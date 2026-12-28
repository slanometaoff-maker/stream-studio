"""План одной нарезки: что вырезать и какие правки к ней применены в редакторе."""
import difflib
from dataclasses import dataclass, field

from .speech import Word, fix_timings


@dataclass
class ClipPlan:
    id: int
    start: float
    end: float
    cov0: float                 # границы, где есть распознанная речь
    cov1: float
    words: list
    category: str
    relevance: float = 0.0
    quality: dict = field(default_factory=dict)   # hook, emotion, clarity, overall (0..100)
    title: str = "Нарезка"
    fmt: str = "tiktok"          # tiktok | youtube
    include: bool = True
    # --- вид
    cam_on: bool = True
    game_on: bool = True
    cam_pos: str = "top"
    bg_mode: str = "blur"
    cam_rect: list = None       # найденная по фото вебка (доли кадра) или None
    cam_found: bool = False
    fallback_full: bool = False   # вебку по фото не нашли: показываем весь кадр
    # --- субтитры
    sub_on: bool = True
    sub_style: str = "game"
    sub_anim: str = "pop"
    sub_pos: str = "auto"         # auto | seam | low | high | custom
    sub_over: dict = field(default_factory=dict)   # тонкая настройка стиля поверх готового варианта
    sub_xy: list = None           # центр субтитров, если sub_pos == "custom"
    # --- свои тексты и баннеры
    texts: list = field(default_factory=list)
    banners: list = field(default_factory=list)
    # --- звук и время
    volume: int = 100
    silence: str = "soft"
    note: str = ""
    ai_note: str = ""

    @property
    def length(self):
        return self.end - self.start


def new_text_item(text="Заголовок", cy=260, cx=540):
    """Свой текст на видео: стиль тот же, что у субтитров (можно менять)."""
    return {"kind": "text", "text": text, "cx": cx, "cy": cy, "on": True, "style": "game",
            "over": {"weight": "bold", "size": 92, "stroke": 0.075, "case": "asis", "punct": "full",
                     "shadow": 5}}


def new_banner_item(path, cy=960, cx=540):
    return {"kind": "banner", "path": str(path), "cx": cx, "cy": cy, "size": 40, "rot": 0,
            "flip_h": False, "flip_v": False, "opacity": 100, "on": True}


def apply_text_edit(words, new_text):
    """Подставляет исправленный текст в субтитры, сохраняя тайминги слов."""
    new_tokens = new_text.split()
    if not new_tokens:
        return []
    strip = "?!.,:;…—-\"«»"
    old = [w.text.lower().strip(strip) for w in words]
    new = [t.lower().strip(strip) for t in new_tokens]
    sm = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out.append(Word(words[i1 + k].start, words[i1 + k].end, new_tokens[j1 + k]))
        elif tag == "delete":
            continue
        else:  # replace / insert
            n = j2 - j1
            if i2 > i1:
                t0, t1 = words[i1].start, words[i2 - 1].end
            else:
                t0 = words[i1 - 1].end if i1 > 0 else (words[0].start if words else 0.0)
                t1 = words[i1].start if i1 < len(words) else t0 + 0.35 * n
                if t1 - t0 < 0.25 * n:
                    t1 = t0 + 0.3 * n
            step = (t1 - t0) / n
            for k in range(n):
                out.append(Word(t0 + k * step, t0 + (k + 1) * step, new_tokens[j1 + k]))
    return fix_timings(out)


def words_to_text(words, a, b):
    """Текст для окна правки: переносы строк на паузах."""
    lines, cur, prev = [], [], None
    for w in words:
        if w.end <= a or w.start >= b:
            continue
        if prev is not None and w.start - prev > 0.8 and cur:
            lines.append(" ".join(cur))
            cur = []
        cur.append(w.text)
        prev = w.end
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines)
