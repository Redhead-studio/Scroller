import re
import time
from queue import Queue
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from scroller.application.control import RunControl
from scroller.application.events import AppEvent, EventType
from scroller.domain.models import Product, Settings, filter_product, parse_ozon_code
from scroller.infrastructure.storage import profiles_dir


class BrowserEngine:
    def __init__(self, settings: Settings, control: RunControl, events: Queue) -> None:
        self.settings = settings
        self.control = control
        self.events = events

    def emit(self, event: AppEvent) -> None:
        self.events.put(event)

    def run(self) -> None:
        total = self.settings.browser_count * self.settings.repetitions
        completed = 0
        with ThreadPoolExecutor(max_workers=self.settings.browser_count) as pool:
            futures = [
                pool.submit(self._run_browser, index)
                for index in range(1, self.settings.browser_count + 1)
            ]
            for future in futures:
                try:
                    future.result()
                    completed += 1
                except Exception as exc:
                    self.emit(AppEvent(EventType.LOG, message=f"Критический сбой потока: {exc}"))
        if self.control.stopped:
            self.emit(AppEvent(EventType.STATUS, message="Остановлено"))
        else:
            self.emit(AppEvent(EventType.STATUS, message="Завершено"))
        self.emit(AppEvent(
            EventType.LOG,
            message=f"Итог: завершено корректно циклов: {completed} из {total}",
        ))

    def _run_browser(self, browser_number: int) -> None:
        profile = profiles_dir() / f"browser-{browser_number}"
        profile.mkdir(parents=True, exist_ok=True)
        self.emit(AppEvent(EventType.BROWSER, browser=browser_number, cycle=0, message="Запуск"))

        with sync_playwright() as playwright:
            browser = None
            context = None
            try:
                browser = playwright.chromium.launch_persistent_context(
                    user_data_dir=str(profile),
                    headless=False,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                page = browser.pages[0] if browser.pages else browser.new_page()
                for cycle in range(1, self.settings.repetitions + 1):
                    if self.control.stopped:
                        break
                    self._run_cycle(browser_number, cycle, page)
                    if cycle < self.settings.repetitions:
                        self.control.wait_seconds(self.settings.pause_between_cycles)
            finally:
                if browser is not None:
                    browser.close()

        self.emit(AppEvent(EventType.BROWSER, browser=browser_number, cycle=0, message="Завершён"))

    def _run_cycle(self, browser_number: int, cycle: int, page) -> None:
        if not self.control.wait_if_paused():
            return
        self.emit(AppEvent(EventType.BROWSER, browser=browser_number, cycle=cycle, message="Открытие Ozon"))
        try:
            page.goto("https://www.ozon.ru/", wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_selector("input[type='text'], input[type='search']", timeout=20_000)
        except Exception as exc:
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message=f"Ошибка главной: не удалось открыть Ozon. Проверьте интернет. {exc}"))
            return

        if self._captcha_or_access(page):
            self.emit(AppEvent(EventType.STATUS, message="Нужно ваше действие"))
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message="Обнаружена капча или ограничение доступа. Пройдите проверку в браузере и нажмите Продолжить"))
            self.control.pause()
            self.control.wait_if_paused()
            self.emit(AppEvent(EventType.STATUS, message="Работает"))
            if self.control.stopped:
                return

        try:
            search = page.locator("input[type='text'], input[type='search']").first
            search.click()
            search.fill("")
            for char in self.settings.query:
                if self.control.stopped:
                    return
                if not self.control.wait_if_paused():
                    return
                search.type(char, delay=self.settings.typing_delay_ms)
            search.press("Enter")
            page.wait_for_load_state("domcontentloaded", timeout=30_000)
        except Exception as exc:
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message=f"Ошибка поиска: не удалось выполнить запрос. Повторите запуск цикла. {exc}"))
            return

        products = self._collect_products(page, browser_number, cycle)
        seen = {}
        for product in products:
            if product.code:
                seen.setdefault(product.code, product)
            elif not product.code:
                seen[id(product)] = product

        found = len(seen)
        selected = []
        skipped = 0
        for product in seen.values():
            allowed, reason = filter_product(product, self.settings.exclusions)
            if allowed:
                selected.append(product)
            else:
                skipped += 1
                self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                    message=f"Пропуск товара {product.code or 'код неизвестен'}: {reason}"))

        self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                            message=f"Итого: найдено {found}, пропущено {skipped}, открывать {len(selected)}"))

        for start in range(0, len(selected), self.settings.max_open_cards):
            if self.control.stopped:
                return
            group = selected[start:start + self.settings.max_open_cards]
            self._open_group(page, browser_number, cycle, group)

        if not selected:
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message="Пустая выдача или подходящих товаров нет"))
        try:
            page.goto("https://www.ozon.ru/", wait_until="domcontentloaded", timeout=30_000)
        except Exception:
            pass

    def _collect_products(self, page, browser_number: int, cycle: int) -> list[Product]:
        products = {}
        deadline = time.monotonic() + self.settings.scroll_seconds
        while time.monotonic() < deadline:
            if self.control.stopped:
                break
            if not self.control.wait_if_paused():
                break
            for element in page.locator("a[href*='/product/']").all():
                try:
                    href = element.get_attribute("href")
                    if not href:
                        continue
                    url = href if href.startswith("http") else f"https://www.ozon.ru{href}"
                    code = parse_ozon_code(url)
                    title = element.inner_text(timeout=500).strip()
                    if code:
                        products.setdefault(code, Product(code=code, title=title, url=url))
                except Exception:
                    continue
            page.evaluate(
                "(speed) => window.scrollBy({top: speed * 0.1, behavior: 'smooth'})",
                self.settings.scroll_speed,
            )
            time.sleep(0.1)
            while self.control.paused and not self.control.stopped:
                deadline += 0.05
                time.sleep(0.05)
        result = list(products.values())
        self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                            message=f"Собрано уникальных товаров: {len(result)}"))
        return result

    def _open_group(self, page, browser_number: int, cycle: int, products: list[Product]) -> None:
        context = page.context
        tabs = []
        for product in products:
            if self.control.stopped:
                break
            tab = context.new_page()
            try:
                tab.goto(product.url, wait_until="domcontentloaded", timeout=15_000)
                tab.wait_for_selector("main, h1", timeout=8_000)
                tabs.append(tab)
            except PlaywrightTimeoutError:
                self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                    message=f"Таймаут карточки {product.code}; вкладка закрывается"))
                try:
                    tab.close()
                except Exception:
                    pass
            except Exception as exc:
                self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                    message=f"Ошибка карточки {product.code}: {exc}"))
                try:
                    tab.close()
                except Exception:
                    pass

        self.control.wait_seconds(self.settings.card_view_seconds)
        for tab in tabs:
            try:
                tab.close()
            except Exception:
                pass
