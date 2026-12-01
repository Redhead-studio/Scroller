import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from urllib.parse import urlparse


class RunState(Enum):
    READY = "Готово к запуску"
    RUNNING = "Работает"
    PAUSED = "На паузе"
    NEED_ACTION = "Нужно ваше действие"
    COMPLETED = "Завершено"
    STOPPED = "Остановлено"


@dataclass(frozen=True)
class Exclusions:
    brands: tuple[str, ...] = ()
    titles: tuple[str, ...] = ()
    codes: tuple[str, ...] = ()

    @staticmethod
    def from_text(brands: str, titles: str, codes: str) -> "Exclusions":
        return Exclusions(
            tuple(normalize_text(v) for v in lines(brands) if normalize_text(v)),
            tuple(normalize_title(v) for v in lines(titles) if normalize_title(v)),
            tuple(parse_ozon_code(v) for v in lines(codes) if parse_ozon_code(v)),
        )

    def validate_codes(self, raw: str) -> list[str]:
        errors = []
        for value in lines(raw):
            code = parse_ozon_code(value)
            if code is None:
                errors.append(f"Некорректный код: «{value}». Введите число или ссылку Ozon.")
        return errors


@dataclass(frozen=True)
class Settings:
    query: str
    browser_count: int = 1
    repetitions: int = 1
    typing_delay_ms: int = 100
    scroll_seconds: int = 7
    scroll_speed: int = 600
    card_view_seconds: int = 2
    max_open_cards: int = 3
    pause_between_cycles: int = 2
    exclusions: Exclusions = field(default_factory=Exclusions)


@dataclass(frozen=True)
class Product:
    code: str | None
    title: str = ""
    brand: str = ""
    url: str = ""


def normalize_text(value: str) -> str:
    return " ".join(value.strip().replace("ё", "е").replace("Ё", "Е").split()).casefold()


def normalize_title(value: str) -> str:
    return normalize_text(value)


def lines(value: str) -> Iterable[str]:
    return (line.strip() for line in value.splitlines() if line.strip())


def parse_ozon_code(value: str) -> str | None:
    value = value.strip()
    if re.fullmatch(r"\d{3,}", value):
        return value
    match = re.search(r"(?:-([0-9]{3,})-?/?(?:\?|$)|/(?:product|context)/.*?([0-9]{3,}))", value)
    if match:
        return match.group(1) or match.group(2)
    try:
        parsed = urlparse(value if "://" in value else f"https://{value}")
        if parsed.netloc.lower().replace("www.", "") not in ("ozon.ru", "ozon.com"):
            return None
        match = re.findall(r"/?(\d{3,})(?:[-/?]|$)", parsed.path)
        if match:
            return match[-1]
    except ValueError:
        pass
    return None


def filter_product(product: Product, exclusions: Exclusions) -> tuple[bool, str]:
    if (exclusions.codes or exclusions.titles or exclusions.brands) and product.code is None:
        return False, "неизвестный код"
    if exclusions.codes and product.code is None:
        return False, "неизвестный код"
    if product.code and product.code in exclusions.codes:
        return False, "код исключён"
    if exclusions.titles:
        if not product.title:
            return False, "недостаточно данных для проверки исключений"
        title = normalize_title(product.title)
        if any(normalize_title(rule) in title for rule in exclusions.titles):
            return False, "название исключено"
    if exclusions.brands:
        if not product.brand:
            return False, "недостаточно данных для проверки исключений"
        if normalize_text(product.brand) in exclusions.brands:
            return False, "бренд исключён"
    return True, ""
