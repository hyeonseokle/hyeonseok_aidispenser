import speech_recognition as sr


YES_PHRASES = [
    "네",
    "예",
    "응",
    "맞아요",
    "좋아요",
    "그래요",
    "오케이",
    "진행해",
    "그걸로 해",
    "해주세요",
    "좋습니다",
]

NO_PHRASES = [
    "아니요",
    "아니오",
    "아뇨",
    "싫어요",
    "취소",
    "그만",
    "하지 마",
    "필요 없어",
]


def classify_text(text):
    text = text.strip().lower()

    yes_found = any(
        phrase.lower() in text
        for phrase in YES_PHRASES
    )

    no_found = any(
        phrase.lower() in text
        for phrase in NO_PHRASES
    )

    if yes_found and no_found:
        return "UNKNOWN"

    if yes_found:
        return "YES"

    if no_found:
        return "NO"

    return "UNKNOWN"


def main():
    recognizer = sr.Recognizer()

    try:
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(
                source,
                duration=1
            )

            print("음성 YES/NO 인식을 시작합니다.")
            print("종료하려면 Ctrl+C를 누르세요.")

            while True:
                try:
                    print("\n듣는 중...")

                    audio = recognizer.listen(
                        source,
                        timeout=8,
                        phrase_time_limit=5
                    )

                    text = recognizer.recognize_google(
                        audio,
                        language="ko-KR"
                    )

                    result = classify_text(text)

                    print("인식 문장:", text)
                    print("분류 결과:", result)

                except sr.WaitTimeoutError:
                    print("음성 입력이 없습니다.")

                except sr.UnknownValueError:
                    print("문장을 인식하지 못했습니다.")

                except sr.RequestError as error:
                    print("음성 서비스 오류:", error)
                    break

    except KeyboardInterrupt:
        print("\n프로그램을 종료합니다.")

    except OSError as error:
        print("마이크 오류:", error)


if __name__ == "__main__":
    main()