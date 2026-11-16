import speech_recognition as sr

recognizer = sr.Recognizer()

try:
    with sr.Microphone() as source:
        print("주변 소음을 측정합니다.")
        recognizer.adjust_for_ambient_noise(
            source,
            duration=1
        )

        print("지금 한국어로 말하세요.")

        audio = recognizer.listen(
            source,
            timeout=8,
            phrase_time_limit=5
        )

    print("음성을 인식하는 중입니다.")

    text = recognizer.recognize_google(
        audio,
        language="ko-KR"
    )

    print("인식 결과:", text)

except sr.WaitTimeoutError:
    print("음성이 입력되지 않았습니다.")

except sr.UnknownValueError:
    print("음성을 인식하지 못했습니다.")

except sr.RequestError as error:
    print("음성 인식 서비스 오류:", error)

except OSError as error:
    print("마이크 오류:", error)