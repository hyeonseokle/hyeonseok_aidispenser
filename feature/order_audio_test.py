import json
import sqlite3
import time
import uuid
import wave
import winsound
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


class Speaker:
    def __init__(self):
        self.until = 0
        self.status = "안내 음성 대기"

    def play(self, track):
        path = BASE_DIR / "audio_prompts" / "wav" / f"{track:04d}.wav"

        if not path.is_file():
            self.stop()
            self.status = f"안내 음성 파일 없음: {track:04d}번"
            print("[음성]", self.status)
            return

        with wave.open(str(path), "rb") as audio:
            duration = audio.getnframes() / audio.getframerate()

        winsound.PlaySound(
            str(path),
            winsound.SND_FILENAME
            | winsound.SND_ASYNC
            | winsound.SND_NODEFAULT,
        )

        self.until = time.monotonic() + duration + 0.6
        self.status = f"안내 음성 재생: {track:04d}번"
        print("[음성]", self.status)

    def busy(self):
        return time.monotonic() < self.until

    def stop(self):
        winsound.PlaySound(None, 0)
        self.until = 0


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

        self.state = "WAIT"
        self.section = 0
        self.confirming = False
        self.values = {}
        self.previous = None
        self.menu = None
        self.recipe = None

    def begin(self, previous):
        self.previous = previous
        self.state = "ASK"
        return 12 if previous else 1

    def new(self):
        self.state = "SURVEY"
        self.section = 0
        self.values = {}
        self.confirming = False
        return 2

    def answer(self, number):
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
            "mode": "simulation",
        }

    def screen_text(self):
        if self.state == "WAIT":
            return [
                "고객 확인 중",
                "카메라 앞에 한 명씩 서주세요.",
            ]

        if self.state == "ASK":
            if self.previous:
                return [
                    "이전 주문으로 준비해드릴까요?",
                    self.previous[0],
                    "팔 동그라미·네·1: 예 / 팔 엑스·아니요·2: 신규 주문",
                ]

            return [
                "맞춤 음료 선택을 시작할까요?",
                "팔 동그라미·네·1: 시작 / 팔 엑스·아니요·2: 선택 화면으로",
            ]

        if self.state == "SURVEY":
            field, title, options = self.sections[self.section]

            if field == "soda":
                return [
                    "탄산을 넣어드릴까요?",
                    "팔 동그라미·네·1: 탄산수 / 팔 엑스·아니요·2: 일반 물",
                ]

            choices = " / ".join(
                f"{i}번: {label}"
                for i, (_, label) in enumerate(options, 1)
            )

            return [
                title,
                choices,
                "어느 손가락이든 펼친 개수로 선택하세요.",
            ]

        if self.state == "CONFIRM":
            return [
                "이대로 가상 제조할까요?",
                self.menu,
                "팔 동그라미·네·1: 제조 / 팔 엑스·아니요·2: 다시 선택",
            ]

        if self.state == "MAKING":
            return ["가상 제조 중", self.menu]

        return [
            "가상 제조 완료",
            self.menu,
            "완료 화면 10초 후, 고객이 자리를 비우면 다음 주문을 받습니다.",
        ]


def open_database():
    folder = BASE_DIR / "database"
    folder.mkdir(exist_ok=True)

    conn = sqlite3.connect(folder / "orders_simulation.db")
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

    with conn:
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

    print("[저장 완료] 고객별 가상 주문을 저장했습니다.")


def make_steps(recipe):
    validate_recipe(recipe)

    # 가상 시험은 실제 설정 시간의 20%로 진행합니다.
    scale = 0.2

    steps = [
        (0, "컵 전원 켜기"),
        (0.5 * scale, "컵 전진"),
        (5.5 * scale, "컵 정지"),
        (5.8 * scale, "컵 복귀"),
        (10.8 * scale, "컵 전원 끄기"),
        (11.4 * scale, "펌프 동시 시작"),
    ]

    for channel, duration in recipe["pump_ms"].items():
        steps.append((
            (11.4 + duration / 1000) * scale,
            f"{channel}번 펌프 정지",
        ))

    return sorted(steps, key=lambda item: item[0])


def draw_panel(frame, lines, font):
    image = Image.fromarray(
        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    )
    measure = ImageDraw.Draw(image)
    wrapped = []

    for text in lines:
        current = ""

        for char in str(text):
            if (
                current
                and measure.textlength(current + char, font=font)
                > image.width - 40
            ):
                wrapped.append(current)
                current = char
            else:
                current += char

        wrapped.append(current)

    canvas = Image.new(
        "RGB",
        (image.width, image.height + 20 + len(wrapped) * 32),
        "#111827",
    )
    canvas.paste(image, (0, 0))
    draw = ImageDraw.Draw(canvas)

    for index, line in enumerate(wrapped):
        draw.text(
            (20, image.height + 8 + index * 32),
            line,
            font=font,
            fill="#F8FAFC",
        )

    return cv2.cvtColor(np.array(canvas), cv2.COLOR_RGB2BGR)


