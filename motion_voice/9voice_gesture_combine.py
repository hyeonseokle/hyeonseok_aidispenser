import cv2
import time
import threading
import queue
import speech_recognition as sr
import mediapipe as mp

from pyk4a import (
    PyK4A,
    Config,
    ColorResolution,
    DepthMode,
)


# =====================================
# 1. 음성 YES / NO 표현
# =====================================

YES_PHRASES = [
    "네", "예", "응", "맞아요",
    "좋아요", "그래요", "오케이",
    "진행해", "그걸로 해", "좋습니다",
]

NO_PHRASES = [
    "아니요", "아니오", "아뇨",
    "싫어요", "취소", "그만",
    "하지 마", "필요 없어",
]


def classify_text(text):

    text = text.strip().lower()

    yes = any(
        phrase.lower() in text
        for phrase in YES_PHRASES
    )

    no = any(
        phrase.lower() in text
        for phrase in NO_PHRASES
    )

    if yes and no:
        return "UNKNOWN"

    if yes:
        return "YES"

    if no:
        return "NO"

    return "UNKNOWN"


# =====================================
# 2. 음성 인식 스레드
# =====================================

events = queue.Queue()


def microphone_worker():

    recognizer = sr.Recognizer()

    try:

        with sr.Microphone() as source:

            print("[음성] 주변 소음 측정 중")

            recognizer.adjust_for_ambient_noise(
                source,
                duration=1
            )

            print("[음성] 준비 완료")

            while True:

                try:

                    audio = recognizer.listen(
                        source,
                        timeout=2,
                        phrase_time_limit=4
                    )

                    text = recognizer.recognize_google(
                        audio,
                        language="ko-KR"
                    )

                    decision = classify_text(text)

                    print(
                        f"[음성 인식] {text} -> {decision}"
                    )

                    if decision in ("YES", "NO"):
                        events.put(decision)

                except sr.WaitTimeoutError:
                    continue

                except sr.UnknownValueError:
                    continue

                except sr.RequestError as error:
                    print("[음성 서비스 오류]", error)
                    break

    except Exception as error:
        print("[마이크 오류]", error)


# =====================================
# 3. MediaPipe Pose 준비
# =====================================

mp_pose = mp.solutions.pose
mp_draw = mp.solutions.drawing_utils


def classify_arms(landmarks):

    # 필요한 관절 가져오기
    nose = landmarks[0]

    left_shoulder = landmarks[11]
    right_shoulder = landmarks[12]

    left_elbow = landmarks[13]
    right_elbow = landmarks[14]

    left_wrist = landmarks[15]
    right_wrist = landmarks[16]

    left_hip = landmarks[23]
    right_hip = landmarks[24]

    # 관절이 잘 보이는지 확인
    points = [
        nose,
        left_shoulder,
        right_shoulder,
        left_elbow,
        right_elbow,
        left_wrist,
        right_wrist,
        left_hip,
        right_hip,
    ]

    if any(point.visibility < 0.5 for point in points):
        return "UNKNOWN"

    # 어깨 사이 거리
    shoulder_width = abs(
        left_shoulder.x - right_shoulder.x
    )

    if shoulder_width < 0.05:
        return "UNKNOWN"

    # 손목과 팔꿈치 사이 좌우 거리
    wrist_distance = abs(
        left_wrist.x - right_wrist.x
    )

    elbow_distance = abs(
        left_elbow.x - right_elbow.x
    )

    # =================================
    # O 동작: 머리 위에서 양팔로 원 만들기
    # =================================

    wrists_above_head = (
        left_wrist.y < nose.y
        and right_wrist.y < nose.y
    )

    wrists_close = (
        wrist_distance < shoulder_width * 0.9
    )

    elbows_open = (
        elbow_distance > shoulder_width * 0.8
    )

    if (
        wrists_above_head
        and wrists_close
        and elbows_open
    ):
        return "O"

    # =================================
    # X 동작: 가슴 앞에서 양팔 교차하기
    # =================================

    elbow_order = (
        left_elbow.x - right_elbow.x
    )

    wrist_order = (
        left_wrist.x - right_wrist.x
    )

    arms_crossed = (
        elbow_order * wrist_order < 0
    )

    wrists_close = (
        wrist_distance < shoulder_width * 0.8
    )

    shoulder_y = (
        left_shoulder.y + right_shoulder.y
    ) / 2

    hip_y = (
        left_hip.y + right_hip.y
    ) / 2

    wrists_in_chest_area = (
        left_wrist.y > shoulder_y
        and right_wrist.y > shoulder_y
        and left_wrist.y < hip_y
        and right_wrist.y < hip_y
    )

    if (
        arms_crossed
        and wrists_close
        and wrists_in_chest_area
    ):
        return "X"

    return "UNKNOWN"


