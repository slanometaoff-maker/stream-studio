"""Сборка нарезки: вебка, игра, фон, субтитры, надпись, ник канала, звук."""
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from . import freelayout
from . import subs
from .config import FPS, H, W, canvas_size
from .ffutil import cpu_threads, probe, run
from .plan import ClipPlan
from .subs import font

TOP, BOTTOM = 112, 1650            # рабочая область под вебку и игру
HANDLE_Y = 1745                    # центр строки с ником канала


# ------------------------------------------------------------------ картинки: надпись и ник

def _draw_line(img, cx, cy, text, fnt, stroke, shadow):
    d = ImageDraw.Draw(img, "RGBA")
    if shadow:
        d.text((cx, cy + shadow), text, font=fnt, fill=(0, 0, 0, 150), anchor="mm",
               stroke_width=stroke, stroke_fill=(0, 0, 0, 150))
    d.text((cx, cy), text, font=fnt, fill=(255, 255, 255, 255), anchor="mm",
           stroke_width=stroke, stroke_fill=(0, 0, 0, 255))


def _wrap(text, fnt, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if not cur or fnt.getlength(trial) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def handle_image(text):
    size = 72
    while size > 36:
        fnt = font(size, extra=False)
        if fnt.getlength(text) <= W - 80:
            break
        size -= 4
    stroke = max(4, round(size * 0.07))
    img = Image.new("RGBA", (W, size + 70), (0, 0, 0, 0))
    _draw_line(img, W // 2, img.height // 2, text, fnt, stroke, 4)
    return img


# ------------------------------------------------------------------ раскладка

def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _rect_ar(rect, src_size):
    fw, fh = src_size
    return max(0.2, (rect[2] * fw) / max(1.0, rect[3] * fh))


def compute_blocks(plan, layout, src_size):
    """Что и куда ставим в кадр 1080x1920. Возвращает (блоки, y стыка или None, одиночный ли кадр)."""
    mode = layout.get("mode", "split")
    cam = plan.cam_rect or layout.get("cam")
    game = layout.get("game")
    blocks = []

    def single(rect, kind):
        ar = _rect_ar(rect, src_size)
        h = int(_clamp(round(W / ar), 400, 1100))
        blocks.append({"kind": kind, "src": rect, "dst": (0, (H - h) // 2, W, h)})

    if getattr(plan, "fallback_full", False):          # вебку по фото не нашли: показываем весь кадр
        single([0.0, 0.0, 1.0, 1.0], "main")
        return blocks, None, True
    if mode == "single":
        if plan.cam_on and layout.get("main"):
            single(layout["main"], "main")
        return blocks, None, True

    want_cam = bool(plan.cam_on and cam)
    want_game = bool(plan.game_on and game)
    if layout.get("out"):                                 # своя расстановка из окна «Расставить на кадре»
        free = freelayout.blocks(layout["out"], {"cam": cam if want_cam else None, "game": game if want_game else None})
        if free:
            seam = int(layout["sub_y"] * H) + 45 if layout.get("sub_y") else None
            return free, seam, len(free) == 1
    if want_cam and want_game:
        cam_h = int(_clamp(round(W / _rect_ar(cam, src_size)), 600, 960))
        game_h = BOTTOM - TOP - cam_h
        if game_h < 560:
            game_h, cam_h = 560, BOTTOM - TOP - 560
        if plan.cam_pos == "bottom":
            blocks.append({"kind": "game", "src": game, "dst": (0, TOP, W, game_h)})
            blocks.append({"kind": "cam", "src": cam, "dst": (0, TOP + game_h, W, cam_h)})
            seam = TOP + game_h
        else:
            blocks.append({"kind": "cam", "src": cam, "dst": (0, TOP, W, cam_h)})
            blocks.append({"kind": "game", "src": game, "dst": (0, TOP + cam_h, W, game_h)})
            seam = TOP + cam_h
        return blocks, seam, False
    if want_cam:
        single(cam, "cam")
    elif want_game:
        single(game, "game")
    return blocks, None, True


def default_sub_y(seam, blocks):
    if seam is not None:
        return seam - 45
    if blocks:
        d = blocks[0]["dst"]
        return min(d[1] + d[3] - 110, 1500)
    return 1400


def _crop(rect):
    x, y, w, h = rect
    return f"crop=iw*{w:.5f}:ih*{h:.5f}:iw*{x:.5f}:ih*{y:.5f}"


def _fit(rect, dst):
    dw, dh = dst[2], dst[3]
    return (f"{_crop(rect)},scale={dw}:{dh}:force_original_aspect_ratio=increase:flags=bicubic,"
            f"crop={dw}:{dh}")


def _bg_chain(in_label, blur):
    return (f"{in_label}scale=216:384:force_original_aspect_ratio=increase,crop=216:384,"
            f"gblur=sigma={blur},scale={W}:{H}:flags=bicubic,eq=brightness=-0.08:saturation=1.2")


def base_graph(blocks, bg_mode, bg_input, src_label="[0:v]"):
    """Фон + блоки. Граф заканчивается меткой [base]."""
    use_blur = bg_mode == "blur" or (bg_mode == "video" and bg_input is None)
    n_split = len(blocks) + (1 if use_blur else 0)
    parts, labels = [], []
    if n_split == 1:
        parts.append(f"{src_label}fps={FPS}[s0]")
        labels = ["[s0]"]
    elif n_split > 1:
        labels = [f"[s{i}]" for i in range(n_split)]
        parts.append(f"{src_label}fps={FPS},split={n_split}{''.join(labels)}")
    idx = 0
    if use_blur:
        parts.append(_bg_chain(labels[0], 6) + "[bg]")
        idx = 1
    elif bg_mode == "video" and bg_input is not None:
        parts.append(_bg_chain(f"[{bg_input}:v]fps={FPS},", 3) + "[bg]")
    else:
        parts.append(f"color=c=black:s={W}x{H}:r={FPS}[bg]")
    cur = "[bg]"
    for i, b in enumerate(blocks):
        parts.append(f"{labels[idx + i]}{_fit(b['src'], b['dst'])}[b{i}]")
        parts.append(f"{cur}[b{i}]overlay={b['dst'][0]}:{b['dst'][1]}[o{i}]")
        cur = f"[o{i}]"
    parts.append(f"{cur}null[base]")
    return ";".join(parts)


# ------------------------------------------------------------------ тишина

def keep_segments(plan, feat):
    """Участки, которые остаются после сокращения пауз. [(начало, конец)] в секундах стрима."""
    a, b = plan.start, plan.end
    mode = plan.silence
    if mode == "off":
        return [(a, b)]
    thr, keep = (1.4, 0.6) if mode == "soft" else (0.8, 0.25)
    ws = [w for w in plan.words if w.end > a and w.start < b]
    segs, cur = [], a
    for w1, w2 in zip(ws, ws[1:]):
        gap = w2.start - w1.end
        if gap <= thr:
            continue
        if feat is not None:
            i0, i1 = feat.window(w1.end + 0.1, w2.start - 0.1)
            if i1 > i0:
                span = max(feat.hi - feat.med, 1.0)
                if float(feat.db[i0:i1].mean()) > feat.med + 0.12 * span:
                    continue          # там шумно (смех, игра), это не тишина
        cut_a, cut_b = w1.end + keep / 2, w2.start - keep / 2
        if cut_b - cut_a > 0.3 and cut_a > cur + 0.3:
            segs.append((cur, cut_a))
            cur = cut_b
    segs.append((cur, b))
    return [(x, y) for x, y in segs if y - x > 0.2] or [(a, b)]


def make_mapping(segs):
    offs, acc = [], 0.0
    for a, b in segs:
        offs.append((a, b, acc))
        acc += b - a

    def f(t):
        for a, b, o in offs:
            if t <= b:
                return o + max(0.0, t - a)
        return acc

    return f, acc


# ------------------------------------------------------------------ лица и положение субтитров

def detect_faces(png_path):
    """Лица на кадре (Haar). Если OpenCV или файл каскада недоступны, возвращает пустой список."""
    try:
        import cv2
        import numpy as np
        path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if not path.exists():
            return []
        casc = cv2.CascadeClassifier(str(path))
        img = cv2.imdecode(np.fromfile(str(png_path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return []
        k = 0.5
        small = cv2.resize(img, None, fx=k, fy=k)
        faces = casc.detectMultiScale(small, scaleFactor=1.15, minNeighbors=5, minSize=(60, 60))
        return [(x / k, y / k, w / k, h / k) for (x, y, w, h) in faces]
    except Exception:
        return []


def choose_sub_y(plan, default_y, faces):
    pos = plan.sub_pos
    if pos == "low":
        return 1480
    if pos == "high":
        return 330
    if pos == "seam" or not faces:
        return default_y

    def hits(y):
        top, bot = y - 120, y + 120
        for fx, fy, fw, fh in faces:
            if fy < bot and fy + fh > top and fx < 940 and fx + fw > 140:
                return True
        return False

    for cand in (default_y, default_y + 170, 1480, 330):
        if not hits(cand):
            return min(max(cand, 300), 1560)
    return default_y


# ------------------------------------------------------------------ баннеры, тексты, слои

_BANNER_CACHE = {}
_BANNER_SRC = {}


def banner_image(item, cw=1080):
    """Картинка баннера с учётом размера, поворота, отзеркаливания и прозрачности."""
    path = item.get("path")
    if not path or not Path(path).exists():
        return None
    key = (path, cw, item["size"], item["rot"], item["flip_h"], item["flip_v"], item["opacity"])
    img = _BANNER_CACHE.get(key)
    if img is not None:
        return img
    src = _BANNER_SRC.get(path)
    if src is None:
        src = Image.open(path).convert("RGBA")
        if max(src.size) > 2400:
            k = 2400.0 / max(src.size)
            src = src.resize((int(src.width * k), int(src.height * k)), Image.LANCZOS)
        _BANNER_SRC[path] = src
    target_w = max(8, int(cw * float(item["size"]) / 100.0))
    k = target_w / src.width
    img = src.resize((target_w, max(1, int(src.height * k))), Image.LANCZOS)
    if item["flip_h"]:
        img = ImageOps.mirror(img)
    if item["flip_v"]:
        img = ImageOps.flip(img)
    if int(item["rot"]) % 360:
        img = img.rotate(-float(item["rot"]), expand=True, resample=Image.BICUBIC)
    if int(item["opacity"]) < 100:
        a = img.getchannel("A").point(lambda v: int(v * int(item["opacity"]) / 100.0))
        img.putalpha(a)
    if len(_BANNER_CACHE) > 60:
        _BANNER_CACHE.clear()
    _BANNER_CACHE[key] = img
    return img


def sub_center(plan, ctx):
    """Центр субтитров (x, y). Свободное положение задаёт пользователь, остальное считает приложение."""
    cw, ch = canvas_size(plan.fmt)
    if plan.sub_pos == "custom" and plan.sub_xy:
        return float(plan.sub_xy[0]), float(plan.sub_xy[1])
    if plan.fmt == "youtube":
        return cw / 2.0, float(150 if plan.sub_pos == "high" else ch - 150)
    default_y = default_sub_y(ctx.get("seam"), ctx.get("blocks") or [])
    return W / 2.0, float(choose_sub_y(plan, default_y, ctx.get("faces") or []))


def static_layers(plan, settings):
    """Слои, которые не меняются по ходу клипа: баннеры, ник канала, тексты."""
    cw, ch = canvas_size(plan.fmt)
    layers = []
    for i, b in enumerate(plan.banners):
        if not b.get("on", True):
            continue
        img = banner_image(b, cw)
        if img is not None:
            layers.append({"id": f"banner:{i}", "img": img, "x": int(b["cx"] - img.width / 2),
                           "y": int(b["cy"] - img.height / 2), "z": 10 + i})
    if plan.fmt == "tiktok":
        handle = handle_image(settings.get("handle_text") or "")
        layers.append({"id": "handle", "img": handle, "x": 0, "y": HANDLE_Y - handle.height // 2,
                       "z": 20})
    for i, t in enumerate(plan.texts):
        if not t.get("on", True) or not (t.get("text") or "").strip():
            continue
        img = subs.text_item_image(t["text"], subs.resolve(t.get("style", "game"), t.get("over"),
                                                            plan.fmt))
        if img is not None:
            layers.append({"id": f"text:{i}", "img": img, "x": int(t["cx"] - img.width / 2),
                           "y": int(t["cy"] - img.height / 2), "z": 30 + i})
    return layers


def build_layers(plan, settings, ctx, t_rel, mapping=None):
    """Все слои для кадра предпросмотра: статичные и субтитры в момент t_rel."""
    layers = static_layers(plan, settings)
    if plan.sub_on:
        st = subs.resolve(plan.sub_style, plan.sub_over, plan.fmt)
        simg, sh = subs.still_image(plan.words, plan.start, plan.end,
                                    mapping or (lambda t: t - plan.start), st, t_rel)
        cx, cy = sub_center(plan, ctx)
        layers.append({"id": "sub", "img": simg, "x": int(cx - simg.width / 2),
                       "y": int(cy - sh / 2), "z": 50})
    return sorted(layers, key=lambda l: l["z"])


def paste_layer(dst, img, x, y):
    """alpha_composite с обрезкой по краям кадра (положение может выходить за экран)."""
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst.width, x + img.width), min(dst.height, y + img.height)
    if x1 <= x0 or y1 <= y0:
        return
    crop = img.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    dst.alpha_composite(crop, (x0, y0))


def composite(base, layers, skip=None):
    out = base.copy()
    for lay in layers:
        if skip is not None and lay["id"] == skip:
            continue
        paste_layer(out, lay["img"], lay["x"], lay["y"])
    return out


# ------------------------------------------------------------------ кадры и клипы

def _bg_input_ok(settings, plan):
    p = settings.get("background_video") or ""
    return bool(p) and plan.bg_mode == "video" and Path(p).exists()


def youtube_graph(src_label="[0:v]", bg_input=None):
    """Для YouTube кадр берётся как на стриме: вписываем в Full HD, чёрные поля при необходимости."""
    return (f"{src_label}fps={FPS},scale=1920:1080:force_original_aspect_ratio=decrease,"
            f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[base]")


def render_base_frame(ffmpeg, video, t, plan, settings, src_size, out_png, cancel=None):
    if plan.fmt == "youtube":
        blocks, seam, single = [], None, True
        graph = youtube_graph()
        cmd = [ffmpeg, "-y", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.3f}",
               "-i", str(video), "-filter_complex", graph, "-map", "[base]", "-frames:v", "1",
               str(out_png)]
    else:
        blocks, seam, single = compute_blocks(plan, settings["layout"], src_size)
        use_bgv = _bg_input_ok(settings, plan)
        cmd = [ffmpeg, "-y", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.3f}",
               "-i", str(video)]
        if use_bgv:
            cmd += ["-i", str(settings["background_video"])]
        graph = base_graph(blocks, plan.bg_mode, 1 if use_bgv else None)
        cmd += ["-filter_complex", graph, "-map", "[base]", "-frames:v", "1", str(out_png)]
    code, err = run(cmd, cancel)
    if code != 0 or not Path(out_png).exists():
        raise RuntimeError("Не получилось собрать кадр.\n" + "\n".join(err.splitlines()[-4:]))
    return blocks, seam, single


def render_base(ffmpeg, video, plan, settings, info, t_rel, tmp_root, cancel=None):
    """Кадр без надписей: фон, вебка, игра. Плюс всё, что нужно для расчёта слоёв."""
    folder = Path(tmp_root)
    folder.mkdir(parents=True, exist_ok=True)
    base_png = folder / f"base_{id(plan) % 9973}.png"
    blocks, seam, single = render_base_frame(ffmpeg, video, plan.start + t_rel, plan, settings,
                                             (info.width, info.height), base_png, cancel)
    base = Image.open(base_png).convert("RGBA")
    faces = (detect_faces(base_png)
             if (plan.fmt == "tiktok" and plan.sub_on and plan.sub_pos == "auto") else [])
    try:
        base_png.unlink()
    except Exception:
        pass
    return {"base": base, "blocks": blocks, "seam": seam, "single": single, "faces": faces}


def render_still(ffmpeg, video, plan, settings, info, t_rel, out_png, tmp_root, cancel=None):
    """Один кадр нарезки со всеми правками (субтитры, тексты, баннеры, ник)."""
    ctx = render_base(ffmpeg, video, plan, settings, info, t_rel, tmp_root, cancel)
    layers = build_layers(plan, settings, ctx, t_rel)
    composite(ctx["base"], layers).convert("RGB").save(out_png)
    return ctx


def render_clip(ffmpeg, video, plan, settings, out_path, tmp_root, cancel, feat=None, info=None,
                preview=False):
    """Собирает MP4. Возвращает число показанных групп субтитров."""
    info = info or probe(ffmpeg, video)
    src_size = (info.width, info.height)
    folder = Path(tmp_root) / "clip_tmp"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    yt = plan.fmt == "youtube"
    if yt:
        blocks, seam, single = [], None, True
    else:
        blocks, seam, single = compute_blocks(plan, settings["layout"], src_size)
    segs = keep_segments(plan, feat)
    mapping, new_dur = make_mapping(segs)
    start = plan.start

    # --- контекст расположения (лица для «умного» места субтитров)
    faces = []
    if (not yt) and plan.sub_on and plan.words and plan.sub_pos == "auto":
        base_png = folder / "face_base.png"
        try:
            mid = start + (plan.end - start) * 0.5
            render_base_frame(ffmpeg, video, mid, plan, settings, src_size, base_png, cancel)
            faces = detect_faces(base_png)
        except Exception:
            faces = []
    ctx = {"blocks": blocks, "seam": seam, "single": single, "faces": faces}

    # --- статичные слои: баннеры, ник, тексты
    static = []
    for n, lay in enumerate(static_layers(plan, settings)):
        p = folder / f"layer_{n}.png"
        lay["img"].save(p, compress_level=1)
        static.append((p, lay["x"], lay["y"]))

    # --- субтитры
    sub_list, n_units, sub_x, sub_y = None, 0, 0, 0
    if plan.sub_on and plan.words:
        st = subs.resolve(plan.sub_style, plan.sub_over, plan.fmt)
        sub_list, n_units, strip_h = subs.build_track(plan.words, plan.start, plan.end, mapping,
                                                      new_dur, st, plan.sub_anim, folder)
        cx, cy = sub_center(plan, ctx)
        sub_x, sub_y = int(cx - st["cw"] / 2), int(cy - strip_h / 2)

    # --- команда
    nthr = str(cpu_threads())
    cmd = [ffmpeg, "-y", "-hide_banner", "-nostdin", "-v", "error", "-filter_threads", nthr,
           "-filter_complex_threads", nthr, "-threads", nthr, "-ss", f"{start:.3f}",
           "-t", f"{plan.end - start:.3f}", "-i", str(video)]
    idx = 1
    static_idx = []
    for p, x, y in static:
        static_idx.append((idx, x, y))
        cmd += ["-loop", "1", "-t", f"{new_dur:.3f}", "-i", str(p)]
        idx += 1
    subs_idx = None
    if sub_list is not None:
        subs_idx = idx
        cmd += ["-f", "concat", "-safe", "0", "-i", str(sub_list)]
        idx += 1
    bg_idx = None
    if (not yt) and _bg_input_ok(settings, plan):
        bg_idx = idx
        cmd += ["-stream_loop", "-1", "-t", f"{new_dur:.3f}", "-i", str(settings["background_video"])]
        idx += 1
    # вступление и концовка (только YouTube)
    extras = []
    if yt and not preview:
        for kind in ("intro", "outro"):
            path = settings.get(f"{kind}_path") or ""
            if path and not settings.get(f"no_{kind}") and Path(path).exists():
                try:
                    einfo = probe(ffmpeg, path)
                except Exception:
                    continue
                extras.append((kind, idx, einfo))
                cmd += ["-i", str(path)]
                idx += 1

    parts = []
    src_v, src_a = "[0:v]", "[0:a]"
    n = len(segs)
    if n > 1:      # сокращение пауз: склеиваем оставшиеся куски
        parts.append(f"[0:v]fps={FPS},split={n}" + "".join(f"[vs{i}]" for i in range(n)))
        for i, (a, b) in enumerate(segs):
            parts.append(f"[vs{i}]trim=start={a - start:.3f}:end={b - start:.3f},"
                         f"setpts=PTS-STARTPTS[vt{i}]")
        parts.append("".join(f"[vt{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vj]")
        src_v = "[vj]"
        if info.has_audio:
            parts.append(f"[0:a]asplit={n}" + "".join(f"[as{i}]" for i in range(n)))
            for i, (a, b) in enumerate(segs):
                parts.append(f"[as{i}]atrim=start={a - start:.3f}:end={b - start:.3f},"
                             f"asetpts=PTS-STARTPTS[at{i}]")
            parts.append("".join(f"[at{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[aj]")
            src_a = "[aj]"
    if yt:
        parts.append(youtube_graph(src_v))
    else:
        parts.append(base_graph(blocks, plan.bg_mode, bg_idx, src_v))
    cur = "[base]"
    for k, (i_in, x, y) in enumerate(static_idx):
        parts.append(f"{cur}[{i_in}:v]overlay={x}:{y}:format=auto[h{k}]")
        cur = f"[h{k}]"
    if subs_idx is not None:
        parts.append(f"{cur}[{subs_idx}:v]overlay={sub_x}:{sub_y}:format=auto[hs]")
        cur = "[hs]"
    if preview:
        tail = "scale=960:540,format=yuv420p" if yt else "scale=540:960,format=yuv420p"
    else:
        tail = "format=yuv420p"
    total_dur = new_dur
    audio_map = None
    if extras:
        # главный кусок и дополнительные видео приводим к одному формату и склеиваем
        parts.append(f"{cur}fps={FPS},scale=1920:1080,setsar=1,format=yuv420p[mv]")
        vol = max(0, min(300, int(plan.volume))) / 100.0
        if info.has_audio:
            vf = f",volume={vol:.2f},alimiter=limit=0.97" if abs(vol - 1.0) > 0.01 else ""
            parts.append(f"{src_a}aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo{vf}[ma]")
        else:
            parts.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={new_dur:.3f}[ma]")
        order = []
        for kind, i_in, einfo in extras:
            parts.append(f"[{i_in}:v]fps={FPS},scale=1920:1080:force_original_aspect_ratio=decrease,"
                         f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=yuv420p[{kind}v]")
            if einfo.has_audio:
                parts.append(f"[{i_in}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[{kind}a]")
            else:
                parts.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={einfo.duration:.3f}[{kind}a]")
            order.append((kind, einfo))
        seq = []
        for kind, einfo in order:
            if kind == "intro":
                seq.append("[introv][introa]")
                total_dur += einfo.duration
        seq.append("[mv][ma]")
        for kind, einfo in order:
            if kind == "outro":
                seq.append("[outrov][outroa]")
                total_dur += einfo.duration
        parts.append("".join(seq) + f"concat=n={len(seq)}:v=1:a=1[vcat][acat]")
        parts.append(f"[vcat]{tail}[vout]")
        audio_map = "[acat]"
    else:
        parts.append(f"{cur}{tail}[vout]")
        if info.has_audio:
            vol = max(0, min(300, int(plan.volume))) / 100.0
            if abs(vol - 1.0) > 0.01:
                parts.append(f"{src_a}volume={vol:.2f},alimiter=limit=0.97[aout]")
                audio_map = "[aout]"
            elif n > 1:
                parts.append(f"{src_a}anull[aout]")
                audio_map = "[aout]"
            else:
                audio_map = "0:a:0"
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]"]
    if audio_map:
        cmd += ["-map", audio_map]
    preset = ("ultrafast", "32") if preview else ("veryfast", "21")
    cmd += ["-threads", nthr, "-c:v", "libx264", "-preset", preset[0], "-crf", preset[1],
            "-r", str(FPS), "-pix_fmt", "yuv420p"]
    if audio_map:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", "44100"]
    cmd += ["-movflags", "+faststart", "-t", f"{total_dur:.3f}", str(out_path)]

    code, err = run(cmd, cancel)
    shutil.rmtree(folder, ignore_errors=True)
    if code != 0 or not Path(out_path).exists() or Path(out_path).stat().st_size < 8_000:
        tail_txt = "\n".join(err.strip().splitlines()[-6:])
        raise RuntimeError("Не удалось собрать нарезку.\n" + tail_txt)
    return n_units


def raw_fragment(ffmpeg, video, a, b, out_path, cancel=None):
    """Быстрый просмотр найденного момента: просто кусок стрима в малом размере."""
    cmd = [ffmpeg, "-y", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{a:.3f}",
           "-t", f"{b - a:.3f}", "-i", str(video), "-vf", "scale=640:-2", "-c:v", "libx264",
           "-preset", "ultrafast", "-crf", "30", "-c:a", "aac", "-b:a", "96k", str(out_path)]
    code, err = run(cmd, cancel)
    if code != 0 or not Path(out_path).exists():
        raise RuntimeError("Не получилось вырезать фрагмент.\n" + "\n".join(err.splitlines()[-4:]))


def render_preview(ffmpeg, video, t, settings, caption, out_png, tmp_root, info=None, cancel=None):
    """Кадр будущей нарезки для окна «Раскладка» (с примерами субтитров, надписи и ника)."""
    from .plan import new_text_item
    info = info or probe(ffmpeg, video)
    plan = ClipPlan(id=0, start=t, end=t + 1.0, cov0=t, cov1=t + 1.0, words=[], category="funny")
    if caption:
        plan.texts = [new_text_item(caption)]
    plan.sub_pos = "seam"
    render_still(ffmpeg, video, plan, settings, info, 0.0, out_png, tmp_root, cancel)
    return out_png
