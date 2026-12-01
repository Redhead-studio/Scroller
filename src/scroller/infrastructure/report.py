from datetime import datetime
from pathlib import Path

from .storage import logs_dir


def save_report(lines: list[str]) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = logs_dir() / f"ozon-scroller_{stamp}.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
