
import sqlite3
from pathlib import Path
from datetime import datetime


# =====================================
# 1. 데이터베이스 경로
# =====================================

BASE_DIR = Path(__file__).resolve().parent

DB_PATH = BASE_DIR / "orders.db"


# =====================================
# 2. 데이터베이스 연결
# =====================================

def connect_db():

    conn = sqlite3.connect(DB_PATH)

    # 외래 키 기능 활성화
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


# =====================================
# 3. 테이블 생성
# =====================================

def create_tables():

    with connect_db() as conn:

        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS customers (
                customer_id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id TEXT NOT NULL,
                menu_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                order_date TEXT NOT NULL,

                FOREIGN KEY (customer_id)
                REFERENCES customers(customer_id)
            )
        """)

    print("[완료] 데이터베이스 테이블 확인")


# =====================================
# 4. 고객 등록
# =====================================

def register_customer(customer_id, name):

    with connect_db() as conn:

        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO customers (
                customer_id,
                name
            )
            VALUES (?, ?)

            ON CONFLICT(customer_id)
            DO UPDATE SET name = excluded.name
        """, (customer_id, name))

    print(f"[완료] 고객 등록: {name}")


# =====================================
# 5. 주문 저장
# =====================================

def save_order(customer_id, menu_name, quantity):

    if quantity <= 0:
        raise ValueError("주문 수량은 1 이상이어야 합니다.")

    order_date = datetime.now().isoformat(
        timespec="seconds"
    )

    with connect_db() as conn:

        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO orders (
                customer_id,
                menu_name,
                quantity,
                order_date
            )
            VALUES (?, ?, ?, ?)
        """, (
            customer_id,
            menu_name,
            quantity,
            order_date
        ))

    print("[완료] 주문 저장")


# =====================================
# 6. 최근 주문 조회
# =====================================

def get_last_order(customer_id):

    with connect_db() as conn:

        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                menu_name,
                quantity,
                order_date

            FROM orders

            WHERE customer_id = ?

            ORDER BY order_id DESC

            LIMIT 1
        """, (customer_id,))

        result = cursor.fetchone()

    return result


# =====================================
# 7. 고객 이름 조회
# =====================================

def get_customer_name(customer_id):

    with connect_db() as conn:

        cursor = conn.cursor()

        cursor.execute("""
            SELECT name
            FROM customers
            WHERE customer_id = ?
        """, (customer_id,))

        result = cursor.fetchone()

    if result:
        return result[0]

    return None


# =====================================
# 8. 최근 주문 확인용 테스트
# =====================================

if __name__ == "__main__":

    create_tables()

    customer_id = "lee_hyunseok"

    name = get_customer_name(customer_id)

    print("\n고객 이름:", name)

    last_order = get_last_order(customer_id)

    print("\n최근 주문 정보")

    if last_order:

        print("메뉴:", last_order[0])
        print("수량:", last_order[1])
        print("주문 시간:", last_order[2])

    else:

        print("주문 기록이 없습니다.")
