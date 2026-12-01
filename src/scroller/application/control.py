from threading import Event
import time


class RunControl:
    def __init__(self) -> None:
        self._pause = Event()
        self._stop = Event()

    def pause(self) -> None:
        self._pause.set()

    def resume(self) -> None:
        self._pause.clear()

    def stop(self) -> None:
        self._stop.set()

    def reset(self) -> None:
        self._pause.clear()
        self._stop.clear()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    def wait_if_paused(self) -> bool:
        while self._pause.is_set() and not self._stop.is_set():
            time.sleep(0.05)
        return not self._stop.is_set()

    def wait_seconds(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self._stop.is_set():
                return False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if not self._pause.is_set():
                time.sleep(min(0.05, remaining))
            else:
                time.sleep(0.05)
                deadline += 0.05
        return not self._stop.is_set()
