"""Окно: мышью расставить вебку, игру и субтитры на готовом кадре."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import config, freelayout, render
from .ffutil import find_ffmpeg

CW, CH = 360, 640
COLORS = {"game": "#7cff4d", "cam": "#00e5ff"}
NAMES = {"game": "Игра", "cam": "Вебка"}


class OutputDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.drag, self.example, self.result = app, None, None, None
        self.title("Расстановка на кадре")
        saved = app.settings["layout"]
        first = freelayout.TEMPLATES["Вебка сверху"]
        self.out = {k: list(v) for k, v in (saved.get("out") or first["out"]).items()}
        self.sub_y = saved.get("sub_y", first["sub_y"])
        left = ttk.Frame(self, padding=12)
        left.pack(side="left")
        self.canvas = tk.Canvas(left, width=CW, height=CH, bg="#111", highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        side = ttk.Frame(self, padding=12)
        side.pack(side="left", fill="y")
        ttk.Label(side, text="Тяни рамку мышью, чтобы передвинуть.\nТяни за правый нижний угол, чтобы изменить размер.\n"
                             "Жёлтая линия: высота субтитров.", wraplength=300).pack(anchor="w", pady=(0, 8))
        for name in freelayout.TEMPLATES:
            ttk.Button(side, text="Шаблон: " + name, command=lambda n=name: self._template(n)).pack(fill="x", pady=2)
        ttk.Button(side, text="Загрузить пример раскладки (картинка)", command=self._example).pack(fill="x", pady=(10, 2))
        ttk.Button(side, text="Предпросмотр на кадре стрима", command=self._preview).pack(fill="x", pady=2)
        ttk.Button(side, text="Сохранить", command=self._save).pack(fill="x", pady=(10, 2))
        ttk.Button(side, text="Вернуть обычную раскладку", command=self._reset).pack(fill="x", pady=2)
        ttk.Button(side, text="Отмена", command=self.destroy).pack(fill="x", pady=2)
        self._draw()

    def _draw(self):
        c = self.canvas
        c.delete("all")
        for picture in (self.result, self.example):
            if picture:
                c.create_image(0, 0, image=picture, anchor="nw")
                break
        for k in ("game", "cam"):
            x, y, w, h = self.out[k]
            c.create_rectangle(x * CW, y * CH, (x + w) * CW, (y + h) * CH, outline=COLORS[k], width=3)
            c.create_text(x * CW + 6, y * CH + 6, text=NAMES[k], fill=COLORS[k], anchor="nw")
            c.create_rectangle((x + w) * CW - 12, (y + h) * CH - 12, (x + w) * CW, (y + h) * CH, fill=COLORS[k])
        c.create_line(0, self.sub_y * CH, CW, self.sub_y * CH, fill="#ffd43b", width=3, dash=(8, 4))

    def _press(self, e):
        self.drag = None
        if abs(e.y - self.sub_y * CH) < 8:
            self.drag = ("sub",)
            return
        for k in ("cam", "game"):
            x, y, w, h = self.out[k]
            if abs(e.x - (x + w) * CW) < 16 and abs(e.y - (y + h) * CH) < 16:
                self.drag = ("size", k)
            elif x * CW <= e.x <= (x + w) * CW and y * CH <= e.y <= (y + h) * CH:
                self.drag = ("move", k, e.x / CW - x, e.y / CH - y)
            if self.drag:
                return

    def _motion(self, e):
        if not self.drag:
            return
        px, py = e.x / CW, e.y / CH
        self.result = None
        if self.drag[0] == "sub":
            self.sub_y = round(min(max(py, .08), .92), 4)
        else:
            k = self.drag[1]
            x, y, w, h = self.out[k]
            if self.drag[0] == "size":
                self.out[k] = freelayout.fix([x, y, px - x, py - y])
            else:
                self.out[k] = freelayout.fix([px - self.drag[2], py - self.drag[3], w, h])
        self._draw()

    def _template(self, name):
        t = freelayout.TEMPLATES[name]
        self.out, self.sub_y, self.result = {k: list(v) for k, v in t["out"].items()}, t["sub_y"], None
        self._draw()

    def _example(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Картинки", "*.png *.jpg *.jpeg *.webp")])
        if path:
            try:
                self.example = ImageTk.PhotoImage(Image.open(path).convert("RGB").resize((CW, CH)))
                self.result = None
                self._draw()
            except Exception as e:
                messagebox.showerror("Пример", "Не получилось открыть картинку: " + str(e), parent=self)

    def _layout(self):
        return {**self.app.settings["layout"], "mode": "split", "out": self.out, "sub_y": self.sub_y}

    def _preview(self):
        if not self.app.video_path:
            messagebox.showinfo("Предпросмотр", "Сначала скачай запись или выбери файл.", parent=self)
            return
        try:
            config.TMP_DIR.mkdir(parents=True, exist_ok=True)
            out = config.TMP_DIR / "free_preview.png"
            render.render_preview(find_ffmpeg(), self.app.video_path, min(self.app.video_duration * .3, 600),
                                  {**self.app.settings, "layout": self._layout()}, "Пример текста", out, config.TMP_DIR)
            self.result = ImageTk.PhotoImage(Image.open(out).resize((CW, CH)))
            self._draw()
        except Exception as e:
            messagebox.showerror("Предпросмотр", "Не получилось собрать кадр: " + str(e)[-300:], parent=self)

    def _store(self, layout):
        self.app.settings["layout"] = layout
        config.save_settings(self.app.settings)
        self.destroy()

    def _save(self):
        self._store(self._layout())

    def _reset(self):
        self._store({k: v for k, v in self.app.settings["layout"].items() if k not in ("out", "sub_y")})
