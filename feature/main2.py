"""음디 Azure Kinect 실행 파일: main2.py
기존 main.py와 같은 feature 폴더에 넣고 기존 가상환경에서 실행.
필수: face_worker.py, yunet.py, mixed_inputs.py, models, Azure Kinect SDK/pyk4a.
PC 통신 프로토콜 2(HELLO/READY,2/Q/MAKE)를 지원하는 펌웨어가 필요합니다.
main2.cpp와 연결: USB-TTL TX→PE6, RX→PE7, GND 공통, 9600bps.
기존 main.py는 그대로 두고 이 파일을 실행합니다.
"""
import json
import sqlite3
import time
import uuid
from pathlib import Path
from datetime import datetime

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pyk4a import PyK4A, Config, ColorResolution, DepthMode, FPS
from pyk4a.errors import K4ATimeoutException

from face_worker import FaceWorker
from mixed_inputs import MultiInput


BASE_DIR = Path(__file__).resolve().parent
APPROACH_MIN_MM = 600
APPROACH_MAX_MM = 1800
APPROACH_HOLD_SECONDS = 1.0
ABANDON_SECONDS = 30
MICROPHONE_INDEX = None
# 실제 제조 완료 응답을 받은 주문만 저장합니다.



class MCUBridge:
    """PC serial protocol v2; all serial I/O runs outside the camera loop."""
    def __init__(self):
        import queue
        import threading
        import os
        import serial
        from serial.tools import list_ports
        self.queue = queue.Queue()
        self.buttons = queue.Queue()
        self.stop_event = threading.Event()
        self.fault = ""
        self.ready_question = 0
        self.voice = False
        self.current_question = 0
        self.done_order = None
        self.started_order = None
        self.last_main = time.monotonic()
        self.main_watchdog_armed = False
        self.port = None
        explicit = os.environ.get("AYU_COM", "").strip()
        ports = [explicit] if explicit else [p.device for p in list_ports.comports()]
        for name in ports:
            port = None
            try:
                port = serial.Serial(name, 9600, timeout=0.05, write_timeout=0.5)
                deadline = time.monotonic() + 8
                sent = 0
                found = False
                while time.monotonic() < deadline:
                    if time.monotonic() - sent > 0.5:
                        port.write(b"HELLO\n"); sent = time.monotonic()
                    if port.readline().strip() == b"READY,2":
                        found = True; break
                if not found:
                    if explicit:
                        raise RuntimeError(
                            f"{name}은 열렸지만 ATmega의 READY,2 응답이 없습니다. "
                            "main2.cpp를 빌드한 HEX 업로드와 PE6/PE7/GND 배선을 확인하세요."
                        )
                    continue
                # Stop old activity; never recover or resend an old manufacture command.
                for command, expected in ((b"STOP\n", b"ACK,STOP"), (b"OPEN\n", b"ACK,OPEN")):
                    port.write(command)
                    until = time.monotonic() + 2
                    while time.monotonic() < until:
                        line = port.readline().strip()
                        if line == expected:
                            break
                        if line.startswith(b"ERR,"):
                            raise RuntimeError(line.decode("ascii", "replace"))
                    else:
                        raise RuntimeError("ATmega 초기 연결 응답 시간 초과")
                self.port = port
                print("[ATmega 연결]", name, "9600bps · 프로토콜 2")
                break
            except serial.SerialException as error:
                if explicit and port is None:
                    raise RuntimeError(
                        f"{name} 열기 실패. 포트 번호와 다른 프로그램의 사용 여부를 확인하세요. ({error})"
                    ) from error
                if explicit:
                    raise
            except Exception:
                if explicit:
                    raise
            finally:
                if port is not None and port is not self.port:
                    port.close()
        if self.port is None:
            raise RuntimeError("ATmega 연결 실패. PC 통신 프로토콜 2 펌웨어와 AYU_COM을 확인하세요. main2.cpp 업로드 및 PE6/PE7 배선을 확인하세요.")
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()

    def touch(self):
        self.main_watchdog_armed = True
        self.last_main = time.monotonic()

    def question(self, page, track):
        self.current_question += 1
        qid = self.current_question
        self.voice = bool(track)
        self.queue.put((f"Q,{qid},{page},{track}", f"ACK,Q,{qid}"))
        return qid

    def make(self, recipe, order):
        validate_recipe(recipe)
        v = recipe["selection"]
        fields = [order, self.current_question, v["soda"], v["alcohol"],
                  v["alc_ratio"], v["syrup"], v["syrup_ratio"]]
        self.queue.put(("MAKE," + ",".join(map(str, fields)), f"ACK,MAKE,{order}"))

    def button(self, qid):
        import queue
        value = None
        while True:
            try:
                received_qid, received = self.buttons.get_nowait()
            except queue.Empty:
                break
            if received_qid == qid:
                value = received
        return value

    def _worker(self):
        import queue
        pending = None
        hb = 0
        last_rx = time.monotonic()
        buffer = bytearray()
        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                if now - self.last_main > (3 if self.main_watchdog_armed else 45):
                    raise RuntimeError("카메라·주문 처리 응답 없음")
                # MCU keeps one complete command: wait for every ACK, including HB.
                if pending is None and now - hb >= 0.5:
                    self.port.write(b"HB\n")
                    hb = now
                    pending = ("ACK,HB", now)
                if pending is None:
                    try:
                        command, ack = self.queue.get_nowait()
                    except queue.Empty:
                        pass
                    else:
                        self.port.write((command + "\n").encode("ascii"))
                        pending = (ack, now)
                chunk = self.port.read(max(1, self.port.in_waiting))
                buffer.extend(chunk)
                if len(buffer) > 2048:
                    raise RuntimeError("ATmega 수신 데이터 형식 오류")
                while b"\n" in buffer:
                    raw, _, rest = buffer.partition(b"\n"); buffer = bytearray(rest)
                    line = raw.decode("ascii", "replace").strip()
                    if not line:
                        continue
                    last_rx = time.monotonic()
                    if line.startswith("ERR,"):
                        raise RuntimeError(line)
                    if line == "READY,2":
                        raise RuntimeError("ATmega가 재시작됐습니다. 프로그램과 장치를 다시 시작하세요.")
                    if pending and line == pending[0]:
                        pending = None
                    parts = line.split(",")
                    if len(parts) == 3 and parts[0:2] == ["ACK", "Q"]:
                        self.ready_question = int(parts[2])
                    elif len(parts) == 3 and parts[0:2] == ["ACK", "MAKE"]:
                        self.started_order = int(parts[2])
                    elif len(parts) == 3 and parts[0] == "BUTTON":
                        self.buttons.put((int(parts[1]), int(parts[2])))
                    elif len(parts) == 3 and parts[0] == "AUDIO" and int(parts[2]) == self.current_question:
                        self.voice = parts[1] == "ON"
                    elif len(parts) == 2 and parts[0] == "DONE":
                        self.done_order = int(parts[1])
                if pending and now - pending[1] > 2:
                    # MAKE has no automatic retry: unknown result must never cause a second drink.
                    raise RuntimeError("ATmega 명령 응답 시간 초과")
                if now - last_rx > 2.5:
                    raise RuntimeError("ATmega 연결이 끊겼습니다.")
        except Exception as error:
            self.fault = str(error)
            try:
                self.port.write(b"STOP\n")
            except Exception:
                pass
        finally:
            self.voice = False

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=1)
        try:
            self.port.write(b"STOP\n")
        except Exception:
            pass
        self.port.close()


