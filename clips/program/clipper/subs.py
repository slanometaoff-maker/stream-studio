"""Субтитры и тексты: стили с тонкой настройкой, анимации, дорожка из картинок для ffmpeg."""
import re
from collections import namedtuple
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import FONT_DIR, FPS
from .ffutil import breathe
from .scoring import EXCL, FAIL, LAUGH, UNEXP

MAX_W = 960          # субтитры не выходят за безопасную область по ширине
FRAME = 1.0 / FPS

RW = namedtuple("RW", "start end text")

WHITE = (255, 255, 255)
YELLOW = (255, 214, 0)
BLACK = (0, 0, 0)

WEIGHT_FILES = {
    "medium": "Montserrat-Medium.ttf",
    "bold": "Montserrat-Bold.ttf",
    "extra": "Montserrat-ExtraBold.ttf",
    "black": "Montserrat-Black.ttf",
}

# Все настройки стиля с значениями по умолчанию. Любую можно переопределить в редакторе.
DEFAULT = dict(
    weight="extra", size=106, fill=WHITE,
    stroke=0.085, stroke_color=BLACK,
    shadow=6, shadow_dx=0, shadow_color=BLACK, shadow_alpha=170, shadow_blur=0,
    glow=0, glow_color=WHITE,
    box=False, box_color=BLACK, box_alpha=150,
    case="upper", punct="light", words=2,
    active=None, keycolor=None, cycle=None,
)

PRESETS = {
    "game": {},
    "comic": dict(fill=YELLOW, stroke=0.13, shadow=10, shadow_dx=8, shadow_alpha=255),
    "keywords": dict(words=3, size=98, keycolor=YELLOW),
    "minimal": dict(weight="bold", size=60, stroke=0.0, shadow=4, shadow_blur=5, case="asis",
                    punct="full", words=6),
    "karaoke": dict(size=84, stroke=0.09, words=4, active=YELLOW),
    "neon_pink": dict(size=100, fill=(255, 232, 248), stroke=0.025, stroke_color=(255, 60, 180),
                      shadow=0, glow=22, glow_color=(255, 40, 170)),
    "neon_green": dict(size=100, fill=(236, 255, 240), stroke=0.025, stroke_color=(60, 255, 120),
                       shadow=0, glow=22, glow_color=(40, 255, 110)),
    "neon_blue": dict(size=100, fill=(232, 248, 255), stroke=0.025, stroke_color=(60, 200, 255),
                      shadow=0, glow=22, glow_color=(30, 180, 255)),
    "box": dict(weight="bold", size=70, stroke=0.0, shadow=0, box=True, box_alpha=175,
                case="asis", punct="full", words=4),
    "thin": dict(weight="bold", size=84, stroke=0.05, shadow=3, shadow_blur=3, words=3,
                 case="asis"),
    "rgb": dict(stroke=0.09, cycle=[(255, 70, 70), (80, 255, 130), (90, 150, 255)]),
    "gold": dict(fill=(255, 200, 40), stroke=0.1, stroke_color=(70, 30, 0), shadow=8),
}

# Анимации: (масштаб, прозрачность) для кадров появления и исчезновения
ANIMS = {
    "pop": dict(enter=[(0.65, 0.6), (0.95, 1.0), (1.12, 1.0), (1.04, 1.0)],
                exit=[(0.88, 0.8), (0.65, 0.4)]),
    "fade": dict(enter=[(1.0, 0.25), (1.0, 0.55), (1.0, 0.85)],
                 exit=[(1.0, 0.6), (1.0, 0.3)]),
    "none": dict(enter=[], exit=[]),
}


def resolve(key, over=None, fmt=None):
    """Итоговый стиль: основа DEFAULT, поверх готовый вариант, поверх правки пользователя."""
    s = dict(DEFAULT)
    s.update(PRESETS.get(key, {}))
    for k, v in (over or {}).items():
        if k in DEFAULT:
            s[k] = v
    for k in ("fill", "stroke_color", "shadow_color", "glow_color", "box_color"):
        s[k] = tuple(s[k])
    for k in ("active", "keycolor"):
        if s[k] is not None:
            s[k] = tuple(s[k])
    if s["cycle"]:
        s["cycle"] = [tuple(c) for c in s["cycle"]]
    s["words"] = max(1, min(6, int(s["words"])))
    s["cw"], s["max_w"] = 1080, MAX_W
    if fmt == "youtube":      # широкий кадр 1920x1080: шрифт и эффекты меньше, строка шире
        k = 0.62
        s["cw"], s["max_w"] = 1920, 1560
        s["size"] = max(24, int(s["size"] * k))
        for key2 in ("shadow", "shadow_dx", "shadow_blur", "glow"):
            s[key2] = int(round(s[key2] * k))
    return s


