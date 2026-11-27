
import cv2
import time
import numpy as np
import pyttsx3

from PIL import Image, ImageDraw, ImageFont

from pyk4a import PyK4A, Config, ColorResolution, DepthMode

from face_worker import FaceWorker

from database.database import (
    get_last_order,
    get_customer_name
)


FONT_PATH = r"C:\Windows\Fonts\malgun.ttf"

CUSTOMER_ID = "lee_hyunseok"

ABSENCE_RESET_SECONDS = 3


# =====================================
# 음성 안내 기능
# =====================================

def speak(text):

    print("[음성 안내]", text)

    engine = pyttsx3.init()

    engine.setProperty("rate", 165)
    engine.setProperty("volume", 1.0)

    voices = engine.getProperty("voices")

    for voice in voices:

        voice_info = (
            voice.id + " " + voice.name
        ).lower()

        if "korean" in voice_info or "heami" in voice_info:

            engine.setProperty(
                "voice",
                voice.id
            )

            break

    engine.say(text)
    engine.runAndWait()
    engine.stop()


# =====================================
# 한글 화면 출력
# =====================================

def draw_korean_text(
    frame,
    text,
    position,
    font_size=28,
    color=(0, 255, 0)
):

    image = Image.fromarray(
        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    )

    draw = ImageDraw.Draw(image)

    font = ImageFont.truetype(
        FONT_PATH,
        font_size
    )

    rgb_color = (
        color[2],
        color[1],
        color[0]
    )

    draw.text(
        position,
        text,
        font=font,
        fill=rgb_color
    )

    return cv2.cvtColor(
        np.array(image),
        cv2.COLOR_RGB2BGR
    )


# =====================================
# 메인 프로그램
# =====================================

def main():

    camera = None

    greeted = False
    last_face_time = 0

    customer_name = None
    last_order = None

    try:

        # 얼굴 인식 시스템
        face_worker = FaceWorker()

        # Azure Kinect 연결
        camera = PyK4A(
            Config(
                color_resolution=ColorResolution.RES_720P,
                depth_mode=DepthMode.NFOV_UNBINNED
            )
        )

        camera.start()

        print("[완료] Azure Kinect 시작")
        print("[대기] 고객을 기다리는 중입니다.")
        print("종료하려면 ESC를 누르세요.")

        while True:

            capture = camera.get_capture()

            if capture.color is None:
                continue

            frame = cv2.cvtColor(
                capture.color,
                cv2.COLOR_BGRA2BGR
            )

            results = face_worker.recognize(frame)

            now = time.time()

            recognized = False

            for result in results:

                x, y, w, h = result["box"]

                if result["is_me"]:

                    recognized = True

                    color = (0, 255, 0)

                    # 최초 인식 시 한 번만 실행
                    if not greeted:

                        customer_name = get_customer_name(
                            CUSTOMER_ID
                        )

                        last_order = get_last_order(
                            CUSTOMER_ID
                        )

                        greeted = True

                        print("\n==============================")

                        if customer_name is None:
                            customer_name = "이현석"

                        print(
                            f"{customer_name}님이 인식되었습니다."
                        )

                        if last_order:

                            menu_name = last_order[0]
                            quantity = last_order[1]

                            message = (
                                f"{customer_name}님, "
                                f"지난번에 드셨던 "
                                f"{menu_name}로 드릴까요?"
                            )

                            print(
                                "최근 주문 메뉴:",
                                menu_name
                            )

                            print(
                                "최근 주문 수량:",
                                quantity
                            )

                            # 음성 안내
                            speak(message)

                        else:

                            message = (
                                f"{customer_name}님, "
                                "반갑습니다. "
                                "주문하시겠습니까?"
                            )

                            speak(message)

                        print("==============================\n")

                else:

                    color = (0, 0, 255)

                # 얼굴 영역 표시
                cv2.rectangle(
                    frame,
                    (x, y),
                    (x + w, y + h),
                    color,
                    2
                )

                # 얼굴 이름 표시
                frame = draw_korean_text(
                    frame,
                    result["name"],
                    (x, max(5, y - 35)),
                    28,
                    color
                )

                # 유사도 표시
                cv2.putText(
                    frame,
                    f"{result['similarity']:.3f}",
                    (x, y + h + 25),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    color,
                    2
                )

            if recognized:

                last_face_time = now

            else:

                # 얼굴이 3초 이상 사라지면 초기화
                if (
                    greeted
                    and now - last_face_time
                    >= ABSENCE_RESET_SECONDS
                ):

                    greeted = False
                    customer_name = None
                    last_order = None

                    print(
                        "[대기] 고객이 화면에서 사라졌습니다."
                    )

            # 화면 안내
            if greeted and last_order:

                message = (
                    f"{last_order[0]} "
                    f"{last_order[1]}잔 주문하시겠습니까?"
                )

                frame = draw_korean_text(
                    frame,
                    message,
                    (20, 20),
                    26,
                    (0, 255, 255)
                )

            elif greeted:

                frame = draw_korean_text(
                    frame,
                    "이전 주문 기록이 없습니다.",
                    (20, 20),
                    26,
                    (0, 255, 255)
                )

            cv2.imshow(
                "Face and Order Recognition",
                frame
            )

            if cv2.waitKey(1) & 0xFF == 27:
                break

    except Exception as e:

        print("[오류]", e)

    finally:

        if camera is not None:
            camera.stop()

        cv2.destroyAllWindows()

        print("프로그램 종료")


if __name__ == "__main__":
    main()
