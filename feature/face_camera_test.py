
import cv2
import time
import os

from PIL import Image, ImageDraw, ImageFont

from pyk4a import PyK4A, Config, ColorResolution, DepthMode
from face_worker import FaceWorker


# Windows 한글 폰트 경로
FONT_PATH = r"C:\Windows\Fonts\malgun.ttf"


def draw_korean_text(
    frame,
    text,
    position,
    font_size=28,
    color=(0, 255, 0)
):

    # OpenCV 이미지(BGR)를 PIL 이미지(RGB)로 변환
    image = Image.fromarray(
        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    )

    draw = ImageDraw.Draw(image)

    font = ImageFont.truetype(
        FONT_PATH,
        font_size
    )

    # OpenCV의 BGR 색상을 PIL의 RGB 색상으로 변환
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

    # PIL 이미지를 다시 OpenCV 이미지(BGR)로 변환
    return cv2.cvtColor(
        __import__("numpy").array(image),
        cv2.COLOR_RGB2BGR
    )


def main():

    camera = None

    try:

        face_worker = FaceWorker()

        camera = PyK4A(
            Config(
                color_resolution=ColorResolution.RES_720P,
                depth_mode=DepthMode.NFOV_UNBINNED
            )
        )

        camera.start()

        print("[완료] Azure Kinect 카메라 시작")
        print("카메라를 바라보세요.")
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

            for result in results:

                x, y, w, h = result["box"]

                if result["is_me"]:

                    name = "이현석 인식 성공"

                    color = (0, 255, 0)

                else:

                    name = "미등록 사용자"

                    color = (0, 0, 255)

                cv2.rectangle(
                    frame,
                    (x, y),
                    (x + w, y + h),
                    color,
                    2
                )

                frame = draw_korean_text(
                    frame,
                    name,
                    (x, max(5, y - 35)),
                    28,
                    color
                )

            cv2.imshow(
                "Azure Kinect Face Recognition",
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
