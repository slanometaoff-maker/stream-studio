"""Редактор нарезок: проверяем моменты, двигаем субтитры, тексты и баннеры прямо на кадре."""
import copy
import os
import queue
import shutil
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import render, subs
from .config import (ASSETS_DIR, BG_MODES, CAM_POS, CASES, CATEGORY_LABEL, H, PUNCTS, SILENCE_MODES,
                     SUB_ANIMS, SUB_POS, SUB_STYLES, TMP_DIR, W, WEIGHTS, WORDS_CHOICES, canvas_size)
from .ffutil import find_ffmpeg, fmt_time
from .gui import (ACCENT, BG, BORDER, FG, FIELD, FONT_BOLD, FONT_H, MUTED, OK, PANEL, WARN,
                  ScrollFrame, enable_clipboard, key_of, label_of, open_file, parse_number)
from .plan import apply_text_edit, new_banner_item, new_text_item, words_to_text

PREV_W, PREV_H = 360, 640
K = PREV_W / float(W)


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


# ------------------------------------------------------------------ правка текста субтитров

class TextEditDialog(tk.Toplevel):
    def __init__(self, parent, plan, on_done):
        super().__init__(parent)
        self.plan, self.on_done = plan, on_done
        self.title("Правка субтитров")
        self.configure(bg=BG)
        self.transient(parent)
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Исправь неверно распознанные слова. Новая строка означает паузу. "
                             "Время показа слов сохранится.", foreground=MUTED, wraplength=520).pack(
            anchor="w", pady=(0, 8))
        self.txt = tk.Text(body, width=64, height=14, bg=FIELD, fg=FG, relief="flat", wrap="word",
                           font=("Segoe UI", 11), insertbackground=FG, padx=8, pady=8)
        self.txt.pack()
        self.txt.insert("1.0", words_to_text(plan.words, plan.start, plan.end))
        enable_clipboard(self.txt)
        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Применить", style="Accent.TButton", command=self._apply).pack(
            side="right")
        self.after(150, self._safe_grab)

    def _safe_grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _apply(self):
        p = self.plan
        text = self.txt.get("1.0", "end").strip()
        inside = [w for w in p.words if w.end > p.start and w.start < p.end]
        before = [w for w in p.words if w.end <= p.start]
        after = [w for w in p.words if w.start >= p.end]
        new = apply_text_edit(inside, text)
        p.words = sorted(before + new + after, key=lambda w: w.start)
        self.on_done()
        self.destroy()


# ------------------------------------------------------------------ панель стиля

class StylePanel(ttk.Frame):
    """Тонкая настройка стиля: вариант, слов в группе, шрифт, регистр, знаки, цвета, обводка,
    тень, неон, плашка. Работает и для субтитров, и для своих текстов."""

    def __init__(self, parent, get_state, set_state, on_change, show_words=True):
        super().__init__(parent, style="Card.TFrame")
        self.get_state, self.set_state, self.on_change = get_state, set_state, on_change
        self._loading = False
        self.show_words = show_words
        self.v_preset = tk.StringVar()
        self.v_words = tk.StringVar()
        self.v_weight = tk.StringVar()
        self.v_case = tk.StringVar()
        self.v_punct = tk.StringVar()
        self.v_box = tk.BooleanVar()
        self.v_rgb = tk.BooleanVar()
        self.colors = {}

        r = 0
        self._label("Вариант", r, 0)
        cb = ttk.Combobox(self, textvariable=self.v_preset, state="readonly", width=26,
                          values=[l for _, l in SUB_STYLES])
        cb.grid(row=r, column=1, columnspan=3, sticky="w", pady=2)
        cb.bind("<<ComboboxSelected>>", lambda e: self._preset_changed())
        r += 1
        if show_words:
            self._label("Слов сразу", r, 0)
            self._combo(self.v_words, [l for _, l in WORDS_CHOICES[1:]], r, 1, "words", 14)
        self._label("Шрифт", r, 2)
        self._combo(self.v_weight, [l for _, l in WEIGHTS], r, 3, "weight", 14)
        r += 1
        self._label("Регистр", r, 0)
        self._combo(self.v_case, [l for _, l in CASES], r, 1, "case", 14)
        self._label("Знаки", r, 2)
        self._combo(self.v_punct, [l for _, l in PUNCTS], r, 3, "punct", 14)
        r += 1
        self.s_size = self._scale("Размер", r, 30, 220, "size")
        r += 1
        self._label("Цвет текста", r, 0)
        self._color_btn("fill", r, 1)
        self._label("Обводка", r, 2)
        self._color_btn("stroke_color", r, 3)
        r += 1
        self.s_stroke = self._scale("Толщина обводки", r, 0, 20, "stroke")
        r += 1
        self._label("Тень (цвет)", r, 0)
        self._color_btn("shadow_color", r, 1)
        r += 1
        self.s_shadow = self._scale("Тень: вниз", r, 0, 30, "shadow")
        r += 1
        self.s_shadow_dx = self._scale("Тень: вбок", r, -30, 30, "shadow_dx")
        r += 1
        self.s_shadow_blur = self._scale("Размытие тени", r, 0, 24, "shadow_blur")
        r += 1
        self._label("Неон (цвет)", r, 0)
        self._color_btn("glow_color", r, 1)
        r += 1
        self.s_glow = self._scale("Неон: сила свечения", r, 0, 44, "glow")
        r += 1
        ttk.Checkbutton(self, text="Плашка под текстом", variable=self.v_box,
                        command=self._box_changed).grid(row=r, column=0, columnspan=2, sticky="w",
                                                        pady=2)
        self._label("Цвет плашки", r, 2)
        self._color_btn("box_color", r, 3)
        r += 1
        self.s_box_alpha = self._scale("Плотность плашки", r, 0, 255, "box_alpha")
        r += 1
        self._label("Цвет выделения", r, 0)
        self._color_btn("active", r, 1)
        ttk.Checkbutton(self, text="Цвета по очереди (RGB)", variable=self.v_rgb,
                        command=self._rgb_changed).grid(row=r, column=2, columnspan=2, sticky="w")
        self.columnconfigure(3, weight=1)

    # --- построение
    def _label(self, text, r, c):
        ttk.Label(self, text=text, style="Card.TLabel").grid(row=r, column=c, sticky="w",
                                                              padx=(0, 8), pady=2)

    def _combo(self, var, values, r, c, key, width):
        cb = ttk.Combobox(self, textvariable=var, state="readonly", width=width, values=values)
        cb.grid(row=r, column=c, sticky="w", padx=(0, 12), pady=2)
        cb.bind("<<ComboboxSelected>>", lambda e, k=key: self._combo_changed(k))
        return cb

    def _scale(self, text, r, lo, hi, key):
        self._label(text, r, 0)
        sc = ttk.Scale(self, from_=lo, to=hi, length=210,
                       command=lambda v, k=key: self._scale_changed(k, float(v)))
        sc.grid(row=r, column=1, columnspan=2, sticky="w", pady=2)
        lab = ttk.Label(self, text="", style="Muted.TLabel", width=5)
        lab.grid(row=r, column=3, sticky="w")
        sc._lab, sc._key = lab, key
        return sc

    def _color_btn(self, key, r, c):
        btn = tk.Button(self, width=5, relief="flat", bd=0, bg="#888888", activebackground="#888888",
                        command=lambda k=key: self._pick(k))
        btn.grid(row=r, column=c, sticky="w", padx=(0, 12), pady=2)
        self.colors[key] = btn

    # --- чтение и запись
    def _write(self, key, value):
        if self._loading:
            return
        preset, over = self.get_state()
        over = dict(over)
        over[key] = value
        self.set_state(preset, over)
        self.on_change()

    def _preset_changed(self):
        if self._loading:
            return
        self.set_state(key_of(SUB_STYLES, self.v_preset.get()), {})
        self.reload()
        self.on_change()

    def _combo_changed(self, key):
        if self._loading:
            return
        if key == "words":
            self._write("words", int(key_of(WORDS_CHOICES, self.v_words.get())))
        elif key == "weight":
            self._write("weight", key_of(WEIGHTS, self.v_weight.get()))
        elif key == "case":
            self._write("case", key_of(CASES, self.v_case.get()))
        elif key == "punct":
            self._write("punct", key_of(PUNCTS, self.v_punct.get()))

    def _scale_changed(self, key, v):
        if self._loading:
            return
        if key == "stroke":
            self._write("stroke", round(v / 100.0, 3))
            self.s_stroke._lab.configure(text=f"{int(v)}")
            return
        iv = int(round(v))
        self._write(key, iv)
        sc = {"size": self.s_size, "shadow": self.s_shadow, "shadow_dx": self.s_shadow_dx,
              "shadow_blur": self.s_shadow_blur, "glow": self.s_glow,
              "box_alpha": self.s_box_alpha}[key]
        sc._lab.configure(text=str(iv))

    def _box_changed(self):
        self._write("box", bool(self.v_box.get()))

    def _rgb_changed(self):
        if self.v_rgb.get():
            self._write("cycle", [(255, 70, 70), (80, 255, 130), (90, 150, 255)])
        else:
            self._write("cycle", None)

    def _pick(self, key):
        st = self.current()
        cur = st.get(key) or (255, 214, 0)
        res = colorchooser.askcolor(color=_hex(cur), parent=self.winfo_toplevel(), title="Выбери цвет")
        if not res or not res[0]:
            return
        rgb = tuple(int(v) for v in res[0])
        extra = {}
        if key == "active":
            extra = {"active": rgb, "keycolor": rgb if st.get("keycolor") else None}
            self._write("active", rgb)
            if st.get("keycolor"):
                self._write("keycolor", rgb)
        else:
            self._write(key, rgb)
        self.colors[key].configure(bg=_hex(rgb), activebackground=_hex(rgb))

    def current(self):
        preset, over = self.get_state()
        return subs.resolve(preset, over)

    def reload(self):
        """Показывает в элементах управления текущие значения стиля."""
        self._loading = True
        preset, over = self.get_state()
        st = subs.resolve(preset, over)
        self.v_preset.set(label_of(SUB_STYLES, preset))
        if self.show_words:
            self.v_words.set(label_of(WORDS_CHOICES, str(st["words"])))
        self.v_weight.set(label_of(WEIGHTS, st["weight"]))
        self.v_case.set(label_of(CASES, st["case"]))
        self.v_punct.set(label_of(PUNCTS, st["punct"]))
        self.v_box.set(bool(st["box"]))
        self.v_rgb.set(bool(st["cycle"]))
        for sc, val in ((self.s_size, st["size"]), (self.s_stroke, st["stroke"] * 100),
                        (self.s_shadow, st["shadow"]), (self.s_shadow_dx, st["shadow_dx"]),
                        (self.s_shadow_blur, st["shadow_blur"]), (self.s_glow, st["glow"]),
                        (self.s_box_alpha, st["box_alpha"])):
            sc.set(val)
            sc._lab.configure(text=str(int(round(val))))
        for key, btn in self.colors.items():
            c = st.get(key)
            if c is None:
                c = st["fill"] if key in ("active", "keycolor") else (136, 136, 136)
            btn.configure(bg=_hex(c), activebackground=_hex(c))
        self._loading = False


