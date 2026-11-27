
import cv2


class HaarCascadeDetector:

    def __init__(self):

        model_path = (
            cv2.data.haarcascades
            + "haarcascade_frontalface_default.xml"
        )

        self.detector = cv2.CascadeClassifier(model_path)

        if self.detector.empty():
            raise RuntimeError("Haar Cascade 모델 로딩 실패")

    def detect(self, frame):

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        faces = self.detector.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(40, 40)
        )

        return faces
