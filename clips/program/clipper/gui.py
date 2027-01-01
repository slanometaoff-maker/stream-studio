"""Окно приложения «Нарезки из стрима»."""
import os
import queue
import subprocess
import shutil
import sys
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import config, history, webcam
from .config import (BG_MODES, CAM_POS, CAP_POS, CATEGORIES, CATEGORY_LABEL, DEVICES, ECO_LEVELS,
                     ICON_FILE, LAYOUTS,
                     SILENCE_MODES, SUB_ANIMS, SUB_POS, SUB_STYLES, TMP_DIR, WHISPER_MODELS,
                     WORDS_CHOICES)
from .ffutil import (CancelToken, Cancelled, apply_priority, find_ffmpeg, fmt_time, probe,
                     set_eco)
from .ffutil import run as run_cmd
from .version import VERSION

BG = "#0f0b1a"
PANEL = "#1b1430"
FIELD = "#2a2147"
BORDER = "#5b3fa0"
FG = "#ececf3"
MUTED = "#9a9ab0"
ACCENT = "#9146ff"
ACCENT_HOVER = "#a970ff"
OK = "#3ecf8e"
WARN = "#ffb454"


def _mix(a, b, k):
    return "#" + "".join("%02x" % round(int(a[i:i + 2], 16) * (1 - k) + int(b[i:i + 2], 16) * k) for i in (1, 3, 5))


# цвета из темы «Стрим Студии»: акцент,фон,текст
_t = (os.environ.get("NAREZKI_THEME") or "").split(",")
if len(_t) == 3:
    ACCENT = _t[0] or ACCENT
    BG, FG = _t[1] or BG, _t[2] or FG
    ACCENT_HOVER = _mix(ACCENT, FG, 0.2)
    PANEL, FIELD = _mix(BG, FG, 0.05), _mix(BG, FG, 0.1)
    BORDER, MUTED = _mix(BG, ACCENT, 0.5), _mix(FG, BG, 0.35)
FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI", 20, "bold")
FONT_H = ("Segoe UI", 12, "bold")


# ------------------------------------------------------------------ вспомогательное

def enable_clipboard(widget):
    """Ctrl+C / Ctrl+V / Ctrl+X / Ctrl+A работают при любой раскладке + меню по правой кнопке."""

    def on_ctrl(event):
        if sys.platform == "win32":
            code = event.keycode
            if code == 86:      # V
                widget.event_generate("<<Paste>>")
                return "break"
            if code == 67:      # C
                widget.event_generate("<<Copy>>")
                return "break"
            if code == 88:      # X
                widget.event_generate("<<Cut>>")
                return "break"
            if code == 65:      # A
                if hasattr(widget, "select_range"):
                    widget.select_range(0, "end")
                    widget.icursor("end")
                else:
                    widget.tag_add("sel", "1.0", "end-1c")
                return "break"
        return None

    widget.bind("<Control-KeyPress>", on_ctrl)

    menu = tk.Menu(widget, tearoff=0)
    menu.add_command(label="Вставить", command=lambda: widget.event_generate("<<Paste>>"))
    menu.add_command(label="Копировать", command=lambda: widget.event_generate("<<Copy>>"))
    menu.add_command(label="Вырезать", command=lambda: widget.event_generate("<<Cut>>"))
    menu.add_separator()
    menu.add_command(label="Выделить всё", command=lambda: (widget.select_range(0, "end"),
                                                             widget.icursor("end")))

    def popup(event):
        widget.focus_set()
        menu.tk_popup(event.x_root, event.y_root)

    widget.bind("<Button-3>", popup)


class ScrollFrame(ttk.Frame):
    """Область с прокруткой колесом мыши и полосой. Содержимое кладём в .inner."""

    def __init__(self, parent, horizontal=False):
        super().__init__(parent)
        self.horizontal = horizontal
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side="right", fill="y")
        self.hbar = None
        if horizontal:
            self.hbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
            self.canvas.configure(xscrollcommand=self.hbar.set)
            self.hbar.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", lambda e: self._fit())

    def _on_inner(self, _e):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._fit()

    def _fit(self):
        w = self.canvas.winfo_width()
        if self.horizontal:
            w = max(w, self.inner.winfo_reqwidth())
        self.canvas.itemconfigure(self._win, width=w)


def install_wheel(root):
    """Колесо мыши прокручивает страницу, даже когда курсор над списком выбора или полем."""

    def handler(event):
        w = event.widget
        if isinstance(w, str):
            try:
                w = root.nametowidget(w)
            except Exception:
                return None
        if isinstance(w, (tk.Text, tk.Listbox, ttk.Treeview)):
            return None
        target = None
        while w is not None:
            if isinstance(w, ScrollFrame):
                target = w
                break
            w = getattr(w, "master", None)
        if target is None:
            return None
        delta = getattr(event, "delta", 0)
        if not delta:
            delta = 120 if getattr(event, "num", 0) == 4 else -120
        steps = int(-delta / 120) or (-1 if delta > 0 else 1)
        if (getattr(event, "state", 0) & 0x1) and target.hbar is not None:
            target.canvas.xview_scroll(steps * 3, "units")
        else:
            target.canvas.yview_scroll(steps * 3, "units")
        return "break"

    root.bind_all("<MouseWheel>", handler)
    root.bind_all("<Button-4>", handler)
    root.bind_all("<Button-5>", handler)
    for cls in ("TCombobox", "TSpinbox", "TScale"):
        root.bind_class(cls, "<MouseWheel>", handler)


def label_of(pairs, key):
    for k, label in pairs:
        if k == key:
            return label
    return pairs[0][1]


def key_of(pairs, label):
    for k, lab in pairs:
        if lab == label:
            return k
    return pairs[0][0]


def open_file(path):
    """Открывает файл в программе по умолчанию (видеоплеер)."""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as e:  # noqa: BLE001
        messagebox.showerror("Не получилось открыть", str(e))


def parse_number(text, default=None):
    try:
        return float(str(text).replace(",", ".").strip())
    except Exception:
        return default


def setup_style(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    root.configure(bg=BG)
    style.configure(".", background=BG, foreground=FG, font=FONT, bordercolor=BORDER,
                    lightcolor=BG, darkcolor=BG, troughcolor=FIELD)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=PANEL)
    style.configure("TLabel", background=BG, foreground=FG)
    style.configure("Card.TLabel", background=PANEL, foreground=FG)
    style.configure("Muted.TLabel", background=PANEL, foreground=MUTED)
    style.configure("Head.TLabel", background=PANEL, foreground=FG, font=FONT_H)
    style.configure("Title.TLabel", background=BG, foreground=FG, font=FONT_TITLE)
    style.configure("Sub.TLabel", background=BG, foreground=MUTED)
    style.configure("Ok.TLabel", background=PANEL, foreground=OK)
    style.configure("Warn.TLabel", background=PANEL, foreground=WARN)
    style.configure("TButton", background=FIELD, foreground=FG, padding=(12, 7), borderwidth=0,
                    focusthickness=0, focuscolor=FIELD)
    style.map("TButton", background=[("active", BORDER), ("disabled", PANEL)],
              foreground=[("disabled", MUTED)])
    style.configure("Accent.TButton", background=ACCENT, foreground="white", padding=(16, 8),
                    font=FONT_BOLD)
    style.map("Accent.TButton", background=[("active", ACCENT_HOVER), ("disabled", BORDER)],
              foreground=[("disabled", MUTED)])
    style.configure("Big.TButton", background=ACCENT, foreground="white", padding=(20, 12),
                    font=("Segoe UI", 12, "bold"))
    style.map("Big.TButton", background=[("active", ACCENT_HOVER), ("disabled", BORDER)],
              foreground=[("disabled", MUTED)])
    style.configure("TCheckbutton", background=PANEL, foreground=FG, focuscolor=PANEL)
    style.map("TCheckbutton", background=[("active", PANEL)],
              indicatorcolor=[("selected", ACCENT), ("!selected", FIELD)],
              foreground=[("disabled", MUTED)])
    style.configure("TRadiobutton", background=PANEL, foreground=FG, focuscolor=PANEL)
    style.map("TRadiobutton", background=[("active", PANEL)],
              indicatorcolor=[("selected", ACCENT), ("!selected", FIELD)])
    style.configure("TEntry", fieldbackground=FIELD, foreground=FG, insertcolor=FG,
                    bordercolor=BORDER, padding=6)
    style.map("TEntry", fieldbackground=[("disabled", PANEL)], foreground=[("disabled", MUTED)])
    style.configure("TSpinbox", fieldbackground=FIELD, foreground=FG, arrowcolor=FG,
                    background=FIELD, insertcolor=FG, bordercolor=BORDER, padding=4)
    style.map("TSpinbox", fieldbackground=[("disabled", PANEL)], foreground=[("disabled", MUTED)])
    style.configure("TCombobox", fieldbackground=FIELD, foreground=FG, arrowcolor=FG,
                    background=FIELD, bordercolor=BORDER, padding=4)
    style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
              foreground=[("readonly", FG)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=FIELD,
                    bordercolor=FIELD, lightcolor=ACCENT, darkcolor=ACCENT)
    style.configure("Horizontal.TScale", background=PANEL, troughcolor=FIELD)
    style.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=FG,
                    rowheight=28, borderwidth=0)
    style.configure("Treeview.Heading", background=PANEL, foreground=FG, relief="flat",
                    font=FONT_BOLD)
    style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])
    style.map("Treeview.Heading", background=[("active", BORDER)])


class Card(ttk.Frame):
    def __init__(self, parent, title):
        super().__init__(parent, style="Card.TFrame", padding=16)
        ttk.Label(self, text=title, style="Head.TLabel").grid(row=0, column=0, sticky="w",
                                                              columnspan=10, pady=(0, 10))


