"""AYU Dispenser PC controller for ATmega128 using xxxxxxxxxxxx.c.

Hardware is disabled by default. Run --demo first.
With --hardware and --port COMx, explicit ARM then START is required.
"""
from __future__ import annotations

import argparse
import queue
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
QUESTIONS = {
    'IDLE': '대기: S를 눌러 주문 시작',
    'CARBON': '탄산 선택: 1 탄산수 / 2 물',
    'ALCOHOL': '술 선택: 1 소주 / 2 위스키 / 3 선택 안함',
    'ALC_AMOUNT': '술 양: 1 조금(5초) / 2 보통(10초) / 3 많이(15초)',
    'SYRUP': '시럽: 1 레몬 / 2 복숭아 / 3 자몽',
    'SYRUP_LEVEL': '시럽 농도: 1 연하게(7초) / 2 보통(9초) / 3 진하게(11초)',
    'CUP': '컵 배출 중',
    'DISPENSE': '음료 제조 중',
    'DONE': '제조 완료',
    'CANCEL': '취소됨',
    'ERROR': '보드 오류',
    'CLEANING': '세척 중',
    'CLEAN_DONE': '세척 완료',
    'SERVICE': '보드 점검 모드',
}
NEXT = {
    'CARBON': lambda k: 'ALCOHOL' if k in '12' else None,
    'ALCOHOL': lambda k: 'SYRUP' if k == '3' else 'ALC_AMOUNT',
    'ALC_AMOUNT': lambda k: 'SYRUP',
    'SYRUP': lambda k: 'SYRUP_LEVEL',
    'SYRUP_LEVEL': lambda k: 'CUP',
}


