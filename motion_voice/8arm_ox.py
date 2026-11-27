
import cv2
import mediapipe as mp
import numpy as np

from pyk4a import PyK4A, Config, ColorResolution, DepthMode


# ==========================================
# 1. MediaPipe 설정
# ==========================================

mp_pose = mp.solutions.pose
mp_draw = mp.solutions.drawing_utils

pose = mp_pose.Pose(
    static_image_mode=False,
    model_complexity=1,
    smooth_landmarks=True,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
)


# ==========================================
# 2. O / X 동작 판단 함수
# ==========================================

def classify_arms(landmarks):

    # 관절 위치 가져오기
    nose = landmarks[0]

    left_shoulder = landmarks[11]
    right_shoulder = landmarks[12]

    left_elbow = landmarks[13]
    right_elbow = landmarks[14]

    left_wrist = landmarks[15]
    right_wrist = landmarks[16]

    left_hip = landmarks[23]
    right_hip = landmarks[24]

    # 관절 인식 신뢰도 확인
    required = [
        left_shoulder, right_shoulder,
        left_elbow, right_elbow,
        left_wrist, right_wrist,
        left_hip, right_hip
    ]

    if any(p.visibility < 0.5 for p in required):
        return "UNKNOWN"

    # 어깨 너비
    shoulder_width = abs(
        left_shoulder.x - right_shoulder.x
    )

    if shoulder_width < 0.05:
        return "UNKNOWN"

    # ======================================
    # O 동작
    # 양손을 머리 위로 올리고
    # 양 팔꿈치를 바깥쪽으로 벌리는 자세
    # ======================================

    wrists_above_head = (
        left_wrist.y < nose.y and
        right_wrist.y < nose.y
    )

    wrists_close = (
        abs(left_wrist.x - right_wrist.x)
        < shoulder_width * 0.9
    )

    elbows_open = (
        abs(left_elbow.x - right_elbow.x)
        > shoulder_width * 0.8
    )

    if wrists_above_head and wrists_close and elbows_open:
        return "O"

    # ======================================
    # X 동작
    # 팔을 몸 앞에서 교차하는 자세
    # ======================================

    wrists_crossed = (
        (left_wrist.x - right_wrist.x)
        * (left_elbow.x - right_elbow.x) < 0
    )

    wrists_close = (
        abs(left_wrist.x - right_wrist.x)
        < shoulder_width * 0.8
    )

    shoulder_y = (
        left_shoulder.y + right_shoulder.y
    ) / 2

    hip_y = (
        left_hip.y + right_hip.y
    ) / 2

    wrists_in_front_area = (
        left_wrist.y > shoulder_y and
        right_wrist.y > shoulder_y and
        left_wrist.y < hip_y and
        right_wrist.y < hip_y
    )

    if wrists_crossed and wrists_close and wrists_in_front_area:
        return "X"

    return "UNKNOWN"


# ==========================================
# 3. Azure Kinect 설정
# ==========================================

kinect = PyK4A(
    Config(
        color_resolution=ColorResolution.RES_720P,
        depth_mode=DepthMode.NFOV_UNBINNED,
        synchronized_images_only=True
    )
)


# ==========================================
# 4. 카메라 시작
# ==========================================

print("Azure Kinect 시작 중...")

kinect.start()

print("카메라 연결 성공!")
print("O: 양손을 머리 위로 올리고 팔꿈치 벌리기")
print("X: 양팔을 몸 앞에서 교차하기")
print("종료: ESC 키")


# ==========================================
# 5. 영상 처리
# ==========================================

try:

    while True:

        capture = kinect.get_capture()

        if capture.color is None:
            continue

        # Azure Kinect 영상 가져오기
        color = capture.color

        # BGRA -> BGR
        frame = cv2.cvtColor(
            color,
            cv2.COLOR_BGRA2BGR
        )

        # MediaPipe 입력용 RGB 변환
        rgb = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        # 사람의 관절 인식
        results = pose.process(rgb)

        gesture = "UNKNOWN"

        if results.pose_landmarks:

            landmarks = results.pose_landmarks.landmark

            # 관절 연결선 표시
            mp_draw.draw_landmarks(
                frame,
                results.pose_landmarks,
                mp_pose.POSE_CONNECTIONS
            )

            # O / X 판단
            gesture = classify_arms(landmarks)

        # 화면에 결과 표시
        cv2.putText(
            frame,
            "Gesture: " + gesture,
            (30, 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.2,
            (0, 255, 0),
            3
        )

        cv2.imshow(
            "Azure Kinect Arm Recognition",
            frame
        )

        # ESC 키를 누르면 종료
        key = cv2.waitKey(1) & 0xFF

        if key == 27:
            break


# ==========================================
# 6. 종료 처리
# ==========================================

finally:

    kinect.stop()

    pose.close()

    cv2.destroyAllWindows()

    print("프로그램 종료")
