import time

from scroller.application.control import RunControl


def test_stop_stops_paused_wait() -> None:
    control = RunControl()
    control.pause()
    control.stop()
    assert control.wait_if_paused() is False


def test_wait_seconds_returns_true_when_completed() -> None:
    control = RunControl()
    started = time.monotonic()
    assert control.wait_seconds(0.05) is True
    assert time.monotonic() - started >= 0.04