class Controller:
    def __init__(self, port: str | None, demo: bool):
        self.demo = demo
        self.state = 'IDLE'
        self.port = port
        self.serial = None
        self.lock = threading.Lock()
        self.message_q: queue.Queue[str] = queue.Queue()
        self.log_q: queue.Queue[str] = queue.Queue()
        self.running = True
        self.armed = False
        self.recipe = {}
        self.logged = False
        self.started_at = 0.0
        self.demo_pump_seconds = 11.0
        self.last_vision = '-'
        self.db = sqlite3.connect(ROOT / 'orders.db', check_same_thread=False)
        self.db.execute('''CREATE TABLE IF NOT EXISTS pc_orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            soda TEXT, alcohol TEXT, alcohol_level TEXT,
            syrup TEXT, syrup_level TEXT, result TEXT
        )''')
        self.db.commit()
        if not demo:
            import serial
            if not port:
                raise RuntimeError('실제 보드 연결 시 --port COM번호가 필요해요.')
            self.serial = serial.Serial(port=port, baudrate=9600, timeout=0.1, write_timeout=0.5)
            time.sleep(1)
            self.serial.reset_input_buffer()
            threading.Thread(target=self._reader, daemon=True).start()
            self.send('PING')
            self.send('STATUS')

    def log(self, msg):
        self.log_q.put(msg)
        print(msg, flush=True)

    def _reader(self):
        while self.running:
            try:
                line = self.serial.readline().decode('ascii', errors='replace').strip()
                if line:
                    self.message_q.put(line)
            except Exception as exc:
                self.message_q.put(f'ERR SERIAL {exc}')
                self.running = False
                break

    def send(self, command: str):
        if self.demo:
            self._demo_send(command)
            return
        try:
            self.serial.write((command + '\n').encode('ascii'))
        except Exception as exc:
            self.log(f'[전송 실패] {exc}')

    def _demo_send(self, cmd):
        if cmd == 'STOP':
            self.armed = False
            self._set_state('IDLE')
        elif cmd == 'ARM':
            if self.state == 'IDLE':
                self.armed = True
                self.log('[DEMO] ARM 승인')
        elif cmd == 'START':
            if self.state == 'IDLE' and self.armed:
                self.armed = False
                self.recipe = {}
                self.logged = False
                self._set_state('CARBON')
        elif cmd in ('1', '2', '3') and self.state in NEXT:
            self._save_selection(cmd)
            target = NEXT[self.state](cmd)
            if target:
                self._set_state(target)
                if target == 'CUP':
                    syrup_s = {'1': 7.0, '2': 9.0, '3': 11.0}.get(self.recipe.get('syrup_level'), 11.0)
                    alcohol_s = {'1': 5.0, '2': 10.0, '3': 15.0}.get(self.recipe.get('alcohol_level'), 0.0)
                    self.demo_pump_seconds = max(3.0, syrup_s, alcohol_s)
                    self.started_at = time.monotonic()
        elif cmd == 'STATUS':
            self.log(f'STATE {self.state}')

    def _save_selection(self, choice):
        key = {
            'CARBON': 'soda', 'ALCOHOL': 'alcohol',
            'ALC_AMOUNT': 'alcohol_level', 'SYRUP': 'syrup',
            'SYRUP_LEVEL': 'syrup_level'
        }.get(self.state)
        if key:
            self.recipe[key] = choice

    def _set_state(self, state):
        if state != self.state:
            self.state = state
            self.log(f'[상태] {state}: {QUESTIONS.get(state, state)}')
            if state == 'DONE' and not self.logged:
                self._record_order()
            if state == 'IDLE':
                self.armed = False

    def _record_order(self):
        self.db.execute('''INSERT INTO pc_orders
            (soda, alcohol, alcohol_level, syrup, syrup_level, result)
            VALUES (?, ?, ?, ?, ?, 'DONE')''',
            tuple(self.recipe.get(k, '') for k in
                  ('soda', 'alcohol', 'alcohol_level', 'syrup', 'syrup_level')))
        self.db.commit()
        self.logged = True
        self.log('[DB] 완료 주문 기록')

    def step(self):
        while True:
            try:
                line = self.message_q.get_nowait()
            except queue.Empty:
                break
            if line.startswith('STATE '):
                self._set_state(line[6:])
            elif line.startswith('OK ') or line.startswith('ERR ') or line.startswith('PONG'):
                self.log('[보드] ' + line)
            # All other lines are informational.
        if self.demo and self.state == 'CUP' and time.monotonic() - self.started_at > 4.4:
            self._set_state('DISPENSE')
            self.started_at = time.monotonic()
        elif self.demo and self.state == 'DISPENSE' and time.monotonic() - self.started_at > self.demo_pump_seconds:
            self._set_state('DONE')
            self.started_at = time.monotonic()
        elif self.demo and self.state == 'DONE' and time.monotonic() - self.started_at > 10:
            self._set_state('IDLE')

    def handle_key(self, key: str):
        key = key.lower()
        if key == 'x':
            self.send('STOP')
            return
        if key == 's':
            if self.state != 'IDLE':
                self.log('[안내] 대기 상태에서만 주문을 시작합니다.')
                return
            self.recipe = {}
            self.logged = False
            # Explicit user action only: arm and start. Never auto-start on detection.
            self.send('ARM')
            if not self.demo:
                time.sleep(0.12)
            self.send('START')
            return
        if key in ('1', '2', '3'):
            if self.state in NEXT:
                self._save_selection(key)
                self.send(key)
            else:
                self.log('[안내] 선택할 질문 화면이 아닙니다.')

    def close(self):
        self.running = False
        if self.serial:
            try:
                self.send('DISARM')
                self.serial.close()
            except Exception:
                pass
        self.db.close()


