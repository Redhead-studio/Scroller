import os
import sys
from pathlib import Path


def configure_bundled_browser() -> None:
    executable_dir = Path(sys.executable).resolve().parent
    candidates = (
        Path(getattr(sys, "_MEIPASS", "")) / "browser-cache",
        executable_dir / "browser-cache",
    )
    for candidate in candidates:
        if candidate.is_dir():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(candidate)
            return


configure_bundled_browser()

from scroller.ui.window import run


def main() -> None:
    run()


if __name__ == "__main__":
    main()
