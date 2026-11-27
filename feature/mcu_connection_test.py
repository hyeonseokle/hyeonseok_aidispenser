import argparse
import time

import serial
from serial.tools import list_ports


def choose_port(requested_port):
    if requested_port:
        return requested_port

    ports = list(list_ports.comports())

    if not ports:
        raise RuntimeError(
            "COM 포트가 없습니다. USB-UART 연결과 드라이버를 확인하세요."
        )

    print("\n사용 가능한 포트")
    for index, port in enumerate(ports, start=1):
        print(f"{index}. {port.device} — {port.description}")

    while True:
        answer = input("\nUSB-UART의 번호 또는 COM 이름 입력: ").strip()

        if answer.isdigit():
            index = int(answer) - 1
            if 0 <= index < len(ports):
                return ports[index].device

        elif answer.upper().startswith("COM"):
            return answer.upper()

        print("표시된 번호 또는 COM5 같은 포트 이름을 입력하세요.")


def exchange(connection, command, expected):
    # 이 시험 프로그램만 포트를 열고 있을 때 사용합니다.
    connection.reset_input_buffer()

    print(f"PC → ATmega: {command}")
    connection.write((command + "\n").encode("ascii"))
    connection.flush()

    response = connection.read_until(b"\n", size=128)
    text = response.decode("ascii", errors="replace").strip()

    print(f"ATmega → PC: {text or '(응답 없음)'}")

    if text != expected:
        raise RuntimeError(
            f"{command} 응답 오류: 기대값={expected!r}, 수신값={text!r}"
        )


def main():
    parser = argparse.ArgumentParser(
        description="음디 ATmega128 UART1 연결 시험"
    )
    parser.add_argument("--port", help="예: COM5")
    args = parser.parse_args()

    try:
        port = choose_port(args.port)

        with serial.Serial(
            port=port,
            baudrate=9600,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=2,
            write_timeout=2,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        ) as connection:
            print(f"\n{port} 연결 완료")
            print("ATmega 부팅·MP3 초기화를 8초 기다립니다.")
            time.sleep(8)

            tests = (
                ("PING", "PONG"),
                ("HELLO", "OK"),
                ("STATUS", "ALIVE"),
            )

            for command, expected in tests:
                exchange(connection, command, expected)

            print("\n[통과] PC ↔ ATmega 양방향 통신 확인 완료")
            print("현재 시험은 펌프와 액추에이터를 작동시키지 않습니다.")

    except (serial.SerialException, RuntimeError, OSError) as error:
        print(f"\n[실패] {error}")
        print("확인: COM 번호, TX/RX 교차 연결, 공통 GND, 보드 전원")
        print("다른 시리얼 프로그램이 포트를 사용 중이면 닫으세요.")
        return 1

    except KeyboardInterrupt:
        print("\n시험을 종료합니다.")
        return 130

    return 0


if __name__ == "__main__":
    raise SystemExit(main())