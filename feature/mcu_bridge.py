import queue
import threading
import time


class VirtualMCU:
    """실제 하드웨어를 제어하지 않는 가상 ATmega."""

    def __init__(self, time_scale=1.0):
        if time_scale <= 0:
            raise ValueError("time_scale은 0보다 커야 합니다.")

        self.time_scale = time_scale
        self.events = queue.Queue()
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread = None
        self._busy = False

    @property
    def busy(self):
        with self._lock:
            return self._busy

    def emit(self, event_type, **data):
        self.events.put({
            "type": event_type,
            "simulated": True,
            **data,
        })

    def poll(self):
        """대기 중인 결과를 한 번에 가져옵니다."""
        results = []

        while True:
            try:
                results.append(self.events.get_nowait())
            except queue.Empty:
                return results

    def connect(self):
        self.emit("CONNECTED", message="가상 ATmega 연결 완료")

    def play_mp3(self, track):
        if not isinstance(track, int) or not 1 <= track <= 2999:
            raise ValueError("트랙 번호는 1~2999 정수입니다.")

        self.emit("MP3", track=track)

    def press_button(self, number):
        if number not in (1, 2, 3):
            raise ValueError("버튼은 1, 2, 3입니다.")

        self.emit("BUTTON", number=number)

    def start_order(self, order_id, pump_ms):
        """
        pump_ms 예: {1: 4000, 3: 7000}
        CH1~7의 작동 시간(ms)을 받습니다.
        CH8은 컵 액추에이터 전원이므로 포함하지 않습니다.
        """
        if not isinstance(order_id, str) or not order_id.strip():
            raise ValueError("주문 ID가 필요합니다.")

        if not isinstance(pump_ms, dict) or not pump_ms:
            raise ValueError("펌프 설정이 필요합니다.")

        recipe = dict(pump_ms)

        for channel, duration in recipe.items():
            if type(channel) is not int or channel not in range(1, 8):
                raise ValueError("펌프 채널은 CH1~7입니다.")

            if type(duration) is not int or not 1 <= duration <= 45000:
                raise ValueError("펌프 시간은 1~45000ms입니다.")

        with self._lock:
            if self._busy:
                raise RuntimeError("이미 제조 중입니다.")

            self._busy = True
            self._cancel.clear()
            self._thread = threading.Thread(
                target=self._manufacture,
                args=(order_id, recipe),
                daemon=True,
            )
            self._thread.start()

    def stop(self):
        with self._lock:
            if self._busy:
                self._cancel.set()

    def _wait(self, seconds):
        cancelled = self._cancel.wait(seconds * self.time_scale)
        return not cancelled

    def _manufacture(self, order_id, recipe):
        completed = False

        try:
            stages = (
                ("CUP_POWER", 0.5),
                ("CUP_FORWARD", 5.0),
                ("CUP_HOLD", 0.3),
                ("CUP_REVERSE", 5.0),
                ("CUP_SETTLE", 0.6),
            )

            for stage, seconds in stages:
                if self._cancel.is_set():
                    return

                self.emit(stage, order_id=order_id)

                if not self._wait(seconds):
                    return

            self.emit(
                "PUMPS_STARTED",
                order_id=order_id,
                channels=sorted(recipe),
            )

            started = time.monotonic()
            remaining = dict(recipe)

            while remaining:
                if self._cancel.is_set():
                    return

                elapsed_ms = (
                    (time.monotonic() - started)
                    / self.time_scale
                    * 1000
                )

                for channel, duration in list(remaining.items()):
                    if elapsed_ms >= duration:
                        del remaining[channel]
                        self.emit(
                            "PUMP_STOPPED",
                            order_id=order_id,
                            channel=channel,
                        )

                if remaining and self._cancel.wait(0.01):
                    return

            completed = True

        except Exception as error:
            self.emit("ERROR", order_id=order_id, message=str(error))

        finally:
            # 종료 결과를 게시하기 전에 busy 상태를 해제합니다.
            with self._lock:
                if self._cancel.is_set():
                    completed = False

                self._busy = False

                self.emit("OUTPUTS_OFF", order_id=order_id)
                self.emit(
                    "SIM_DONE" if completed else "SIM_CANCELLED",
                    order_id=order_id,
                )

    def close(self):
        self.stop()

        if self._thread is not None:
            self._thread.join(timeout=2)


def main():
    # 시연 시간을 실제 설정의 20%로 줄입니다.
    mcu = VirtualMCU(time_scale=0.2)
    mcu.connect()

    def print_events():
        while not finished.is_set():
            for event in mcu.poll():
                print("\n[가상 MCU]", event)
            finished.wait(0.05)

    finished = threading.Event()
    printer = threading.Thread(target=print_events, daemon=True)
    printer.start()

    print("1/2/3: 버튼 입력")
    print("m: 가상 제조 / s: 중단 / q: 종료")
    print("제조 설정은 통신 시험용이며 실제 음료 배합이 아닙니다.")

    order_number = 0

    try:
        while True:
            command = input("> ").strip().lower()

            try:
                if command in ("1", "2", "3"):
                    mcu.press_button(int(command))

                elif command == "m":
                    order_number += 1
                    mcu.start_order(
                        f"SIM-{order_number:04d}",
                        {1: 4000, 3: 7000},
                    )

                elif command == "s":
                    mcu.stop()

                elif command == "q":
                    break

                else:
                    print("1 / 2 / 3 / m / s / q 중 입력하세요.")

            except (ValueError, RuntimeError) as error:
                print("[안내]", error)

    except (KeyboardInterrupt, EOFError):
        pass

    finally:
        mcu.close()
        finished.set()
        printer.join(timeout=1)

        for event in mcu.poll():
            print("[가상 MCU]", event)


if __name__ == "__main__":
    main()