def camera_mode(ctrl: Controller, gesture_input: bool, voice_enabled: bool):
    import cv2
    import numpy as np
    from pyk4a import PyK4A, Config, ColorResolution, DepthMode, FPS

    # Optional models. Never pretend unknown people are registered customers.
    face_detector = None
    face_path = ROOT / 'models' / 'face_detection_yunet_2023mar.onnx'
    if face_path.exists() and hasattr(cv2, 'FaceDetectorYN_create'):
        try:
            face_detector = cv2.FaceDetectorYN_create(str(face_path), '', (1280, 720))
        except Exception as exc:
            ctrl.log(f'[얼굴 모델 경고] {exc}')

    pose = None
    if gesture_input:
        try:
            import mediapipe as mp
            if hasattr(mp, 'solutions'):
                pose = mp.solutions.pose.Pose(
                    static_image_mode=False, model_complexity=0,
                    min_detection_confidence=0.6,
                    min_tracking_confidence=0.6)
            else:
                ctrl.log('[안내] MediaPipe solutions 미지원: 모션 입력 꺼짐')
        except Exception as exc:
            ctrl.log(f'[모션 모델 경고] {exc}')

    # Speech input, if explicitly enabled, runs in a separate thread.
    if voice_enabled:
        threading.Thread(target=voice_worker, args=(ctrl,), daemon=True).start()

    kinect = PyK4A(Config(
        color_resolution=ColorResolution.RES_720P,
        depth_mode=DepthMode.NFOV_UNBINNED,
        camera_fps=FPS.FPS_30, synchronized_images_only=True))
    started = False
    stable_gesture, stable_since, last_auto = '-', 0., 0.
    try:
        kinect.start()
        started = True
        ctrl.log('[카메라] RGB / Depth / IR 시작')
        while ctrl.running:
            ctrl.step()
            capture = kinect.get_capture()
            if capture.color is None or capture.depth is None or capture.ir is None:
                continue
            rgb = capture.color[:, :, :3].copy()
            depth = cv2.applyColorMap(
                cv2.convertScaleAbs(capture.depth, alpha=255 / 4000),
                cv2.COLORMAP_JET)
            ir = cv2.cvtColor(
                cv2.convertScaleAbs(capture.ir, alpha=255 / 2000),
                cv2.COLOR_GRAY2BGR)
            if face_detector is not None:
                try:
                    face_detector.setInputSize((rgb.shape[1], rgb.shape[0]))
                    _, faces = face_detector.detect(rgb)
                    if faces is not None:
                        for face in faces:
                            x, y, w, h = [int(v) for v in face[:4]]
                            cv2.rectangle(rgb, (x, y), (x + w, y + h), (0, 255, 0), 2)
                except Exception:
                    pass
            gesture = '-'
            if pose is not None:
                try:
                    res = pose.process(cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB))
                    if res.pose_landmarks:
                        lm = res.pose_landmarks.landmark
                        # approximate arms above head = O, crossed wrists around chest = X
                        L = [lm[i] for i in (11, 12, 15, 16, 0)]
                        ls, rs, lw, rw, nose = L
                        valid = all(p.visibility > .65 for p in (ls, rs, lw, rw))
                        if valid:
                            if lw.y < nose.y and rw.y < nose.y:
                                gesture = 'O'
                            elif abs(lw.x - rw.x) < .12 and abs(lw.y - rw.y) < .18 \
                                 and .2 < (lw.y + rw.y) / 2 < .75:
                                gesture = 'X'
                except Exception:
                    pass
            now = time.monotonic()
            if gesture != stable_gesture:
                stable_gesture, stable_since = gesture, now
            if (gesture_input and gesture in ('O', 'X') and
                ctrl.state == 'CARBON' and now - stable_since > 1.2 and
                now - last_auto > 3.0):
                ctrl.log(f'[모션 입력] {gesture}')
                ctrl.handle_key('1' if gesture == 'O' else '2')
                last_auto = now
            panels = []
            for title, img in [('RGB', rgb), ('DEPTH', depth), ('IR', ir)]:
                img = cv2.resize(img, (480, 270))
                cv2.putText(img, title, (12, 26), cv2.FONT_HERSHEY_SIMPLEX,
                            .8, (255, 255, 255), 2)
                panels.append(img)
            combined = np.hstack(panels)
            cv2.rectangle(combined, (0, 270), (1440, 350), (25, 25, 25), -1)
            cv2.putText(combined, f'STATE: {ctrl.state}   GESTURE: {gesture}',
                        (15, 305), cv2.FONT_HERSHEY_SIMPLEX, .8, (255, 255, 255), 2)
            cv2.putText(combined, 'S:START   1/2/3:CHOOSE   X:STOP   Q:QUIT',
                        (15, 337), cv2.FONT_HERSHEY_SIMPLEX, .72, (255, 255, 255), 2)
            cv2.imshow('AYU Dispenser - xxxxxxxxxxxx', combined)
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            if key in [ord('s'), ord('x'), ord('1'), ord('2'), ord('3')]:
                ctrl.handle_key(chr(key))
    finally:
        if started:
            kinect.stop()
        if pose is not None:
            pose.close()
        cv2.destroyAllWindows()