def main():
    conn = None
    camera = None
    inputs = None
    started_camera = False
    speaker = Speaker()
    flow = OrderFlow()

    customer_id = None
    candidate = None
    candidate_since = 0
    last_seen = time.monotonic()
    last_detection = 0
    results = []
    misses = 0

    steps = []
    step_index = 0
    making_since = 0
    done_since = 0
    completion_key = None
    stage = ""

    try:
        font = ImageFont.truetype(
            r"C:\Windows\Fonts\malgun.ttf", 23
        )
        conn = open_database()
        face = FaceWorker()
        inputs = MultiInput()

        camera = PyK4A(Config(
            color_resolution=ColorResolution.RES_720P,
            depth_mode=DepthMode.OFF,
            camera_fps=FPS.FPS_15,
            synchronized_images_only=False,
        ))
        camera.start()
        started_camera = True

        window = "음디 주문 시험"
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window, 1000, 800)

        print("[시작] 질문 진행과 안내 음성을 연결했습니다.")
        print("[안내] 음성이 끝난 뒤 답해주세요.")
        print("[안내] 키보드 영문 큐 또는 탈출 키로 프로그램을 종료합니다.")

        while True:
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

            if now - last_detection >= 0.3:
                results = face.recognize(frame)
                last_detection = now

                if results:
                    last_seen = now

                if flow.state == "WAIT":
                    identity = (
                        results[0]["customer_id"] or "GUEST"
                        if len(results) == 1 else None
                    )

                    if identity != candidate:
                        candidate = identity
                        candidate_since = now

                    if identity and now - candidate_since >= 1:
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

                        track = flow.begin(
                            previous_order(conn, customer_id)
                        )
                        speaker.play(track)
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
                elapsed = now - making_since

                while (
                    step_index < len(steps)
                    and elapsed >= steps[step_index][0]
                ):
                    stage = steps[step_index][1]
                    print("[가상 제조]", stage)
                    step_index += 1

                if (
                    elapsed >= steps[-1][0] + 0.2
                    and not speaker.busy()
                ):
                    save_completed(
                        conn, customer_id, flow, completion_key
                    )
                    flow.state = "DONE"
                    done_since = now
                    stage = "모든 가상 출력 정지"
                    speaker.play(6)

            if (
                flow.state == "DONE"
                and now - done_since >= 10
                and now - last_seen >= 3
                and not speaker.busy()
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
            inputs.set_context(context_state, flow, None)

            accepting = (
                flow.state in ("ASK", "SURVEY", "CONFIRM")
                and not speaker.busy()
            )

            raw_key = cv2.waitKey(1) & 0xFF
            key = inputs.poll(frame, raw_key, accepting)

            if raw_key in (ord("q"), 27):
                break

            if accepting and key in (ord("1"), ord("2"), ord("3")):
                number = key - ord("0")
                before = flow.state
                track = flow.answer(number)

                if track is not None:
                    print(f"[질문 진행] {number}번 선택 확정")
                    inputs.set_active(False)
                    speaker.play(track)

                    if before != "MAKING" and flow.state == "MAKING":
                        steps = make_steps(flow.recipe)
                        step_index = 0
                        making_since = time.monotonic()
                        completion_key = "SIM-" + uuid.uuid4().hex
                        stage = "가상 제조 준비"

            lines = flow.screen_text()

            if flow.state == "MAKING":
                lines.append(stage)

            if speaker.busy():
                lines.append("안내 음성 재생 중 · 끝난 뒤 답해주세요.")
            else:
                lines.append("안내 음성 종료 · 화면의 질문에 답해주세요.")

            lines.append(
                "가상 제조 시험 · 실제 펌프와 액추에이터는 작동하지 않음"
            )

            display = draw_panel(frame, lines, font)
            cv2.imshow(window, display)

    except KeyboardInterrupt:
        print("[종료] 프로그램을 종료합니다.")

    except Exception as error:
        print("[오류]", error)

    finally:
        speaker.stop()

        if flow.state == "MAKING":
            print("[종료] 가상 제조 중단 · 주문 미저장")

        if inputs is not None:
            inputs.close()

        if started_camera:
            camera.stop()

        cv2.destroyAllWindows()

        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