# ------------------------------------------------------------------ главное окно

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Нарезки из стрима")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(940, sw - 40)}x{min(640, sh - 90)}")
        self.minsize(min(860, sw - 40), min(520, sh - 90))
        setup_style(self)
        install_wheel(self)
        try:
            if ICON_FILE.exists():
                self.iconbitmap(default=str(ICON_FILE))   # значок окна и кнопки на панели задач
        except Exception:
            pass

        self.settings = config.load_settings()
        set_eco(self.settings.get("eco", "gentle"))
        self.msgq = queue.Queue()
        self.cancel = None
        self.busy = False
        self.video_path = None
        self.video_title = ""
        self.video_duration = 0.0
        self.video_size = (0, 0)
        self.result_zip = None
        self.find = None

        self._build()
        self._apply_target()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll)
        self.after(4000, self._auto_update)
        self.after(600, self._ask_handle)
        self.after(1400, self._show_whats_new)
        self.after(6000, self._check_updates_auto)
        if self.settings.get("last_url"):
            self.url_var.set(self.settings["last_url"])

    def _ask_handle(self):
        """Первый запуск: узнаём ник канала для подписи внизу видео."""
        if self.settings.get("handle_text"):
            return
        from tkinter import simpledialog
        text = simpledialog.askstring(
            "Как называется твой канал?",
            "Эта подпись будет внизу каждой нарезки.\nНапример: twitch: nickname", parent=self,
            initialvalue="twitch: ")
        text = (text or "").strip()
        if not text or text.lower() == "twitch:":
            text = "twitch: ваш_ник"
        self.settings["handle_text"] = text
        config.save_settings(self.settings)

    def _show_whats_new(self):
        """После обновления (и при первом запуске) показываем, что поменялось."""
        from .version import notes_since
        last = self.settings.get("last_seen_version", "")
        if last == VERSION:
            return
        notes = notes_since(last)
        self.settings["last_seen_version"] = VERSION
        config.save_settings(self.settings)
        if notes:
            WhatsNewDialog(self, notes, first=not last)

    def _check_updates_auto(self):
        from . import updater
        if not self.settings.get("auto_update", True) or not updater.manifest_url(self.settings):
            return
        if time.time() - float(self.settings.get("last_app_update_check") or 0) < 6 * 3600:
            return
        self.settings["last_app_update_check"] = time.time()
        config.save_settings(self.settings)
        threading.Thread(target=self._update_worker, args=(False,), daemon=True).start()

    def check_updates_manual(self):
        self.status.configure(text="Проверяю обновления…")
        threading.Thread(target=self._update_worker, args=(True,), daemon=True).start()

    def _update_worker(self, manual):
        from . import updater
        try:
            m = updater.check_for_update(self.settings)
            self._post("update", m, manual)
        except Exception as e:  # noqa: BLE001
            if manual:
                self._post("update_err", str(e))

    def _auto_update(self):
        try:
            from .updater import maybe_update_downloader
            maybe_update_downloader(self.settings, config.save_settings)
        except Exception:
            pass

    # ---------------------------------------------------------------- интерфейс
    def _build(self):
        self.scroll = ScrollFrame(self)
        self.scroll.pack(fill="both", expand=True)
        outer = ttk.Frame(self.scroll.inner, padding=(22, 18, 22, 18))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)

        head = ttk.Frame(outer)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        head.columnconfigure(0, weight=1)
        ttk.Label(head, text="Нарезки из стрима", style="Title.TLabel").grid(row=0, column=0,
                                                                              sticky="w")
        ttk.Label(head, text="Вставь ссылку на запись стрима, и приложение само нарежет клипы "
                             "в твоём стиле  ·  версия " + VERSION, style="Sub.TLabel").grid(
            row=1, column=0, sticky="w")
        hb = ttk.Frame(head)
        hb.grid(row=0, column=1, rowspan=2, sticky="e")
        if not os.environ.get("NAREZKI_BUNDLED"):
            ttk.Button(hb, text="Обновления", command=self.check_updates_manual).pack(side="left",
                                                                                padx=(0, 8))
        ttk.Button(hb, text="Настройки", command=self._open_settings).pack(side="left")

        # --- 1. Запись стрима
        c1 = Card(outer, "1. Запись стрима")
        c1.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        c1.columnconfigure(0, weight=1)
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(c1, textvariable=self.url_var, font=("Segoe UI", 11))
        self.url_entry.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        enable_clipboard(self.url_entry)
        self.url_entry.bind("<Return>", lambda e: self._on_download())
        self.btn_download = ttk.Button(c1, text="Скачать", style="Accent.TButton",
                                       command=self._on_download)
        self.btn_download.grid(row=1, column=1)
        self.btn_file = ttk.Button(c1, text="Выбрать файл…", command=self._on_pick_file)
        self.btn_file.grid(row=1, column=2, padx=(8, 0))
        ttk.Label(c1, text="Ссылка вида twitch.tv/videos/123456789 (можно вставить через Ctrl+V "
                           "или правой кнопкой мыши)", style="Muted.TLabel").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.dl_bar = ttk.Progressbar(c1, mode="determinate", maximum=100)
        self.dl_bar.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.video_label = ttk.Label(c1, text="Запись ещё не выбрана", style="Muted.TLabel")
        self.video_label.grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))

        lay = ttk.Frame(c1, style="Card.TFrame")
        lay.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.btn_layout = ttk.Button(lay, text="Раскладка: вебка и игра…",
                                     command=self._open_layout)
        self.btn_layout.pack(side="left")
        ttk.Button(lay, text="Расставить на кадре", command=self._open_output).pack(side="left", padx=(8, 0))
        self.layout_label = ttk.Label(lay, text="", style="Muted.TLabel")
        self.layout_label.pack(side="left", padx=12)
        self._refresh_layout_label()

        # --- 2. Что нарезать
        c0 = self._build_target_card(outer)
        c2 = Card(outer, "2. Что нарезать")
        c2.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        c2.columnconfigure(5, weight=1)

        self.len_auto = tk.BooleanVar(value=True)
        self.len_min = tk.StringVar(value="15")
        self.len_max = tk.StringVar(value="60")
        self.cnt_auto = tk.BooleanVar(value=True)
        self.cnt_min = tk.StringVar(value="3")
        self.cnt_max = tk.StringVar(value="8")
        self.len_widgets = self._range_row(c2, 1, "Длина нарезки, секунд", self.len_auto,
                                           self.len_min, self.len_max, 5, 180)
        self.cnt_widgets = self._range_row(c2, 2, "Количество нарезок", self.cnt_auto,
                                           self.cnt_min, self.cnt_max, 1, 50)

        ttk.Label(c2, text="Тип нарезок", style="Card.TLabel", font=FONT_BOLD).grid(
            row=3, column=0, sticky="nw", pady=(14, 0))
        types = ttk.Frame(c2, style="Card.TFrame")
        types.grid(row=3, column=1, columnspan=5, sticky="w", pady=(12, 0))
        self.any_cat = tk.BooleanVar(value=True)
        ttk.Checkbutton(types, text="Любые", variable=self.any_cat,
                        command=self._on_any_cat).grid(row=0, column=0, sticky="w", padx=(0, 18))
        self.cat_vars = {}
        self.cat_checks = []
        for i, (key, label, _) in enumerate(CATEGORIES):
            var = tk.BooleanVar(value=False)
            self.cat_vars[key] = var
            cb = ttk.Checkbutton(types, text=label, variable=var)
            cb.grid(row=1 + i // 3, column=i % 3, sticky="w", padx=(0, 22), pady=2)
            self.cat_checks.append(cb)
        self._on_any_cat()

        self.cap_on = tk.BooleanVar(value=False)
        self.cap_text = tk.StringVar()
        cap = ttk.Frame(c2, style="Card.TFrame")
        cap.grid(row=4, column=0, columnspan=6, sticky="ew", pady=(14, 0))
        cap.columnconfigure(1, weight=1)
        ttk.Checkbutton(cap, text="Надпись сверху", variable=self.cap_on,
                        command=self._on_cap).grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.cap_entry = ttk.Entry(cap, textvariable=self.cap_text, state="disabled")
        self.cap_entry.grid(row=0, column=1, sticky="ew")
        enable_clipboard(self.cap_entry)
        ttk.Label(cap, text="пусто = надпись по типу нарезки («Эпичный фейл», «Смешной момент»…)",
                  style="Muted.TLabel").grid(row=1, column=1, sticky="w", pady=(4, 0))

        extra = ttk.Frame(c2, style="Card.TFrame")
        extra.grid(row=5, column=0, columnspan=6, sticky="ew", pady=(14, 0))
        self.sub_style_var = tk.StringVar(value=label_of(SUB_STYLES, self.settings.get("sub_style")))
        self.sub_anim_var = tk.StringVar(value=label_of(SUB_ANIMS, self.settings.get("sub_anim")))
        self.silence_var = tk.StringVar(value=label_of(SILENCE_MODES, self.settings.get("silence")))
        ttk.Label(extra, text="Стиль субтитров", style="Card.TLabel", font=FONT_BOLD).grid(
            row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Combobox(extra, textvariable=self.sub_style_var, state="readonly", width=24,
                     values=[l for _, l in SUB_STYLES]).grid(row=0, column=1, padx=(0, 16))
        ttk.Label(extra, text="Анимация", style="Card.TLabel", font=FONT_BOLD).grid(
            row=0, column=2, sticky="w", padx=(0, 8))
        ttk.Combobox(extra, textvariable=self.sub_anim_var, state="readonly", width=18,
                     values=[l for _, l in SUB_ANIMS]).grid(row=0, column=3, padx=(0, 16))
        self.words_var = tk.StringVar(value=label_of(WORDS_CHOICES, str(self.settings.get("sub_words", 0))))
        ttk.Label(extra, text="Слов в субтитре", style="Card.TLabel", font=FONT_BOLD).grid(
            row=0, column=4, sticky="w", padx=(0, 8))
        ttk.Combobox(extra, textvariable=self.words_var, state="readonly", width=14,
                     values=[l for _, l in WORDS_CHOICES]).grid(row=0, column=5)
        ttk.Label(extra, text="Тишина в нарезках", style="Card.TLabel", font=FONT_BOLD).grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=(10, 0))
        ttk.Combobox(extra, textvariable=self.silence_var, state="readonly", width=24,
                     values=[l for _, l in SILENCE_MODES]).grid(row=1, column=1, pady=(10, 0),
                                                                padx=(0, 16))
        self.no_repeat = tk.BooleanVar(value=bool(self.settings.get("no_repeat", True)))
        ttk.Checkbutton(extra, text="Не повторять прошлые нарезки этого стрима",
                        variable=self.no_repeat).grid(row=1, column=2, columnspan=2, sticky="w",
                                                      pady=(10, 0))
        ttk.Button(extra, text="Забыть прошлые", command=self._reset_history).grid(
            row=1, column=4, pady=(10, 0), padx=(10, 0))

        self.tiktok_widgets = [w for r in range(1, 6) for w in c2.grid_slaves(row=r)]
        self._build_youtube_frame(c2)

        # --- 3. Запуск
        c3 = Card(outer, "3. Нарезка")
        c3.grid(row=4, column=0, sticky="nsew", pady=(0, 10))
        c3.columnconfigure(0, weight=1)
        c3.rowconfigure(3, weight=1)
        row = ttk.Frame(c3, style="Card.TFrame")
        row.grid(row=1, column=0, sticky="ew")
        self.btn_run = ttk.Button(row, text="Нарезать", style="Big.TButton", command=self._on_run,
                                  state="disabled")
        self.btn_run.pack(side="left")
        self.btn_cancel = ttk.Button(row, text="Остановить", command=self._on_cancel, state="disabled")
        self.btn_cancel.pack(side="left", padx=10)
        self.btn_pause = ttk.Button(row, text="Пауза / Продолжить", command=self._on_pause)
        self.btn_pause.pack(side="left", padx=(0, 10))
        self.btn_editor = ttk.Button(row, text="Открыть редактор нарезок", command=self._open_editor,
                                     state="disabled")
        self.btn_editor.pack(side="left")
        self.run_bar = ttk.Progressbar(c3, mode="determinate", maximum=100)
        self.run_bar.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self.log = tk.Text(c3, height=7, bg=FIELD, fg=FG, relief="flat", wrap="word",
                           font=("Consolas", 9), padx=8, pady=6, state="disabled",
                           insertbackground=FG, highlightthickness=0)
        self.log.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        self.status = ttk.Label(c3, text="", style="Muted.TLabel")
        self.status.grid(row=4, column=0, sticky="w", pady=(6, 0))

        # --- 4. Результат
        c4 = Card(outer, "4. Результат")
        c4.grid(row=5, column=0, sticky="ew")
        self.work_cards = [c0, c2, c3, c4]
        c4.columnconfigure(0, weight=1)
        self.result_label = ttk.Label(c4, text="Здесь появится zip-файл с готовыми нарезками",
                                      style="Muted.TLabel")
        self.result_label.grid(row=1, column=0, sticky="w")
        self.btn_save = ttk.Button(c4, text="Загрузить", style="Accent.TButton",
                                   command=self._on_save_zip, state="disabled")
        self.btn_save.grid(row=1, column=1, sticky="e")
        self._build_hero(outer)
        for card in self.work_cards:
            card.grid_remove()

    def _build_hero(self, outer):
        """Стартовый экран: пока записи нет, показываем только то, что нужно сделать."""
        hero = ttk.Frame(outer, style="Card.TFrame", padding=(28, 24))
        hero.grid(row=2, column=0, rowspan=4, sticky="nsew", pady=(0, 10))
        hero.columnconfigure(1, weight=1)
        self._hero_img = None
        try:
            if ICON_FILE.exists():
                img = Image.open(ICON_FILE).convert("RGBA").resize((96, 96), Image.LANCZOS)
                self._hero_img = ImageTk.PhotoImage(img)
        except Exception:
            self._hero_img = None
        if self._hero_img is not None:
            tk.Label(hero, image=self._hero_img, bg=PANEL).grid(row=0, column=0, rowspan=2,
                                                                padx=(0, 22), sticky="n")
        ttk.Label(hero, text="Готов нарезать твой стрим", style="Head.TLabel",
                  font=("Segoe UI", 16, "bold")).grid(row=0, column=1, sticky="w")
        ttk.Label(hero, text="Приложение само найдёт лучшие моменты, оформит их в твоём стиле и "
                             "соберёт всё в один архив.", style="Muted.TLabel",
                  wraplength=620).grid(row=1, column=1, sticky="w", pady=(2, 14))
        steps = (("1", "Вставь ссылку на запись стрима и нажми «Скачать»"),
                 ("2", "Один раз покажи, где у тебя вебка и игра (кнопка «Раскладка»)"),
                 ("3", "Выбери, что нарезать, нажми «Нарезать» и поправь всё в редакторе"))
        for i, (n, text) in enumerate(steps):
            row = ttk.Frame(hero, style="Card.TFrame")
            row.grid(row=2 + i, column=0, columnspan=2, sticky="w", pady=4)
            tk.Label(row, text=n, bg=ACCENT, fg="white", width=3, font=("Segoe UI", 11, "bold")).pack(
                side="left", padx=(0, 12))
            ttk.Label(row, text=text, style="Card.TLabel", font=("Segoe UI", 11)).pack(side="left")
        self.hero = hero

    def _show_work(self):
        """Запись выбрана: прячем стартовый экран и показываем рабочие карточки."""
        if getattr(self, "hero", None) is not None:
            self.hero.grid_remove()
        for card in self.work_cards:
            card.grid()
        try:
            sh = self.winfo_screenheight()
            if self.winfo_height() < min(860, sh - 90):
                if not os.environ.get("NAREZKI_VIEW"):
                    self.geometry(f"{min(940, self.winfo_screenwidth() - 40)}x{min(920, sh - 90)}")
        except Exception:
            pass

    def _range_row(self, parent, row, title, auto_var, min_var, max_var, lo, hi):
        ttk.Label(parent, text=title, style="Card.TLabel", font=FONT_BOLD).grid(
            row=row, column=0, sticky="w", pady=6, padx=(0, 16))
        cb = ttk.Checkbutton(parent, text="Без разницы", variable=auto_var)
        cb.grid(row=row, column=1, sticky="w", padx=(0, 18))
        l1 = ttk.Label(parent, text="Минимум", style="Card.TLabel")
        l1.grid(row=row, column=2, sticky="e", padx=(0, 6))
        s1 = ttk.Spinbox(parent, from_=lo, to=hi, textvariable=min_var, width=6)
        s1.grid(row=row, column=3, sticky="w", padx=(0, 18))
        l2 = ttk.Label(parent, text="Максимум", style="Card.TLabel")
        l2.grid(row=row, column=4, sticky="e", padx=(0, 6))
        s2 = ttk.Spinbox(parent, from_=lo, to=hi, textvariable=max_var, width=6)
        s2.grid(row=row, column=5, sticky="w")
        for s in (s1, s2):
            enable_clipboard(s)

        def sync(*_):
            state = "disabled" if auto_var.get() else "normal"
            s1.configure(state=state)
            s2.configure(state=state)

        cb.configure(command=sync)
        sync()
        return (s1, s2)

    def _on_any_cat(self):
        any_on = self.any_cat.get()
        for var in self.cat_vars.values():
            if any_on:
                var.set(False)
        for cb in self.cat_checks:
            cb.configure(state="disabled" if any_on else "normal")

    def _on_cap(self):
        self.cap_entry.configure(state="normal" if self.cap_on.get() else "disabled")

    def _refresh_layout_label(self):
        if self.settings.get("layout"):
            self.layout_label.configure(text="✔ раскладка настроена", style="Ok.TLabel")
        else:
            self.layout_label.configure(text="⚠ сначала настрой, где у тебя вебка и игра",
                                        style="Warn.TLabel")

    # ---------------------------------------------------------------- события потока
    def _post(self, *msg):
        self.msgq.put(msg)

    def _poll(self):
        try:
            while True:
                msg = self.msgq.get_nowait()
                self._handle(msg)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _handle(self, msg):
        kind = msg[0]
        if kind == "log":
            self._log(msg[1])
        elif kind == "dl_prog":
            frac, text = msg[1], msg[2]
            self.video_label.configure(text=text, style="Muted.TLabel")
            if frac is None:
                self.dl_bar.configure(mode="indeterminate")
                self.dl_bar.start(15)
            else:
                self.dl_bar.stop()
                self.dl_bar.configure(mode="determinate", value=frac * 100)
        elif kind == "prog":
            self.run_bar.configure(value=msg[1] * 100)
            self.status.configure(text=msg[2])
        elif kind == "dl_done":
            self.dl_bar.stop()
            self.dl_bar.configure(mode="determinate", value=100)
            self._set_busy(False)
            self._set_video(msg[1], msg[2])
        elif kind == "update":
            manifest, manual = msg[1], msg[2]
            if manual:
                self.status.configure(text="")
            if manifest:
                UpdateDialog(self, manifest)
            elif manual:
                messagebox.showinfo("Обновления", f"У тебя последняя версия ({VERSION}).", parent=self)
        elif kind == "update_err":
            self.status.configure(text="")
            messagebox.showinfo("Обновления", msg[1], parent=self)
        elif kind == "games":
            self._after_games(msg[1])
        elif kind == "found":
            self.find = msg[1]
            self.run_bar.configure(value=100)
            self.status.configure(text="Моменты найдены")
            self.result_label.configure(
                text=f"Найдено моментов: {len(self.find.plans)}. Проверь их в редакторе.",
                style="Ok.TLabel")
            self._set_busy(False)
            self._log("Моменты найдены. Открываю редактор.")
            from .editor import EditorWindow
            EditorWindow(self, self.find)
        elif kind == "done":
            res = msg[1]
            self.result_zip = res["zip"]
            self.run_bar.configure(value=100)
            self.status.configure(text="Готово!")
            self.result_label.configure(
                text=f"{res['zip'].name}   ·   нарезок: {res['count']}", style="Ok.TLabel")
            self.btn_save.configure(state="normal")
            self._set_busy(False)
            self._log("Готово: " + ", ".join(res["names"]))
        elif kind == "error":
            self.dl_bar.stop()
            self.dl_bar.configure(mode="determinate", value=0)
            self.status.configure(text="Ошибка")
            self._set_busy(False)
            self._log("ОШИБКА: " + msg[1])
            if self.find is None:
                self._lock_target(False)
            messagebox.showerror("Не получилось", msg[1], parent=self)
        elif kind == "cancelled":
            self.dl_bar.stop()
            self.dl_bar.configure(mode="determinate", value=0)
            self.status.configure(text="Остановлено")
            self._set_busy(False)
            if self.find is None:
                self._lock_target(False)
            self._log("Остановлено.")

    def _log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_busy(self, busy):
        self.busy = busy
        idle = "disabled" if busy else "normal"
        self.btn_download.configure(state=idle)
        self.btn_file.configure(state=idle)
        self.btn_layout.configure(state=idle)
        self.btn_run.configure(state="disabled" if busy or not self.video_path else "normal")
        self.btn_cancel.configure(state="normal" if busy else "disabled")
        self.btn_editor.configure(state="disabled" if busy or not self.find else "normal")

    def _start_thread(self, target):
        self.cancel = CancelToken()
        from .ffutil import PAUSE
        PAUSE.clear()
        token = self.cancel
        set_eco(self.settings.get("eco", "gentle"))
        apply_priority()
        self._set_busy(True)

        def runner():
            try:
                target(token)
            except Cancelled:
                self._post("cancelled")
            except Exception as e:  # noqa: BLE001
                if token.cancelled:
                    self._post("cancelled")
                else:
                    try:
                        config.ERROR_LOG.write_text(traceback.format_exc(), encoding="utf-8")
                    except Exception:
                        pass
                    self._post("error", str(e) or e.__class__.__name__)

        threading.Thread(target=runner, daemon=True).start()

    # ---------------------------------------------------------------- видео
    def _set_video(self, path, title):
        try:
            info = probe(find_ffmpeg(), path)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Не получилось", str(e), parent=self)
            return
        self.video_path = Path(path)
        self.video_title = title
        self.find = None
        self._lock_target(False)
        self.video_duration = info.duration
        self.video_size = (info.width, info.height)
        self.video_label.configure(
            text=f"✔ Запись готова: {title}  ·  {fmt_time(info.duration)}  ·  "
                 f"{info.width}x{info.height}", style="Ok.TLabel")
        self.btn_run.configure(state="normal")
        self._show_work()
        self._log(f"Запись выбрана: {title} ({fmt_time(info.duration)})")

    def _on_pick_file(self):
        path = filedialog.askopenfilename(
            parent=self, title="Выбери файл с записью стрима",
            filetypes=[("Видео", "*.mp4 *.mkv *.mov *.ts *.flv *.webm *.avi"), ("Все файлы", "*.*")])
        if path:
            self._set_video(path, Path(path).stem)

    def _on_download(self):
        url = self.url_var.get().strip().strip('"')
        if not url:
            messagebox.showinfo("Ссылка", "Вставь ссылку на запись стрима.", parent=self)
            return
        if os.path.isfile(url):
            self._set_video(url, Path(url).stem)
            return
        if not url.lower().startswith("http"):
            messagebox.showinfo("Ссылка", "Это не похоже на ссылку. Нужна ссылка вида\n"
                                          "https://www.twitch.tv/videos/123456789", parent=self)
            return
        self.settings["last_url"] = url
        config.save_settings(self.settings)
        self.video_path = None
        self.btn_run.configure(state="disabled")
        self.video_label.configure(text="Подключаюсь к Твичу…", style="Muted.TLabel")
        self.dl_bar.configure(mode="determinate", value=0)
        height = int(self.settings.get("download_height", 1080))

        def work(token):
            from .download import download_vod
            path, title = download_vod(url, height,
                                       lambda f, t: self._post("dl_prog", f, t), token)
            self._post("dl_done", path, title)

        self._start_thread(work)

    # ---------------------------------------------------------------- нарезка
    def _gather(self):
        from .pipeline import Options
        opts = Options()
        opts.length_auto = self.len_auto.get()
        opts.count_auto = self.cnt_auto.get()
        if not opts.length_auto:
            lo, hi = parse_number(self.len_min.get()), parse_number(self.len_max.get())
            if lo is None or hi is None or lo < 5 or hi < 5:
                raise ValueError("Длина нарезки: впиши минимум и максимум в секундах (не меньше 5).")
            if lo > hi:
                raise ValueError("Длина нарезки: минимум не может быть больше максимума.")
            opts.length_min, opts.length_max = lo, hi
        if not opts.count_auto:
            lo, hi = parse_number(self.cnt_min.get()), parse_number(self.cnt_max.get())
            if lo is None or hi is None or lo < 1 or hi < 1:
                raise ValueError("Количество нарезок: впиши минимум и максимум (не меньше 1).")
            if lo > hi:
                raise ValueError("Количество нарезок: минимум не может быть больше максимума.")
            opts.count_min, opts.count_max = int(lo), int(hi)
        if self.any_cat.get():
            opts.categories = ()
        else:
            chosen = tuple(k for k, v in self.cat_vars.items() if v.get())
            if not chosen:
                raise ValueError("Выбери хотя бы один тип нарезок или оставь «Любые».")
            opts.categories = chosen
        opts.caption_on = self.cap_on.get()
        opts.caption_text = self.cap_text.get() or ""
        opts.silence = key_of(SILENCE_MODES, self.silence_var.get())
        opts.sub_style = key_of(SUB_STYLES, self.sub_style_var.get())
        opts.sub_anim = key_of(SUB_ANIMS, self.sub_anim_var.get())
        opts.no_repeat = self.no_repeat.get()
        opts.sub_words = int(key_of(WORDS_CHOICES, self.words_var.get()))
        self.settings["sub_words"] = opts.sub_words
        self.settings["silence"], self.settings["sub_style"] = opts.silence, opts.sub_style
        self.settings["sub_anim"], self.settings["no_repeat"] = opts.sub_anim, opts.no_repeat
        config.save_settings(self.settings)
        return opts

    def _on_run(self):
        if not self.video_path:
            messagebox.showinfo("Запись", "Сначала скачай запись стрима или выбери файл.", parent=self)
            return
        if self.target_var.get() == "youtube":
            self._run_youtube()
            return
        if not self.settings.get("layout"):
            messagebox.showinfo("Раскладка", "Сначала нужно один раз показать, где у тебя на стриме "
                                             "вебка и игра. Сейчас откроется окно настройки.",
                                parent=self)
            self._open_layout()
            return
        try:
            opts = self._gather()
        except ValueError as e:
            messagebox.showinfo("Проверь настройки", str(e), parent=self)
            return
        self._lock_target(True)
        self.result_zip = None
        self.find = None
        self.btn_save.configure(state="disabled")
        self.result_label.configure(text="Ищу моменты… потом откроется редактор", style="Muted.TLabel")
        self.run_bar.configure(value=0)
        video, title = self.video_path, self.video_title
        settings = dict(self.settings)

        def work(token):
            from .pipeline import find_moments
            res = find_moments(video, title, opts, settings,
                               lambda t: self._post("log", t),
                               lambda f, t: self._post("prog", f, t), token)
            self._post("found", res)

        self._start_thread(work)

    def _open_editor(self):
        if self.find:
            from .editor import EditorWindow
            EditorWindow(self, self.find)

    def start_render(self, find):
        """Из редактора: собираем все включённые нарезки в zip."""
        self.result_zip = None
        self.btn_save.configure(state="disabled")
        self.result_label.configure(text="Собираю нарезки… результат появится здесь", style="Muted.TLabel")
        self.run_bar.configure(value=0)
        settings = dict(self.settings)

        def work(token):
            from .pipeline import render_plans
            res = render_plans(find, settings, lambda t: self._post("log", t),
                               lambda f, t: self._post("prog", f, t), token)
            self._post("done", res)

        self._start_thread(work)

    def _reset_history(self):
        if not self.video_path:
            messagebox.showinfo("Запись", "Сначала выбери запись стрима.", parent=self)
            return
        history.clear(history.video_key(self.video_path, self.video_duration))
        messagebox.showinfo("Готово", "Прошлые нарезки этого стрима забыты: теперь моменты могут "
                                      "повториться.", parent=self)

    # ---------------------------------------------------------------- куда нарезаем: TikTok или YouTube
    def _build_target_card(self, outer):
        c0 = Card(outer, "Для чего нарезаем")
        c0.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        c0.columnconfigure(0, weight=1)
        self.target_var = tk.StringVar(value=self.settings.get("target", "tiktok"))
        row = ttk.Frame(c0, style="Card.TFrame")
        row.grid(row=1, column=0, sticky="w")
        rb1 = ttk.Radiobutton(row, text="TikTok и Shorts  (вертикально, 1080×1920)",
                              variable=self.target_var, value="tiktok", command=self._apply_target)
        rb2 = ttk.Radiobutton(row, text="YouTube  (Full HD 1920×1080, по одной нарезке на игру)",
                              variable=self.target_var, value="youtube", command=self._apply_target)
        rb1.pack(side="left", padx=(0, 24))
        rb2.pack(side="left")
        self.target_radios = [rb1, rb2]
        self.lock_label = ttk.Label(c0, text="", style="Warn.TLabel")
        self.lock_label.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.btn_reset = ttk.Button(c0, text="Сбросить и выбрать заново", command=self._reset_session)
        self.btn_reset.grid(row=1, column=1, sticky="e")
        self.btn_reset.grid_remove()
        self.target_locked = False
        return c0

    def _build_youtube_frame(self, c2):
        fr = ttk.Frame(c2, style="Card.TFrame")
        fr.grid(row=6, column=0, columnspan=6, sticky="ew", pady=(10, 0))
        fr.columnconfigure(1, weight=1)
        ttk.Label(fr, text="Приложение само найдёт, где стример начал и закончил каждую игру. "
                           "Сколько игр найдётся, столько нарезок можно сделать. Длину и количество "
                           "задавать не нужно. Субтитры для длинных видео по умолчанию выключены "
                           "(распознавание часа речи занимает много времени), включить можно в редакторе.",
                  style="Muted.TLabel", wraplength=780).grid(row=0, column=0, columnspan=4, sticky="w",
                                                             pady=(0, 10))
        self.intro_var = tk.StringVar(value=self.settings.get("intro_path", ""))
        self.outro_var = tk.StringVar(value=self.settings.get("outro_path", ""))
        self.no_intro = tk.BooleanVar(value=bool(self.settings.get("no_intro", False)))
        self.no_outro = tk.BooleanVar(value=bool(self.settings.get("no_outro", False)))
        self._yt_rows = []
        for r, (title, var, skip, kind) in enumerate((
                ("Вступление (видео)", self.intro_var, self.no_intro, "intro"),
                ("Концовка (видео)", self.outro_var, self.no_outro, "outro")), start=1):
            ttk.Label(fr, text=title, style="Card.TLabel", font=FONT_BOLD).grid(
                row=r, column=0, sticky="w", padx=(0, 10), pady=4)
            ent = ttk.Entry(fr, textvariable=var)
            ent.grid(row=r, column=1, sticky="ew", padx=(0, 8))
            enable_clipboard(ent)
            btn = ttk.Button(fr, text="Выбрать…", command=lambda v=var: self._pick_extra(v))
            btn.grid(row=r, column=2, padx=(0, 10))
            chk = ttk.Checkbutton(fr, text="Без " + ("вступления" if kind == "intro" else "концовки"),
                                  variable=skip, command=self._sync_extra)
            chk.grid(row=r, column=3, sticky="w")
            self._yt_rows.append((ent, btn, skip))
        self.yt_frame = fr
        self._sync_extra()

    def _pick_extra(self, var):
        p = filedialog.askopenfilename(parent=self, title="Видео",
                                       filetypes=[("Видео", "*.mp4 *.mov *.mkv *.webm *.avi"),
                                                  ("Все файлы", "*.*")])
        if p:
            var.set(p)

    def _sync_extra(self):
        for ent, btn, skip in self._yt_rows:
            state = "disabled" if skip.get() else "normal"
            ent.configure(state=state)
            btn.configure(state=state)

    def _apply_target(self):
        yt = self.target_var.get() == "youtube"
        for w in self.tiktok_widgets:
            if yt:
                w.grid_remove()
            else:
                w.grid()
        if yt:
            self.yt_frame.grid()
        else:
            self.yt_frame.grid_remove()
        self.settings["target"] = self.target_var.get()
        config.save_settings(self.settings)

    def _lock_target(self, flag):
        self.target_locked = flag
        for rb in self.target_radios:
            rb.configure(state="disabled" if flag else "normal")
        self.lock_label.configure(text=("Режим можно сменить, когда нарезки будут собраны и сохранены "
                                        "(кнопка «Загрузить»)." if flag else ""))
        if flag:
            self.btn_reset.grid()
        else:
            self.btn_reset.grid_remove()

    def _reset_session(self):
        if self.busy:
            messagebox.showinfo("Подожди", "Сейчас идёт работа. Дождись конца или нажми «Отмена».",
                                parent=self)
            return
        if not messagebox.askyesno("Начать заново", "Несохранённые нарезки пропадут. Продолжить?",
                                   parent=self):
            return
        self.find = None
        self.result_zip = None
        self.btn_save.configure(state="disabled")
        self.btn_editor.configure(state="disabled")
        self.result_label.configure(text="Здесь появится zip-файл с готовыми нарезками",
                                    style="Muted.TLabel")
        self._lock_target(False)

    def _run_youtube(self):
        s = self.settings
        s["intro_path"], s["outro_path"] = self.intro_var.get().strip(), self.outro_var.get().strip()
        s["no_intro"], s["no_outro"] = bool(self.no_intro.get()), bool(self.no_outro.get())
        config.save_settings(s)
        for kind, label in (("intro", "вступления"), ("outro", "концовки")):
            if s[f"no_{kind}"]:
                continue
            p = s[f"{kind}_path"]
            if not p:
                messagebox.showinfo("YouTube", f"Выбери видео {label} или поставь галочку «Без {label}».",
                                    parent=self)
                return
            if not os.path.isfile(p):
                messagebox.showinfo("YouTube", f"Не нашёл файл {label}:\n{p}", parent=self)
                return
        if not messagebox.askyesno(
                "Нарезки для YouTube",
                "Ты действительно хочешь сделать нарезки для YouTube?\n\n"
                "Приложение найдёт игры на стриме. Сколько игр найдётся, столько нарезок можно сделать, "
                "ты выберешь сколько именно.\n\n"
                "Каждая нарезка это целая игра (может быть час и больше), поэтому сборка займёт много "
                "времени.", parent=self):
            return
        self._lock_target(True)
        self.result_zip = None
        self.find = None
        self.btn_save.configure(state="disabled")
        self.result_label.configure(text="Ищу игры на стриме…", style="Muted.TLabel")
        self.run_bar.configure(value=0)
        video, title = self.video_path, self.video_title
        settings = dict(self.settings)

        def work(token):
            from .pipeline import find_games
            scan = find_games(video, title, settings, lambda t: self._post("log", t),
                              lambda f, t: self._post("prog", f, t), token)
            self._post("games", scan)

        self._start_thread(work)

    def _after_games(self, scan):
        self._set_busy(False)
        self.run_bar.configure(value=100)
        if not scan.games:
            messagebox.showinfo(
                "Игры не найдены",
                "Не нашёл на этом стриме игр. Если запись скачана не по ссылке с Твича, попробуй скачать "
                "её по ссылке: тогда границы игр берутся из отметок Твича и находятся точно.", parent=self)
            self._lock_target(False)
            return
        dlg = GamesDialog(self, scan)
        self.wait_window(dlg)
        if not dlg.selected:
            self._lock_target(False)
            self.status.configure(text="")
            return
        from .pipeline import build_game_plans
        self.find = build_game_plans(scan, dlg.selected)
        self.result_label.configure(
            text=f"Выбрано игр: {len(self.find.plans)}. Проверь границы в редакторе.", style="Ok.TLabel")
        self._set_busy(False)
        self._open_editor()

    def _on_pause(self):
        from .ffutil import PAUSE
        if str(self.btn_cancel.cget("state")) == "disabled":
            return
        if PAUSE.is_set():
            PAUSE.clear()
            self.status.configure(text="Продолжаю…")
        else:
            PAUSE.set()
            self.status.configure(text="Пауза: текущий шаг доделается и нарезка подождёт")

    def _on_cancel(self):
        from .ffutil import PAUSE
        PAUSE.clear()
        if self.cancel:
            self.cancel.cancel()
            self.status.configure(text="Останавливаю…")

    def _on_save_zip(self):
        if not self.result_zip or not Path(self.result_zip).exists():
            messagebox.showinfo("Файл", "Готового файла не нашёл. Нарежь ещё раз.", parent=self)
            return
        dest = filedialog.asksaveasfilename(
            parent=self, title="Куда сохранить нарезки", initialdir=str(config.downloads_dir()),
            initialfile=Path(self.result_zip).name, defaultextension=".zip",
            filetypes=[("ZIP-архив", "*.zip")])
        if not dest:
            return
        try:
            shutil.copyfile(self.result_zip, dest)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Не получилось сохранить", str(e), parent=self)
            return
        messagebox.showinfo("Готово", f"Нарезки сохранены:\n{dest}", parent=self)
        self.find = None
        self.btn_editor.configure(state="disabled")
        self._lock_target(False)

    # ---------------------------------------------------------------- окна
    def _open_output(self):
        layout = self.settings.get("layout") or {}
        if not (layout.get("cam") and layout.get("game")):
            messagebox.showinfo("Расстановка", "Сначала нажми «Раскладка: вебка и игра» и обведи вебку и игру на стриме.", parent=self)
            return
        from .outlayout import OutputDialog
        OutputDialog(self)

    def _open_layout(self):
        if not self.video_path:
            messagebox.showinfo("Запись", "Сначала скачай запись стрима (или выбери файл): "
                                          "раскладка настраивается по кадру из записи.", parent=self)
            return
        LayoutDialog(self)

    def _open_settings(self):
        SettingsDialog(self)

    def _on_close(self):
        if self.cancel:
            self.cancel.cancel()
        self.destroy()


# ------------------------------------------------------------------ настройка ИИ

class AIDialog(tk.Toplevel):
    """Профили ИИ: Claude, GPT, Gemini, DeepSeek и свои серверы. Ключей и серверов может быть много."""

    def __init__(self, app):
        super().__init__(app)
        import copy
        from . import ai
        self.app, self.ai = app, ai
        self.title("ИИ для умного отбора")
        self.configure(bg=BG)
        self.transient(app)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(900, sw - 60)}x{min(640, sh - 100)}")
        self.profiles = copy.deepcopy(ai.ensure_profiles(app.settings))
        self.active = app.settings.get("ai_active") or ""
        self.idx = None
        self.q = queue.Queue()
        sf = ScrollFrame(self)
        sf.pack(fill="both", expand=True)
        body = ttk.Frame(sf.inner, padding=18)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 16))
        ttk.Label(left, text="Профили", font=FONT_H).pack(anchor="w")
        self.listbox = tk.Listbox(left, width=30, height=9, bg=FIELD, fg=FG, relief="flat",
                                  highlightthickness=0, selectbackground=ACCENT, exportselection=False)
        self.listbox.pack(pady=(6, 6))
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._select())
        add = ttk.Frame(left)
        add.pack(fill="x")
        self.v_new = tk.StringVar(value=ai.PRESETS[0]["name"])
        ttk.Combobox(add, textvariable=self.v_new, state="readonly", width=22,
                     values=[p["name"] for p in ai.PRESETS]).pack(anchor="w")
        ttk.Button(add, text="+ Добавить профиль", command=self._add).pack(anchor="w", pady=(6, 0))
        ttk.Button(left, text="Сделать основным", command=self._make_active).pack(anchor="w", pady=(10, 0))
        ttk.Button(left, text="Удалить", command=self._delete).pack(anchor="w", pady=(6, 0))

        form = ttk.Frame(body)
        form.grid(row=0, column=1, sticky="nsew")
        form.columnconfigure(1, weight=1)
        self.v_name, self.v_preset, self.v_kind = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.v_base, self.v_key, self.v_model = tk.StringVar(), tk.StringVar(), tk.StringVar()
        rows = [("Название", self.v_name)]
        ttk.Label(form, text="Название").grid(row=0, column=0, sticky="w", pady=5)
        e = ttk.Entry(form, textvariable=self.v_name)
        e.grid(row=0, column=1, sticky="ew")
        enable_clipboard(e)
        ttk.Label(form, text="Сервис").grid(row=1, column=0, sticky="w", pady=5)
        self.cb_preset = ttk.Combobox(form, textvariable=self.v_preset, state="readonly",
                                      values=[p["name"] for p in ai.PRESETS])
        self.cb_preset.grid(row=1, column=1, sticky="ew")
        self.cb_preset.bind("<<ComboboxSelected>>", lambda e: self._preset_changed())
        ttk.Label(form, text="Формат запросов").grid(row=2, column=0, sticky="w", pady=5)
        self.cb_kind = ttk.Combobox(form, textvariable=self.v_kind, state="readonly",
                                    values=[l for _, l in ai.KINDS])
        self.cb_kind.grid(row=2, column=1, sticky="ew")
        ttk.Label(form, text="Адрес сервера").grid(row=3, column=0, sticky="w", pady=5)
        e = ttk.Entry(form, textvariable=self.v_base)
        e.grid(row=3, column=1, sticky="ew")
        enable_clipboard(e)
        ttk.Label(form, text="Ключ API").grid(row=4, column=0, sticky="w", pady=5)
        e = ttk.Entry(form, textvariable=self.v_key, show="•")
        e.grid(row=4, column=1, sticky="ew")
        enable_clipboard(e)
        ttk.Label(form, text="Модель").grid(row=5, column=0, sticky="w", pady=5)
        self.cb_model = ttk.Combobox(form, textvariable=self.v_model)
        self.cb_model.grid(row=5, column=1, sticky="ew")
        enable_clipboard(self.cb_model)
        btns = ttk.Frame(form)
        btns.grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Button(btns, text="Проверить подключение", style="Accent.TButton",
                   command=self._test).pack(side="left")
        ttk.Button(btns, text="Загрузить список моделей", command=self._models).pack(side="left", padx=8)
        ttk.Button(btns, text="Где взять ключ", command=self._key_page).pack(side="left")
        self.status = ttk.Label(form, text="", foreground=MUTED, wraplength=520)
        self.status.grid(row=7, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(form, text="Для своего сервера вставь адрес API (например https://сайт/v1) и ключ из "
                             "раздела API вашего сервиса. Если вставить адрес веб-панели вида "
                             "https://сайт/portal/#/, приложение уберёт лишнее само. Модель впиши "
                             "точно как в сервисе или нажми «Загрузить список моделей».",
                  foreground=MUTED, wraplength=520).grid(row=8, column=0, columnspan=2, sticky="w",
                                                         pady=(10, 0))
        bottom = ttk.Frame(body)
        bottom.grid(row=1, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(bottom, text="Закрыть", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(bottom, text="Сохранить", style="Accent.TButton", command=self._save).pack(side="right")
        self._refresh()
        if self.profiles:
            self.listbox.selection_set(0)
            self._select()
        self.after(150, self._safe_grab)
        self.after(150, self._poll)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    # --- список
    def _refresh(self, select=None):
        self.listbox.delete(0, "end")
        for p in self.profiles:
            mark = "✔ " if p["id"] == self.active else "   "
            self.listbox.insert("end", mark + (p["name"] or "Без названия"))
        if select is not None and 0 <= select < len(self.profiles):
            self.listbox.selection_set(select)

    def _preset_of(self, p):
        return self.ai.PRESET_BY_ID.get(p.get("preset"), self.ai.PRESET_BY_ID["custom"])

    def _store(self):
        if self.idx is None or self.idx >= len(self.profiles):
            return
        p = self.profiles[self.idx]
        p["name"] = self.v_name.get().strip() or p["name"]
        p["kind"] = key_of(self.ai.KINDS, self.v_kind.get())
        p["base_url"] = self.v_base.get().strip()
        p["key"] = self.v_key.get().strip()
        p["model"] = self.v_model.get().strip()

    def _select(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        self._store()
        self.idx = sel[0]
        self._load()

    def _load(self):
        p = self.profiles[self.idx]
        preset = self._preset_of(p)
        self.v_name.set(p["name"])
        self.v_preset.set(preset["name"])
        self.v_kind.set(label_of(self.ai.KINDS, p["kind"]))
        self.v_base.set(p["base_url"])
        self.v_key.set(p["key"])
        self.v_model.set(p["model"])
        self.cb_model.configure(values=preset["models"])
        self.status.configure(text="")

    def _preset_changed(self):
        if self.idx is None:
            return
        pr = next((x for x in self.ai.PRESETS if x["name"] == self.v_preset.get()), self.ai.PRESETS[-1])
        p = self.profiles[self.idx]
        p.update({"preset": pr["id"], "kind": pr["kind"], "base_url": pr["base_url"], "model": pr["model"]})
        if p["name"] in {x["name"] for x in self.ai.PRESETS}:
            p["name"] = pr["name"]
        self._load()
        self._refresh(self.idx)

    def _add(self):
        self._store()
        pr = next((x for x in self.ai.PRESETS if x["name"] == self.v_new.get()), self.ai.PRESETS[0])
        self.profiles.append(self.ai.make_profile(pr["id"]))
        if not self.active:
            self.active = self.profiles[-1]["id"]
        self.idx = len(self.profiles) - 1
        self._refresh(self.idx)
        self._load()

    def _delete(self):
        if self.idx is None or not self.profiles:
            return
        if not messagebox.askyesno("Удалить", "Удалить этот профиль вместе с ключом?", parent=self):
            return
        gone = self.profiles.pop(self.idx)
        if gone["id"] == self.active:
            self.active = self.profiles[0]["id"] if self.profiles else ""
        self.idx = None
        self._refresh()
        if self.profiles:
            self.listbox.selection_set(0)
            self._select()

    def _make_active(self):
        if self.idx is None:
            return
        self._store()
        self.active = self.profiles[self.idx]["id"]
        self._refresh(self.idx)

    # --- проверка и модели (в потоках)
    def _current(self):
        self._store()
        return dict(self.profiles[self.idx]) if self.idx is not None else None

    def _test(self):
        p = self._current()
        if not p:
            return
        self.status.configure(text="Проверяю…", foreground=MUTED)

        def work():
            ok, msg = self.ai.test_connection(p)
            self.q.put(("test", ok, msg))

        threading.Thread(target=work, daemon=True).start()

    def _models(self):
        p = self._current()
        if not p:
            return
        self.status.configure(text="Запрашиваю список моделей…", foreground=MUTED)

        def work():
            try:
                self.q.put(("models", self.ai.list_models(p), ""))
            except Exception as e:  # noqa: BLE001
                self.q.put(("models_err", None, str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, val, msg = self.q.get_nowait()
                if kind == "test":
                    self.status.configure(text=("✔ " if val else "✖ ") + msg,
                                          foreground=OK if val else "#ff6b6b")
                elif kind == "models":
                    self.cb_model.configure(values=val)
                    self.status.configure(text=f"Найдено моделей: {len(val)}. Выбери из списка в поле «Модель».",
                                          foreground=OK)
                elif kind == "models_err":
                    self.status.configure(text="✖ Список не получен: " + msg, foreground="#ff6b6b")
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self.after(150, self._poll)
        except tk.TclError:
            pass

    def _key_page(self):
        import webbrowser
        if self.idx is None:
            return
        url = self._preset_of(self.profiles[self.idx]).get("key_url")
        if url:
            webbrowser.open(url)
        else:
            messagebox.showinfo("Ключ", "Для своего сервера ключ берётся в личном кабинете самого "
                                        "сервиса, раздел API или «Ключи».", parent=self)

    def _save(self):
        self._store()
        s = self.app.settings
        s["ai_profiles"] = self.profiles
        valid = [p for p in self.profiles if p.get("key")]
        s["ai_active"] = self.active if any(p["id"] == self.active for p in valid) else (
            valid[0]["id"] if valid else "")
        config.save_settings(s)
        self.destroy()


# ------------------------------------------------------------------ обновления и «что нового»

class WhatsNewDialog(tk.Toplevel):
    """Окно после обновления: что поменялось и что добавилось."""

    def __init__(self, app, notes, first):
        super().__init__(app)
        from .version import VERSION
        self.title("Добро пожаловать" if first else "Что нового")
        self.configure(bg=BG)
        self.transient(app)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(640, sw - 60)}x{min(560, sh - 100)}")
        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        title = "Добро пожаловать!" if first else "Приложение обновилось"
        ttk.Label(body, text=title, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(body, text=f"Версия {VERSION}", foreground=MUTED).pack(anchor="w", pady=(2, 10))
        box = tk.Text(body, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 11),
                      padx=14, pady=12, highlightthickness=0, height=14)
        box.pack(fill="both", expand=True)
        box.tag_configure("ver", font=("Segoe UI", 12, "bold"), foreground="#b794ff", spacing1=8,
                          spacing3=4)
        for version, items in notes:
            box.insert("end", f"Версия {version}\n", "ver")
            for it in items:
                box.insert("end", f"  •  {it}\n")
        box.configure(state="disabled")
        ttk.Button(body, text="Понятно", style="Accent.TButton", command=self.destroy).pack(
            anchor="e", pady=(12, 0))
        self.after(150, self._safe_grab)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass


class UpdateDialog(tk.Toplevel):
    """Вышла новая версия: показываем список изменений и обновляем одним нажатием."""

    def __init__(self, app, manifest):
        super().__init__(app)
        from . import updater
        from .version import VERSION
        self.app, self.manifest, self.updater = app, manifest, updater
        self.mode = updater.update_mode(manifest)
        self.q = queue.Queue()
        self.title("Доступно обновление")
        self.configure(bg=BG)
        self.transient(app)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(620, sw - 60)}x{min(520, sh - 100)}")
        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"Вышла версия {manifest['version']}", font=("Segoe UI", 17, "bold")).pack(
            anchor="w")
        ttk.Label(body, text=f"Сейчас у тебя {VERSION}", foreground=MUTED).pack(anchor="w", pady=(2, 10))
        box = tk.Text(body, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 11),
                      padx=14, pady=12, highlightthickness=0, height=9)
        box.pack(fill="both", expand=True)
        for it in manifest.get("notes", []) or ["Улучшения и исправления."]:
            box.insert("end", f"  •  {it}\n")
        box.configure(state="disabled")
        if self.mode == "installer":
            ttk.Label(body, text="Это большое обновление: приложение скачает установщик и поставит "
                                 "новую версию поверх.", foreground=MUTED, wraplength=560).pack(
                anchor="w", pady=(8, 0))
        self.bar = ttk.Progressbar(body, mode="determinate", maximum=100)
        self.bar.pack(fill="x", pady=(12, 0))
        self.status = ttk.Label(body, text="", foreground=MUTED, wraplength=560)
        self.status.pack(anchor="w", pady=(4, 0))
        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(10, 0))
        self.btn_later = ttk.Button(btns, text="Позже", command=self.destroy)
        self.btn_later.pack(side="right", padx=(8, 0))
        label = "Обновить сейчас" if self.mode == "code" else "Скачать и установить"
        self.btn_go = ttk.Button(btns, text=label, style="Accent.TButton", command=self._go)
        self.btn_go.pack(side="right")
        if app.busy:
            self.btn_go.configure(state="disabled")
            self.status.configure(text="Сейчас идёт работа. Обнови, когда она закончится.")
        self.after(150, self._safe_grab)
        self.after(150, self._poll)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _go(self):
        self.btn_go.configure(state="disabled")
        self.btn_later.configure(state="disabled")
        self.status.configure(text="Скачиваю обновление…")
        m, up, q = self.manifest, self.updater, self.q

        def work():
            try:
                if self.mode == "code":
                    up.apply_code_update(m, lambda f: q.put(("p", f)))
                    q.put(("restart", None))
                else:
                    path = up.download_installer(m, lambda f: q.put(("p", f)))
                    q.put(("install", path))
            except Exception as e:  # noqa: BLE001
                q.put(("err", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "p":
                    self.bar.configure(value=val * 100)
                elif kind == "restart":
                    self.bar.configure(value=100)
                    self.status.configure(text="Готово. Перезапускаю приложение…")
                    self.after(900, self.updater.restart_app)
                elif kind == "install":
                    self.bar.configure(value=100)
                    self.status.configure(text="Запускаю установщик…")
                    self.after(700, lambda p=val: self.updater.run_installer_and_exit(p))
                elif kind == "err":
                    self.status.configure(text="Ошибка: " + val)
                    self.btn_later.configure(state="normal")
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self.after(150, self._poll)
        except tk.TclError:
            pass


# ------------------------------------------------------------------ выбор игр (YouTube)

class GamesDialog(tk.Toplevel):
    """Показывает найденные игры. Сколько игр, столько нарезок: отмечаешь нужные."""

    def __init__(self, app, scan):
        super().__init__(app)
        self.title("Найденные игры")
        self.configure(bg=BG)
        self.transient(app)
        self.selected = None
        self.scan = scan
        self.games = sorted(scan.games, key=lambda g: g["start"])
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(760, sw - 60)}x{min(560, sh - 100)}")
        n = len(self.games)
        top = ttk.Frame(self, padding=(18, 16, 18, 4))
        top.pack(fill="x")
        ttk.Label(top, text=f"Найдено игр: {n}", font=FONT_H).pack(anchor="w")
        ttk.Label(top, text="Будет загрузка, поиск игр на стриме. Сколько игр найдётся, столько нарезок "
                            "и будет. Отметь, какие нарезать.", foreground=MUTED, wraplength=700).pack(
            anchor="w", pady=(2, 4))
        ttk.Label(top, text=scan.note, foreground=MUTED, wraplength=700).pack(anchor="w")
        row = ttk.Frame(top)
        row.pack(anchor="w", pady=(10, 0))
        ttk.Label(row, text="Сколько нарезок сделать:").pack(side="left")
        self.count = tk.StringVar(value=str(n))
        cb = ttk.Combobox(row, textvariable=self.count, state="readonly", width=5,
                          values=[str(i) for i in range(1, n + 1)])
        cb.pack(side="left", padx=8)
        cb.bind("<<ComboboxSelected>>", lambda e: self._by_count())
        ttk.Label(row, text="(возьму самые длинные игры, дальше можно поправить галочками)",
                  foreground=MUTED).pack(side="left")
        sf = ScrollFrame(self)
        sf.pack(fill="both", expand=True, padx=18, pady=8)
        self.vars = []
        for g in self.games:
            v = tk.BooleanVar(value=True)
            self.vars.append(v)
            length = g["end"] - g["start"]
            ttk.Checkbutton(sf.inner, variable=v,
                            text=f"{g['title']}    {fmt_time(g['start'])} – {fmt_time(g['end'])}    "
                                 f"({fmt_time(length)})").pack(anchor="w", pady=4)
        btns = ttk.Frame(self, padding=(18, 4, 18, 16))
        btns.pack(fill="x")
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Нарезать выбранные", style="Accent.TButton", command=self._ok).pack(
            side="right")
        self.after(150, self._safe_grab)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _by_count(self):
        k = int(self.count.get())
        order = sorted(range(len(self.games)), key=lambda i: -(self.games[i]["end"] - self.games[i]["start"]))
        top = set(order[:k])
        for i, v in enumerate(self.vars):
            v.set(i in top)

    def _ok(self):
        sel = [g for g, v in zip(self.games, self.vars) if v.get()]
        if not sel:
            messagebox.showinfo("Игры", "Отметь хотя бы одну игру.", parent=self)
            return
        self.selected = sel
        self.destroy()


# ------------------------------------------------------------------ настройки

class SettingsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Настройки")
        self.configure(bg=BG)
        self.transient(app)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(720, sw - 60)}x{min(800, sh - 100)}")
        s = app.settings
        sf = ScrollFrame(self)
        sf.pack(fill="both", expand=True)
        body = ttk.Frame(sf.inner, padding=20)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        ttk.Label(body, text="Ник канала на видео").grid(row=0, column=0, sticky="w", pady=6)
        self.handle = tk.StringVar(value=s.get("handle_text", ""))
        e = ttk.Entry(body, textvariable=self.handle, width=36)
        e.grid(row=0, column=1, columnspan=2, sticky="ew", padx=10)
        enable_clipboard(e)

        ttk.Label(body, text="Точность субтитров").grid(row=1, column=0, sticky="w", pady=6)
        self.model_labels = {label: key for key, label in WHISPER_MODELS}
        cur = next((l for k, l in WHISPER_MODELS if k == s.get("whisper_model")), WHISPER_MODELS[0][1])
        self.model = tk.StringVar(value=cur)
        ttk.Combobox(body, textvariable=self.model, values=[l for _, l in WHISPER_MODELS],
                     state="readonly", width=42).grid(row=1, column=1, columnspan=2, padx=10,
                                                      sticky="ew")

        ttk.Label(body, text="Распознавание речи").grid(row=2, column=0, sticky="w", pady=6)
        self.device = tk.StringVar(value=label_of(DEVICES, s.get("device", "cpu")))
        ttk.Combobox(body, textvariable=self.device, values=[l for _, l in DEVICES],
                     state="readonly", width=42).grid(row=2, column=1, columnspan=2, padx=10,
                                                      sticky="ew")

        ttk.Label(body, text="Нагрузка на компьютер").grid(row=3, column=0, sticky="w", pady=6)
        self.eco = tk.StringVar(value=label_of(ECO_LEVELS, s.get("eco", "gentle")))
        ttk.Combobox(body, textvariable=self.eco, values=[l for _, l in ECO_LEVELS],
                     state="readonly", width=42).grid(row=3, column=1, columnspan=2, padx=10,
                                                      sticky="ew")
        ttk.Label(body, text="Качество скачивания").grid(row=4, column=0, sticky="w", pady=6)
        self.height = tk.StringVar(value=str(s.get("download_height", 1080)) + "p")
        ttk.Combobox(body, textvariable=self.height, values=["480p", "720p", "1080p"],
                     state="readonly", width=12).grid(row=4, column=1, sticky="w", padx=10)

        ttk.Label(body, text="Фоновое видео").grid(row=5, column=0, sticky="w", pady=6)
        self.bg = tk.StringVar(value=s.get("background_video", ""))
        e2 = ttk.Entry(body, textvariable=self.bg, width=36)
        e2.grid(row=5, column=1, sticky="ew", padx=10)
        enable_clipboard(e2)
        ttk.Button(body, text="Выбрать…", command=self._pick_bg).grid(row=5, column=2)
        ttk.Label(body, text="Необязательно: размытое видео за вебкой и игрой. Пусто = размытый "
                             "кадр самого стрима.", foreground=MUTED, wraplength=520).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(0, 6))

        ttk.Label(body, text="Фото вебки").grid(row=7, column=0, sticky="w", pady=6)
        ttk.Button(body, text="Загрузить и выбрать фото вебки…", command=self._refs).grid(
            row=7, column=1, sticky="w", padx=10)
        self.refs_label = ttk.Label(body, text="", foreground=MUTED)
        self.refs_label.grid(row=7, column=2, sticky="w")
        self._refresh_refs()

        ttk.Separator(body).grid(row=8, column=0, columnspan=3, sticky="ew", pady=10)
        self.use_ai = tk.BooleanVar(value=bool(s.get("use_ai")))
        ttk.Checkbutton(body, text="Умный отбор через ИИ (по желанию, платно по запросам)",
                        variable=self.use_ai).grid(row=9, column=0, columnspan=3, sticky="w")
        from . import ai as _ai
        self.ai_label = ttk.Label(body, text="", foreground=MUTED, wraplength=560)
        self.ai_label.grid(row=10, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Button(body, text="Настроить ИИ…", command=self._open_ai).grid(row=10, column=2, sticky="e")
        self._refresh_ai_label()
        ttk.Label(body, text="ИИ читает текст найденных моментов и оценивает, поймёт ли их человек из "
                             "ленты без контекста. Подходят Claude, GPT, Gemini, DeepSeek и любой свой "
                             "сервер. Без ключа приложение работает бесплатно на своих правилах.",
                  foreground=MUTED, wraplength=560).grid(row=11, column=0, columnspan=3, sticky="w",
                                                         pady=(0, 6))

        ttk.Separator(body).grid(row=14, column=0, columnspan=3, sticky="ew", pady=10)
        upd = ttk.Frame(body)
        upd.grid(row=15, column=0, columnspan=3, sticky="ew")
        upd.columnconfigure(1, weight=1)
        ttk.Label(upd, text=f"Версия {VERSION}").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Button(upd, text="Проверить обновления", command=self.app.check_updates_manual).grid(
            row=0, column=2, sticky="e")
        self.auto_update = tk.BooleanVar(value=bool(s.get("auto_update", True)))
        ttk.Checkbutton(upd, text="Проверять обновления при запуске", variable=self.auto_update).grid(
            row=1, column=0, columnspan=3, sticky="w")
        ttk.Label(upd, text="Адрес обновлений (ЛОГИН/репозиторий)").grid(row=2, column=0, sticky="w", pady=4)
        self.update_url = tk.StringVar(value=s.get("update_url", ""))
        e5 = ttk.Entry(upd, textvariable=self.update_url)
        e5.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(10, 0))
        enable_clipboard(e5)
        btns = ttk.Frame(body)
        btns.grid(row=16, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Сохранить", style="Accent.TButton", command=self._save).pack(
            side="right")
        self.after(150, self._safe_grab)

    def _open_ai(self):
        dlg = AIDialog(self.app)
        self.wait_window(dlg)
        self._refresh_ai_label()

    def _refresh_ai_label(self):
        from . import ai as _ai
        prof = _ai.active_profile(self.app.settings)
        self.ai_label.configure(text=(f"Основной ИИ: {prof['name']}, модель {prof['model'] or 'не выбрана'}"
                                      if prof else "ИИ не настроен: добавь профиль и вставь ключ."))

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _refresh_refs(self):
        n = len(webcam.list_refs())
        self.refs_label.configure(text=f"загружено: {n}" if n else "пока нет")

    def _refs(self):
        ReferencesDialog(self.app)
        self._refresh_refs()

    def _pick_bg(self):
        p = filedialog.askopenfilename(parent=self, title="Фоновое видео",
                                       filetypes=[("Видео", "*.mp4 *.mov *.mkv *.webm"),
                                                  ("Все файлы", "*.*")])
        if p:
            self.bg.set(p)

    def _save(self):
        s = self.app.settings
        s["handle_text"] = self.handle.get().strip()
        s["whisper_model"] = self.model_labels.get(self.model.get(), "small")
        s["device"] = key_of(DEVICES, self.device.get())
        s["eco"] = key_of(ECO_LEVELS, self.eco.get())
        set_eco(s["eco"])
        s["download_height"] = int(self.height.get().rstrip("p") or 1080)
        s["background_video"] = self.bg.get().strip()
        s["auto_update"] = bool(self.auto_update.get())
        s["update_url"] = self.update_url.get().strip()
        s["use_ai"] = bool(self.use_ai.get())
        config.save_settings(s)
        self.destroy()


