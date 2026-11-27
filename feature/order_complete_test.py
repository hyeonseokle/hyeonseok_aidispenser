import json
import time
import uuid
from datetime import datetime

import cv2
from pyk4a import PyK4A, Config, ColorResolution, DepthMode

from face_worker import FaceWorker
from order_survey import OrderSurvey
from multimodal_inputs import MultiInput
from order_flow_test import initialize


def last_order(conn, customer_id):
    return conn.execute("""
        SELECT o.menu_name, d.recipe_json
        FROM orders o
        LEFT JOIN order_details d ON d.order_id=o.order_id
        WHERE o.customer_id=?
        ORDER BY o.order_id DESC LIMIT 1
    """, (customer_id,)).fetchone()


def save_completed(conn, customer_id, menu, recipe):
    # 미등록 고객은 얼굴/주문 기록을 저장하지 않습니다.
    if customer_id is None:
        print("[완료] 미등록 고객: 개인 주문 기록은 저장하지 않습니다.")
        return

    with conn:
        cursor = conn.execute("""
            INSERT INTO orders
                (customer_id, menu_name, quantity, order_date)
            VALUES (?, ?, ?, ?)
        """, (
            customer_id, menu, 1,
            datetime.now().isoformat(timespec="seconds")
        ))
        conn.execute("""
            INSERT INTO order_details
                (order_id, completion_key, recipe_json)
            VALUES (?, ?, ?)
        """, (
            cursor.lastrowid,
            "SIM-" + uuid.uuid4().hex,
            json.dumps(recipe, ensure_ascii=False),
        ))

    print("[저장 완료] 이 고객의 가상 주문으로 기록했습니다.")


def make_steps(recipe):
    pumps = recipe.get("pump_ms")
    if not isinstance(pumps, dict) or not pumps:
        raise ValueError("재주문할 펌프 배합이 없습니다.")

    steps = [
        (0.0, "컵 전원 켜기"),
        (0.5, "컵 전진"),
        (1.5, "컵 정지"),
        (1.8, "컵 복귀"),
        (2.8, "컵 전원 끄기"),
        (3.0, "선택한 펌프 동시 시작"),
    ]

    for channel, duration in pumps.items():
        if str(channel) not in [str(i) for i in range(1, 8)]:
            raise ValueError("펌프 채널 오류")
        if type(duration) is not int or not 1 <= duration <= 45000:
            raise ValueError("펌프 시간 오류")
        steps.append((
            3.0 + duration / 1000 * 0.2,
            f"CH{channel} 펌프 정지",
        ))

    return sorted(steps, key=lambda item: item[0])