class Speaker:
    """Audio playback is exclusively on ATmega's UART0 MP3 module."""
    def __init__(self, bridge):
        self.bridge = bridge
    def busy(self):
        return self.bridge.voice


def customer_in_zone(capture, result, width, height):
    x, y, w, h = result["box"]
    cx, cy = (x + w / 2) / width, (y + h / 2) / height
    if not (0.25 <= cx <= 0.75 and 0.10 <= cy <= 0.90):
        return False
    depth = capture.transformed_depth
    if depth is None:
        return False
    # Central face region avoids background values near the bounding-box edge.
    x0, x1 = max(0, int(x+w*.25)), min(width, int(x+w*.75))
    y0, y1 = max(0, int(y+h*.25)), min(height, int(y+h*.75))
    region = depth[y0:y1, x0:x1]
    valid = region[region > 0]
    return valid.size >= 20 and APPROACH_MIN_MM <= float(np.median(valid)) <= APPROACH_MAX_MM


def hardware_question(flow):
    if flow.state == "WAIT":
        return 0, 0
    if flow.state == "ASK":
        return (2, 12) if flow.previous else (1, 1)
    if flow.state == "CONFIRM":
        return 8, 13
    if flow.state == "SURVEY":
        return [(3, 2), (4, 3), (5, 10), (6, 4), (7, 11)][flow.section]
    return None


