import time
from concurrent.futures import ThreadPoolExecutor
from queue import Queue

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
        successful = 0
        failed = 0
        with ThreadPoolExecutor(max_workers=self.settings.browser_count) as pool:
            futures = [
                pool.submit(self._run_browser, index)
                for index in range(1, self.settings.browser_count + 1)
            ]
            for future_index, future in enumerate(futures, start=1):
                try:
                    browser_successful, browser_failed = future.result()
                    successful += browser_successful
                    failed += browser_failed
                except Exception as exc:  # noqa: BLE001 - boundary isolates browser threads
                    failed += self.settings.repetitions
                    self.emit(AppEvent(EventType.LOG,
                                        browser=future_index,
                                        message=f"Критический сбой браузера: {exc}"))
        if self.control.stopped:
            self.emit(AppEvent(EventType.STATUS, message="Остановлено"))
        else:
            self.emit(AppEvent(EventType.STATUS, message="Завершено"))
        self.emit(AppEvent(
            EventType.LOG,
            message=f"Итог: успешно: {successful}, с ошибками: {failed}, "
                    f"остановлено или незавершено: {max(0, total - successful - failed)}",
        ))

    def _run_browser(self, browser_number: int) -> tuple[int, int]:
        profile = profiles_dir() / f"browser-{browser_number}"
        profile.mkdir(parents=True, exist_ok=True)
        self.emit(AppEvent(EventType.BROWSER, browser=browser_number, cycle=0, message="Запуск"))
        successful = 0
        failed = 0
        try:
            from scroller.infrastructure.storage import profile_lock

            with profile_lock(profile), sync_playwright() as playwright:
                    browser = None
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
                            outcome = self._run_cycle(browser_number, cycle, page)
                            if outcome == "success":
                                successful += 1
                            elif outcome == "error":
                                failed += 1
                            if (
                                outcome != "stopped"
                                and cycle < self.settings.repetitions
                                and not self.control.wait_seconds(self.settings.pause_between_cycles)
                            ):
                                break
                            completed = successful + failed
                            self.emit(AppEvent(
                                EventType.PROGRESS,
                                browser=browser_number,
                                cycle=cycle,
                                progress=completed / (self.settings.browser_count * self.settings.repetitions),
                            ))
                    except Exception as exc:  # noqa: BLE001 - browser lifecycle failure
                        failed += self.settings.repetitions - successful - failed
                        self.emit(AppEvent(EventType.LOG, browser=browser_number,
                                            message=f"Сбой браузера: проверьте браузер и повторите запуск. {exc}"))
                    finally:
                        if browser is not None:
                            browser.close()
        except Exception as exc:  # noqa: BLE001 - profile lock or Playwright startup failure
            failed = self.settings.repetitions
            self.emit(AppEvent(EventType.LOG, browser=browser_number,
                                message=f"Профиль браузера занят другим экземпляром приложения: {exc}"))
        self.emit(AppEvent(EventType.BROWSER, browser=browser_number, cycle=0, message="Завершён"))
        return successful, failed

    def _run_cycle(self, browser_number: int, cycle: int, page) -> str:
        if not self.control.wait_if_paused():
            return "stopped"
        self.emit(AppEvent(EventType.BROWSER, browser=browser_number, cycle=cycle, message="Открытие Ozon"))
        try:
            page.goto("https://www.ozon.ru/", wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_selector("input[type='text'], input[type='search']", timeout=20_000)
        except Exception as exc:  # noqa: BLE001 - Playwright navigation boundary
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message=f"Ошибка главной: не удалось открыть Ozon. Проверьте интернет. {exc}"))
            return "error"

        if self._captcha_or_access(page):
            self.emit(AppEvent(EventType.STATUS, message="Нужно ваше действие"))
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message="Обнаружена капча или ограничение доступа. Пройдите проверку в браузере и нажмите Продолжить"))
            self.control.pause()
            self.control.wait_if_paused()
            self.emit(AppEvent(EventType.STATUS, message="Работает"))
            if self.control.stopped:
                return "stopped"

        try:
            search = page.locator("input[type='text'], input[type='search']").first
            search.click()
            search.fill("")
            for char in self.settings.query:
                if self.control.stopped:
                    return "stopped"
                if not self.control.wait_if_paused():
                    return "stopped"
                search.type(char, delay=self.settings.typing_delay_ms)
            search.press("Enter")
            page.wait_for_load_state("domcontentloaded", timeout=30_000)
        except Exception as exc:  # noqa: BLE001 - Playwright search boundary
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message=f"Ошибка поиска: не удалось выполнить запрос. Повторите запуск цикла. {exc}"))
            return "error"

        products = self._collect_products(page, browser_number, cycle)
        if self.control.stopped:
            return "stopped"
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

        opened = 0
        for start in range(0, len(selected), self.settings.max_open_cards):
            if self.control.stopped:
                return "stopped"
            group = selected[start:start + self.settings.max_open_cards]
            opened += self._open_group(page, browser_number, cycle, group)

        if not selected:
            self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                message="Пустая выдача или подходящих товаров нет"))
        try:
            page.goto("https://www.ozon.ru/", wait_until="domcontentloaded", timeout=30_000)
        except Exception as exc:  # noqa: BLE001 - return to home is non-critical
            self.emit(AppEvent(
                EventType.LOG,
                browser=browser_number,
                cycle=cycle,
                message=f"Не удалось вернуть вкладку на главную Ozon: {exc}",
            ))
        self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                            message=f"Цикл завершён: найдено {found}, пропущено {skipped}, "
                                    f"открыто {opened}"))
        return "success"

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
                        brand = self._extract_brand(element)
                        products.setdefault(code, Product(code=code, title=title, brand=brand, url=url))
                except Exception as exc:  # noqa: BLE001 - malformed cards must not stop the cycle
                    self.emit(AppEvent(
                        EventType.LOG,
                        browser=browser_number,
                        cycle=cycle,
                        message=f"Карточка пропущена при чтении выдачи: {exc}",
                    ))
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

    def _extract_brand(self, element) -> str:
        try:
            brand_link = element.locator("xpath=ancestor::*[self::article or self::div][1]")
            brand = brand_link.locator("a[href*='/brand/']").first.inner_text(timeout=500)
            if brand:
                return brand.strip()
        except Exception as exc:  # noqa: BLE001 - brand metadata lookup is optional
            self.emit(AppEvent(
                EventType.LOG,
                message=f"Не удалось определить бренд по ссылке карточки: {exc}",
            ))
        try:
            data = element.evaluate(
                """el => {
                    const card = el.closest('div, article');
                    if (!card) return '';
                    const script = card.querySelector('script[type="application/ld+json"]');
                    if (!script) return '';
                    try {
                        const data = JSON.parse(script.textContent);
                        return data.brand?.name || data.brand || '';
                    } catch (_) { return ''; }
                }"""
            )
            return str(data).strip() if data else ""
        except Exception as exc:  # noqa: BLE001 - optional structured brand metadata
            self.emit(AppEvent(EventType.LOG, message=f"Не удалось прочитать бренд из карточки: {exc}"))
            return ""

    def _open_group(self, page, browser_number: int, cycle: int, products: list[Product]) -> int:
        context = page.context
        tabs = []
        opened = 0
        for product in products:
            if not self.control.wait_if_paused():
                break
            if self.control.stopped:
                break
            tab = context.new_page()
            try:
                tab.goto(product.url, wait_until="domcontentloaded", timeout=15_000)
                tab.wait_for_selector("main, h1", timeout=8_000)
                tabs.append(tab)
                opened += 1
            except PlaywrightTimeoutError:
                self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                    message=f"Таймаут карточки {product.code}; вкладка закрывается"))
                try:
                    tab.close()
                except Exception as exc:  # noqa: BLE001 - close timeout fallback
                    self.emit(AppEvent(
                        EventType.LOG,
                        browser=browser_number,
                        cycle=cycle,
                        message=f"Не удалось закрыть карточку {product.code}: {exc}",
                    ))
            except Exception as exc:  # noqa: BLE001 - card errors must remain isolated
                self.emit(AppEvent(EventType.LOG, browser=browser_number, cycle=cycle,
                                    message=f"Ошибка карточки {product.code}: {exc}"))
                try:
                    tab.close()
                except Exception as exc:  # noqa: BLE001 - close timeout fallback
                    self.emit(AppEvent(
                        EventType.LOG,
                        browser=browser_number,
                        cycle=cycle,
                        message=f"Не удалось закрыть вкладку карточки {product.code}: {exc}",
                    ))

        self.control.wait_seconds(self.settings.card_view_seconds)
        for tab in tabs:
            try:
                tab.close()
            except Exception as exc:  # noqa: BLE001 - closing is a best-effort cleanup
                self.emit(AppEvent(
                    EventType.LOG,
                    browser=browser_number,
                    cycle=cycle,
                    message=f"Не удалось закрыть вкладку после просмотра: {exc}",
                ))
        return opened

    def _captcha_or_access(self, page) -> bool:
        try:
            text = page.locator("body").inner_text(timeout=1500).lower()
        except Exception as exc:  # noqa: BLE001 - browser DOM is optional
            self.emit(AppEvent(EventType.LOG, message=f"Не удалось проверить капчу: {exc}"))
            return False
        markers = (
            "captcha",
            "капча",
            "доступ ограничен",
            "подтвердите, что вы человек",
            "робот",
        )
        return any(marker in text for marker in markers)
