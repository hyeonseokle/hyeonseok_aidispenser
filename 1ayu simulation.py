
import tkinter as tk
from tkinter import ttk
from datetime import datetime

# 가상 고객 데이터: 실제 DB로 교체할 예정
customers = {
    "C001": {
        "name": "고객 A",
        "orders": ["아이스 아메리카노", "아이스 아메리카노",
                   "레몬에이드"]
    },
    "C002": {
        "name": "고객 B",
        "orders": ["레몬에이드", "레몬에이드"]
    }
}

DRINKS = ["아이스 아메리카노", "레몬에이드",
          "아이스티", "탄산음료"]

current_customer = None
selected_drink = None
question_index = 0
answers = []

root = tk.Tk()
root.title("음디 통합 시스템 시뮬레이터")
root.geometry("850x620")

title = ttk.Label(
    root, text="음디 | AI Beverage Dispenser",
    font=("맑은 고딕", 20, "bold")
)
title.pack(pady=12)

status = tk.StringVar(value="대기 중")
ttk.Label(root, textvariable=status).pack()

customer_text = tk.StringVar(value="고객: 미확인")
history_text = tk.StringVar(value="주문 이력: 없음")
recommend_text = tk.StringVar(value="추천 음료: 없음")
drink_text = tk.StringVar(value="선택 음료: 없음")
stage_text = tk.StringVar(value="제조 상태: 대기")

for variable in [
    customer_text, history_text, recommend_text,
    drink_text, stage_text
]:
    ttk.Label(root, textvariable=variable,
              font=("맑은 고딕", 11)).pack(pady=4)

log_box = tk.Text(root, height=12, width=90)
log_box.pack(padx=12, pady=8)


def log(message):
    now = datetime.now().strftime("%H:%M:%S")
    log_box.insert("end", f"[{now}] {message}\n")
    log_box.see("end")


def recognize_customer():
    global current_customer, selected_drink

    current_customer = "C001"
    data = customers[current_customer]
    selected_drink = None

    customer_text.set(
        f"고객: {data['name']} ({current_customer})"
    )
    history_text.set(
        f"주문 이력: {len(data['orders'])}회 / "
        f"최근 음료: {data['orders'][-1]}"
    )

    counts = {}
    for drink in data["orders"]:
        counts[drink] = counts.get(drink, 0) + 1

    favorite = max(counts, key=counts.get)
    recommend_text.set(f"추천 음료: {favorite}")
    drink_text.set("선택 음료: 없음")
    status.set("기존 고객 확인 (가상 데이터)")
    log(f"{data['name']} 식별. 추천: {favorite}")


def choose_drink(drink):
    global selected_drink
    selected_drink = drink
    drink_text.set(f"선택 음료: {drink}")
    log(f"주문 선택: {drink}")


def manufacture():
    if selected_drink is None:
        log("오류: 먼저 음료를 선택하세요.")
        return

    status.set("제조 진행 중")
    stage_text.set("제조 상태: 컵 배출 중")
    log("컵 배출 시작")

    def pump_stage():
        stage_text.set("제조 상태: 펌프 작동 중")
        log(f"{selected_drink} 제조 시작 (가상 펌프)")

        def finish():
            stage_text.set("제조 상태: 완료")
            status.set("주문 완료")
            log("제조 완료 (실제 장치 미연결)")

            if current_customer:
                customers[current_customer]["orders"].append(
                    selected_drink
                )
                data = customers[current_customer]
                history_text.set(
                    f"주문 이력: {len(data['orders'])}회 / "
                    f"최근 음료: {selected_drink}"
                )

        root.after(1500, finish)

    root.after(1000, pump_stage)


ttk.Button(
    root, text="① 고객 인식 (가상)",
    command=recognize_customer
).pack(pady=4)

drink_frame = ttk.LabelFrame(root, text="② 음료 선택")
drink_frame.pack(padx=12, pady=8)

for drink in DRINKS:
    ttk.Button(
        drink_frame, text=drink,
        command=lambda d=drink: choose_drink(d)
    ).pack(side="left", padx=4, pady=8)

ttk.Button(
    root, text="③ 음료 제조 (가상)",
    command=manufacture
).pack(pady=6)

root.mainloop()