def main():
    conn = initialize()
    inputs = None
    camera = None
    started_camera = False

    state = "WAIT"
    survey = None
    reorder = None
    customer_mismatch_since = None
    customer_id = None
    candidate = None
    candidate_since = 0
    last_seen = time.monotonic()
    results = []
    recognized_at = 0
    stage = "Waiting for customer"
    steps = []
    step_index = 0
    manufacturing_since = 0
    manufacturing_end = 0
    menu = None
    recipe = None
    previous = None

    try:
        worker = FaceWorker()
        inputs = MultiInput()

        camera = PyK4A(Config(
            color_resolution=ColorResolution.RES_720P,
            depth_mode=DepthMode.NFOV_UNBINNED,
        ))
        camera.start()
        started_camera = True

        print("\n[시작] 얼굴 인식 + 가상 주문 시험")
        print("카메라 영상 창을 클릭한 뒤 키보드로 입력하세요.")
        print("1: 예 / 신규 시험 주문, 2: 다른 시험 주문")
        print("3: 취소, Q 또는 ESC: 종료")
        print("실제 기계와 MP3는 작동하지 않습니다.")

        while True:
            capture = camera.get_capture(timeout=1000)
            if capture.color is None:
                continue

            color = capture.color
            frame = (
                cv2.cvtColor(color, cv2.COLOR_BGRA2BGR)
                if color.shape[2] == 4 else color.copy()
            )
            now = time.monotonic()

            # 얼굴 인식을 매 영상 프레임마다 실행하지 않습니다.
            if now - recognized_at >= 0.25:
                results = worker.recognize(frame)
                recognized_at = now

                if results:
                    last_seen = now

                if len(results) == 1:
                    identity = results[0]["customer_id"] or "GUEST"
                else:
                    identity = None

                if state == "WAIT":
                    if identity != candidate:
                        candidate = identity
                        candidate_since = now

                    if identity and now - candidate_since >= 1.0:
                        customer_id = None if identity == "GUEST" else identity
                        previous = None

                        if customer_id:
                            with conn:
                                conn.execute("""
                                    INSERT INTO customers(customer_id, name)
                                    VALUES (?, ?)
                                    ON CONFLICT(customer_id) DO NOTHING
                                """, (customer_id, customer_id))

                            previous = last_order(conn, customer_id)
                            print("\n등록 고객 확인:", customer_id)
                        else:
                            print("\n미등록 고객: 일반 주문으로 진행합니다.")

                        if previous and previous[1]:
                            print("지난 주문:", previous[0])
                            print("1: 같은 주문 / 2: 신규 시험 주문 / 3: 취소")
                            stage = "Previous order? 1:YES 2:NEW 3:CANCEL"
                        else:
                            print("저장된 배합이 없습니다.")
                            print("1: 신규 시험 주문 / 3: 취소")
                            stage = "New test order? 1:YES 3:CANCEL"

                        state = "ASK"

                elif state in ("ASK", "SURVEY"):
                    expected = customer_id or "GUEST"
                    # 다른 사람이 대신 답하지 않도록 고객 변경 시 취소합니다.
                    if results and identity != expected:
                        if customer_mismatch_since is None:
                            customer_mismatch_since = now
                    else:
                        customer_mismatch_since = None

                    if (
                        customer_mismatch_since is not None
                        and now - customer_mismatch_since >= 1.5
                    ):
                        state = "RESET"
                        stage = "Customer changed - cancelled"
                        print("[취소] 고객이 바뀌었거나 여러 명이 감지됐습니다.")

            if state in ("ASK", "SURVEY") and now - last_seen >= 3:
                state = "RESET"
                stage = "Customer left - cancelled"
                print("[취소] 고객이 화면에서 사라졌습니다.")

            if state == "MAKING":
                elapsed = now - manufacturing_since

                while step_index < len(steps) and elapsed >= steps[step_index][0]:
                    print("[가상 MCU]", steps[step_index][1])
                    stage = steps[step_index][1]
                    step_index += 1

                if elapsed >= manufacturing_end:
                    print("[가상 MCU] 모든 출력 정지 · 제조 완료")
                    save_completed(conn, customer_id, menu, recipe)
                    state = "RESET"
                    stage = "Done! Leave camera view to reset"

            if state == "RESET" and now - last_seen >= 3:
                state = "WAIT"
                candidate = None
                customer_id = None
                stage = "Waiting for customer"
                print("\n[대기] 다음 고객을 기다립니다.")

            for result in results:
                x, y, w, h = result["box"]
                color = (0, 220, 0) if result["is_me"] else (0, 180, 255)
                cv2.rectangle(frame, (x, y), (x+w, y+h), color, 2)

            # OpenCV 기본 글꼴은 한글을 지원하지 않아 영상 안내는 영어 사용.
            # 한글 주문 안내와 가상 제조 과정은 터미널에 표시합니다.
            cv2.putText(
                frame, f"State: {state}", (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2
            )
            cv2.putText(
                frame, "1: YES / 2: NEW / 3: CANCEL / Q: EXIT",
                (20, 70), cv2.FONT_HERSHEY_SIMPLEX,
                0.65, (255, 255, 255), 2
            )
            key = cv2.waitKey(1) & 0xFF
            key = inputs.poll(frame, key, state in ('ASK', 'SURVEY'))
            cv2.imshow("UMDI - Face and Virtual Order", frame)

            if key in (27, ord("q")):
                break

            if key == ord("3") and state in ("ASK", "SURVEY", "MAKING"):
                print("[취소] 모든 가상 출력 정지. 주문 미저장")
                state = "RESET"
                stage = "Cancelled"
                continue


            if state in ("ASK", "SURVEY") and key in (ord("1"), ord("2")):
                chosen = None

                # 질문이 바뀌면 이전 질문의 음성·모션 결과를 무효화합니다.
                inputs.set_active(False)

                if state in ("ASK", "SURVEY"):
                    if key == ord("1") and previous and previous[1]:
                        menu = previous[0]
                        recipe = json.loads(previous[1])

                        # 이전 주문도 제조 전 최종 확인을 받습니다.
                        reorder = (menu, recipe)
                        survey = None
                        state = "SURVEY"

                        print("\n[이전 주문 최종 확인]")
                        print(menu)
                        print("이대로 가상 제조할까요?")
                        print("O / 네 / 1: 제조")
                        print("X / 아니요 / 2: 새로 선택")
                    else:
                        reorder = None
                        survey = OrderSurvey()
                        state = "SURVEY"
                        survey.show()

                elif reorder is not None:
                    if key == ord("1"):
                        chosen = reorder
                    else:
                        reorder = None
                        survey = OrderSurvey()
                        survey.show()

                else:
                    chosen = survey.answer(key == ord("1"))

                if chosen is not None:
                    menu, recipe = chosen
                    steps = make_steps(recipe)
                    step_index = 0
                    manufacturing_since = time.monotonic()
                    manufacturing_end = steps[-1][0] + 0.3
                    state = "MAKING"
                    print("\n[가상 제조 시작]", menu)


    except KeyboardInterrupt:
        print("\n종료합니다.")

    finally:
        if state == "MAKING":
            print("[종료] 가상 제조 중단. 주문 미저장")
        if started_camera:
            camera.stop()
        if inputs is not None:
            inputs.close()
        cv2.destroyAllWindows()
        conn.close()


if __name__ == "__main__":
    main()