# ------------------------------------------------------------------ редактор

class EditorWindow(tk.Toplevel):
    """Редактор: слева найденные моменты, по центру кадр (элементы можно двигать мышкой),
    справа настройки по вкладкам."""

    def __init__(self, app, find):
        super().__init__(app)
        self.app, self.find = app, find
        self.title("Редактор нарезок")
        self.configure(bg=BG)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1400, sw - 30)}x{min(900, sh - 80)}")
        self.minsize(min(1000, sw - 30), min(600, sh - 80))
        self.cw, self.ch = 1080, 1920
        self.cur = None
        self._loading = False
        self._req = 0
        self._lock = threading.Lock()
        self.q = queue.Queue()
        self.orig = {p.id: (p.start, p.end) for p in find.plans}
        self.ctx = None
        self.ctx_sig = None
        self.layers = []
        self.target = "sub"
        self.drag = None
        self.photo = None
        self._build()
        self.after(120, self._poll)
        if find.plans:
            iid = str(find.plans[0].id)
            self.tree.selection_set(iid)
            self._select()

    # ---------------------------------------------------------------- построение
    def _section(self, parent, title):
        fr = ttk.Frame(parent, style="Card.TFrame", padding=(12, 8))
        fr.pack(fill="x", pady=(0, 8))
        ttk.Label(fr, text=title, style="Head.TLabel").grid(row=0, column=0, columnspan=6,
                                                            sticky="w", pady=(0, 6))
        return fr

    def _combo(self, parent, var, pairs, row, col, width=22, colspan=1, cmd=None):
        cb = ttk.Combobox(parent, textvariable=var, state="readonly", width=width,
                          values=[l for _, l in pairs])
        cb.grid(row=row, column=col, columnspan=colspan, sticky="w", padx=(0, 12), pady=2)
        cb.bind("<<ComboboxSelected>>", lambda e: (cmd or self._apply)())
        return cb

    def _build(self):
        sf = ScrollFrame(self, horizontal=True)
        sf.pack(fill="both", expand=True)
        root = ttk.Frame(sf.inner, padding=12)
        root.pack(fill="both", expand=True)
        root.columnconfigure(2, weight=1)
        root.rowconfigure(0, weight=1)

        # --- слева: список моментов
        left = ttk.Frame(root)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        ttk.Label(left, text="Найденные моменты", font=FONT_H).pack(anchor="w")
        ttk.Label(left, text="Нажми на галочку, чтобы включить или выключить нарезку.",
                  foreground=MUTED, wraplength=330).pack(anchor="w", pady=(0, 6))
        cols = ("use", "n", "title", "time", "len", "score")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", height=24, selectmode="browse")
        for c, text, w in (("use", "✔", 30), ("n", "№", 30), ("title", "Название", 110),
                           ("time", "Время", 62), ("len", "Длина", 52), ("score", "Оценка", 54)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, anchor="center" if c != "title" else "w", stretch=False)
        self.tree.pack(side="left", fill="y")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        for p in self.find.plans:
            self.tree.insert("", "end", iid=str(p.id), values=self._row(p))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._select())
        self.tree.bind("<Button-1>", self._on_click)

        # --- по центру: кадр
        mid = ttk.Frame(root)
        mid.grid(row=0, column=1, sticky="n", padx=(0, 12))
        self.canvas = tk.Canvas(mid, width=PREV_W, height=PREV_H, bg="#000", highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        ttk.Label(mid, text="Нажми на субтитры, текст или баннер и перетащи мышкой.",
                  foreground=MUTED, wraplength=PREV_W).pack(anchor="w", pady=(6, 0))
        ttk.Label(mid, text="Момент кадра").pack(anchor="w", pady=(6, 0))
        self.v_moment = tk.DoubleVar(value=0.0)
        self.moment = ttk.Scale(mid, from_=0, to=10, variable=self.v_moment, length=PREV_W)
        self.moment.pack(anchor="w")
        self.moment.bind("<ButtonRelease-1>", lambda e: self._ensure_base(force=True))
        self.status = ttk.Label(mid, text="", foreground=MUTED, wraplength=PREV_W)
        self.status.pack(anchor="w", pady=(6, 0))

        # --- справа: вкладки
        right = ttk.Frame(root)
        right.grid(row=0, column=2, sticky="nsew")
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True)
        self.tab_view = ttk.Frame(self.nb, padding=8)
        self.tab_subs = ttk.Frame(self.nb, padding=8)
        self.tab_items = ttk.Frame(self.nb, padding=8)
        self.tab_time = ttk.Frame(self.nb, padding=8)
        self.nb.add(self.tab_view, text="Оценка и вид")
        self.nb.add(self.tab_subs, text="Субтитры")
        self.nb.add(self.tab_items, text="Тексты и баннеры")
        self.nb.add(self.tab_time, text="Звук и время")
        self._build_view()
        self._build_subs()
        self._build_items()
        self._build_time()

        acts = ttk.Frame(right)
        acts.pack(fill="x", pady=(8, 0))
        ttk.Button(acts, text="Обновить кадр", command=lambda: self._ensure_base(force=True)).pack(
            side="left")
        ttk.Button(acts, text="Смотреть момент", command=self._watch_raw).pack(side="left", padx=6)
        ttk.Button(acts, text="Смотреть нарезку", command=self._watch_clip).pack(side="left")
        ttk.Button(acts, text="Применить ко всем", command=self._apply_all).pack(side="left", padx=6)
        bottom = ttk.Frame(root)
        bottom.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Button(bottom, text="Собрать zip", style="Big.TButton", command=self._build_zip).pack(
            side="right")
        ttk.Button(bottom, text="Закрыть (можно открыть снова)", command=self.destroy).pack(
            side="right", padx=10)
        ttk.Label(bottom, text="Оценки и типы приблизительные: смотри нарезки глазами перед выкладкой.",
                  foreground=MUTED).pack(side="left")

    def _build_view(self):
        self.yt_view_sec = ttk.Frame(self.tab_view, style="Card.TFrame", padding=(12, 8))
        ttk.Label(self.yt_view_sec, text="Нарезка для YouTube", style="Head.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(self.yt_view_sec, text="Кадр берётся как на стриме и вписывается в Full HD. Здесь "
                  "главное: границы игры (вкладка «Звук и время»), субтитры, тексты и баннеры. "
                  "Вступление и концовка добавляются при сборке, если они выбраны в главном окне.",
                  style="Muted.TLabel", wraplength=520).grid(row=1, column=0, sticky="w", pady=(6, 0))
        sec = self._section(self.tab_view, "Оценка нарезки (1–100)")
        self.score_sec = sec
        self.bars = tk.Canvas(sec, width=520, height=110, bg=PANEL, highlightthickness=0)
        self.bars.grid(row=1, column=0, columnspan=6, sticky="w")
        self.note = ttk.Label(sec, text="", style="Muted.TLabel", wraplength=520)
        self.note.grid(row=2, column=0, columnspan=6, sticky="w")
        ttk.Button(sec, text="Оценить заново", command=self._rescore).grid(row=3, column=0,
                                                                            sticky="w", pady=(6, 0))
        sec = self._section(self.tab_view, "Вид")
        self.view_sec = sec
        self.v_cam_on, self.v_game_on = tk.BooleanVar(), tk.BooleanVar()
        ttk.Checkbutton(sec, text="Вебка", variable=self.v_cam_on, command=self._apply).grid(
            row=1, column=0, sticky="w", padx=(0, 12))
        ttk.Checkbutton(sec, text="Игра", variable=self.v_game_on, command=self._apply).grid(
            row=1, column=1, sticky="w", padx=(0, 12))
        self.v_cam_pos, self.v_bg = tk.StringVar(), tk.StringVar()
        self._combo(sec, self.v_cam_pos, CAM_POS, 1, 2, 16)
        ttk.Label(sec, text="Фон", style="Card.TLabel").grid(row=2, column=0, sticky="w")
        self._combo(sec, self.v_bg, BG_MODES, 2, 1, 22, 2)

    def _build_subs(self):
        top = ttk.Frame(self.tab_subs, style="Card.TFrame", padding=(12, 8))
        top.pack(fill="x", pady=(0, 8))
        self.v_sub_on = tk.BooleanVar()
        ttk.Checkbutton(top, text="Показывать субтитры", variable=self.v_sub_on,
                        command=self._apply_overlay).grid(row=0, column=0, sticky="w", padx=(0, 16))
        ttk.Label(top, text="Анимация", style="Card.TLabel").grid(row=0, column=1, sticky="w",
                                                                   padx=(0, 6))
        self.v_sub_anim = tk.StringVar()
        self._combo(top, self.v_sub_anim, SUB_ANIMS, 0, 2, 18, cmd=self._apply_overlay)
        ttk.Label(top, text="Расположение", style="Card.TLabel").grid(row=1, column=0, sticky="w",
                                                                       pady=(6, 0))
        self.v_sub_pos = tk.StringVar()
        self._combo(top, self.v_sub_pos, SUB_POS, 1, 1, 26, 2, cmd=self._sub_pos_changed)
        ttk.Label(top, text="X", style="Card.TLabel").grid(row=2, column=0, sticky="e", pady=(6, 0))
        self.v_sub_x, self.v_sub_y = tk.StringVar(), tk.StringVar()
        self.sp_sub_x = ttk.Spinbox(top, from_=-300, to=1400, increment=10, width=7,
                                    textvariable=self.v_sub_x, command=self._sub_xy_changed)
        self.sp_sub_x.grid(row=2, column=1, sticky="w", pady=(6, 0))
        ttk.Label(top, text="Y", style="Card.TLabel").grid(row=2, column=2, sticky="e", pady=(6, 0))
        self.sp_sub_y = ttk.Spinbox(top, from_=-300, to=2300, increment=10, width=7,
                                    textvariable=self.v_sub_y, command=self._sub_xy_changed)
        self.sp_sub_y.grid(row=2, column=3, sticky="w", pady=(6, 0))
        for sp in (self.sp_sub_x, self.sp_sub_y):
            sp.bind("<Return>", lambda e: self._sub_xy_changed())
            sp.bind("<FocusOut>", lambda e: self._sub_xy_changed())
        ttk.Button(top, text="По центру", command=self._sub_center_x).grid(row=2, column=4, padx=8,
                                                                          pady=(6, 0))
        ttk.Button(top, text="Править текст…", command=self._edit_text).grid(row=0, column=3,
                                                                           columnspan=2, padx=8)
        self.sub_note = ttk.Label(top, text="", style="Muted.TLabel", wraplength=520)
        self.sub_note.grid(row=3, column=0, columnspan=6, sticky="w", pady=(6, 0))
        sec = self._section(self.tab_subs, "Стиль субтитров")
        self.sub_style_panel = StylePanel(
            sec, lambda: (self.cur.sub_style, self.cur.sub_over), self._set_sub_style,
            self._apply_overlay)
        self.sub_style_panel.grid(row=1, column=0, columnspan=6, sticky="w")

    def _set_sub_style(self, preset, over):
        self.cur.sub_style, self.cur.sub_over = preset, over

    def _build_items(self):
        sec = self._section(self.tab_items, "Тексты и баннеры этой нарезки")
        self.elem_list = tk.Listbox(sec, height=5, width=46, bg=FIELD, fg=FG, relief="flat",
                                    highlightthickness=0, selectbackground=ACCENT,
                                    exportselection=False)
        self.elem_list.grid(row=1, column=0, columnspan=4, sticky="w")
        self.elem_list.bind("<<ListboxSelect>>", lambda e: self._elem_selected())
        row = ttk.Frame(sec, style="Card.TFrame")
        row.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Button(row, text="+ Текст", command=self._add_text).pack(side="left")
        ttk.Button(row, text="+ Баннер или фото…", command=self._add_banner).pack(side="left", padx=6)
        ttk.Button(row, text="Показать / скрыть", command=self._toggle_elem).pack(side="left")
        ttk.Button(row, text="Удалить", command=self._del_elem).pack(side="left", padx=6)

        # --- управление текстом
        self.text_frame = ttk.Frame(self.tab_items, style="Card.TFrame", padding=(12, 8))
        ttk.Label(self.text_frame, text="Текст", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.v_t_text = tk.StringVar()
        self.t_entry = ttk.Entry(self.text_frame, textvariable=self.v_t_text, width=40)
        self.t_entry.grid(row=0, column=1, columnspan=4, sticky="w", padx=6)
        enable_clipboard(self.t_entry)
        self.t_entry.bind("<KeyRelease>", lambda e: self._text_changed())
        self.v_t_x, self.v_t_y = tk.StringVar(), tk.StringVar()
        self._xy_row(self.text_frame, 1, self.v_t_x, self.v_t_y, self._text_xy_changed)
        self.text_style_panel = StylePanel(
            self.text_frame, self._text_state, self._set_text_state, self._apply_overlay,
            show_words=False)
        self.text_style_panel.grid(row=2, column=0, columnspan=6, sticky="w", pady=(6, 0))

        # --- управление баннером
        self.banner_frame = ttk.Frame(self.tab_items, style="Card.TFrame", padding=(12, 8))
        self.b_name = ttk.Label(self.banner_frame, text="", style="Card.TLabel")
        self.b_name.grid(row=0, column=0, columnspan=6, sticky="w")
        self.s_b_size = self._b_scale(1, "Размер, % ширины", 5, 160, "size")
        self.s_b_rot = self._b_scale(2, "Поворот, градусы", -180, 180, "rot")
        self.s_b_op = self._b_scale(3, "Прозрачность, %", 5, 100, "opacity")
        row = ttk.Frame(self.banner_frame, style="Card.TFrame")
        row.grid(row=4, column=0, columnspan=6, sticky="w", pady=(4, 0))
        ttk.Button(row, text="↺ 90°", command=lambda: self._b_rotate(-90)).pack(side="left")
        ttk.Button(row, text="↻ 90°", command=lambda: self._b_rotate(90)).pack(side="left", padx=6)
        self.v_b_fh, self.v_b_fv = tk.BooleanVar(), tk.BooleanVar()
        ttk.Checkbutton(row, text="Отзеркалить по горизонтали", variable=self.v_b_fh,
                        command=self._banner_flags).pack(side="left", padx=(10, 0))
        ttk.Checkbutton(row, text="По вертикали", variable=self.v_b_fv,
                        command=self._banner_flags).pack(side="left", padx=(10, 0))
        self.v_b_x, self.v_b_y = tk.StringVar(), tk.StringVar()
        self._xy_row(self.banner_frame, 5, self.v_b_x, self.v_b_y, self._banner_xy_changed)

    def _b_scale(self, r, text, lo, hi, key):
        ttk.Label(self.banner_frame, text=text, style="Card.TLabel").grid(row=r, column=0,
                                                                          sticky="w", pady=2)
        sc = ttk.Scale(self.banner_frame, from_=lo, to=hi, length=230,
                       command=lambda v, k=key: self._banner_scale(k, float(v)))
        sc.grid(row=r, column=1, columnspan=3, sticky="w", padx=8)
        lab = ttk.Label(self.banner_frame, text="", style="Muted.TLabel", width=5)
        lab.grid(row=r, column=4, sticky="w")
        sc._lab = lab
        return sc

    def _xy_row(self, parent, row, vx, vy, cmd):
        ttk.Label(parent, text="X", style="Card.TLabel").grid(row=row, column=0, sticky="e", pady=4)
        sx = ttk.Spinbox(parent, from_=-400, to=1500, increment=10, width=7, textvariable=vx, command=cmd)
        sx.grid(row=row, column=1, sticky="w", padx=6)
        ttk.Label(parent, text="Y", style="Card.TLabel").grid(row=row, column=2, sticky="e")
        sy = ttk.Spinbox(parent, from_=-400, to=2400, increment=10, width=7, textvariable=vy, command=cmd)
        sy.grid(row=row, column=3, sticky="w", padx=6)
        for sp in (sx, sy):
            sp.bind("<Return>", lambda e: cmd())
            sp.bind("<FocusOut>", lambda e: cmd())
        ttk.Button(parent, text="По центру", command=lambda: (vx.set(str(int(self.cw / 2))), cmd())).grid(
            row=row, column=4, padx=6)

    def _build_time(self):
        sec = self._section(self.tab_time, "Звук")
        ttk.Label(sec, text="Громкость", style="Card.TLabel").grid(row=1, column=0, sticky="w")
        self.v_volume = tk.DoubleVar(value=100)
        self.vol_scale = ttk.Scale(sec, from_=0, to=200, variable=self.v_volume, length=220,
                                   command=lambda v: self.vol_label.configure(text=f"{int(float(v))}%"))
        self.vol_scale.grid(row=1, column=1, sticky="w", padx=8)
        self.vol_scale.bind("<ButtonRelease-1>", lambda e: self._apply())
        self.vol_label = ttk.Label(sec, text="100%", style="Card.TLabel", width=6)
        self.vol_label.grid(row=1, column=2, sticky="w")
        ttk.Label(sec, text="Тишина", style="Card.TLabel").grid(row=2, column=0, sticky="w")
        self.v_silence = tk.StringVar()
        self._combo(sec, self.v_silence, SILENCE_MODES, 2, 1, 22)
        sec = self._section(self.tab_time, "Границы нарезки")
        ttk.Label(sec, text="Время на стриме, формат Ч:ММ:СС. Можно сократить или растянуть нарезку "
                  "в любую сторону.", style="Muted.TLabel", wraplength=520).grid(
            row=1, column=0, columnspan=6, sticky="w", pady=(0, 6))
        self.v_start, self.v_end = tk.StringVar(), tk.StringVar()
        for r, (title, var, which) in enumerate((("Начало", self.v_start, "start"),
                                                 ("Конец", self.v_end, "end")), start=0):
            ttk.Label(sec, text=title, style="Card.TLabel").grid(row=2 + r * 2, column=0, sticky="w")
            ent = ttk.Entry(sec, textvariable=var, width=10)
            ent.grid(row=2 + r * 2, column=1, sticky="w", padx=6)
            enable_clipboard(ent)
            ent.bind("<Return>", lambda e: self._apply_range())
            ent.bind("<FocusOut>", lambda e: self._apply_range())
            row = ttk.Frame(sec, style="Card.TFrame")
            row.grid(row=3 + r * 2, column=0, columnspan=6, sticky="w", pady=(2, 8))
            for label, delta in (("−5 мин", -300), ("−1 мин", -60), ("−10 с", -10), ("+10 с", 10),
                                 ("+1 мин", 60), ("+5 мин", 300)):
                ttk.Button(row, text=label, width=7,
                           command=lambda w=which, d=delta: self._nudge(w, d)).pack(side="left",
                                                                                    padx=(0, 4))
        self.trim_label = ttk.Label(sec, text="", style="Muted.TLabel")
        self.trim_label.grid(row=6, column=0, columnspan=6, sticky="w")
        row = ttk.Frame(sec, style="Card.TFrame")
        row.grid(row=7, column=0, columnspan=6, sticky="w", pady=(8, 0))
        ttk.Button(row, text="Смотреть начало (40 с)", command=lambda: self._watch_edge("start")).pack(
            side="left")
        ttk.Button(row, text="Смотреть конец (40 с)", command=lambda: self._watch_edge("end")).pack(
            side="left", padx=6)
        row2 = ttk.Frame(sec, style="Card.TFrame")
        row2.grid(row=8, column=0, columnspan=6, sticky="w", pady=(6, 0))
        ttk.Button(row2, text="Кадр в начале", command=lambda: self._frame_at("start")).pack(side="left")
        ttk.Button(row2, text="Кадр в конце", command=lambda: self._frame_at("end")).pack(side="left",
                                                                                          padx=6)

    # ---------------------------------------------------------------- границы нарезки
    @staticmethod
    def _hms(t):
        t = int(max(0, t))
        return f"{t // 3600}:{(t % 3600) // 60:02d}:{t % 60:02d}"

    @staticmethod
    def _parse_hms(text):
        text = (text or "").strip().replace(",", ".")
        if not text:
            return None
        try:
            parts = [float(x) for x in text.split(":")]
        except ValueError:
            return None
        if len(parts) > 3:
            return None
        sec = 0.0
        for x in parts:
            sec = sec * 60 + x
        return sec

    def _fill_time_fields(self):
        p = self.cur
        self.v_start.set(self._hms(p.start))
        self.v_end.set(self._hms(p.end))
        self.trim_label.configure(text=f"Длина нарезки: {self._hms(p.length)}")

    def _nudge(self, which, delta):
        if not self.cur:
            return
        p = self.cur
        if which == "start":
            self._set_range(p.start + delta, p.end)
        else:
            self._set_range(p.start, p.end + delta)

    def _apply_range(self):
        if self._loading or not self.cur:
            return
        a, b = self._parse_hms(self.v_start.get()), self._parse_hms(self.v_end.get())
        if a is None or b is None:
            self._fill_time_fields()
            return
        self._set_range(a, b)

    def _set_range(self, a, b):
        p = self.cur
        dur = self.find.duration
        a = max(0.0, min(a, dur - 3.0))
        b = min(dur, max(b, a + 3.0))
        if abs(a - p.start) < 0.01 and abs(b - p.end) < 0.01:
            self._fill_time_fields()
            return
        if p.fmt == "tiktok" and (a < p.cov0 - 0.01 or b > p.cov1 + 0.01):
            self.status.configure(text="Распознаю речь в добавленной части…")
            plan, settings = p, self.app.settings

            def work():
                from . import pipeline
                from .ffutil import CancelToken
                try:
                    pipeline.extend_coverage(self.find, plan, a, b, settings, lambda m: None,
                                             CancelToken())
                    self.q.put(("range", 0, (plan, a, b)))
                except Exception as e:  # noqa: BLE001
                    self.q.put(("err", 0, str(e)))

            threading.Thread(target=work, daemon=True).start()
            return
        self._commit_range(p, a, b)

    def _commit_range(self, p, a, b):
        from . import pipeline
        p.start, p.end = a, b
        pipeline.rescore(p, self.find.feat)
        self._update_row(p)
        if self.cur is p:
            self._fill_time_fields()
            self._after_change()
            self.moment.configure(to=max(1.0, p.length - 0.2))
            self.status.configure(text="")
            self._ensure_base(force=True)

    def _watch_edge(self, which):
        if not self.cur:
            return
        p = self.cur
        a, b = (p.start, min(p.end, p.start + 40)) if which == "start" else (max(p.start, p.end - 40), p.end)
        self.status.configure(text="Вырезаю фрагмент…")

        def work():
            try:
                out = TMP_DIR / "watch_edge.mp4"
                render.raw_fragment(find_ffmpeg(), self.find.video, a, b, out)
                self.q.put(("play", 0, out))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", 0, str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _frame_at(self, which):
        if not self.cur:
            return
        p = self.cur
        self.v_moment.set(0.0 if which == "start" else max(0.0, p.length - 0.5))
        self._ensure_base(force=True)

    # ---------------------------------------------------------------- список моментов
    def _row(self, p):
        return ("✔" if p.include else "", p.id, p.title, fmt_time(p.start), f"{int(p.length)} с",
                p.quality.get("overall", ""))

    def _update_row(self, p):
        self.tree.item(str(p.id), values=self._row(p))

    def _on_click(self, e):
        if self.tree.identify_region(e.x, e.y) != "cell":
            return None
        if self.tree.identify_column(e.x) != "#1":
            return None
        iid = self.tree.identify_row(e.y)
        if not iid:
            return None
        p = self._plan(iid)
        p.include = not p.include
        self._update_row(p)
        return "break"

    def _plan(self, iid):
        return next(p for p in self.find.plans if str(p.id) == str(iid))

    def _select(self):
        sel = self.tree.selection()
        if not sel:
            return
        self.cur = self._plan(sel[0])
        self.target = "sub"
        self.ctx_sig = None
        self._load(self.cur)
        self._ensure_base(force=True)

    # ---------------------------------------------------------------- план <-> элементы
    def _load(self, p):
        self._loading = True
        self.v_cam_on.set(p.cam_on)
        self.v_game_on.set(p.game_on)
        self.v_cam_pos.set(label_of(CAM_POS, p.cam_pos))
        self.v_bg.set(label_of(BG_MODES, p.bg_mode))
        self.v_sub_on.set(p.sub_on)
        self.v_sub_anim.set(label_of(SUB_ANIMS, p.sub_anim))
        self.v_sub_pos.set(label_of(SUB_POS, p.sub_pos))
        self.v_volume.set(p.volume)
        self.vol_label.configure(text=f"{int(p.volume)}%")
        self.v_silence.set(label_of(SILENCE_MODES, p.silence))
        self._fill_time_fields()
        self._set_canvas_for(p)
        self.moment.configure(to=max(1.0, p.length - 0.2))
        self.v_moment.set(min(p.length * 0.4, p.length - 0.3))
        self._loading = False
        self.sub_style_panel.reload()
        self._refresh_elements()
        self._after_change()

    def _set_canvas_for(self, p):
        self.cw, self.ch = canvas_size(p.fmt)
        self.canvas.configure(width=int(self.cw * K), height=int(self.ch * K))
        for w in (self.score_sec, self.view_sec, self.yt_view_sec):
            w.pack_forget()
        if p.fmt == "youtube":
            self.yt_view_sec.pack(fill="x", pady=(0, 8))
            self.sub_note.configure(text="Для YouTube субтитры распознаются при сборке архива. Для "
                                         "часовой игры это долго, поэтому они выключены по умолчанию.")
        else:
            self.score_sec.pack(fill="x", pady=(0, 8))
            self.view_sec.pack(fill="x", pady=(0, 8))
            self.sub_note.configure(text="")

    def _after_change(self):
        p = self.cur
        self._draw_bars(p.quality)
        notes = [t for t in (p.note, p.ai_note) if t]
        self.note.configure(text="  ".join(notes))
        self.trim_label.configure(text=f"Длина нарезки: {self._hms(p.length)}")

    def _apply(self):
        """Настройки, меняющие сам кадр (вебка, игра, фон) и звук."""
        if self._loading or not self.cur:
            return
        p = self.cur
        p.cam_on, p.game_on = self.v_cam_on.get(), self.v_game_on.get()
        p.cam_pos = key_of(CAM_POS, self.v_cam_pos.get())
        p.bg_mode = key_of(BG_MODES, self.v_bg.get())
        p.volume = int(self.v_volume.get())
        p.silence = key_of(SILENCE_MODES, self.v_silence.get())
        self._ensure_base()

    def _apply_overlay(self):
        """Настройки субтитров, текстов и баннеров: кадр пересобираем сразу, без ffmpeg."""
        if self._loading or not self.cur:
            return
        p = self.cur
        p.sub_on = self.v_sub_on.get()
        p.sub_anim = key_of(SUB_ANIMS, self.v_sub_anim.get())
        self._recompose()

    def _rescore(self):
        if not self.cur:
            return
        from . import pipeline
        pipeline.rescore(self.cur, self.find.feat)
        self._update_row(self.cur)
        self._after_change()

    def _apply_all(self):
        if not self.cur:
            return
        c = self.cur
        for p in self.find.plans:
            for name in ("cam_on", "game_on", "cam_pos", "bg_mode", "sub_on", "sub_style", "sub_anim",
                         "sub_pos", "volume", "silence"):
                setattr(p, name, getattr(c, name))
            p.sub_over = copy.deepcopy(c.sub_over)
            p.sub_xy = list(c.sub_xy) if c.sub_xy else None
            p.texts = copy.deepcopy(c.texts)
            p.banners = copy.deepcopy(c.banners)
        self.status.configure(text="Настройки применены ко всем нарезкам.")
        self._ensure_base(force=True)

    def _edit_text(self):
        if not self.cur:
            return

        def done():
            self._rescore()
            self._recompose()

        TextEditDialog(self, self.cur, done)

    # ---------------------------------------------------------------- субтитры: положение
    def _sub_pos_changed(self):
        if self._loading or not self.cur:
            return
        p = self.cur
        p.sub_pos = key_of(SUB_POS, self.v_sub_pos.get())
        if p.sub_pos == "custom" and not p.sub_xy:
            cx, cy = self._layer_center("sub") or (self.cw / 2, self.ch * 0.6)
            p.sub_xy = [cx, cy]
        self._ensure_base()
        self._recompose()

    def _sub_xy_changed(self):
        if self._loading or not self.cur:
            return
        p = self.cur
        x = parse_number(self.v_sub_x.get())
        y = parse_number(self.v_sub_y.get())
        if x is None or y is None:
            return
        p.sub_pos = "custom"
        p.sub_xy = [x, y]
        self._loading = True
        self.v_sub_pos.set(label_of(SUB_POS, "custom"))
        self._loading = False
        self._recompose()

    def _sub_center_x(self):
        if not self.cur:
            return
        cy = parse_number(self.v_sub_y.get(), 1000.0)
        self.v_sub_x.set(str(int(self.cw / 2)))
        self.cur.sub_pos, self.cur.sub_xy = "custom", [self.cw / 2.0, cy]
        self._recompose()

    # ---------------------------------------------------------------- тексты и баннеры
    def _elements(self):
        p = self.cur
        out = []
        for i, t in enumerate(p.texts):
            out.append((f"text:{i}", ("✔ " if t.get("on", True) else "✖ ") +
                        f"Текст {i + 1}: {t.get('text', '')[:26]}"))
        for i, b in enumerate(p.banners):
            out.append((f"banner:{i}", ("✔ " if b.get("on", True) else "✖ ") +
                        f"Баннер {i + 1}: {os.path.basename(b.get('path', ''))[:24]}"))
        return out

    def _refresh_elements(self, select=None):
        self.elem_keys = []
        self.elem_list.delete(0, "end")
        for key, label in self._elements():
            self.elem_keys.append(key)
            self.elem_list.insert("end", label)
        if select in self.elem_keys:
            self.elem_list.selection_set(self.elem_keys.index(select))
        self._show_elem_controls()

    def _elem_selected(self):
        sel = self.elem_list.curselection()
        if not sel:
            return
        self.target = self.elem_keys[sel[0]]
        self._show_elem_controls()
        self._recompose()

    def _item(self, key=None):
        key = key or self.target
        if not key or key == "sub":
            return None
        kind, i = key.split(":")
        lst = self.cur.texts if kind == "text" else self.cur.banners
        i = int(i)
        return lst[i] if i < len(lst) else None

    def _show_elem_controls(self):
        self.text_frame.pack_forget()
        self.banner_frame.pack_forget()
        item = self._item()
        if item is None:
            return
        self._loading = True
        if item["kind"] == "text":
            self.v_t_text.set(item["text"])
            self.v_t_x.set(str(int(item["cx"])))
            self.v_t_y.set(str(int(item["cy"])))
            self.text_frame.pack(fill="x")
        else:
            self.b_name.configure(text=os.path.basename(item["path"]))
            for sc, val in ((self.s_b_size, item["size"]), (self.s_b_rot, item["rot"]),
                            (self.s_b_op, item["opacity"])):
                sc.set(val)
                sc._lab.configure(text=str(int(val)))
            self.v_b_fh.set(item["flip_h"])
            self.v_b_fv.set(item["flip_v"])
            self.v_b_x.set(str(int(item["cx"])))
            self.v_b_y.set(str(int(item["cy"])))
            self.banner_frame.pack(fill="x")
        self._loading = False
        if item["kind"] == "text":
            self.text_style_panel.reload()

    def _text_state(self):
        item = self._item()
        if item is None or item["kind"] != "text":
            return ("game", {})
        return item["style"], item["over"]

    def _set_text_state(self, preset, over):
        item = self._item()
        if item is not None and item["kind"] == "text":
            item["style"], item["over"] = preset, over

    def _add_text(self):
        if not self.cur:
            return
        base_y = 260 if self.cur.fmt == "tiktok" else 110
        self.cur.texts.append(new_text_item("Заголовок", cy=base_y + 120 * (len(self.cur.texts) % 4),
                                            cx=self.cw / 2))
        key = f"text:{len(self.cur.texts) - 1}"
        self.target = key
        self._refresh_elements(select=key)
        self._recompose()

    def _add_banner(self):
        if not self.cur:
            return
        path = filedialog.askopenfilename(
            parent=self, title="Баннер или фото",
            filetypes=[("Картинки", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            ASSETS_DIR.mkdir(parents=True, exist_ok=True)
            dst = ASSETS_DIR / f"banner_{int(time.time() * 1000)}{Path(path).suffix.lower()}"
            shutil.copy2(path, dst)
            Image.open(dst).verify()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Баннер", f"Не получилось открыть картинку.\n{e}", parent=self)
            return
        yt = self.cur.fmt == "youtube"
        self.cur.banners.append(new_banner_item(dst, cy=(self.ch * 0.8 if yt else 1500),
                                                cx=(self.cw * 0.15 if yt else self.cw / 2)))
        key = f"banner:{len(self.cur.banners) - 1}"
        self.target = key
        self._refresh_elements(select=key)
        self._recompose()

    def _toggle_elem(self):
        item = self._item()
        if item is None:
            return
        item["on"] = not item.get("on", True)
        self._refresh_elements(select=self.target)
        self._recompose()

    def _del_elem(self):
        item = self._item()
        if item is None:
            return
        kind, i = self.target.split(":")
        (self.cur.texts if kind == "text" else self.cur.banners).pop(int(i))
        self.target = "sub"
        self._refresh_elements()
        self._recompose()

    def _text_changed(self):
        item = self._item()
        if self._loading or item is None or item["kind"] != "text":
            return
        item["text"] = self.v_t_text.get()
        self._refresh_elements(select=self.target)
        self._recompose()

    def _text_xy_changed(self):
        item = self._item()
        if self._loading or item is None or item["kind"] != "text":
            return
        x, y = parse_number(self.v_t_x.get()), parse_number(self.v_t_y.get())
        if x is None or y is None:
            return
        item["cx"], item["cy"] = x, y
        self._recompose()

    def _banner_xy_changed(self):
        item = self._item()
        if self._loading or item is None or item["kind"] != "banner":
            return
        x, y = parse_number(self.v_b_x.get()), parse_number(self.v_b_y.get())
        if x is None or y is None:
            return
        item["cx"], item["cy"] = x, y
        self._recompose()

    def _banner_scale(self, key, v):
        item = self._item()
        if self._loading or item is None or item["kind"] != "banner":
            return
        item[key] = int(round(v))
        {"size": self.s_b_size, "rot": self.s_b_rot, "opacity": self.s_b_op}[key]._lab.configure(
            text=str(int(round(v))))
        self._recompose()

    def _b_rotate(self, delta):
        item = self._item()
        if item is None or item["kind"] != "banner":
            return
        r = int(item["rot"]) + delta
        r = (r + 180) % 360 - 180
        item["rot"] = r
        self.s_b_rot.set(r)
        self.s_b_rot._lab.configure(text=str(r))
        self._recompose()

    def _banner_flags(self):
        item = self._item()
        if self._loading or item is None or item["kind"] != "banner":
            return
        item["flip_h"], item["flip_v"] = bool(self.v_b_fh.get()), bool(self.v_b_fv.get())
        self._recompose()

    # ---------------------------------------------------------------- кадр: сборка и показ
    def _base_sig(self):
        p = self.cur
        return (p.id, round(float(self.v_moment.get()), 2), p.cam_on, p.game_on, p.cam_pos, p.bg_mode,
                tuple(p.cam_rect or ()), p.fallback_full, round(p.start, 2),
                bool(p.sub_on and p.sub_pos == "auto"))

    def _ensure_base(self, force=False):
        if not self.cur or self._loading:
            return
        sig = self._base_sig()
        if not force and sig == self.ctx_sig and self.ctx is not None:
            self._recompose()
            return
        self._req += 1
        req, plan, t_rel = self._req, self.cur, float(self.v_moment.get())
        self.status.configure(text="Собираю кадр…")

        def work():
            try:
                with self._lock:
                    ctx = render.render_base(find_ffmpeg(), self.find.video, plan, self.app.settings,
                                             self.find.info, t_rel, TMP_DIR)
                self.q.put(("base", req, (ctx, sig)))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", req, str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _bbox(self, lay):
        bb = lay["img"].getchannel("A").getbbox()
        if not bb:
            return None
        return (lay["x"] + bb[0], lay["y"] + bb[1], lay["x"] + bb[2], lay["y"] + bb[3])

    def _recompose(self):
        if not self.cur or self.ctx is None:
            return
        try:
            self.layers = render.build_layers(self.cur, self.app.settings, self.ctx,
                                              float(self.v_moment.get()))
        except Exception as e:  # noqa: BLE001
            self.status.configure(text="Ошибка: " + str(e)[:200])
            return
        for lay in self.layers:
            lay["bbox"] = self._bbox(lay)
        self.full = render.composite(self.ctx["base"], self.layers)
        self._show(self.full)
        self._sync_xy_fields()

    def _show(self, img, bbox=None):
        small = img.resize((int(self.cw * K), int(self.ch * K)), Image.BILINEAR).convert("RGB")
        self.photo = ImageTk.PhotoImage(small)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        if bbox is None:
            for lay in self.layers:
                if lay["id"] == self.target:
                    bbox = lay.get("bbox")
        if bbox:
            self.canvas.create_rectangle(bbox[0] * K - 2, bbox[1] * K - 2, bbox[2] * K + 2,
                                         bbox[3] * K + 2, outline="#00e5ff", dash=(5, 3), width=2)

    def _layer_center(self, lid):
        for lay in self.layers:
            if lay["id"] == lid:
                return lay["x"] + lay["img"].width / 2.0, lay["y"] + lay["img"].height / 2.0
        return None

    def _sync_xy_fields(self):
        """Показывает в полях X и Y, где сейчас субтитры, текст или баннер."""
        self._loading = True
        c = self._layer_center("sub")
        if c:
            self.v_sub_x.set(str(int(c[0])))
            self.v_sub_y.set(str(int(c[1])))
        item = self._item()
        if item is not None:
            if item["kind"] == "text":
                self.v_t_x.set(str(int(item["cx"])))
                self.v_t_y.set(str(int(item["cy"])))
            else:
                self.v_b_x.set(str(int(item["cx"])))
                self.v_b_y.set(str(int(item["cy"])))
        self._loading = False

    # ---------------------------------------------------------------- перетаскивание мышкой
    def _press(self, e):
        if not self.layers:
            return
        px, py = e.x / K, e.y / K
        hit = None
        for lay in reversed(self.layers):
            bb = lay.get("bbox")
            if lay["id"] != "handle" and bb and bb[0] <= px <= bb[2] and bb[1] <= py <= bb[3]:
                hit = lay["id"]
                break
        if hit is not None and hit != self.target:
            self.target = hit
            if hit == "sub":
                self.nb.select(self.tab_subs)
            else:
                self.nb.select(self.tab_items)
                self._refresh_elements(select=hit)
        lay = next((l for l in self.layers if l["id"] == self.target), None)
        if lay is None:
            return
        center = (lay["x"] + lay["img"].width / 2.0, lay["y"] + lay["img"].height / 2.0)
        self.drag = {"lay": lay, "off": (px - center[0], py - center[1]),
                     "under": render.composite(self.ctx["base"], self.layers, skip=lay["id"]),
                     "bb_off": lay.get("bbox")}

    def _motion(self, e):
        d = self.drag
        if not d:
            return
        lay = d["lay"]
        w, h = lay["img"].width, lay["img"].height
        cx = e.x / K - d["off"][0]
        cy = e.y / K - d["off"][1]
        if abs(cx - self.cw / 2) < 14:
            cx = self.cw / 2.0
        bb = d["bb_off"]
        if bb:   # держим видимую часть внутри кадра
            lx, ly = bb[0] - lay["x"], bb[1] - lay["y"]
            rx, ry = bb[2] - lay["x"], bb[3] - lay["y"]
            cx = min(max(cx, 16 - (lx - w / 2.0)), self.cw - 16 - (rx - w / 2.0))
            cy = min(max(cy, 16 - (ly - h / 2.0)), self.ch - 16 - (ry - h / 2.0))
        d["cx"], d["cy"] = cx, cy
        x, y = int(cx - w / 2.0), int(cy - h / 2.0)
        img = d["under"].copy()
        render.paste_layer(img, lay["img"], x, y)
        box = None
        if bb:
            box = (x + bb[0] - lay["x"], y + bb[1] - lay["y"], x + bb[2] - lay["x"], y + bb[3] - lay["y"])
        self._show(img, box)

    def _release(self, _e):
        d = self.drag
        self.drag = None
        if not d or "cx" not in d:
            return
        cx, cy = d["cx"], d["cy"]
        tid = d["lay"]["id"]
        if tid == "sub":
            self.cur.sub_pos, self.cur.sub_xy = "custom", [cx, cy]
            self._loading = True
            self.v_sub_pos.set(label_of(SUB_POS, "custom"))
            self._loading = False
        else:
            item = self._item(tid)
            if item is not None:
                item["cx"], item["cy"] = cx, cy
        self._recompose()

    # ---------------------------------------------------------------- оценка (полоски)
    def _draw_bars(self, q):
        c = self.bars
        c.delete("all")
        rows = (("Первые секунды", q.get("hook", 0)), ("Эмоциональность", q.get("emotion", 0)),
                ("Понятно без контекста", q.get("clarity", 0)), ("Общая оценка", q.get("overall", 0)))
        for i, (name, val) in enumerate(rows):
            y = 6 + i * 26
            color = OK if val >= 70 else (WARN if val >= 40 else "#ff6b6b")
            c.create_text(0, y + 9, text=name, anchor="w", fill=FG, font=("Segoe UI", 10))
            c.create_rectangle(190, y, 190 + 270, y + 18, fill=FIELD, outline="")
            c.create_rectangle(190, y, 190 + 2.7 * val, y + 18, fill=color, outline="")
            c.create_text(470, y + 9, text=str(val), anchor="w", fill=FG, font=("Segoe UI", 10, "bold"))

    # ---------------------------------------------------------------- просмотр
    def _watch_raw(self):
        if not self.cur:
            return
        p = self.cur
        self.status.configure(text="Вырезаю момент…")

        def work():
            try:
                out = TMP_DIR / "watch_raw.mp4"
                render.raw_fragment(find_ffmpeg(), self.find.video, p.start, p.end, out)
                self.q.put(("play", 0, out))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", 0, str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _watch_clip(self):
        if not self.cur:
            return
        p = self.cur
        if p.fmt == "youtube":      # час видео для просмотра не собираем: только первые 40 секунд
            import copy as _copy
            p = _copy.copy(p)
            p.end = min(p.end, p.start + 40.0)
            p.words = [w for w in p.words if p.start <= w.start < p.end]
        self.status.configure(text="Собираю быстрый просмотр нарезки (это занимает время)…")

        def work():
            from .ffutil import CancelToken
            try:
                out = TMP_DIR / "watch_clip.mp4"
                render.render_clip(find_ffmpeg(), self.find.video, p, self.app.settings, out, TMP_DIR,
                                   CancelToken(), feat=self.find.feat, info=self.find.info, preview=True)
                self.q.put(("play", 0, out))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", 0, str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                kind, req, payload = self.q.get_nowait()
                if kind == "base" and req == self._req:
                    self.ctx, self.ctx_sig = payload
                    self.status.configure(text="")
                    self._recompose()
                elif kind == "range":
                    plan, a, b = payload
                    self._commit_range(plan, a, b)
                elif kind == "play":
                    self.status.configure(text="")
                    open_file(payload)
                elif kind == "err":
                    self.status.configure(text="Ошибка: " + str(payload)[:300])
        except queue.Empty:
            pass
        self.after(120, self._poll)

    def _build_zip(self):
        if not any(p.include for p in self.find.plans):
            messagebox.showinfo("Нарезки", "Не выбрано ни одной нарезки: поставь галочки.", parent=self)
            return
        self.app.start_render(self.find)
        self.destroy()
