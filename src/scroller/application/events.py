from dataclasses import dataclass
from enum import Enum
from typing import Optional


class EventType(Enum):
    STATUS = "status"
    LOG = "log"
    BROWSER = "browser"
    PROGRESS = "progress"
    ACTION = "action"


@dataclass(frozen=True)
class AppEvent:
    type: EventType
    browser: Optional[int] = None
    cycle: Optional[int] = None
    message: str = ""
    progress: float = 0.0
