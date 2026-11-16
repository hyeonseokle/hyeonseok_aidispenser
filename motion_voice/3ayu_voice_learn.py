def process_answer(text):
    text = text.strip().replace(" ", "")

    yes_words = ["응", "네", "예", "그래요", "맞아요"]
    no_words = ["아니요", "아니오", "아뇨", "싫어요"]

    if text in yes_words:
        print("네, 잠시만 기다려 주세요.")
        return "PREVIOUS_ORDER"

    elif text in no_words:
        print("원하는 음료를 선택해 주세요.")
        return "NORMAL_SELECTION"

    else:
        print("죄송해요. 응 또는 아니요로 말씀해 주세요.")
        return "RETRY"