class OrderFlow:
    def __init__(self):
        self.sections = [
            ("soda", "탄산 선택", [
                (1, "탄산수"), (0, "일반 물"),
            ]),
            ("alcohol", "술 선택", [
                (1, "알코올"), (2, "위스키"), (0, "없음"),
            ]),
            ("alc_ratio", "술 비율", [
                (1, "10%"), (2, "20%"), (3, "30%"),
            ]),
            ("syrup", "시럽 선택", [
                (1, "레몬"), (2, "복숭아"), (3, "자몽"),
            ]),
            ("syrup_ratio", "시럽 비율", [
                (1, "10%"), (2, "20%"), (3, "30%"),
            ]),
        ]

        self.question_id = 0
        self.last_choice = "아직 선택하지 않았습니다."
        self.state = "WAIT"
        self.section = 0
        self.confirming = False
        self.values = {}
        self.previous = None
        self.menu = None
        self.recipe = None

    def begin(self, previous):
        self.previous = previous
        self.question_id += 1
        self.state = "ASK"
        return 12 if previous else 1

    def new(self):
        self.question_id += 1
        self.state = "SURVEY"
        self.section = 0
        self.values = {}
        self.confirming = False
        return 2

    def allowed_numbers(self):
        if self.state in ("ASK", "CONFIRM"):
            return (1, 2)
        if self.state == "SURVEY":
            return tuple(range(1, len(self.sections[self.section][2]) + 1))
        return ()

    def answer(self, number):
        if type(number) is not int or number not in self.allowed_numbers():
            print("[선택 무시] 현재 화면에 표시된 번호만 선택해주세요.")
            return None
        self.last_choice = f"{number}번 선택 확정"
        self.question_id += 1
        if self.state == "ASK":
            if number == 1 and self.previous:
                self.menu, self.recipe = self.previous
                self.state = "CONFIRM"
                self.confirming = True
                return 13

            if number in (1, 2):
                return self.new()

        elif self.state == "SURVEY":
            field, _, options = self.sections[self.section]

            if not 1 <= number <= len(options):
                print("[안내] 화면에 표시된 번호만 선택해주세요.")
                return None

            self.values[field] = options[number - 1][0]
            self.section += 1

            if self.section == 2 and self.values.get("alcohol") == 0:
                self.values["alc_ratio"] = 0
                self.section += 1

            if self.section == len(self.sections):
                self.menu, self.recipe = self.build()
                self.state = "CONFIRM"
                self.confirming = True
                return 13

            field = self.sections[self.section][0]
            return {
                "soda": 2,
                "alcohol": 3,
                "alc_ratio": 10,
                "syrup": 4,
                "syrup_ratio": 11,
            }[field]

        elif self.state == "CONFIRM":
            if number == 1:
                self.state = "MAKING"
                return 5

            if number == 2:
                return self.new()

        return None

    def build(self):
        v = self.values

        alcohol_ml = (
            (140 * v["alc_ratio"] + 5) // 10
            if v["alcohol"] else 0
        )
        syrup_ml = (140 * v["syrup_ratio"] + 5) // 10
        base_ml = 140 - alcohol_ml - syrup_ml

        pumps = {
            str(v["syrup"] + 2): {
                1: 5000, 2: 7000, 3: 9000
            }[v["syrup_ratio"]],
            "7" if v["soda"] else "6":
                (base_ml * 4000 + 25) // 50,
        }

        if v["alcohol"]:
            pumps[str(v["alcohol"])] = (
                alcohol_ml * 7600 + 5
            ) // 10

        syrup = dict(self.sections[3][2])[v["syrup"]]
        base = dict(self.sections[0][2])[v["soda"]]
        alcohol = dict(self.sections[1][2])[v["alcohol"]]

        menu = (
            f"{syrup} / {base} / {alcohol}"
            f" / 시럽 {v['syrup_ratio'] * 10}%"
        )

        if v["alcohol"]:
            menu += f" / 술 {v['alc_ratio'] * 10}%"

        return menu, {
            "pump_ms": pumps,
            "selection": dict(v),
            "total_ml": 140,
            "mode": "hardware",
        }