def _sig(st):
    return repr(sorted(st.items(), key=lambda kv: kv[0]))


def n_lines(st):
    return 1 if st["words"] <= 3 else 2


def max_chars(st):
    return {1: 16, 2: 16, 3: 24, 4: 28, 5: 34, 6: 40}[st["words"]]


def strip_height(st, lines=None):
    """Высота полоски под текст: хватает на масштаб анимации, тень и свечение."""
    lines = lines or n_lines(st)
    size = st["size"]
    margin = size * 0.7 + st["glow"] * 3 + abs(st["shadow"]) * 2 + st["shadow_blur"] * 3 + 30
    return int(max(220, lines * size * 1.18 + 2 * margin))


# ------------------------------------------------------------------ шрифты

_FONT_CACHE = {}


def font_w(weight, size):
    key = (weight, size)
    f = _FONT_CACHE.get(key)
    if f is not None:
        return f
    name = WEIGHT_FILES.get(weight, WEIGHT_FILES["extra"])
    cands = [FONT_DIR / name, Path("C:/Windows/Fonts/arialbd.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf"),
             Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    f = ImageFont.load_default()
    for c in cands:
        try:
            if c.exists():
                f = ImageFont.truetype(str(c), size)
                break
        except Exception:
            continue
    if len(_FONT_CACHE) > 400:
        _FONT_CACHE.clear()
    _FONT_CACHE[key] = f
    return f


def font(size, extra=True):
    """Для старых вызовов: ник канала и подписи."""
    return font_w("extra" if extra else "bold", size)


# ------------------------------------------------------------------ единицы показа

def fmt_token(t, st):
    if st["punct"] == "none":
        t = re.sub(r"[^\w\-]", "", t, flags=re.UNICODE)
    elif st["punct"] == "light":
        t = re.sub(r"[^\w\-?!]", "", t, flags=re.UNICODE)
    t = t.strip("-_")
    if st["case"] == "upper":
        t = t.upper()
    elif st["case"] == "lower":
        t = t.lower()
    return t


def _rel_words(words, t0, t1, mapping, st):
    out = []
    for w in words:
        if w.end <= t0 or w.start >= t1:
            continue
        text = fmt_token(w.text, st)
        if not text:
            continue
        s = mapping(max(w.start, t0))
        e = mapping(min(w.end, t1))
        if e - s < 0.05:
            e = s + 0.05
        out.append(RW(s, e, text))
    return out


def build_units(words, t0, t1, mapping, st):
    """Группы слов, которые показываются вместе. Времена уже во времени готовой нарезки."""
    ws = _rel_words(words, t0, t1, mapping, st)
    per = st["words"]
    gap_limit = 0.35 if per <= 3 else 0.5
    limit = max_chars(st)
    units, i = [], 0
    while i < len(ws):
        grp, j = [ws[i]], i + 1
        while j < len(ws) and len(grp) < per:
            gap = ws[j].start - ws[j - 1].end
            chars = sum(len(g.text) for g in grp) + len(ws[j].text) + len(grp)
            if gap < gap_limit and chars <= limit:
                grp.append(ws[j])
                j += 1
            else:
                break
        units.append({"words": grp, "start": grp[0].start, "end": grp[-1].end})
        i = j
    for k, u in enumerate(units):
        nxt = units[k + 1]["start"] if k + 1 < len(units) else None
        end = u["end"] + 0.25
        if nxt is not None and nxt - u["end"] < 0.6:
            end = nxt
        u["end"] = max(end, u["start"] + 0.25)
    for k in range(len(units) - 1):
        if units[k]["end"] > units[k + 1]["start"]:
            units[k]["end"] = units[k + 1]["start"]
    return [u for u in units if u["end"] - u["start"] > 0.05]


def _key_colors(tokens, st):
    colors = {}
    keycolor = st.get("keycolor")
    if not keycolor:
        return colors
    for i, t in enumerate(tokens):
        low = t.lower()
        if EXCL.search(low) or LAUGH.search(low) or FAIL.search(low) or UNEXP.search(low) \
                or any(ch.isdigit() for ch in t) or t.endswith("!"):
            colors[i] = keycolor
    if not colors and tokens:
        longest = max(range(len(tokens)), key=lambda i: len(tokens[i]))
        if len(tokens[longest]) >= 6:
            colors[longest] = keycolor
    return colors


# ------------------------------------------------------------------ рисование

def _partition(tokens, fnt, max_w):
    space = fnt.getlength(" ")
    lines, cur, w = [], [], 0.0
    for i, t in enumerate(tokens):
        tw = fnt.getlength(t)
        if cur and w + space + tw > max_w:
            lines.append(cur)
            cur, w = [], 0.0
        w += (space if cur else 0) + tw
        cur.append(i)
    if cur:
        lines.append(cur)
    return lines


_FIT_CACHE = {}


def unit_size(tokens, st, max_lines=None):
    max_lines = max_lines or n_lines(st)
    key = (tuple(tokens), _sig(st), max_lines)
    if key in _FIT_CACHE:
        return _FIT_CACHE[key]
    size = st["size"]
    while size > 30:
        fnt = font_w(st["weight"], size)
        if len(_partition(tokens, fnt, st["max_w"])) <= max_lines:
            break
        size -= 4
    if len(_FIT_CACHE) > 5000:
        _FIT_CACHE.clear()
    _FIT_CACHE[key] = size
    return size


def _blur_mask(mask, radius):
    if radius <= 0:
        return mask
    bbox = mask.getbbox()
    if not bbox:
        return mask
    m = int(radius * 3) + 2
    box = (max(0, bbox[0] - m), max(0, bbox[1] - m), min(mask.width, bbox[2] + m),
           min(mask.height, bbox[3] + m))
    crop = mask.crop(box).filter(ImageFilter.GaussianBlur(radius))
    out = Image.new("L", mask.size, 0)
    out.paste(crop, box[:2])
    return out


def _shifted(mask, dx, dy):
    if dx == 0 and dy == 0:
        return mask
    out = Image.new("L", mask.size, 0)
    out.paste(mask, (dx, dy))
    return out


def draw_unit(tokens, st, size_fit, strip_h, scale=1.0, alpha=1.0, active=None, max_lines=None):
    """Рисует группу слов в полоске W x strip_h по центру."""
    CW = st["cw"]
    size = max(12, int(round(size_fit * scale)))
    fnt_fit = font_w(st["weight"], size_fit)
    fnt = font_w(st["weight"], size)
    lines_idx = _partition(tokens, fnt_fit, st["max_w"])      # разбивка не прыгает при масштабе
    stroke = int(round(size * st["stroke"]))
    space = fnt.getlength(" ") + stroke
    lh = size * 1.18
    n = len(lines_idx)
    colors = _key_colors(tokens, st)
    cycle = st.get("cycle")

    text = Image.new("RGBA", (CW, strip_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(text, "RGBA")
    boxes = []
    for li, idxs in enumerate(lines_idx):
        widths = [fnt.getlength(tokens[i]) for i in idxs]
        total = sum(widths) + space * (len(idxs) - 1)
        x = (CW - total) / 2
        cy = strip_h / 2 + (li - (n - 1) / 2) * lh
        boxes.append((x, cy - lh / 2, x + total, cy + lh / 2))
        for i, wdt in zip(idxs, widths):
            color = st["fill"]
            if cycle:
                color = cycle[i % len(cycle)]
            if i in colors:
                color = colors[i]
            if active is not None and i == active and st.get("active"):
                color = st["active"]
            d.text((x, cy), tokens[i], font=fnt, anchor="lm", fill=tuple(color) + (255,),
                   stroke_width=stroke, stroke_fill=tuple(st["stroke_color"]) + (255,))
            x += wdt + space

    mask = text.getchannel("A")
    out = Image.new("RGBA", (CW, strip_h), (0, 0, 0, 0))
    if st["box"] and boxes:
        pad = size * 0.28
        x0 = min(b[0] for b in boxes) - pad
        y0 = min(b[1] for b in boxes) - pad * 0.5
        x1 = max(b[2] for b in boxes) + pad
        y1 = max(b[3] for b in boxes) + pad * 0.5
        ImageDraw.Draw(out, "RGBA").rounded_rectangle(
            (x0, y0, x1, y1), radius=int(size * 0.3),
            fill=tuple(st["box_color"]) + (int(st["box_alpha"]),))
    if st["glow"] > 0:
        r = st["glow"] * scale / 2.0
        gm = _blur_mask(mask, r).point(lambda v: min(255, int(v * 2.4)))
        glow = Image.new("RGBA", (CW, strip_h), tuple(st["glow_color"]) + (0,))
        glow.putalpha(gm)
        out = Image.alpha_composite(out, glow)
        out = Image.alpha_composite(out, glow)
    sh = int(round(st["shadow"] * scale))
    sdx = int(round(st["shadow_dx"] * scale))
    if sh or sdx:
        sm = _blur_mask(_shifted(mask, sdx, sh), st["shadow_blur"] * scale)
        shadow = Image.new("RGBA", (CW, strip_h), tuple(st["shadow_color"]) + (0,))
        shadow.putalpha(sm.point(lambda v: int(v * st["shadow_alpha"] / 255)))
        out = Image.alpha_composite(out, shadow)
    out = Image.alpha_composite(out, text)
    if alpha < 0.999:
        out.putalpha(out.getchannel("A").point(lambda v: int(v * alpha)))
    return out


def text_item_image(text, st):
    """Статичный текст (заголовок, надпись): до 3 строк. Возвращает картинку W x высота."""
    tokens = [fmt_token(t, st) for t in text.split()]
    tokens = [t for t in tokens if t]
    if not tokens:
        return None
    strip_h = strip_height(st, 3)
    size = unit_size(tokens, st, 3)
    return draw_unit(tokens, st, size, strip_h, 1.0, 1.0, None)


# ------------------------------------------------------------------ дорожка

def _concat_path(p):
    return Path(p).as_posix().replace("'", "'\\''")


def build_track(words, t0, t1, mapping, new_dur, st, anim_key, folder):
    """Пишет картинки и список для ffmpeg. Возвращает (путь к списку, число групп, высота полоски)."""
    folder = Path(folder)
    CW = st["cw"]
    anim = ANIMS.get(anim_key, ANIMS["none"])
    units = build_units(words, t0, t1, mapping, st)
    strip_h = strip_height(st)
    sig = _sig(st)

    blank = folder / "blank.png"
    Image.new("RGBA", (CW, strip_h), (0, 0, 0, 0)).save(blank, compress_level=1)
    cache = {}

    def img_path(tokens, size_fit, scale, alpha, active):
        key = (tuple(tokens), round(scale, 2), round(alpha, 2), active)
        p = cache.get(key)
        if p is None:
            p = folder / f"s_{len(cache):05d}.png"
            draw_unit(tokens, st, size_fit, strip_h, scale, alpha, active).save(p, compress_level=1)
            cache[key] = p
            if len(cache) % 40 == 0:
                breathe(0.5)
        return p

    entries, t = [], 0.0

    def add(path, dur):
        nonlocal t
        if dur <= 1e-4:
            return
        entries.append((path, dur))
        t += dur

    karaoke = bool(st.get("active"))
    for k, u in enumerate(units):
        tokens = [w.text for w in u["words"]]
        size_fit = unit_size(tokens, st)
        if u["start"] > t + 1e-3:
            add(blank, u["start"] - t)
        t = max(t, u["start"]) if not entries else t
        if karaoke:
            segs = []
            for wi, w in enumerate(u["words"]):
                s0 = max(w.start, u["start"])
                e0 = u["words"][wi + 1].start if wi + 1 < len(u["words"]) else u["end"]
                segs.append((wi, s0, max(e0, s0 + 0.05)))
            segs[0] = (segs[0][0], u["start"], segs[0][2])
        else:
            segs = [(None, u["start"], u["end"])]
        n_enter = len(anim["enter"])
        first_dur = segs[0][2] - segs[0][1]
        n_enter = max(0, min(n_enter, int(first_dur / FRAME) - 1))
        for si, (active, s0, e0) in enumerate(segs):
            dur = e0 - s0
            if si == 0:
                for sc, al in anim["enter"][:n_enter]:
                    add(img_path(tokens, size_fit, sc, al, active), FRAME)
                dur -= n_enter * FRAME
            add(img_path(tokens, size_fit, 1.0, 1.0, active), dur)
        nxt = units[k + 1]["start"] if k + 1 < len(units) else None
        n_exit = len(anim["exit"])
        free = (nxt - t) if nxt is not None else 99.0
        if n_exit and free >= n_exit * FRAME + 0.03:
            last_active = segs[-1][0]
            for sc, al in anim["exit"]:
                add(img_path(tokens, size_fit, sc, al, last_active), FRAME)

    if new_dur - t > 1e-3 or not entries:
        add(blank, max(new_dur - t, 0.5))

    lines = []
    for path, dd in entries:
        lines.append(f"file '{_concat_path(path)}'")
        lines.append(f"duration {dd:.4f}")
    lines.append(f"file '{_concat_path(entries[-1][0])}'")
    lst = folder / "subs.txt"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst, len(units), strip_h


def still_image(words, t0, t1, mapping, st, t_rel):
    """Картинка субтитров для предпросмотра в момент t_rel (или пример, если речи нет)."""
    units = build_units(words, t0, t1, mapping, st)
    unit = None
    for u in units:
        if u["start"] <= t_rel <= u["end"]:
            unit = u
            break
    if unit is None and units:
        unit = min(units, key=lambda u: abs(u["start"] - t_rel))
    if unit is None:
        base = ["Пример", "субтитров", "тут", "вот", "так"][:st["words"]]
        tokens = [fmt_token(x, st) for x in base]
        active = 0
    else:
        tokens = [w.text for w in unit["words"]]
        active = 0
        for wi, w in enumerate(unit["words"]):
            if w.start <= t_rel:
                active = wi
    strip_h = strip_height(st)
    img = draw_unit(tokens, st, unit_size(tokens, st), strip_h, 1.0, 1.0,
                    active if st.get("active") else None)
    return img, strip_h
