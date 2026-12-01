from dataclasses import dataclass
from enum import Enum


class EventType(Enum):
    STATUS = "status"
    LOG = "log"
    BROWSER = "browser"
    PROGRESS = "progress"
    ACTION = "action"


@dataclass(frozen=True)
class AppEvent:
    type: EventType
    browser: int | None = None
    cycle: int | None = None
    message: str = ""
    progress: float = 0.0
