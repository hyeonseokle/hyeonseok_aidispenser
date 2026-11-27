import time
import msvcrt

import serial
from serial.tools import list_ports


def send_command(uart, command):
    expected = {
        "Q": "D1 ON",
        "W": "D2 ON",
        "E": "D3 ON",
        "0": "ALL OFF",
    }[command]

    uart.reset_input_buffer()
    uart.write(command.encode("ascii"))
    uart.flush()

    response = uart.readline().decode(
        "ascii", errors="replace"
    ).strip()

    if response == expected:
        print(f"[보드 응답 확인] {response}")
    elif response:
        print(f"[보드 응답] {response}")
    else:
        print(
            f"[{command} 전송 / 응답 없음] "
            "UART 포트, TX·RX·GND, 보드 실행 상태를 확인하세요."
        )


def main():
    uart = None

    try:
        print("사용 가능한 COM 포트:")
        for device in list_ports.comports():
            print(f"  {device.device}: {device.description}")

        port = input(
            "\nUART0에 연결된 COM 번호 입력 (예: COM7): "
        ).strip().upper()

        if not port:
            print("COM 번호를 입력하지 않았습니다.")
            return

        uart = serial.Serial(
            port=port,
            baudrate=9600,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=1,
            write_timeout=1,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        )

        # 포트를 열 때 보드가 재시작하는 경우를 고려
        time.sleep(2)
        uart.reset_input_buffer()

        print("\nQ: D1 / W: D2 / E: D3")
        print("0: 모두 끄기 / ESC: 종료")
        print("이 터미널을 클릭하고 키를 누르세요. Enter는 필요 없습니다.\n")

        # 최초 통신 확인 및 LED 끄기
        send_command(uart, "0")

        while True:
            key = msvcrt.getwch()

            # 방향키 등 특수키의 두 번째 문자 무시
            if key in ("\x00", "\xe0"):
                msvcrt.getwch()
                continue

            if key == "\x1b":  # ESC
                break

            if key == "\x03":  # Ctrl+C
                break

            command = key.upper()

            if command in ("Q", "W", "E", "0"):
                send_command(uart, command)

    except serial.SerialException as error:
        print("\n시리얼 오류:", error)
        print("COM 번호와 다른 프로그램의 포트 사용 여부를 확인하세요.")

    except KeyboardInterrupt:
        pass

    finally:
        if uart is not None and uart.is_open:
            try:
                uart.write(b"0")
                uart.flush()
            except serial.SerialException:
                pass
            finally:
                uart.close()

        print("프로그램 종료")


if __name__ == "__main__":
    main()