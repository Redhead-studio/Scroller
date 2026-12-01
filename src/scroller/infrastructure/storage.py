import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def _try_lock(path: Path) -> object:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        try:
            handle.write("locked")
            handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            handle.close()
            raise
    else:
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, BlockingIOError, OSError):
            handle.close()
            raise RuntimeError("Файл уже используется другим процессом")
    return handle


def _unlock(handle: object) -> None:
    if os.name == "nt":
        import msvcrt

        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except (OSError, AttributeError):
            pass
    else:
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except (ImportError, OSError):
            pass
    handle.close()


@contextmanager
def app_lock() -> Iterator[None]:
    handle = _try_lock(app_data_dir() / "app.lock")
    try:
        yield
    finally:
        _unlock(handle)


@contextmanager
def profile_lock(profile: Path) -> Iterator[None]:
    handle = _try_lock(profile / "profile.lock")
    try:
        yield
    finally:
        _unlock(handle)


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    path = Path(base) / "OzonScroller"
    path.mkdir(parents=True, exist_ok=True)
    return path


def profiles_dir() -> Path:
    path = app_data_dir() / "profiles"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file() -> Path:
    return app_data_dir() / "settings.json"


def logs_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_settings(data: dict) -> None:
    settings_file().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_settings() -> dict:
    path = settings_file()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
