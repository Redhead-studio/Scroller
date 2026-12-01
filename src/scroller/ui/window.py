import sys
import threading
import tkinter as tk
from pathlib import Path
from queue import Empty, Queue
from tkinter import messagebox, ttk

from scroller.application.control import RunControl
from scroller.application.events import AppEvent, EventType
from scroller.browser.engine import BrowserEngine
from scroller.domain.models import Exclusions, RunState, Settings
from scroller.infrastructure.report import save_report
from scroller.infrastructure.storage import app_lock, load_settings, save_settings

COLORS = {
    "bg": "#f3f6fa",
    "surface": "#ffffff",
    "surface_alt": "#f7f9fc",
    "text": "#182230",
    "muted": "#66758a",
    "line": "#dce4ee",
    "blue": "#2864dc",
    "blue_hover": "#1f52bd",
    "red": "#bd4545",
}


class ScrollerWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Ozon Scroller")
        icon_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
        self._window_icon = tk.PhotoImage(file=str(icon_root / "icon.png"))
        self.root.iconphoto(True, self._window_icon)
        self.root.geometry("980x760")
        self.root.minsize(760, 620)
        self.root.configure(bg=COLORS["bg"])
        self.control = RunControl()
        self.events: Queue[AppEvent] = Queue()
        self.logs: list[str] = []
        self.running = False
        self.worker: threading.Thread | None = None
        self._app_lock = None
        self._run_widgets: list[tk.Widget] = []
        self._field_errors: dict[str, ttk.Label] = {}
        self.completed_cycles = 0
        self.total_cycles = 1
        self._browser_states: dict[int, str] = {}
        self._field_widgets: dict[str, tk.Widget] = {}
        self._configure_style()
        self._build()
        self._load_settings()
        self.root.after(50, self._poll_events)

    def _configure_style(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=COLORS["bg"])
        style.configure(
            "Card.TFrame",
            background=COLORS["surface"],
            bordercolor=COLORS["line"],
            borderwidth=1,
            relief="solid",
        )
        style.configure("FlatCard.TFrame", background=COLORS["surface"])
        style.configure(
            "TLabel",
            background=COLORS["bg"],
            foreground=COLORS["text"],
            font=("Segoe UI", 10),
        )
        style.configure("Title.TLabel", font=("Segoe UI", 23, "bold"))
        style.configure(
            "Section.TLabel",
            background=COLORS["surface"],
            font=("Segoe UI", 12, "bold"),
        )
        style.configure(
            "Field.TLabel",
            background=COLORS["surface"],
            font=("Segoe UI", 9, "bold"),
        )
        style.configure("Muted.TLabel", foreground=COLORS["muted"], font=("Segoe UI", 9))
        style.configure(
            "CardMuted.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "CardError.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["red"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "Status.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["blue"],
            font=("Segoe UI", 11, "bold"),
        )
        style.configure(
            "Summary.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "TEntry",
            padding=9,
            fieldbackground=COLORS["surface"],
            bordercolor=COLORS["line"],
            lightcolor=COLORS["blue"],
            darkcolor=COLORS["line"],
        )
        style.map("TEntry", bordercolor=[("focus", COLORS["blue"])])
        style.configure("TSpinbox", padding=7, fieldbackground=COLORS["surface"])
        style.configure(
            "TButton",
            padding=(12, 9),
            font=("Segoe UI", 9, "bold"),
            background=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["line"],
        )
        style.map(
            "TButton",
            background=[("active", COLORS["surface_alt"]), ("disabled", COLORS["bg"])],
            foreground=[("disabled", COLORS["muted"])],
        )
        style.configure(
            "Accent.TButton",
            padding=(20, 10),
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
        )
        style.map(
            "Accent.TButton",
            background=[("active", COLORS["blue_hover"]), ("!disabled", COLORS["blue"])],
            foreground=[("!disabled", COLORS["surface"])],
        )
        style.configure("Stop.TButton", foreground=COLORS["red"])
        style.map("Stop.TButton", foreground=[("active", COLORS["red"])])
        style.configure(
            "Horizontal.TProgressbar",
            background=COLORS["blue"],
            troughcolor=COLORS["line"],
            borderwidth=0,
            thickness=8,
        )

    def _build(self) -> None:
        shell = ttk.Frame(self.root, padding=(22, 18))
        shell.pack(fill="both", expand=True)

        header = ttk.Frame(shell)
        header.pack(fill="x")
        ttk.Label(header, text="Ozon Scroller", style="Title.TLabel").pack(side="left")
        ttk.Label(
            header,
            text="Локальный помощник для просмотра выдачи",
            style="Muted.TLabel",
        ).pack(side="left", padx=(14, 0), pady=(8, 0))
        ttk.Label(
            shell,
            text="Задайте параметры поиска и нажмите «Старт». Вход в аккаунт не требуется.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 14))

        canvas = tk.Canvas(shell, highlightthickness=0, bg=COLORS["bg"])
        scrollbar = ttk.Scrollbar(shell, orient="vertical", command=canvas.yview)
        content = ttk.Frame(canvas)
        content.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        content_window = canvas.create_window((0, 0), window=content, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(content_window, width=e.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        content.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        status_card = ttk.Frame(content, style="Card.TFrame", padding=(16, 13))
        status_card.pack(fill="x", pady=(0, 12))
        status_row = ttk.Frame(status_card, style="FlatCard.TFrame")
        status_row.pack(fill="x")
        status_text = ttk.Frame(status_row, style="FlatCard.TFrame")
        status_text.pack(side="left")
        ttk.Label(status_text, text="СТАТУС", style="CardMuted.TLabel").pack(anchor="w")
        self.status_var = tk.StringVar(value=RunState.READY.value)
        ttk.Label(status_text, textvariable=self.status_var, style="Status.TLabel").pack(
            anchor="w", pady=(2, 0)
        )
        self.total_var = tk.StringVar(value="1 браузер × 1 повторение = 1 цикл")
        ttk.Label(status_row, textvariable=self.total_var, style="Summary.TLabel").pack(
            side="right", anchor="e"
        )
        self.progress = ttk.Progressbar(status_card, mode="determinate")
        self.progress.pack(fill="x", pady=(12, 0))

        form = ttk.Frame(content)
        form.pack(fill="x", pady=(0, 12))
        form.columnconfigure((0, 1), weight=1)

        left = ttk.Frame(form, style="Card.TFrame", padding=16)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right = ttk.Frame(form, style="Card.TFrame", padding=16)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        ttk.Label(left, text="Основные настройки", style="Section.TLabel").pack(
            anchor="w", pady=(0, 6)
        )
        ttk.Label(
            left,
            text="Что и как долго просматривать",
            style="CardMuted.TLabel",
        ).pack(anchor="w", pady=(0, 4))
        ttk.Label(right, text="Дополнительно", style="Section.TLabel").pack(
            anchor="w", pady=(0, 6)
        )
        ttk.Label(
            right,
            text="Тонкая настройка поведения браузера",
            style="CardMuted.TLabel",
        ).pack(anchor="w", pady=(0, 4))

        self.query_var = tk.StringVar()
        query_entry = self._labeled_entry(left, "Поисковая фраза", self.query_var,
                                         "Например: беспроводные наушники")
        self._field_widgets["query"] = query_entry

        self.browser_var = tk.StringVar(value="1")
        self.repeat_var = tk.StringVar(value="1")
        _pairs = ttk.Frame(left)
        _pairs.pack(fill="x", pady=(8, 0))
        self._field_widgets["browser_count"] = self._number_field(
            _pairs, "Количество браузеров", self.browser_var, 0
        )
        self._field_widgets["repetitions"] = self._number_field(
            _pairs, "Повторения на каждый браузер", self.repeat_var, 1
        )

        self.scroll_var = tk.StringVar(value="7")
        scroll_entry = self._labeled_entry(left, "Продолжительность прокрутки, сек", self.scroll_var,
                                           "Время активной прокрутки выдачи")
        self._field_widgets["scroll_seconds"] = scroll_entry

        self.extra_visible = tk.BooleanVar(value=False)
        extra_toggle = ttk.Button(
            right,
            text="Показать настройки",
            command=lambda: self._toggle_extra(extra_toggle),
        )
        self.extra_toggle = extra_toggle
        extra_toggle.pack(anchor="w", pady=(8, 0))
        extra = ttk.Frame(right)
        self.extra_frame = extra
        extra.columnconfigure((0, 1), weight=1)
        extra_left = ttk.Frame(extra, style="FlatCard.TFrame")
        extra_left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        extra_right = ttk.Frame(extra, style="FlatCard.TFrame")
        extra_right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.typing_var = tk.StringVar(value="100")
        self.speed_var = tk.StringVar(value="600")
        self.view_var = tk.StringVar(value="2")
        self.cards_var = tk.StringVar(value="3")
        self.pause_var = tk.StringVar(value="2")
        typing_entry = self._labeled_entry(extra_left, "Задержка набора, мс", self.typing_var)
        view_entry = self._labeled_entry(extra_left, "Просмотр карточки, сек", self.view_var)
        pause_entry = self._labeled_entry(extra_left, "Пауза между циклами, сек", self.pause_var)
        speed_entry = self._labeled_entry(extra_right, "Скорость прокрутки, px/с", self.speed_var)
        cards_entry = self._labeled_entry(extra_right, "Открытых карточек одновременно",
                                          self.cards_var)
        self._field_widgets.update({
            "typing_delay_ms": typing_entry,
            "scroll_speed": speed_entry,
            "card_view_seconds": view_entry,
            "max_open_cards": cards_entry,
            "pause_between_cycles": pause_entry,
        })

        exclusions = ttk.Frame(content, style="Card.TFrame", padding=16)
        exclusions.pack(fill="x", pady=(0, 12))
        ttk.Label(exclusions, text="Исключения", style="Section.TLabel").pack(
            anchor="w", pady=(0, 4)
        )
        ttk.Label(
            exclusions,
            text="По одному правилу на строку. Совпадение любого правила пропустит товар.",
            style="CardMuted.TLabel",
        ).pack(anchor="w", pady=(0, 12))
        grid = ttk.Frame(exclusions, style="FlatCard.TFrame")
        grid.pack(fill="x")
        grid.columnconfigure((0, 1, 2), weight=1)
        self.brand_text = self._text_field(grid, "Бренды", "Samsung\nApple", 0)
        self.title_text = self._text_field(grid, "Фразы в названиях", "ремонт\nантикварный", 1)
        self.code_text = self._text_field(grid, "Коды Ozon или ссылки", "123456789\nhttps://www.ozon.ru/product/...", 2)
        self._field_widgets["codes"] = self.code_text

        actions = ttk.Frame(content, style="Card.TFrame", padding=(12, 10))
        actions.pack(fill="x", pady=(0, 12))
        self.start_btn = ttk.Button(actions, text="Старт", style="Accent.TButton", command=self.start)
        self.start_btn.pack(side="left")
        self.pause_btn = ttk.Button(actions, text="Пауза", command=self.toggle_pause)
        self.pause_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = ttk.Button(actions, text="Стоп", style="Stop.TButton", command=self.stop)
        self.stop_btn.pack(side="left", padx=(8, 0))

        browsers = ttk.Frame(content, style="Card.TFrame", padding=16)
        browsers.pack(fill="x", pady=(0, 12))
        ttk.Label(browsers, text="Браузеры", style="Section.TLabel").pack(
            anchor="w", pady=(0, 8)
        )
        self.browser_list = tk.Text(
            browsers,
            height=3,
            wrap="word",
            relief="flat",
            bg=COLORS["surface_alt"],
            fg=COLORS["text"],
            font=("Segoe UI", 9),
            padx=10,
            pady=8,
            highlightthickness=1,
            highlightbackground=COLORS["line"],
            highlightcolor=COLORS["blue"],
        )
        self.browser_list.pack(fill="x")
        self.browser_list.configure(state="disabled")

        log_frame = ttk.Frame(content, style="Card.TFrame", padding=16)
        log_frame.pack(fill="both", expand=True)
        log_header = ttk.Frame(log_frame, style="FlatCard.TFrame")
        log_header.pack(fill="x", pady=(0, 8))
        ttk.Label(log_header, text="Журнал", style="Section.TLabel").pack(side="left")
        ttk.Button(log_header, text="Сохранить отчёт", command=self.save_report).pack(side="right")
        self.log = tk.Text(
            log_frame,
            height=8,
            wrap="word",
            relief="flat",
            bg=COLORS["surface_alt"],
            fg=COLORS["text"],
            font=("Consolas", 9),
            padx=10,
            pady=8,
            highlightthickness=1,
            highlightbackground=COLORS["line"],
            highlightcolor=COLORS["blue"],
        )
        self.log.pack(fill="both", expand=True)

        for var in (self.browser_var, self.repeat_var):
            var.trace_add("write", lambda *_: self._update_total())
        self.root.after_idle(canvas.yview_moveto, 0)
        self.root.after_idle(self.root.focus_set)

    def _labeled_entry(
        self,
        parent: ttk.Frame,
        label: str,
        variable: tk.StringVar,
        hint: str = "",
    ) -> ttk.Entry:
        frame = ttk.Frame(parent)
        frame.pack(fill="x", pady=(2, 0))
        ttk.Label(frame, text=label, style="Field.TLabel").pack(anchor="w", pady=(7, 4))
        entry = ttk.Entry(frame, textvariable=variable)
        entry.pack(fill="x")
        error = ttk.Label(frame, text="", style="CardError.TLabel")
        if hint:
            ttk.Label(frame, text=hint, style="CardMuted.TLabel").pack(
                anchor="w", pady=(4, 0)
            )
        self._field_errors[id(entry)] = error
        return entry

    def _number_field(
        self,
        parent: ttk.Frame,
        label: str,
        variable: tk.StringVar,
        column: int,
    ) -> ttk.Spinbox:
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 8, 8 if column == 0 else 0))
        parent.columnconfigure(column, weight=1)
        ttk.Label(frame, text=label, style="Field.TLabel").pack(anchor="w", pady=(0, 4))
        spinbox = ttk.Spinbox(frame, from_=1, to=20, textvariable=variable)
        spinbox.pack(fill="x")
        error = ttk.Label(frame, text="", style="CardError.TLabel")
        self._field_errors[id(spinbox)] = error
        return spinbox

    def _text_field(self, parent, label: str, placeholder: str, column: int) -> tk.Text:
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=column, sticky="nsew", padx=(0, 8 if column < 2 else 0))
        ttk.Label(frame, text=label, style="Field.TLabel").pack(anchor="w")
        example = placeholder.splitlines()[0]
        ttk.Label(
            frame,
            text=f"Пример: {example}",
            style="CardMuted.TLabel",
        ).pack(anchor="w", pady=(3, 0))
        text = tk.Text(
            frame,
            height=4,
            wrap="word",
            relief="flat",
            bg=COLORS["surface_alt"],
            fg=COLORS["text"],
            font=("Segoe UI", 9),
            padx=9,
            pady=8,
            highlightthickness=1,
            highlightbackground=COLORS["line"],
            highlightcolor=COLORS["blue"],
            insertbackground=COLORS["text"],
        )
        text.pack(fill="x", pady=(8, 0))
        error = ttk.Label(frame, text="", style="CardError.TLabel")
        self._field_errors[id(text)] = error
        return text

    def _text_value(self, widget: tk.Text) -> str:
        return widget.get("1.0", "end").strip()

    def _toggle_extra(self, button: tk.Widget) -> None:
        if self.extra_visible.get():
            self.extra_frame.pack_forget()
            self.extra_visible.set(False)
            button.configure(text="Показать настройки")
        else:
            self.extra_frame.pack(fill="x")
            self.extra_visible.set(True)
            button.configure(text="Скрыть настройки")

    def _set_field_error(self, field_name: str, message: str) -> None:
        widget = self._field_widgets.get(field_name)
        if widget is None:
            return
        label = self._field_errors.get(id(widget))
        if label is not None:
            label.configure(text=message)
            if not label.winfo_manager():
                label.pack(anchor="w", pady=(3, 0))
        try:
            widget.configure(foreground=COLORS["red"])
        except tk.TclError:
            pass

    def _clear_field_errors(self) -> None:
        for label in self._field_errors.values():
            label.configure(text="")
            label.pack_forget()
        self.code_text.configure(highlightthickness=0)
        for widget in self._field_widgets.values():
            try:
                widget.configure(foreground=COLORS["text"])
            except tk.TclError:
                pass

    def _set_run_settings_disabled(self, disabled: bool) -> None:
        state = "disabled" if disabled else "normal"
        for widget in self._field_widgets.values():
            try:
                widget.configure(state=state)
            except tk.TclError:
                pass
        for widget in (self.brand_text, self.title_text, self.code_text):
            widget.configure(state=state)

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

    def _validate(self) -> Settings | None:
        self._clear_field_errors()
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
            for name, var in (
                ("browser_count", self.browser_var),
                ("repetitions", self.repeat_var),
                ("typing_delay_ms", self.typing_var),
                ("scroll_seconds", self.scroll_var),
                ("scroll_speed", self.speed_var),
                ("card_view_seconds", self.view_var),
                ("max_open_cards", self.cards_var),
                ("pause_between_cycles", self.pause_var),
            ):
                try:
                    int(var.get())
                except ValueError:
                    self._set_field_error(name, "Введите целое число.")
            return None

        if not self.query_var.get().strip():
            self._set_field_error("query", "Введите поисковую фразу.")
            return None
        if browser_count < 1 or repetitions < 1 or typing_delay < 0 or scroll_seconds < 1:
            if browser_count < 1:
                self._set_field_error("browser_count", "Укажите не менее 1 браузера.")
            if repetitions < 1:
                self._set_field_error("repetitions", "Укажите не менее 1 повторения.")
            if typing_delay < 0:
                self._set_field_error("typing_delay_ms", "Задержка не может быть отрицательной.")
            if scroll_seconds < 1:
                self._set_field_error("scroll_seconds", "Укажите не менее 1 секунды.")
            return None
        if scroll_speed < 1 or card_view < 0 or max_cards < 1 or cycle_pause < 0:
            if scroll_speed < 1:
                self._set_field_error("scroll_speed", "Скорость должна быть больше нуля.")
            if card_view < 0:
                self._set_field_error("card_view_seconds", "Время просмотра не может быть отрицательным.")
            if max_cards < 1:
                self._set_field_error("max_open_cards", "Укажите не менее 1 карточки.")
            if cycle_pause < 0:
                self._set_field_error("pause_between_cycles", "Пауза не может быть отрицательной.")
            return None

        raw_codes = self._text_value(self.code_text)
        exclusions = Exclusions.from_text(
            self._text_value(self.brand_text),
            self._text_value(self.title_text),
            raw_codes,
        )
        code_errors = exclusions.validate_codes(raw_codes)
        if code_errors:
            self.code_text.configure(highlightthickness=1, highlightbackground=COLORS["red"])
            self._set_field_error("codes", "\n".join(code_errors))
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
        try:
            self._app_lock = app_lock()
            self._app_lock.__enter__()
        except (RuntimeError, OSError):
            messagebox.showerror(
                "Программа уже запущена",
                "Ozon Scroller уже работает в другом окне. Закройте второй экземпляр и повторите запуск.",
            )
            return
        self.control.reset()
        self.running = True
        self.completed_cycles = 0
        self.total_cycles = settings.browser_count * settings.repetitions
        self._set_run_settings_disabled(True)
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
                    self._set_run_settings_disabled(False)
                    self.progress.configure(value=100)
                    if self._app_lock is not None:
                        try:
                            self._app_lock.__exit__(None, None, None)
                        finally:
                            self._app_lock = None
            elif event.type == EventType.PROGRESS:
                if event.progress > 0:
                    self.progress.configure(value=max(0, min(100, event.progress * 100)))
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
    root.option_add("*Font", ("Segoe UI", 10))
    ScrollerWindow(root)
    root.mainloop()