# =====================================
# 4. 메인 프로그램
# =====================================

def main():

    # 음성 인식 실행
    microphone_thread = threading.Thread(
        target=microphone_worker,
        daemon=True
    )

    microphone_thread.start()

    # Azure Kinect 실행
    camera = PyK4A(
        Config(
            color_resolution=ColorResolution.RES_720P,
            depth_mode=DepthMode.NFOV_UNBINNED,
            synchronized_images_only=True,
        )
    )

    # 판정 관련 변수
    voice_priority_until = 0

    last_gesture = "UNKNOWN"
    same_frames = 0

    last_gesture_time = 0

    try:

        camera.start()

        with mp_pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            smooth_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        ) as pose:

            print("음성 + 양팔 동작 인식 시작")
            print("종료하려면 Q를 누르세요.")

            while True:

                # -------------------------
                # 음성 결과 확인
                # -------------------------

                while not events.empty():

                    decision = events.get()

                    print(
                        f"\n[최종 판정] 음성: {decision}"
                    )

                    # 음성 판정 후 10초간 손동작 무시
                    voice_priority_until = (
                        time.time() + 10
                    )

                # -------------------------
                # Kinect 영상 가져오기
                # -------------------------

                capture = camera.get_capture()

                if capture.color is None:
                    continue

                frame = cv2.cvtColor(
                    capture.color,
                    cv2.COLOR_BGRA2BGR
                )

                rgb = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB
                )

                # -------------------------
                # 사람 관절 인식
                # -------------------------

                result = pose.process(rgb)

                gesture = "UNKNOWN"

                if result.pose_landmarks:

                    landmarks = (
                        result.pose_landmarks.landmark
                    )

                    mp_draw.draw_landmarks(
                        frame,
                        result.pose_landmarks,
                        mp_pose.POSE_CONNECTIONS
                    )

                    gesture = classify_arms(
                        landmarks
                    )

                # -------------------------
                # 연속 프레임 확인
                # -------------------------

                if gesture in ("O", "X"):

                    if gesture == last_gesture:
                        same_frames += 1

                    else:
                        last_gesture = gesture
                        same_frames = 1

                else:

                    last_gesture = "UNKNOWN"
                    same_frames = 0

                # -------------------------
                # 최종 판정
                # -------------------------

                now = time.time()

                if (
                    now >= voice_priority_until
                    and same_frames >= 5
                    and now - last_gesture_time >= 2.5
                ):

                    if gesture == "O":
                        decision = "YES"

                    else:
                        decision = "NO"

                    print(
                        f"\n[최종 판정] 양팔 {gesture}: {decision}"
                    )

                    last_gesture_time = now

                # -------------------------
                # 화면 출력
                # -------------------------

                if now < voice_priority_until:
                    status = "VOICE PRIORITY"

                else:
                    status = "ARM GESTURE READY"

                cv2.putText(
                    frame,
                    f"Arm Gesture: {gesture}",
                    (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    (0, 255, 0),
                    2
                )

                cv2.putText(
                    frame,
                    status,
                    (20, 80),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (255, 255, 0),
                    2
                )

                cv2.imshow(
                    "Voice + Arm Gesture",
                    frame
                )

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    except Exception as error:

        print("[통합 실행 오류]", error)

    finally:

        try:
            camera.stop()
        except Exception:
            pass

        cv2.destroyAllWindows()

        print("프로그램 종료")


if __name__ == "__main__":
    main()