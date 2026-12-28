"""Поиск игр на стриме: границы берём из отметок Твича, а если их нет, ищем по смене картинки."""
import json
import re
import subprocess
import threading
from pathlib import Path

import numpy as np

from .config import VOD_DIR
from .ffutil import Cancelled, popen, thread_args

# Категории Твича, которые не считаются играми
NON_GAMES = {
    "just chatting", "общение", "болталка", "irl", "special events", "особые мероприятия",
    "talk shows & podcasts", "ток-шоу и подкасты", "music", "музыка", "art", "арт", "asmr",
    "food & drink", "еда и напитки", "travel & outdoors", "путешествия и активный отдых",
    "pools, hot tubs, and beaches", "fitness & health", "фитнес и здоровье", "sports", "спорт",
    "makers & crafting", "science & technology", "наука и технологии", "software and game development",
    "software & game development",
}
MIN_GAME = 180.0          # короче трёх минут игрой не считаем
MERGE_GAP = 600.0         # куски одной игры с перерывом меньше 10 минут склеиваем


def chapters_path(video):
    return VOD_DIR / f"{Path(video).stem}.chapters.json"


def save_chapters(video_id, chapters):
    try:
        VOD_DIR.mkdir(parents=True, exist_ok=True)
        with open(VOD_DIR / f"{video_id}.chapters.json", "w", encoding="utf-8") as f:
            json.dump(chapters, f, ensure_ascii=False)
    except Exception:
        pass


def load_chapters(video):
    try:
        with open(chapters_path(video), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) and data else None
    except Exception:
        return None


def games_from_chapters(chapters, duration):
    """Игры по отметкам Твича. Возвращает (список игр, сколько кусков пропущено как «не игры»)."""
    items = []
    for c in chapters:
        try:
            a = float(c.get("start_time") or 0.0)
            b = float(c.get("end_time") or duration)
        except Exception:
            continue
        a, b = max(0.0, a), min(duration, b)
        title = (c.get("title") or "").strip() or "Игра"
        if b - a > 1:
            items.append({"title": title, "start": a, "end": b})
    items.sort(key=lambda x: x["start"])
    games, skipped = [], 0
    for it in items:
        if it["title"].lower() in NON_GAMES or it["end"] - it["start"] < MIN_GAME:
            skipped += 1
            continue
        if games and games[-1]["title"] == it["title"] and it["start"] - games[-1]["end"] < MERGE_GAP:
            games[-1]["end"] = it["end"]
        else:
            games.append(dict(it, source="twitch"))
    return games, skipped


# ------------------------------------------------------------------ запасной способ: по картинке

def keyframe_thumbs(ffmpeg, video, cancel):
    """Маленькие цветные миниатюры ключевых кадров: (времена, массив N x 1008)."""
    fb = 24 * 14 * 3
    for variant in (["-fps_mode", "passthrough"], ["-vsync", "0"]):
        cmd = [ffmpeg, "-hide_banner", "-nostdin", *thread_args(), "-skip_frame", "nokey",
               "-i", str(video), "-an", "-sn", *variant, "-vf", "scale=24:14:flags=area,showinfo",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        times, frames = [], []
        proc = popen(cmd, cancel, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                     stdin=subprocess.DEVNULL)

        def read_err():
            for line in iter(proc.stderr.readline, b""):
                m = re.search(rb"pts_time:\s*([0-9.]+)", line)
                if m:
                    times.append(float(m.group(1)))

        t = threading.Thread(target=read_err, daemon=True)
        t.start()
        try:
            while True:
                cancel.check()
                buf = proc.stdout.read(fb)
                if len(buf) < fb:
                    break
                frames.append(np.frombuffer(buf, dtype=np.uint8).astype(np.float32))
        finally:
            cancel.remove(proc)
            proc.wait()
            t.join(timeout=5)
        if len(frames) >= 5:
            break
    n = min(len(frames), len(times))
    if n < 5:
        return np.zeros(0), np.zeros((0, fb))
    return np.array(times[:n], dtype=np.float32), np.stack(frames[:n])


def games_from_visual(times, thumbs, duration, min_len=480.0, win=60.0, step=30.0):
    """Делит запись на крупные части по смене картинки (смена сцены, игры, перерыв)."""
    if len(times) < 8:
        return []
    grid = np.arange(win, max(win + step, duration - win), step)
    dist = np.zeros(len(grid))
    for i, g in enumerate(grid):
        l0, l1 = np.searchsorted(times, g - win), np.searchsorted(times, g)
        r0, r1 = np.searchsorted(times, g), np.searchsorted(times, g + win)
        if l1 - l0 < 2 or r1 - r0 < 2:
            continue
        dist[i] = float(np.abs(np.median(thumbs[l0:l1], axis=0) - np.median(thumbs[r0:r1], axis=0)).mean())
    if not np.any(dist > 0):
        return []
    thr = max(14.0, float(np.percentile(dist, 90)))
    cand = [i for i in range(1, len(grid) - 1)
            if dist[i] >= thr and dist[i] >= dist[i - 1] and dist[i] >= dist[i + 1]]
    bounds = [(float(grid[i]), float(dist[i])) for i in cand]      # (время, сила)
    # не даём границам стоять ближе, чем min_len: оставляем сильнейшие
    changed = True
    while changed:
        changed = False
        pts = [0.0] + [b[0] for b in bounds] + [duration]
        for k in range(len(pts) - 1):
            if pts[k + 1] - pts[k] < min_len and bounds:
                left = bounds[k - 1] if k - 1 >= 0 else None
                right = bounds[k] if k < len(bounds) else None
                drop = left if (right is None or (left is not None and left[1] <= right[1])) else right
                bounds.remove(drop)
                changed = True
                break
    pts = [0.0] + [b[0] for b in bounds] + [duration]
    out = []
    for k in range(len(pts) - 1):
        if pts[k + 1] - pts[k] >= min_len * 0.6:
            out.append({"title": f"Часть {len(out) + 1}", "start": pts[k], "end": pts[k + 1],
                        "source": "visual"})
    return out


def detect_games(ffmpeg, video, duration, cancel, log, min_len=480.0):
    """Возвращает (игры, откуда границы, пояснение)."""
    chapters = load_chapters(video)
    if chapters:
        games, skipped = games_from_chapters(chapters, duration)
        note = f"Границы игр взяты из отметок Твича. Пропущено не игр (общение и т.п.): {skipped}."
        if games:
            return games, "twitch", note
        log("В отметках Твича игр не нашлось, пробую определить по картинке.")
    else:
        log("Отметок Твича нет (запись не из ссылки), определяю игры по смене картинки.")
    times, thumbs = keyframe_thumbs(ffmpeg, video, cancel)
    games = games_from_visual(times, thumbs, duration, min_len=min_len)
    note = ("Границы определены по смене картинки, это приблизительно. Если записей нет в "
            "отметках Твича, лучше скачивать запись по ссылке: тогда границы игр будут точными.")
    return games, "visual", note
