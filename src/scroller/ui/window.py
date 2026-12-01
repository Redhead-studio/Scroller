import threading
import tkinter as tk
from tkinter import ttk, messagebox
from queue import Empty, Queue
from typing import Optional

from scroller.application.control import RunControl
from scroller.application.events import AppEvent, EventType
from scroller.browser.engine import BrowserEngine
from scroller.domain.models import Exclusions, RunState, Settings
from scroller.infrastructure.report import save_report
from scroller.infrastructure.storage import load_settings, save_settings


COLORS = {
    "bg": "#f4f6f8",
    "surface": "#ffffff",
    "text": "#20252b",
    "muted": "#6b747d",
    "line": "#dfe4e8",
    "blue": "#2f70e8",
    "blue_hover": "#245fc8",
    "red": "#bd3f3f",
}


class ScrollerWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Ozon Scroller")
        self.root.geometry("980x760")
        self.root.minsize(760, 620)
        self.root.configure(bg=COLORS["bg"])
        self.control = RunControl()
        self.events: Queue[AppEvent] = Queue()
        self.logs: list[str] = []
        self.running = False
        self.worker: Optional[threading.Thread] = None
        self._configure_style()
        self._build()
        self._load_settings()
        self.root.after(50, self._poll_events)

    def _configure_style(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=COLORS["bg"])
        style.configure("Surface.TFrame", background=COLORS["surface"])
        style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"))
        style.configure("Muted.TLabel", foreground=COLORS["muted"], font=("Segoe UI", 9))
        style.configure("Status.TLabel", background=COLORS["surface"], font=("Segoe UI", 11, "bold"))
        style.configure("TEntry", padding=7, fieldbackground="#ffffff")
        style.configure("TSpinbox", padding=6)
        style.configure("TButton", padding=(12, 8), font=("Segoe UI", 10))
        style.map("Accent.TButton", background=[("active", COLORS["blue_hover"]), ("!active", COLORS["blue"])],
                  foreground=[("!disabled", "#ffffff")])
        style.configure("Accent.TButton", padding=(18, 10), font=("Segoe UI", 11, "bold"))
        style.configure("Stop.TButton", foreground=COLORS["red"])

    def _build(self) -> None:
        shell = ttk.Frame(self.root, padding=18)
        shell.pack(fill="both", expand=True)

        header = ttk.Frame(shell)
        header.pack(fill="x")
        ttk.Label(header, text="Ozon Scroller", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="Локальная работа · вход в аккаунт не требуется",
                  style="Muted.TLabel").pack(side="left", padx=(12, 0), pady=(5, 0))

        canvas = tk.Canvas(shell, highlightthickness=0, bg=COLORS["bg"])
        scrollbar = ttk.Scrollbar(shell, orient="vertical", command=canvas.yview)
        content = ttk.Frame(canvas)
        content.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=content, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        content.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        status_card = ttk.Frame(content, style="Surface.TFrame", padding=14)
        status_card.pack(fill="x", pady=(12, 10))
        self.status_var = tk.StringVar(value=RunState.READY.value)
        ttk.Label(status_card, text="Статус", style="Muted.TLabel").pack(side="left")
        ttk.Label(status_card, textvariable=self.status_var, style="Status.TLabel",
                  background=COLORS["surface"]).pack(side="left", padx=(8, 0))
        self.total_var = tk.StringVar(value="1 браузер × 1 повторение = 1 цикл")
        ttk.Label(status_card, textvariable=self.total_var, style="Muted.TLabel",
                  background=COLORS["surface"]).pack(side="right")

        form = ttk.Frame(content)
        form.pack(fill="x")
        form.columnconfigure((0, 1), weight=1)

        left = ttk.Frame(form)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ttk.Frame(form)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        self.query_var = tk.StringVar()
        self._labeled_entry(left, "Поисковая фраза", self.query_var,
                            "Например: беспроводные наушники")

        self.browser_var = tk.StringVar(value="1")
        self.repeat_var = tk.StringVar(value="1")
        _pairs = ttk.Frame(left)
        _pairs.pack(fill="x", pady=(8, 0))
        self._number_field(_pairs, "Количество браузеров", self.browser_var, 0)
        self._number_field(_pairs, "Повторения на каждый браузер", self.repeat_var, 1)

        self.scroll_var = tk.StringVar(value="7")
        self._labeled_entry(left, "Продолжительность прокрутки, сек", self.scroll_var,
                            "Время активной прокрутки выдачи")

        extra = ttk.Frame(right)
        extra.pack(fill="x")
        ttk.Label(extra, text="Дополнительные настройки").pack(anchor="w", pady=(0, 6))
        self.typing_var = tk.StringVar(value="100")
        self.speed_var = tk.StringVar(value="600")
        self.view_var = tk.StringVar(value="2")
        self.cards_var = tk.StringVar(value="3")
        self.pause_var = tk.StringVar(value="2")
        self._labeled_entry(extra, "Задержка набора, мс", self.typing_var)
        self._labeled_entry(extra, "Скорость прокрутки, px/c", self.speed_var)
        self._labeled_entry(extra, "Просмотр карточки, сек", self.view_var)
        self._labeled_entry(extra, "Открытых карточек одновременно", self.cards_var)
        self._labeled_entry(extra, "Пауза между циклами, сек", self.pause_var)

        exclusions = ttk.Frame(content)
        exclusions.pack(fill="x", pady=(12, 8))
        ttk.Label(exclusions, text="Исключения").pack(anchor="w", pady=(0, 6))
        grid = ttk.Frame(exclusions)
        grid.pack(fill="x")
        grid.columnconfigure((0, 1, 2), weight=1)
        self.brand_text = self._text_field(grid, "Бренды", "Samsung\nApple", 0)
        self.title_text = self._text_field(grid, "Фразы в названиях", "ремонт\nантикварный", 1)
        self.code_text = self._text_field(grid, "Коды Ozon или ссылки", "123456789\nhttps://www.ozon.ru/product/...", 2)

        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(10, 8))
        self.start_btn = ttk.Button(actions, text="Старт", style="Accent.TButton", command=self.start)
        self.start_btn.pack(side="left")
        self.pause_btn = ttk.Button(actions, text="Пауза", command=self.toggle_pause)
        self.pause_btn.pack(side="left", padx=8)
        self.stop_btn = ttk.Button(actions, text="Стоп", style="Stop.TButton", command=self.stop)
        self.stop_btn.pack(side="left")

        progress = ttk.Frame(content)
        progress.pack(fill="x", pady=(4, 8))
        self.progress = ttk.Progressbar(progress, mode="determinate")
        self.progress.pack(fill="x")

        browsers = ttk.Frame(content)
        browsers.pack(fill="x")
        ttk.Label(browsers, text="Браузеры").pack(anchor="w")
        self.browser_list = tk.Text(browsers, height=4, wrap="word", relief="flat",
                                    bg=COLORS["surface"], fg=COLORS["text"],
                                    font=("Segoe UI", 9), padx=10, pady=8)
        self.browser_list.pack(fill="x", pady=(4, 8))
        self.browser_list.configure(state="disabled")

        log_frame = ttk.Frame(content)
        log_frame.pack(fill="both", expand=True)
        ttk.Label(log_frame, text="Подробный журнал").pack(anchor="w")
        self.log = tk.Text(log_frame, height=12, wrap="word", relief="flat",
                           bg=COLORS["surface"], fg=COLORS["text"],
                           font=("Consolas", 9), padx=10, pady=8)
        self.log.pack(fill="both", expand=True, pady=(4, 8))

        bottom = ttk.Frame(content)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Сохранить отчёт", command=self.save_report).pack(side="right")

        for var in (self.browser_var, self.repeat_var):
            var.trace_add("write", lambda *_: self._update_total())

    def _labeled_entry(self, parent, label: str, variable: tk.StringVar, hint: str = "") -> None:
        ttk.Label(parent, text=label).pack(anchor="w", pady=(6, 2))
        ttk.Entry(parent, textvariable=variable).pack(fill="x")
        if hint:
            ttk.Label(parent, text=hint, style="Muted.TLabel").pack(anchor="w", pady=(2, 0))

    def _number_field(self, parent, label: str, variable: tk.StringVar, column: int) -> None:
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 8, 8 if column == 0 else 0))
        parent.columnconfigure(column, weight=1)
        ttk.Label(frame, text=label).pack(anchor="w")
        ttk.Spinbox(frame, from_=1, to=20, textvariable=variable).pack(fill="x", pady=(2, 0))

    def _text_field(self, parent, label: str, placeholder: str, column: int) -> tk.Text:
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=column, sticky="nsew", padx=(0, 8 if column < 2 else 0))
        ttk.Label(frame, text=label).pack(anchor="w")
        ttk.Label(frame, text="Одно значение на строку", style="Muted.TLabel").pack(anchor="w")
        text = tk.Text(frame, height=5, wrap="word", relief="solid", borderwidth=1,
                       bg=COLORS["surface"], fg=COLORS["text"], font=("Segoe UI", 9),
                       padx=8, pady=6)
        text.pack(fill="x", pady=(4, 0))
        return text

    def _text_value(self, widget: tk.Text) -> str:
        return widget.get("1.0", "end").strip()

    def _update_total(self) -> None:
        try:
            browsers = max(1, int(self.browser_var.get()))
        except ValueError:
            browsers = 1
        try:
            repetitions = max(1, int(self.repeat_var.get()))
        except ValueError:
            repetitions = 1
        self.total_var.set(f"{browsers} браузер(ов) × {repetitions} повторение(ий) = "
                           f"{browsers * repetitions} циклов")

    def _load_settings(self) -> None:
        data = load_settings()
        fields = {
            "query": self.query_var,
            "browser_count": self.browser_var,
            "repetitions": self.repeat_var,
            "typing_delay_ms": self.typing_var,
            "scroll_seconds": self.scroll_var,
            "scroll_speed": self.speed_var,
            "card_view_seconds": self.view_var,
            "max_open_cards": self.cards_var,
            "pause_between_cycles": self.pause_var,
        }
        for key, var in fields.items():
            if key in data:
                var.set(str(data[key]))
        exclusions = data.get("exclusions", {})
        for key, widget in (
            ("brands", self.brand_text),
            ("titles", self.title_text),
            ("codes", self.code_text),
        ):
            if key in exclusions:
                widget.delete("1.0", "end")
                widget.insert("1.0", "\n".join(exclusions[key]))
        self._update_total()

    def _validate(self) -> Optional[Settings]:
        try:
            browser_count = int(self.browser_var.get())
            repetitions = int(self.repeat_var.get())
            typing_delay = int(self.typing_var.get())
            scroll_seconds = int(self.scroll_var.get())
            scroll_speed = int(self.speed_var.get())
            card_view = int(self.view_var.get())
            max_cards = int(self.cards_var.get())
            cycle_pause = int(self.pause_var.get())
        except ValueError:
            messagebox.showerror("Проверьте поля", "Все числовые поля должны содержать целые числа.")
            return None

        if not self.query_var.get().strip():
            messagebox.showerror("Введите поисковую фразу", "Поисковая фраза не может быть пустой.")
            return None
        if browser_count < 1 or repetitions < 1 or typing_delay < 0 or scroll_seconds < 1:
            messagebox.showerror("Проверьте поля", "Число браузеров и повторений должно быть больше нуля.")
            return None
        if scroll_speed < 1 or card_view < 0 or max_cards < 1 or cycle_pause < 0:
            messagebox.showerror("Проверьте поля", "Значения должны быть неотрицательными; скорость и число карточек — больше нуля.")
            return None

        raw_codes = self._text_value(self.code_text)
        exclusions = Exclusions.from_text(
            self._text_value(self.brand_text),
            self._text_value(self.title_text),
            raw_codes,
        )
        code_errors = exclusions.validate_codes(raw_codes)
        if code_errors:
            messagebox.showerror("Проверьте исключения", "\n".join(code_errors))
            return None

        settings = Settings(
            query=self.query_var.get().strip(),
            browser_count=browser_count,
            repetitions=repetitions,
            typing_delay_ms=typing_delay,
            scroll_seconds=scroll_seconds,
            scroll_speed=scroll_speed,
            card_view_seconds=card_view,
            max_open_cards=max_cards,
            pause_between_cycles=cycle_pause,
            exclusions=exclusions,
        )
        save_settings({
            "query": settings.query,
            "browser_count": settings.browser_count,
            "repetitions": settings.repetitions,
            "typing_delay_ms": settings.typing_delay_ms,
            "scroll_seconds": settings.scroll_seconds,
            "scroll_speed": settings.scroll_speed,
            "card_view_seconds": settings.card_view_seconds,
            "max_open_cards": settings.max_open_cards,
            "pause_between_cycles": settings.pause_between_cycles,
            "exclusions": {
                "brands": self._text_value(self.brand_text).splitlines(),
                "titles": self._text_value(self.title_text).splitlines(),
                "codes": raw_codes.splitlines(),
            },
        })
        return settings

    def start(self) -> None:
        if self.running:
            return
        settings = self._validate()
        if settings is None:
            return
        self.control.reset()
        self.running = True
        self.start_btn.configure(state="disabled")
        self.status_var.set(RunState.RUNNING.value)
        self.progress.configure(value=0)
        self._append_log(f"Старт: {settings.browser_count} браузер(ов), "
                         f"{settings.repetitions} повторение(ий)")
        self.worker = threading.Thread(
            target=self._run_engine,
            args=(settings,),
            daemon=True,
        )
        self.worker.start()

    def _run_engine(self, settings: Settings) -> None:
        BrowserEngine(settings, self.control, self.events).run()

    def toggle_pause(self) -> None:
        if not self.running:
            return
        if self.control.paused:
            self.control.resume()
            self.status_var.set(RunState.RUNNING.value)
            self.pause_btn.configure(text="Пауза")
        else:
            self.control.pause()
            self.status_var.set(RunState.PAUSED.value)
            self.pause_btn.configure(text="Продолжить")

    def stop(self) -> None:
        if not self.running:
            return
        self.control.stop()
        self.status_var.set(RunState.STOPPED.value)
        self._append_log("Остановлено пользователем")

    def save_report(self) -> None:
        path = save_report(self.logs)
        messagebox.showinfo("Отчёт сохранён", f"Журнал сохранён:\n{path}")

    def _append_log(self, message: str) -> None:
        stamp = __import__("datetime").datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self.logs.append(line)
        self.log.insert("end", line + "\n")
        self.log.see("end")

    def _poll_events(self) -> None:
        while True:
            try:
                event = self.events.get_nowait()
            except Empty:
                break
            if event.type == EventType.STATUS:
                self.status_var.set(event.message)
                if event.message in (RunState.COMPLETED.value, RunState.STOPPED.value):
                    self.running = False
                    self.start_btn.configure(state="normal")
                    self.pause_btn.configure(text="Пауза")
                    self.progress.configure(value=100)
            elif event.type == EventType.LOG:
                prefix = ""
                if event.browser:
                    prefix = f"Браузер {event.browser}"
                    if event.cycle:
                        prefix += f", цикл {event.cycle}"
                    prefix += ": "
                self._append_log(prefix + event.message)
            elif event.type == EventType.BROWSER:
                prefix = f"Браузер {event.browser}"
                if event.cycle:
                    prefix += f", цикл {event.cycle}"
                self._append_browser_line(prefix, event.message)
        self.root.after(50, self._poll_events)

    def _append_browser_line(self, prefix: str, message: str) -> None:
        self.browser_list.configure(state="normal")
        self.browser_list.insert("end", f"{prefix}: {message}\n")
        self.browser_list.see("end")
        self.browser_list.configure(state="disabled")


def run() -> None:
    root = tk.Tk()
    root.option_add("*Font", "Segoe UI 10")
    ScrollerWindow(root)
    root.mainloop()
