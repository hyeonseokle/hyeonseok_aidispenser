
import cv2
import numpy as np
import time

from pyk4a import PyK4A, Config, ColorResolution, DepthMode


def colorize_depth(depth):
    """실제 깊이값(mm)을 보기 쉬운 컬러 영상으로 변환"""

    # 깊이 영상이 없는 경우
    if depth is None:
        return None

    # 0은 깊이를 측정하지 못한 픽셀
    valid = depth > 0

    # 0.5m~5m 범위만 표시
    depth_clipped = np.clip(depth, 500, 5000)

    # 가까운 곳과 먼 곳의 차이를 0~255로 변환
    normalized = (
        (depth_clipped.astype(np.float32) - 500)
        / (5000 - 500) * 255
    ).astype(np.uint8)

    # 측정되지 않은 곳은 검은색
    normalized[~valid] = 0

    # 색상으로 깊이 차이를 표시
    depth_color = cv2.applyColorMap(
        normalized, cv2.COLORMAP_JET
    )

    depth_color[~valid] = (0, 0, 0)

    return depth_color


def main():
    kinect = PyK4A(
        Config(
            color_resolution=ColorResolution.RES_720P,
            depth_mode=DepthMode.NFOV_UNBINNED
        )
    )

    started = False

    try:
        print("Azure Kinect 연결 중...")
        kinect.start()
        started = True

        print("RGB + Depth 영상 실행")
        print("종료하려면 영상 창에서 Q 키를 누르세요.")

        cv2.namedWindow(
            "Azure Kinect RGB + Depth",
            cv2.WINDOW_NORMAL
        )
        cv2.resizeWindow(
            "Azure Kinect RGB + Depth", 1280, 480
        )

        previous_time = time.perf_counter()
        fps = 0.0

        while True:
            capture = kinect.get_capture()

            if capture.color is None or capture.depth is None:
                continue

            # 실제 RGB 카메라 영상
            color = cv2.cvtColor(
                capture.color, cv2.COLOR_BGRA2BGR
            )

            # 실제 Depth 센서 데이터
            depth_color = colorize_depth(capture.depth)

            if depth_color is None:
                continue

            # 두 영상을 한 화면에 맞게 축소
            color_small = cv2.resize(
                color, (640, 360)
            )
            depth_small = cv2.resize(
                depth_color, (640, 360)
            )

            # 각 화면의 제목
            cv2.putText(
                color_small, "RGB CAMERA",
                (15, 30), cv2.FONT_HERSHEY_SIMPLEX,
                0.8, (0, 255, 0), 2
            )

            cv2.putText(
                depth_small, "DEPTH CAMERA",
                (15, 30), cv2.FONT_HERSHEY_SIMPLEX,
                0.8, (255, 255, 255), 2
            )

            # FPS 계산
            current_time = time.perf_counter()
            elapsed = current_time - previous_time

            if elapsed > 0:
                current_fps = 1.0 / elapsed
                fps = (
                    current_fps if fps == 0
                    else 0.9 * fps + 0.1 * current_fps
                )

            previous_time = current_time

            cv2.putText(
                depth_small,
                f"FPS: {fps:.1f} | Range: 0.5-5.0 m",
                (15, 350), cv2.FONT_HERSHEY_SIMPLEX,
                0.55, (255, 255, 255), 1
            )

            # RGB와 Depth를 하나의 영상으로 합치기
            combined = np.hstack(
                (color_small, depth_small)
            )

            cv2.imshow(
                "Azure Kinect RGB + Depth", combined
            )

            # Q 키를 누르면 종료
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    except Exception as e:
        print("\n카메라 실행 오류:")
        print(e)
        print(
            "\nViewer가 종료되어 있는지, "
            "USB 연결 상태가 정상인지 확인하세요."
        )

    finally:
        if started:
            kinect.stop()

        cv2.destroyAllWindows()
        print("카메라 종료 완료")


if __name__ == "__main__":
    main()