# ------------------------------------------------------------------ фото вебки

class CropDialog(tk.Toplevel):
    """Выделяем на снимке рамку вебки. Рамка запоминается как «лицо» вебки."""

    def __init__(self, parent, path):
        super().__init__(parent)
        self.title("Выдели вебку на снимке")
        self.configure(bg=BG)
        self.path = path
        self.img = Image.open(path).convert("RGB")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.scale = min((sw - 140) / self.img.width, (sh - 300) / self.img.height, 1.0)
        w, h = int(self.img.width * self.scale), int(self.img.height * self.scale)
        self.cw, self.ch = w, h
        self.photo = ImageTk.PhotoImage(self.img.resize((w, h)))
        self.rect = None
        self.anchor = None
        body = ttk.Frame(self, padding=14)
        body.pack()
        ttk.Label(body, text="Выдели мышкой рамку точно по границе своей вебки (там, где она "
                             "начинается и заканчивается). Именно по этой рамке приложение потом будет "
                             "вырезать вебку.", foreground=MUTED, wraplength=860).pack(anchor="w",
                                                                                      pady=(0, 8))
        self.canvas = tk.Canvas(body, width=w, height=h, bg="#000", highlightthickness=0)
        self.canvas.pack()
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Пропустить", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Всё фото — это вебка", command=self._whole).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Это вебка (по рамке)", style="Accent.TButton",
                   command=self._ok).pack(side="right")
        self.after(150, self._safe_grab)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _press(self, e):
        self.anchor = (e.x, e.y)

    def _motion(self, e):
        if not self.anchor:
            return
        x0, y0 = self.anchor
        x1 = min(max(e.x, 0), self.cw)
        y1 = min(max(e.y, 0), self.ch)
        self.rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self.canvas.delete("sel")
        self.canvas.create_rectangle(*self.rect, outline="#00e5ff", width=3, tags="sel")

    def _ok(self):
        if not self.rect or (self.rect[2] - self.rect[0]) / self.scale < 40 or \
                (self.rect[3] - self.rect[1]) / self.scale < 40:
            messagebox.showinfo("Рамка", "Сначала выдели рамку вебки мышкой.", parent=self)
            return
        x0, y0, x1, y1 = self.rect
        crop = (x0 / self.cw, y0 / self.ch, (x1 - x0) / self.cw, (y1 - y0) / self.ch)
        webcam.add_reference(self.path, crop=crop)
        self.destroy()

    def _whole(self):
        webcam.add_reference(self.path)
        self.destroy()


class ReferencesDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Фото вебки")
        self.configure(bg=BG)
        self.transient(app)
        body = ttk.Frame(self, padding=18)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Загрузи снимки, где видна твоя вебка (например, скриншоты из стрима). "
                             "К каждому снимку выделишь рамкой саму вебку. Приложение запомнит, как она "
                             "выглядит (ты, фон, подсветка), и будет находить именно её, а не модель "
                             "или реакцию. Чем больше разных снимков (позы, свет, сцены), тем надёжнее.",
                  foreground=MUTED, wraplength=640).pack(anchor="w", pady=(0, 10))
        row = ttk.Frame(body)
        row.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(row, width=30, height=12, bg=FIELD, fg=FG, relief="flat",
                                  highlightthickness=0, selectbackground=ACCENT)
        self.listbox.pack(side="left", fill="y")
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._show())
        self.thumb = tk.Label(row, bg="#000", width=48, height=14)
        self.thumb.pack(side="left", padx=14)
        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text="Добавить фото…", style="Accent.TButton", command=self._add).pack(
            side="left")
        ttk.Button(btns, text="Удалить", command=self._remove).pack(side="left", padx=8)
        ttk.Button(btns, text="Готово", command=self.destroy).pack(side="right")
        self.paths = []
        self._refresh()
        self.after(150, self._safe_grab)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _refresh(self):
        self.paths = webcam.list_refs()
        self.listbox.delete(0, "end")
        for i, p in enumerate(self.paths, 1):
            try:
                w, h = Image.open(p).size
            except Exception:
                w = h = 0
            self.listbox.insert("end", f"Фото {i}  ({w}×{h})")
        self.thumb.configure(image="", text="")

    def _show(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        img = Image.open(self.paths[sel[0]]).convert("RGB")
        k = min(380 / img.width, 260 / img.height, 1.0)
        photo = ImageTk.PhotoImage(img.resize((max(1, int(img.width * k)), max(1, int(img.height * k)))))
        self.thumb.configure(image=photo, width=photo.width(), height=photo.height())
        self.thumb.image = photo

    def _add(self):
        files = filedialog.askopenfilenames(
            parent=self, title="Снимки вебки",
            filetypes=[("Картинки", "*.png *.jpg *.jpeg *.bmp *.webp"), ("Все файлы", "*.*")])
        for f in files:
            dlg = CropDialog(self, f)
            self.wait_window(dlg)
        self._refresh()

    def _remove(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        webcam.remove_reference(self.paths[sel[0]])
        self._refresh()


# ------------------------------------------------------------------ редактор нарезок

# ------------------------------------------------------------------ раскладка

class LayoutDialog(tk.Toplevel):
    """Один раз показываем, где на стриме вебка и игра. Рамка держит нужные пропорции."""
    CANVAS_W, CANVAS_H = 960, 540

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Раскладка: вебка и игра")
        self.configure(bg=BG)
        self.transient(app)
        fw, fh = app.video_size
        if not fw or not fh:
            fw, fh = 1920, 1080
        self.fw, self.fh = fw, fh
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.CANVAS_W = max(480, min(960, sw - 140))
        self.CANVAS_H = max(270, min(540, sh - 420))
        self.geometry(f"{min(1040, sw - 40)}x{min(860, sh - 90)}")
        self.scale = min(self.CANVAS_W / fw, self.CANVAS_H / fh)
        self.cw, self.ch = int(fw * self.scale), int(fh * self.scale)

        saved = app.settings.get("layout") or {}
        self.mode = tk.StringVar(value=saved.get("mode", "split"))
        self.which = tk.StringVar(value="cam")
        self.rects = {k: saved.get(k) for k in ("cam", "game", "main")}
        if not self.rects["game"]:
            self.rects["game"] = self._full_rect("game")
        if not self.rects["main"]:
            self.rects["main"] = self._full_rect("main")
        self.photo = None
        self.drag = None
        self.frame_time = tk.DoubleVar(value=min(app.video_duration * 0.3, max(app.video_duration - 5, 0)))

        sf = ScrollFrame(self)
        sf.pack(fill="both", expand=True)
        body = ttk.Frame(sf.inner, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Левой кнопкой мыши нарисуй рамку: в нарезке будет ровно то, что внутри неё. "
                             "Правой кнопкой можно двигать готовую рамку.", foreground=MUTED,
                  wraplength=900).pack(anchor="w", pady=(0, 8))

        top = ttk.Frame(body)
        top.pack(fill="x", pady=(0, 8))
        ttk.Radiobutton(top, text="Вебка + игра (сверху и снизу)", variable=self.mode,
                        value="split", command=self._on_mode).pack(side="left", padx=(0, 16))
        ttk.Radiobutton(top, text="Один кадр (разговорный, IRL)", variable=self.mode,
                        value="single", command=self._on_mode).pack(side="left", padx=(0, 30))
        self.which_frame = ttk.Frame(top)
        self.which_frame.pack(side="left")

        self.canvas = tk.Canvas(body, width=self.cw, height=self.ch, bg="#000", highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<ButtonPress-3>", self._press_move)
        self.canvas.bind("<B3-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-3>", self._release)

        slider = ttk.Frame(body)
        slider.pack(fill="x", pady=(8, 0))
        ttk.Label(slider, text="Момент записи:").pack(side="left")
        self.scale_w = ttk.Scale(slider, from_=0, to=max(app.video_duration - 2, 1),
                                 variable=self.frame_time, length=560)
        self.scale_w.pack(side="left", padx=10)
        self.scale_w.bind("<ButtonRelease-1>", lambda e: self._load_frame())
        self.time_label = ttk.Label(slider, text="")
        self.time_label.pack(side="left")

        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text="Предпросмотр", command=self._preview).pack(side="left")
        ttk.Button(btns, text="Найти вебку по фото", command=self._find_cam).pack(side="left",
                                                                                padx=(8, 0))
        self.info = ttk.Label(btns, text="", foreground=MUTED)
        self.info.pack(side="left", padx=14)
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Сохранить", style="Accent.TButton", command=self._save).pack(
            side="right")

        self._on_mode()
        self._load_frame()
        self.after(150, self._safe_grab)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    # ---- геометрия
    def _ratio(self, key):
        geo = LAYOUTS[self.mode.get()]
        x, y, w, h = geo[key]
        return w / h

    def _full_rect(self, key):
        ar = LAYOUTS["split" if key != "main" else "single"][key][2] / LAYOUTS[
            "split" if key != "main" else "single"][key][3]
        w = 1.0
        h = w * self.fw / (ar * self.fh)
        if h > 1.0:
            h = 1.0
            w = h * ar * self.fh / self.fw
        return [round((1 - w) / 2, 5), round((1 - h) / 2, 5), round(w, 5), round(h, 5)]

    def _current_key(self):
        return "main" if self.mode.get() == "single" else self.which.get()

    def _on_mode(self):
        for child in self.which_frame.winfo_children():
            child.destroy()
        if self.mode.get() == "split":
            if self.which.get() not in ("cam", "game"):
                self.which.set("cam")
            ttk.Radiobutton(self.which_frame, text="Рисую: вебку", variable=self.which, value="cam",
                            command=self._redraw).pack(side="left", padx=(0, 12))
            ttk.Radiobutton(self.which_frame, text="Рисую: игру (экран)", variable=self.which,
                            value="game", command=self._redraw).pack(side="left")
        else:
            ttk.Label(self.which_frame, text="Рисую: основной кадр").pack(side="left")
        if self.winfo_exists() and hasattr(self, "canvas"):
            self._redraw()

    # ---- кадр
    def _load_frame(self):
        t = float(self.frame_time.get())
        self.time_label.configure(text=fmt_time(t))
        out = TMP_DIR / "layout_frame.png"
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        try:
            out.unlink()
        except Exception:
            pass
        cmd = [find_ffmpeg(), "-y", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{t:.2f}",
               "-i", str(self.app.video_path), "-frames:v", "1",
               "-vf", f"scale={self.cw}:{self.ch}", str(out)]
        code, err = run_cmd(cmd)
        if code != 0 or not out.exists():
            messagebox.showerror("Кадр", "Не получилось взять кадр из записи.\n" + err[-300:],
                                 parent=self)
            return
        self.photo = ImageTk.PhotoImage(Image.open(out))
        self._redraw()

    # ---- рисование рамок
    def _redraw(self):
        c = self.canvas
        c.delete("all")
        if self.photo:
            c.create_image(0, 0, image=self.photo, anchor="nw")
        keys = ["main"] if self.mode.get() == "single" else ["cam", "game"]
        colors = {"cam": "#00e5ff", "game": "#7cff4d", "main": "#ffb454"}
        names = {"cam": "Вебка", "game": "Игра", "main": "Кадр"}
        for k in keys:
            r = self.rects.get(k)
            if not r:
                continue
            x0, y0 = r[0] * self.cw, r[1] * self.ch
            x1, y1 = (r[0] + r[2]) * self.cw, (r[1] + r[3]) * self.ch
            active = (k == self._current_key())
            c.create_rectangle(x0, y0, x1, y1, outline=colors[k], width=3 if active else 2,
                               dash=() if active else (6, 4))
            c.create_text(x0 + 8, y0 + 8, text=names[k], anchor="nw", fill=colors[k],
                          font=("Segoe UI", 11, "bold"))
        need = "вебку" if self.mode.get() == "split" and not self.rects.get("cam") else ""
        self.info.configure(text=f"Сначала нарисуй {need}" if need else "")

    def _inside(self, key, x, y):
        r = self.rects.get(key)
        if not r:
            return False
        return (r[0] * self.cw <= x <= (r[0] + r[2]) * self.cw and
                r[1] * self.ch <= y <= (r[1] + r[3]) * self.ch)

    def _press(self, e):
        """Левая кнопка: рисуем новую рамку."""
        self.drag = ("new", e.x, e.y)

    def _press_move(self, e):
        """Правая кнопка: двигаем рамку, схватив её внутри."""
        key = self._current_key()
        if self._inside(key, e.x, e.y):
            r = self.rects[key]
            self.drag = ("move", e.x - r[0] * self.cw, e.y - r[1] * self.ch)
        else:
            self.drag = None

    def _motion(self, e):
        if not self.drag:
            return
        key = self._current_key()
        if self.drag[0] == "move":
            r = self.rects[key]
            nx = (e.x - self.drag[1]) / self.cw
            ny = (e.y - self.drag[2]) / self.ch
            nx = min(max(nx, 0.0), 1.0 - r[2])
            ny = min(max(ny, 0.0), 1.0 - r[3])
            self.rects[key] = [nx, ny, r[2], r[3]]
        else:
            ax, ay = self.drag[1], self.drag[2]
            ar_px = self._ratio(key)
            dx, dy = e.x - ax, e.y - ay
            width = abs(dx)
            max_w = (self.cw - ax) if dx >= 0 else ax
            max_h = (self.ch - ay) if dy >= 0 else ay
            width = min(width, max_w, max_h * ar_px)
            if width < 12:
                return
            height = width / ar_px
            x0 = ax if dx >= 0 else ax - width
            y0 = ay if dy >= 0 else ay - height
            self.rects[key] = [x0 / self.cw, y0 / self.ch, width / self.cw, height / self.ch]
        self._redraw()

    def _release(self, _e):
        self.drag = None

    def _find_cam(self):
        refs = webcam.list_refs()
        if not refs:
            messagebox.showinfo("Фото вебки", "Сначала загрузи фото вебки: Настройки, потом "
                                              "«Загрузить и выбрать фото вебки».", parent=self)
            return
        self.configure(cursor="watch")
        self.update_idletasks()
        res = None
        try:
            finder = webcam.WebcamFinder(refs)
            if not finder.ready:
                raise RuntimeError("Фото не подходят: на них слишком мало деталей. Выдели вебку "
                                   "вместе с фоном (шкаф, подсветка).")
            size = webcam.analysis_size(self.fw, self.fh)
            gray = webcam.grab_gray_frame(find_ffmpeg(), self.app.video_path,
                                          float(self.frame_time.get()), size)
            res = finder.locate(gray)
        except ImportError:
            messagebox.showerror("Вебка", "Не установлена библиотека OpenCV. Запусти "
                                          "«1_УСТАНОВИТЬ.bat» ещё раз.", parent=self)
            return
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Вебка", str(e), parent=self)
            return
        finally:
            self.configure(cursor="")
        if not res:
            messagebox.showinfo("Вебка", "На этом кадре вебку по фото не нашёл. Выбери ползунком "
                                         "момент, где она хорошо видна, или нарисуй рамку вручную.",
                                parent=self)
            return
        self.mode.set("split")
        self.which.set("cam")
        self.rects["cam"] = res[0]
        self._on_mode()
        self._redraw()
        messagebox.showinfo("Вебка", "Вебка найдена по фото, рамка выставлена точно по контуру. "
                                     "Теперь выбери «Рисую: игру» и проверь рамку игры.", parent=self)

    # ---- сохранение и предпросмотр
    def _layout_dict(self):
        mode = self.mode.get()
        if mode == "split":
            if not self.rects.get("cam") or not self.rects.get("game"):
                raise ValueError("Нарисуй рамку вебки и рамку игры.")
            return {"mode": "split", "cam": [round(v, 5) for v in self.rects["cam"]],
                    "game": [round(v, 5) for v in self.rects["game"]]}
        return {"mode": "single", "main": [round(v, 5) for v in self.rects["main"]]}

    def _preview(self):
        try:
            layout = self._layout_dict()
            old = self.app.settings.get("layout") or {}
            layout.update({k: old[k] for k in ("out", "sub_y") if k in old})
        except ValueError as e:
            messagebox.showinfo("Раскладка", str(e), parent=self)
            return
        from .render import render_preview
        settings = dict(self.app.settings)
        settings["layout"] = layout
        out = TMP_DIR / "preview.png"
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            render_preview(find_ffmpeg(), self.app.video_path, float(self.frame_time.get()),
                           settings, "Надпись сверху", out, TMP_DIR)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Предпросмотр", str(e), parent=self)
            return
        finally:
            self.configure(cursor="")
        win = tk.Toplevel(self)
        win.title("Так будет выглядеть нарезка")
        win.configure(bg=BG)
        img = Image.open(out)
        scale = min(800 / img.height, 1.0)
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        lbl = tk.Label(win, image=photo, bg=BG)
        lbl.image = photo
        lbl.pack(padx=10, pady=10)

    def _save(self):
        try:
            layout = self._layout_dict()
        except ValueError as e:
            messagebox.showinfo("Раскладка", str(e), parent=self)
            return
        self.app.settings["layout"] = layout
        config.save_settings(self.app.settings)
        self.app._refresh_layout_label()
        self.destroy()


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:   # своя иконка и группа на панели задач (а не значок Python)
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NarezkiIzStrima.App")
        except Exception:
            pass
    config.ensure_dirs()
    app = App()
    from . import embed
    embed.attach(app)
    app.mainloop()
