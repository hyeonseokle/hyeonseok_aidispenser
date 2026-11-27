
import pyttsx3


def speak(text):

    engine = pyttsx3.init()

    engine.setProperty("rate", 165)
    engine.setProperty("volume", 1.0)

    # 한국어 음성 선택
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


if __name__ == "__main__":

    speak(
        "이현석님, 지난번에 드셨던 아메리카노로 드릴까요?"
    )
