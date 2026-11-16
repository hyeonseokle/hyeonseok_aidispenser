import cv2
import numpy as np

image = np.zeros((360, 640, 3), dtype=np.uint8)

cv2.putText(
    image,
    "Python + OpenCV OK",
    (55, 150),
    cv2.FONT_HERSHEY_SIMPLEX,
    1.2,
    (255, 255, 255),
    2
)

cv2.putText(
    image,
    "Press Q to close",
    (165, 210),
    cv2.FONT_HERSHEY_SIMPLEX,
    0.8,
    (200, 200, 200),
    2
)

while True:
    cv2.imshow("Step 1 - Test", image)

    if cv2.waitKey(20) & 0xFF == ord("q"):
        break

cv2.destroyAllWindows()

print("OpenCV test finished.")