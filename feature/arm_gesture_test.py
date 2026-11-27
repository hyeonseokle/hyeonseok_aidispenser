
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

    yes = any(phrase in text for phrase in YES_PHRASES)
    no = any(phrase in text for phrase in NO_PHRASES)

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

                    print(f"[음성 인식] {text} -> {decision}")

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

    nose = landmarks[0]

    left_shoulder = landmarks[11]
    right_shoulder = landmarks[12]

    left_elbow = landmarks[13]
    right_elbow = landmarks[14]

    left_wrist = landmarks[15]
    right_wrist = landmarks[16]

    left_hip = landmarks[23]
    right_hip = landmarks[24]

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

    shoulder_width = abs(
        left_shoulder.x - right_shoulder.x
    )

    if shoulder_width < 0.05:
        return "UNKNOWN"

    wrist_distance = abs(
        left_wrist.x - right_wrist.x
    )

    elbow_distance = abs(
        left_elbow.x - right_elbow.x
    )

    # =================================
    # O 동작: 머리 위로 양손 올리기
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
    # X 동작: 가슴 앞에서 양팔 교차
    # =================================

    shoulder_center_x = (
        left_shoulder.x + right_shoulder.x
    ) / 2

    shoulder_center_y = (
        left_shoulder.y + right_shoulder.y
    ) / 2

    hip_center_y = (
        left_hip.y + right_hip.y
    ) / 2

    # 각 손목이 가슴과 배 사이에 있는지 확인
    wrists_in_chest_area = (
        left_wrist.y > shoulder_center_y
        and right_wrist.y > shoulder_center_y
        and left_wrist.y < hip_center_y
        and right_wrist.y < hip_center_y
    )

    # 손목이 서로 충분히 가까운지 확인
    wrists_near = (
        wrist_distance < shoulder_width * 0.95
    )

    # 손목이 몸의 중앙선을 기준으로 반대편에 있는지 확인
    margin = shoulder_width * 0.05

    left_wrist_crossed = (
        (left_wrist.x - shoulder_center_x)
        * (left_shoulder.x - shoulder_center_x) < 0
        and abs(left_wrist.x - shoulder_center_x) > margin
    )

    right_wrist_crossed = (
        (right_wrist.x - shoulder_center_x)
        * (right_shoulder.x - shoulder_center_x) < 0
        and abs(right_wrist.x - shoulder_center_x) > margin
    )

    # 기존 팔꿈치-손목 좌우 순서도 보조 조건으로 활용
    elbow_order = left_elbow.x - right_elbow.x
    wrist_order = left_wrist.x - right_wrist.x

    arms_crossed = elbow_order * wrist_order < 0

    # 중앙선을 넘어간 손목 두 개 또는 기존 교차 판정
    crossed_condition = (
        (left_wrist_crossed and right_wrist_crossed)
        or arms_crossed
    )

    if (
        wrists_in_chest_area
        and wrists_near
        and crossed_condition
    ):
        return "X"


    # X_FOREARM_INTERSECTION_V1
    # Preserve existing O/X rules; additionally detect crossed forearms.
    ls, rs = landmarks[11], landmarks[12]
    le, re = landmarks[13], landmarks[14]
    lw, rw = landmarks[15], landmarks[16]
    lh, rh = landmarks[23], landmarks[24]

    width = abs(ls.x - rs.x)
    shoulder_y = (ls.y + rs.y) / 2
    hip_y = (lh.y + rh.y) / 2

    def side(a, b, c):
        return (
            (b.x - a.x) * (c.y - a.y)
            - (b.y - a.y) * (c.x - a.x)
        )

    # Forearm segments: left elbow -> wrist, right elbow -> wrist.
    crossed = (
        side(le, lw, re) * side(le, lw, rw) < -1e-8
        and side(re, rw, le) * side(re, rw, lw) < -1e-8
    )

    wrists_near_chest = (
        shoulder_y - width * 0.6 < lw.y < hip_y
        and shoulder_y - width * 0.6 < rw.y < hip_y
    )

    if width > 0.05 and crossed and wrists_near_chest:
        return "X"

    return "UNKNOWN"


# =====================================
# 4. 메인 프로그램
# =====================================

def main():

    microphone_thread = threading.Thread(
        target=microphone_worker,
        daemon=True
    )

    microphone_thread.start()

    camera = PyK4A(
        Config(
            color_resolution=ColorResolution.RES_720P,
            depth_mode=DepthMode.NFOV_UNBINNED,
            synchronized_images_only=True,
        )
    )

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
            print("O = YES / X = NO")
            print("종료하려면 Q를 누르세요.")

            while True:

                # -------------------------
                # 음성 결과 확인
                # -------------------------

                while not events.empty():
                    decision = events.get()

                    print(f"\n[최종 판정] 음성: {decision}")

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

                    landmarks = result.pose_landmarks.landmark

                    mp_draw.draw_landmarks(
                        frame,
                        result.pose_landmarks,
                        mp_pose.POSE_CONNECTIONS
                    )

                    gesture = classify_arms(landmarks)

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
                # 최종 제스처 판정
                # -------------------------

                now = time.time()

                if (
                    same_frames >= 5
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
                    "VOICE + ARM GESTURE READY",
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
