
import cv2
import numpy as np
from pathlib import Path
from pyk4a import PyK4A, Config, ColorResolution, DepthMode

# SQLite 기능 가져오기
from database.database import get_last_order


# ==========================================
# 1. 경로 및 고객 정보
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

# 모델 파일은 feature 폴더 바로 아래에 있음
YUNET_MODEL = BASE_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_MODEL = BASE_DIR / "face_recognition_sface_2021dec.onnx"

REGISTER_DIR = BASE_DIR / "registered_faces"
REGISTER_FILE = REGISTER_DIR / "my_face.npy"

REGISTER_DIR.mkdir(exist_ok=True)

CUSTOMER_ID = "lee_hyunseok"
CUSTOMER_NAME = "이현석"

SIMILARITY_THRESHOLD = 0.363


# ==========================================
# 2. 모델 파일 확인
# ==========================================

print("[1] 모델 파일 확인 중...")

if not YUNET_MODEL.is_file():
    raise FileNotFoundError(f"YuNet 모델 없음: {YUNET_MODEL}")

if not SFACE_MODEL.is_file():
    raise FileNotFoundError(f"SFace 모델 없음: {SFACE_MODEL}")

print("[완료] 모델 파일 확인 성공")


# ==========================================
# 3. 얼굴 인식 모델 로딩
# ==========================================

print("[2] 얼굴 인식 모델 로딩 중...")

detector = cv2.FaceDetectorYN_create(
    str(YUNET_MODEL),
    "",
    (320, 320),
    0.8,
    0.3,
    5000
)

recognizer = cv2.FaceRecognizerSF_create(
    str(SFACE_MODEL),
    ""
)

print("[완료] YuNet 로딩 성공")
print("[완료] SFace 로딩 성공")


# ==========================================
# 4. 등록 얼굴 불러오기
# ==========================================

registered_face = None

if REGISTER_FILE.exists():
    registered_face = np.load(str(REGISTER_FILE))
    print("[완료] 등록된 얼굴 불러오기 성공")
else:
    print("[안내] 등록된 얼굴이 없습니다.")
    print("[안내] R 키를 눌러 얼굴을 등록하세요.")


# ==========================================
# 5. Azure Kinect 실행
# ==========================================

print("[3] Azure Kinect 연결 중...")

camera = PyK4A(
    Config(
        color_resolution=ColorResolution.RES_720P,
        depth_mode=DepthMode.NFOV_UNBINNED
    )
)

camera.start()

print("[완료] Azure Kinect 실행 성공")
print("R : 얼굴 등록")
print("Q : 프로그램 종료")


# ==========================================
# 6. 고객 주문 조회 상태
# ==========================================

previously_recognized = False


# ==========================================
# 7. 얼굴 인식 실행
# ==========================================

try:

    while True:

        capture = camera.get_capture()

        if capture.color is None:
            continue

        frame = cv2.cvtColor(
            capture.color,
            cv2.COLOR_BGRA2BGR
        )

        height, width = frame.shape[:2]
        detector.setInputSize((width, height))

        _, faces = detector.detect(frame)

        detected_face = None
        currently_recognized = False

        if faces is not None and len(faces) > 0:

            detected_face = max(
                faces,
                key=lambda face: face[2] * face[3]
            )

            x, y, w, h = detected_face[:4].astype(int)

            aligned_face = recognizer.alignCrop(
                frame,
                detected_face
            )

            face_feature = recognizer.feature(
                aligned_face
            )

            if registered_face is not None:

                score = recognizer.match(
                    face_feature,
                    registered_face,
                    cv2.FaceRecognizerSF_FR_COSINE
                )

                if score >= SIMILARITY_THRESHOLD:

                    text = f"REGISTERED ({score:.3f})"
                    color = (0, 255, 0)
                    currently_recognized = True

                    # 새롭게 인식된 순간에만 주문 조회
                    if not previously_recognized:

                        print("\n[고객 인식 성공]")
                        print("고객:", CUSTOMER_NAME)
                        print("고객 ID:", CUSTOMER_ID)

                        last_order = get_last_order(CUSTOMER_ID)

                        if last_order:

                            menu_name = last_order[0]
                            quantity = last_order[1]

                            print(
                                f"{CUSTOMER_NAME}님, "
                                f"저번에 드셨던 "
                                f"{menu_name} {quantity}잔으로 "
                                f"드릴까요?"
                            )

                        else:
                            print("이전 주문 기록이 없습니다.")
                            print("신규 주문을 진행해 주세요.")

                else:

                    text = f"UNKNOWN ({score:.3f})"
                    color = (0, 0, 255)

            else:

                text = "PRESS R TO REGISTER"
                color = (0, 255, 255)

            cv2.rectangle(
                frame,
                (x, y),
                (x + w, y + h),
                color,
                2
            )

            cv2.putText(
                frame,
                text,
                (x, max(y - 10, 25)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                color,
                2
            )

        # 인식 상태 저장
        previously_recognized = currently_recognized

        cv2.imshow(
            "Azure Kinect Face Recognition",
            frame
        )

        key = cv2.waitKey(1) & 0xFF

        # R 키: 얼굴 등록
        if key == ord("r"):

            if detected_face is not None:

                aligned_face = recognizer.alignCrop(
                    frame,
                    detected_face
                )

                registered_face = recognizer.feature(
                    aligned_face
                )

                np.save(
                    str(REGISTER_FILE),
                    registered_face
                )

                print("[완료] 얼굴 등록 성공!")

            else:
                print("[오류] 얼굴이 검출되지 않았습니다.")

        # Q 키: 종료
        elif key == ord("q"):
            break

finally:

    camera.stop()
    cv2.destroyAllWindows()

    print("프로그램 종료")
