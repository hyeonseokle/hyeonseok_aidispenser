import json
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent / "database"
DB_DIR.mkdir(exist_ok=True)
DB_PATH = DB_DIR / "orders_simulation.db"
CUSTOMER_ID = "sim_customer_001"


def initialize():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")

    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS customers (
                customer_id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id TEXT NOT NULL,
                menu_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                order_date TEXT NOT NULL,
                FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS order_details (
                order_id INTEGER PRIMARY KEY,
                completion_key TEXT UNIQUE NOT NULL,
                recipe_json TEXT NOT NULL,
                FOREIGN KEY(order_id) REFERENCES orders(order_id)
            )
        """)
        conn.execute("""
            INSERT INTO customers(customer_id, name)
            VALUES (?, ?)
            ON CONFLICT(customer_id) DO NOTHING
        """, (CUSTOMER_ID, "시험 고객"))

    return conn


def previous_order(conn):
    return conn.execute("""
        SELECT o.menu_name, d.recipe_json
        FROM orders o
        LEFT JOIN order_details d ON d.order_id = o.order_id
        WHERE o.customer_id = ?
        ORDER BY o.order_id DESC
        LIMIT 1
    """, (CUSTOMER_ID,)).fetchone()


def manufacture(conn, menu, recipe):
    pumps = recipe.get("pump_ms", {})

    if not pumps:
        print("배합 정보가 없어 제조할 수 없습니다.")
        return

    for channel, duration in pumps.items():
        if str(channel) not in [str(i) for i in range(1, 8)]:
            raise ValueError("펌프 채널 오류")
        if type(duration) is not int or not 1 <= duration <= 45000:
            raise ValueError("펌프 시간 오류")

    print("\n[가상 제조] 실제 기계는 작동하지 않습니다.")
    print("제조 중 Ctrl+C를 누르면 중단합니다.")

    try:
        stages = [
            "컵 전원 켜기",
            "컵 액추에이터 전진",
            "컵 액추에이터 정지",
            "컵 액추에이터 복귀",
            "컵 전원 끄기",
        ]

        for stage in stages:
            print("[가상 MCU]", stage)
            time.sleep(0.5)

        print("[가상 MCU] 선택한 펌프 동시 시작")

        # 시험에서는 설정 시간의 20% 속도로 진행합니다.
        started = time.monotonic()
        pending = dict(pumps)

        while pending:
            elapsed_ms = (time.monotonic() - started) * 1000 / 0.2

            for channel, duration in list(pending.items()):
                if elapsed_ms >= duration:
                    print(f"[가상 MCU] CH{channel} 펌프 정지")
                    del pending[channel]

            time.sleep(0.02)

        print("[가상 MCU] 모든 출력 정지 · 가상 제조 완료")

    except KeyboardInterrupt:
        print("\n[중단] 모든 가상 출력 정지. 주문을 저장하지 않았습니다.")
        return

    # 가상 제조가 정상 종료된 경우에만 저장합니다.
    with conn:
        cursor = conn.execute("""
            INSERT INTO orders
                (customer_id, menu_name, quantity, order_date)
            VALUES (?, ?, ?, ?)
        """, (
            CUSTOMER_ID,
            menu,
            1,
            datetime.now().isoformat(timespec="seconds"),
        ))

        order_id = cursor.lastrowid

        conn.execute("""
            INSERT INTO order_details
                (order_id, completion_key, recipe_json)
            VALUES (?, ?, ?)
        """, (
            order_id,
            "SIM-" + uuid.uuid4().hex,
            json.dumps(recipe, ensure_ascii=False),
        ))

    print(f"[저장 완료] 가상 주문 번호: {order_id}")


def main():
    conn = initialize()

    print("\n음디 가상 제조 + 주문 저장 시험")
    print("ATmega와 Kinect 연결 없이 실행합니다.")
    print("이번 시험의 배합은 실제 음료 제조용이 아닙니다.")

    try:
        while True:
            print("\n1: 신규 가상 주문")
            print("2: 이전 주문 재주문")
            print("3: 최근 주문 확인")
            print("q: 종료")

            choice = input("> ").strip().lower()

            if choice == "1":
                manufacture(
                    conn,
                    "시험용 혼합음료",
                    {"pump_ms": {"1": 4000, "3": 7000}},
                )

            elif choice == "2":
                previous = previous_order(conn)

                if not previous or not previous[1]:
                    print("재주문할 배합이 없습니다. 먼저 1번을 실행하세요.")
                    continue

                print("이전 메뉴:", previous[0])
                manufacture(conn, previous[0], json.loads(previous[1]))

            elif choice == "3":
                row = conn.execute("""
                    SELECT menu_name, quantity, order_date
                    FROM orders
                    WHERE customer_id = ?
                    ORDER BY order_id DESC
                    LIMIT 1
                """, (CUSTOMER_ID,)).fetchone()

                if row:
                    print(f"메뉴: {row[0]} / 수량: {row[1]} / 시간: {row[2]}")
                else:
                    print("아직 주문 기록이 없습니다.")

            elif choice == "q":
                break

            else:
                print("1, 2, 3, q 중 입력하세요.")

    except (KeyboardInterrupt, EOFError):
        print("\n종료합니다.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
