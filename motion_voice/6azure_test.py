import cv2
from pyk4a import PyK4A, Config, ColorResolution, DepthMode


def main():
    camera = PyK4A(
        Config(
            color_resolution=ColorResolution.RES_720P,
            depth_mode=DepthMode.NFOV_UNBINNED,
            synchronized_images_only=True,
        )
    )

    try:
        camera.start()

        print("Azure Kinect 실행 중입니다.")
        print("종료하려면 영상 창에서 Q를 누르세요.")

        while True:
            capture = camera.get_capture()

            if capture.color is None:
                continue

            frame = cv2.cvtColor(
                capture.color,
                cv2.COLOR_BGRA2BGR
            )

            cv2.imshow(
                "Step 3 - Azure Kinect",
                frame
            )

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    except Exception as error:
        print("Kinect 오류:", error)

    finally:
        try:
            camera.stop()
        except Exception:
            pass

        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()