def open_database():
    folder = BASE_DIR / "database"
    folder.mkdir(exist_ok=True)

    conn = sqlite3.connect(folder / "orders_hardware.db")
    conn.execute("PRAGMA foreign_keys = ON")

    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS customers (
                customer_id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id TEXT NOT NULL,
                menu_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                order_date TEXT NOT NULL,
                FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS order_details (
                order_id INTEGER PRIMARY KEY,
                completion_key TEXT UNIQUE NOT NULL,
                recipe_json TEXT NOT NULL,
                FOREIGN KEY(order_id) REFERENCES orders(order_id)
            )
        """)

    return conn


def previous_order(conn, customer_id):
    if customer_id is None:
        return None

    row = conn.execute("""
        SELECT o.menu_name, d.recipe_json
        FROM orders o
        LEFT JOIN order_details d ON d.order_id=o.order_id
        WHERE o.customer_id=?
        ORDER BY o.order_id DESC LIMIT 1
    """, (customer_id,)).fetchone()

    if not row or not row[1]:
        return None

    try:
        recipe = json.loads(row[1])
        validate_recipe(recipe)
    except (ValueError, TypeError, KeyError):
        print("[주문] 이전 배합을 사용할 수 없어 신규 주문으로 진행합니다.")
        return None

    return row[0], recipe


def validate_recipe(recipe):
    if not isinstance(recipe, dict):
        raise ValueError("배합 형식 오류")

    pumps = recipe.get("pump_ms")

    if not isinstance(pumps, dict) or not pumps:
        raise ValueError("펌프 배합 없음")

    for channel, duration in pumps.items():
        if str(channel) not in tuple(str(i) for i in range(1, 8)):
            raise ValueError("펌프 채널 오류")

        if type(duration) is not int or not 1 <= duration <= 45000:
            raise ValueError("펌프 시간 오류")


def save_completed(conn, customer_id, flow, completion_key):
    if customer_id is None:
        print("[완료] 미등록 고객의 개인 주문 기록은 저장하지 않습니다.")
        return

    validate_recipe(flow.recipe)
    payload = json.dumps(flow.recipe, ensure_ascii=False)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("""SELECT o.order_id, o.customer_id, o.menu_name, o.quantity, d.recipe_json
            FROM order_details d JOIN orders o ON o.order_id=d.order_id
            WHERE d.completion_key=?""", (completion_key,)).fetchone()
        if existing:
            if (existing[1:4] != (customer_id, flow.menu, 1)
                    or json.loads(existing[4]) != flow.recipe):
                raise ValueError("같은 완료 번호에 서로 다른 주문이 전달됐습니다.")
            return existing[0]
        cursor = conn.execute("""
            INSERT INTO orders
                (customer_id, menu_name, quantity, order_date)
            VALUES (?, ?, ?, ?)
        """, (
            customer_id,
            flow.menu,
            1,
            datetime.now().isoformat(timespec="seconds"),
        ))

        conn.execute("""
            INSERT INTO order_details
                (order_id, completion_key, recipe_json)
            VALUES (?, ?, ?)
        """, (
            cursor.lastrowid,
            completion_key,
            json.dumps(flow.recipe, ensure_ascii=False),
        ))

    print("[저장 완료] 고객별 실제 주문을 저장했습니다.")
    return cursor.lastrowid


UI_FONT_PATH = r"C:\Windows\Fonts\malgun.ttf"
_UI_FONTS = {}


def ui_font(size):
    if size not in _UI_FONTS:
        _UI_FONTS[size] = ImageFont.truetype(UI_FONT_PATH, size)
    return _UI_FONTS[size]


def screen_content(flow, registering=False):
    """화면에는 고객 식별 정보나 인식 진단 정보를 전달하지 않습니다."""
    if registering:
        return {"title": "얼굴 등록 중", "subtitle": "한 명만 정면을 바라봐 주세요.", "options": [], "done": False}
    state = flow.state
    if state == "WAIT":
        return {"title": "고객 확인 중", "subtitle": "카메라를 바라봐 주세요.", "options": [], "done": False}
    binary = [("동그라미", "예"), ("엑스", "아니오")]
    if state == "ASK":
        return {"title": "지난 주문으로 드릴까요?" if flow.previous else "음료를 선택할까요?",
                "subtitle": flow.previous[0] if flow.previous else "",
                "options": binary, "done": False}
    if state == "SURVEY":
        field, _, options = flow.sections[flow.section]
        titles = {"soda": "탄산을 넣을까요?", "alcohol": "술을 선택해 주세요.",
                  "alc_ratio": "술의 비율을 선택해 주세요.", "syrup": "시럽을 선택해 주세요.",
                  "syrup_ratio": "시럽 비율을 선택해 주세요."}
        choices = binary if field == "soda" else [(str(i), label) for i, (_, label) in enumerate(options, 1)]
        return {"title": titles[field], "subtitle": "", "options": choices, "done": False}
    if state == "CONFIRM":
        return {"title": "이대로 만들어 드릴까요?", "subtitle": flow.menu or "",
                "options": binary, "done": False}
    if state == "MAKING":
        return {"title": "음료를 만들고 있어요", "subtitle": "잠시만 기다려 주세요.", "options": [], "done": False}
    return {"title": "음료가 완성됐어요", "subtitle": "컵을 가져가세요", "options": [], "done": True}


def draw_panel(frame, content, font=None, speaking=False):
    image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    width, height = image.size
    scale = width / 1280
    title_font = ui_font(max(24, round(52 * scale)))
    subtitle_font = ui_font(max(18, round((34 if content["done"] else 25) * scale)))
    option_font = ui_font(max(19, round(30 * scale)))
    small_font = ui_font(max(16, round(20 * scale)))
    padding = max(18, round(36 * scale))
    measure = ImageDraw.Draw(image)
    max_width = width - padding * 2

    def wrap(text, chosen_font):
        lines, current = [], ""
        for char in str(text):
            if current and measure.textlength(current + char, font=chosen_font) > max_width:
                lines.append(current)
                current = char
            else:
                current += char
        if current:
            lines.append(current)
        return lines

    title_lines = wrap(content["title"], title_font)
    subtitle_lines = wrap(content.get("subtitle", ""), subtitle_font)
    title_height = round(title_font.size * 1.35)
    subtitle_height = round(subtitle_font.size * 1.45)
    options = content.get("options", [])
    icon_space = round(55 * scale) if content["done"] else 0
    speaking_space = round(30 * scale) if speaking and options else 0
    options_space = round(78 * scale) if options else 0
    panel_height = max(round(205 * scale), padding * 2 + icon_space + speaking_space
                       + len(title_lines) * title_height + len(subtitle_lines) * subtitle_height
                       + options_space)
    canvas = Image.new("RGB", (width, height + panel_height), "#101827")
    canvas.paste(image, (0, 0))
    draw = ImageDraw.Draw(canvas)
    y = height + padding

    def centered(text, chosen_font, color):
        text_width = draw.textlength(text, font=chosen_font)
        draw.text(((width - text_width) / 2, y), text, font=chosen_font, fill=color, anchor="lt")

    if content["done"]:
        radius = max(14, round(20 * scale))
        cx, cy = width / 2, y + radius
        draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), fill="#70EFCA")
        draw.line([(cx-radius*.5, cy), (cx-radius*.1, cy+radius*.4), (cx+radius*.55, cy-radius*.45)],
                  fill="#101827", width=max(2, round(4*scale)))
        y += icon_space
    if speaking and options:
        centered("안내 중 · 동작으로 선택 가능", small_font, "#A8B5C9")
        y += speaking_space
    for line in title_lines:
        centered(line, title_font, "#FFFFFF")
        y += title_height
    for line in subtitle_lines:
        centered(line, subtitle_font, "#DCE5F0" if content["done"] else "#BFCBDC")
        y += subtitle_height
    if options:
        y += round(12 * scale)
        gap = max(10, round(16 * scale))
        box_width = (max_width - gap * (len(options)-1)) / len(options)
        box_height = max(44, round(60 * scale))
        for index, (number, label) in enumerate(options):
            x = padding + index * (box_width + gap)
            draw.rounded_rectangle((x, y, x + box_width, y + box_height),
                                   radius=max(8, round(12*scale)), fill="#1D2A3F",
                                   outline="#3B4B63", width=1)
            text = f"{number}  {label}"
            chosen_font = option_font
            # 어떤 창 크기에서도 선택지가 상자 밖으로 나가지 않도록 조정합니다.
            while draw.textlength(text, font=chosen_font) > box_width - 16 and chosen_font.size > 14:
                chosen_font = ui_font(chosen_font.size - 1)
            text_width = draw.textlength(text, font=chosen_font)
            draw.text((x + (box_width-text_width)/2, y + box_height/2), text,
                      font=chosen_font, fill="#F7FAFF", anchor="lm")
    return cv2.cvtColor(np.array(canvas), cv2.COLOR_RGB2BGR)


def main():
    conn = None
    camera = None
    inputs = None
    started_camera = False
    bridge = None
    speaker = None
    flow = OrderFlow()

    customer_id = None
    candidate = None
    candidate_since = 0
    last_seen = time.monotonic()
    last_detection = 0
    results = []
    misses = 0

    synced_identity = None
    active_qid = 0
    order_number = None
    making_since = 0
    done_since = 0
    completion_key = None
    stage = ""

    try:
        ui_font(52)
        bridge = MCUBridge()
        speaker = Speaker(bridge)
        conn = open_database()
        face = FaceWorker()
        inputs = MultiInput(microphone_index=MICROPHONE_INDEX)

        camera = PyK4A(Config(
            color_resolution=ColorResolution.RES_720P,
            depth_mode=DepthMode.NFOV_UNBINNED,
            camera_fps=FPS.FPS_15,
            synchronized_images_only=False,
        ))
        camera.start()
        started_camera = True

        window = "음디 주문"
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window, 1000, 800)

        print("[시작] 음디 통합 프로그램 · 실행 파일은 main2.py입니다. Azure Kinect를 사용합니다.")
        print("[얼굴 등록] 대기 중 영문 알 키: 본인 얼굴 등록 동의 및 시작")
        print("[안내] 안내 중에도 손가락·팔 O/X·키보드로 선택할 수 있습니다. 모션은 0.5초 유지하세요.")
        print("[안내] 키보드 영문 큐 또는 탈출 키로 프로그램을 종료합니다.")

        while True:
            bridge.touch()
            if bridge.fault:
                raise RuntimeError(bridge.fault)
            try:
                capture = camera.get_capture(timeout=2000)
                misses = 0

            except K4ATimeoutException:
                misses += 1
                inputs.set_active(False)
                print(f"[카메라] 영상 수신 재시도: {misses}/5")

                if cv2.waitKey(10) & 0xFF in (ord("q"), 27):
                    break

                if misses >= 5:
                    raise RuntimeError("카메라 연결을 확인해주세요.")

                continue

            if capture.color is None:
                continue

            color = capture.color
            frame = (
                cv2.cvtColor(color, cv2.COLOR_BGRA2BGR)
                if color.shape[2] == 4 else color.copy()
            )
            now = time.monotonic()

            detect_interval = 0.1 if face.registering else (0.6 if flow.state == "WAIT" else 0.3)
            if now - last_detection >= detect_interval:
                results = face.recognize(frame)
                last_detection = now

                if results:
                    last_seen = now

                if flow.state == "WAIT":
                    identity = (
                        results[0]["customer_id"] or "GUEST"
                        if len(results) == 1 and customer_in_zone(capture, results[0], frame.shape[1], frame.shape[0]) else None
                    )

                    if identity != candidate:
                        candidate = identity
                        candidate_since = now

                    if identity and not face.registering and now - candidate_since >= APPROACH_HOLD_SECONDS:
                        customer_id = (
                            None if identity == "GUEST" else identity
                        )

                        if customer_id:
                            with conn:
                                conn.execute("""
                                    INSERT INTO customers(customer_id, name)
                                    VALUES (?, ?)
                                    ON CONFLICT(customer_id) DO NOTHING
                                """, (customer_id, customer_id))

                        flow.begin(previous_order(conn, customer_id))
                        inputs.set_active(False)

            for result in results:
                x, y, width, height = result["box"]
                cv2.rectangle(
                    frame,
                    (x, y),
                    (x + width, y + height),
                    (0, 220, 0),
                    2,
                )

            if flow.state == "MAKING":
                if now - making_since > 75:
                    raise RuntimeError("제조 완료 응답 시간 초과")
                if bridge.done_order == order_number:
                    save_completed(conn, customer_id, flow, completion_key)
                    flow.state = "DONE"
                    done_since = now
                    print("[제조 완료] ATmega 구동 종료 응답 수신")

            if (flow.state in ("ASK", "SURVEY", "CONFIRM")
                    and now - last_seen > ABANDON_SECONDS):
                flow = OrderFlow()
                customer_id = None
                candidate = None
                inputs.set_active(False)

            if (
                flow.state == "DONE"
                and now - done_since >= 10
                and now - last_seen >= 3
            ):
                flow = OrderFlow()
                customer_id = None
                candidate = None
                stage = ""
                inputs.set_active(False)

            # 기존 혼합 인식기에 질문 종류를 알려줍니다.
            context_state = (
                "SURVEY" if flow.state == "CONFIRM" else flow.state
            )
            inputs.set_context(context_state, flow, None,
                               question_id=flow.question_id,
                               allowed=flow.allowed_numbers())

            identity = (id(flow), flow.question_id, flow.state)
            question = hardware_question(flow)
            if question is not None and identity != synced_identity:
                active_qid = bridge.question(*question)
                synced_identity = identity
            accepting = (
                flow.state in ("ASK", "SURVEY", "CONFIRM")
                and bridge.ready_question == active_qid
            )

            raw_key = cv2.waitKey(1) & 0xFF
            reason = "고객 또는 주문 진행 대기 중"
            button = bridge.button(active_qid)
            input_key = raw_key if raw_key in (ord("q"), 27, ord("r")) else (
                ord(str(button)) if button in flow.allowed_numbers() else raw_key)
            if flow.state in ("ASK", "SURVEY", "CONFIRM"):
                key = inputs.poll(frame, input_key, accepting, reason=reason,
                                  voice_active=not speaker.busy())
            else:
                inputs.set_active(False)
                key = 255

            if raw_key in (ord("q"), 27):
                break

            if raw_key == ord("r"):
                if flow.state == "WAIT":
                    face.start_registration()
                    candidate = None
                    candidate_since = time.monotonic()
                else:
                    print("[안내] 얼굴 등록은 고객 대기 화면에서만 가능합니다.")

            if accepting and key in (ord("1"), ord("2"), ord("3")):
                number = key - ord("0")
                before = flow.state
                track = flow.answer(number)

                if track is not None:
                    state_names = {"ASK":"주문 시작", "SURVEY":"음료 선택", "CONFIRM":"최종 확인", "MAKING":"음료 제조"}
                    flow.last_choice = f"{inputs.last_source}: {number}번 선택 확정"
                    print(f"[질문 진행] {flow.last_choice} → {state_names.get(flow.state, flow.state)}")
                    inputs.set_active(False)

                    if before != "MAKING" and flow.state == "MAKING":
                        making_since = time.monotonic()
                        order_number = (uuid.uuid4().int & 0xFFFFFFFF) or 1
                        completion_key = "HW-" + uuid.uuid4().hex
                        bridge.make(flow.recipe, order_number)
                        stage = "ATmega 제조 시작 대기"

            # 안내 문구는 이 하단 패널 한 곳에서만 그립니다.
            content = screen_content(flow, registering=face.registering)
            # Application-level sleep: black preview; camera still watches for approach.
            if flow.state == "WAIT" and not face.registering:
                frame[:] = 0
                content = {"title": "대기 중", "subtitle": "가까이 오시면 시작합니다.", "options": [], "done": False}
            display = draw_panel(frame, content, speaking=speaker.busy())
            cv2.imshow(window, display)

    except KeyboardInterrupt:
        print("[종료] 프로그램을 종료합니다.")

    except Exception as error:
        print("[오류]", error)
        if bridge is not None:
            bridge.close()
            bridge = None
        # Make communication failures visible instead of silently returning to a prompt.
        if started_camera:
            frame = np.zeros((360, 1280, 3), dtype=np.uint8)
            content = {"title": "작동을 중지했어요", "subtitle": str(error), "options": [], "done": False}
            cv2.imshow(window, draw_panel(frame, content))
            print("[안내] 출력 정지. 오류를 확인한 뒤 창에서 아무 키나 누르세요.")
            cv2.waitKey(0)

    finally:
        if bridge is not None:
            bridge.close()

        if flow.state == "MAKING":
            print("[종료] 제조 중단 · 미완료 주문 미저장")

        if inputs is not None:
            inputs.close()

        if started_camera:
            camera.stop()

        cv2.destroyAllWindows()

        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