def voice_worker(ctrl: Controller):
    try:
        import speech_recognition as sr
        recognizer = sr.Recognizer()
        microphone = sr.Microphone()
        with microphone as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.8)
        ctrl.log('[음성] 한국어 예/아니오 사용 가능 (탄산 질문에서만)')
        while ctrl.running:
            if ctrl.state != 'CARBON':
                time.sleep(.25)
                continue
            try:
                with microphone as source:
                    audio = recognizer.listen(source, timeout=2, phrase_time_limit=2.5)
                words = recognizer.recognize_google(audio, language='ko-KR').replace(' ', '')
            except (sr.WaitTimeoutError, sr.UnknownValueError):
                continue
            except sr.RequestError as exc:
                ctrl.log(f'[음성 네트워크 경고] {exc}')
                time.sleep(2)
                continue
            if ctrl.state == 'CARBON':
                if words in ('네', '예', '응', '좋아', '오케이', '고고'):
                    ctrl.log(f'[음성] {words} -> 탄산수')
                    ctrl.handle_key('1')
                elif words in ('아니', '아니요', '아니오', '놉', '싫어'):
                    ctrl.log(f'[음성] {words} -> 물')
                    ctrl.handle_key('2')
    except Exception as exc:
        # Includes microphone errors, network recognition errors and timeouts.
        ctrl.log(f'[음성 입력 종료] {exc}')


def console_mode(ctrl):
    ctrl.log('[실행] S 시작 / 1,2,3 선택 / X 정지 / Q 종료')
    stop = threading.Event()

    def inputs():
        while not stop.is_set():
            try:
                value = input('명령 > ').strip().lower()
            except (EOFError, KeyboardInterrupt):
                value = 'q'
            if value == 'q':
                stop.set()
                return
            if value in ('s', '1', '2', '3', 'x'):
                ctrl.handle_key(value)
            elif value == 'status':
                ctrl.send('STATUS')
            elif value == 'ping':
                ctrl.send('PING')
            else:
                ctrl.log('S/1/2/3/X/Q, status, ping 중 하나를 입력하세요.')

    thread = threading.Thread(target=inputs, daemon=True)
    thread.start()
    while not stop.is_set() and ctrl.running:
        ctrl.step()
        time.sleep(.05)


def main():
    ap = argparse.ArgumentParser(description='AYU Dispenser - xxxxxxxxxxxx')
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true', help='시뮬레이션: 실제 펌프 작동 없음')
    mode.add_argument('--hardware', action='store_true', help='실제 보드 사용')
    ap.add_argument('--port', help='USB-UART1 포트, 예: COM7')
    ap.add_argument('--camera', action='store_true', help='RGB/Depth/IR 화면 켜기')
    ap.add_argument('--gesture-input', action='store_true', help='O/X 탄산 질문 입력 활성화')
    ap.add_argument('--voice', action='store_true', help='마이크 입력 (Google 인식, 인터넷 필요)')
    args = ap.parse_args()
    if args.hardware and not args.port:
        ap.error('--hardware를 사용하려면 --port COM번호가 필요합니다.')
    ctrl = Controller(args.port, args.demo)
    try:
        if args.camera:
            camera_mode(ctrl, args.gesture_input, args.voice)
        else:
            if args.gesture_input or args.voice:
                print('모션/음성 옵션은 --camera와 함께 사용하세요.')
            console_mode(ctrl)
    except KeyboardInterrupt:
        pass
    finally:
        ctrl.close()


if __name__ == '__main__':
    main()
