import math
import queue
import threading
import time
import cv2

def finger_count(landmarks, width, height):
    import math
    if len(landmarks) != 21:
        return None
    points = [(point.x * width, point.y * height) for point in landmarks]

    def distance(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1])

    def angle(a, b, c):
        ux, uy = (a[0] - b[0], a[1] - b[1])
        vx, vy = (c[0] - b[0], c[1] - b[1])
        scale = math.hypot(ux, uy) * math.hypot(vx, vy)
        if scale < 0.0001:
            return 0
        cosine = (ux * vx + uy * vy) / scale
        return math.degrees(math.acos(max(-1, min(1, cosine))))
    palm = distance(points[0], points[9])
    if palm < 10:
        return None
    thumb_open = angle(points[2], points[3], points[4]) > 150 and angle(points[1], points[2], points[3]) > 140 and (distance(points[4], points[5]) > palm * 0.6)
    if thumb_open:
        return None
    states = []
    for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)):
        straight = angle(points[mcp], points[pip], points[tip]) > 155
        outward = distance(points[tip], points[0]) > distance(points[pip], points[0]) * 1.1
        states.append(straight and outward)
    patterns = {(False, False, False, False): 0, (True, False, False, False): 1, (True, True, False, False): 2, (True, True, True, False): 3}
    return patterns.get(tuple(states))

def voice_number(text):
    text = ''.join((char for char in text.lower() if char.isalnum()))
    numbers = {'1': 1, '1번': 1, '일번': 1, '하나': 1, '한개': 1, '한개요': 1, '네': 1, '예': 1, '응': 1, '오케이': 1, '좋아요': 1, '2': 2, '2번': 2, '이번': 2, '둘': 2, '두개': 2, '두개요': 2, '아니': 2, '아니요': 2, '아뇨': 2, '아니오': 2, '놉': 2, '3': 3, '3번': 3, '삼번': 3, '셋': 3, '세개': 3, '세개요': 3}
    return numbers.get(text)

class MultiInput:

    def __init__(self):
        import mediapipe as mp
        if not hasattr(mp, 'solutions'):
            raise RuntimeError('현재 설치된 모션 인식 모듈에 필요한 기능이 없습니다.')
        self.hand_module = mp.solutions.hands
        self.draw = mp.solutions.drawing_utils
        self.hands = self.hand_module.Hands(static_image_mode=False, max_num_hands=2, min_detection_confidence=0.6, min_tracking_confidence=0.6)
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.events = queue.Queue()
        self.active = False
        self.token = 0
        self.pending = None
        self.armed = False
        self.neutral_since = None
        self.last_number = None
        self.number_since = time.monotonic()
        print('[손가락] 입력 준비 완료')
        print('[손가락] 한 손으로 한 개·두 개·세 개를 표시하세요.')
        threading.Thread(target=self.microphone_worker, daemon=True).start()

    def microphone_worker(self):
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            recognizer.operation_timeout = 5
            with sr.Microphone() as source:
                recognizer.adjust_for_ambient_noise(source, duration=1)
                print('[음성] 입력 준비 완료')
                while not self.stop.is_set():
                    with self.lock:
                        active = self.active
                        token = self.token
                    if not active:
                        self.stop.wait(0.1)
                        continue
                    try:
                        audio = recognizer.listen(source, timeout=1, phrase_time_limit=3)
                        with self.lock:
                            if not self.active or token != self.token:
                                continue
                        text = recognizer.recognize_google(audio, language='ko-KR')
                        number = voice_number(text)
                        print('[음성 인식]', text)
                        if number is not None:
                            self.events.put((token, number, time.monotonic()))
                    except (sr.WaitTimeoutError, sr.UnknownValueError):
                        continue
                    except sr.RequestError as error:
                        print('[음성 서비스 오류]', error)
                        self.stop.wait(1)
        except Exception as error:
            print('[음성 사용 불가]', error)
            print('모션과 키보드로 계속 진행합니다.')

    def reset_gesture(self):
        self.armed = False
        self.neutral_since = None
        self.last_number = None
        self.number_since = time.monotonic()

    def set_active(self, active):
        with self.lock:
            if self.active == active:
                return
            self.active = active
            self.token += 1
        self.pending = None
        self.reset_gesture()

    def consume(self):
        with self.lock:
            self.token += 1
        self.pending = None
        self.reset_gesture()

    def poll(self, frame, key, active):
        self.set_active(active)
        now = time.monotonic()
        result = self.hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        detected = result.multi_hand_landmarks or []
        number = None
        for hand in detected:
            self.draw.draw_landmarks(frame, hand, self.hand_module.HAND_CONNECTIONS)
        if len(detected) == 1:
            height, width = frame.shape[:2]
            number = finger_count(detected[0].landmark, width, height)
        self.detected_number = number
        if not active:
            return key
        if key in (ord('1'), ord('2'), ord('3'), ord('q'), 27):
            self.consume()
            return key
        neutral = not detected or (len(detected) == 1 and number == 0)
        if neutral:
            if self.neutral_since is None:
                self.neutral_since = now
            if now - self.neutral_since >= 0.3:
                self.armed = True
        else:
            self.neutral_since = None
        if number != self.last_number:
            self.last_number = number
            self.number_since = now
        candidates = []
        if len(detected) == 1 and self.armed and (number in (1, 2, 3)) and (now - self.number_since >= 0.7):
            candidates.append((2, number, '손가락'))
            self.armed = False
        while True:
            try:
                token, value, received = self.events.get_nowait()
            except queue.Empty:
                break
            with self.lock:
                valid = token == self.token
            if valid and now - received <= 2:
                candidates.append((1, value, '음성'))
        for priority, value, source in candidates:
            if self.pending is None:
                self.pending = (priority, value, source, now)
            elif priority > self.pending[0]:
                self.pending = (priority, value, source, self.pending[3])
        if self.pending and now - self.pending[3] >= 0.35:
            _, value, source, _ = self.pending
            print(f'[최종 입력] {source}: {value}번')
            self.consume()
            return ord(str(value))
        return key

    def close(self):
        self.stop.set()
        with self.lock:
            self.active = False
            self.token += 1
        self.hands.close()
