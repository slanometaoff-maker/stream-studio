"""Скачивание записи стрима по ссылке (Twitch и другие, которые знает yt-dlp)."""
import re
from pathlib import Path

from .config import VOD_DIR, ensure_dirs
from .ffutil import Cancelled, download_limits, find_ffmpeg


def _clean_vod_dir(keep_ids=()):
    """Удаляет старые записи из рабочей папки, чтобы не копились гигабайты."""
    for p in VOD_DIR.glob("*"):
        try:
            if p.is_file() and not any(k and k in p.name for k in keep_ids):
                p.unlink()
        except Exception:
            pass


def download_vod(url, max_height, progress, cancel):
    """Скачивает запись. progress(доля 0..1, текст). Возвращает (путь, название)."""
    ensure_dirs()
    try:
        import yt_dlp
    except ImportError:
        raise RuntimeError("Не установлен yt-dlp. Запусти «1_УСТАНОВИТЬ.bat» ещё раз.")

    ffmpeg = find_ffmpeg()

    def hook(d):
        cancel.check()
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            frac = None
            if d.get("fragment_count"):
                frac = (d.get("fragment_index") or 0) / max(1, d["fragment_count"])
            elif total:
                frac = (d.get("downloaded_bytes") or 0) / total
            speed = d.get("speed")
            text = "Скачиваю запись стрима…"
            if frac is not None:
                text = f"Скачиваю запись стрима… {int(frac * 100)}%"
            if speed:
                text += f"  ({speed / 1024 / 1024:.1f} МБ/с)"
            progress(frac, text)
        elif d.get("status") == "finished":
            progress(1.0, "Собираю файл…")

    frags, limit = download_limits()
    opts = {
        "outtmpl": str(VOD_DIR / "%(id)s.%(ext)s"),
        "format": f"b[height<={max_height}]/bv*[height<={max_height}]+ba/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "concurrent_fragment_downloads": frags,
        "retries": 10,
        "fragment_retries": 10,
        "ffmpeg_location": ffmpeg,
        "noprogress": True,
    }
    if limit:
        opts["ratelimit"] = limit

    # Сначала узнаём id, чтобы почистить старые записи, не трогая нужную.
    try:
        with yt_dlp.YoutubeDL({**opts, "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        cancel.check()
        raise RuntimeError(_friendly(e))
    vid = str(info.get("id") or "")
    title = info.get("title") or vid or "stream"
    chapters = info.get("chapters") or []
    _clean_vod_dir(keep_ids=(vid,))

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = Path(ydl.prepare_filename(info))
    except Cancelled:
        raise
    except Exception as e:
        cancel.check()
        raise RuntimeError(_friendly(e))

    chapters = info.get("chapters") or chapters
    if chapters:       # отметки Твича (смена игры) нужны для нарезок на YouTube
        from .games import save_chapters
        save_chapters(vid, [{"start_time": c.get("start_time"), "end_time": c.get("end_time"),
                             "title": c.get("title")} for c in chapters])
    if not path.exists():
        mp4 = path.with_suffix(".mp4")
        if mp4.exists():
            path = mp4
        else:
            cands = sorted(VOD_DIR.glob(f"{vid}*"), key=lambda p: p.stat().st_size, reverse=True)
            if not cands:
                raise RuntimeError("Скачивание закончилось, но файл не найден.")
            path = cands[0]
    try:   # время начала стрима нужно, чтобы сопоставить запись с чатом
        if info.get("timestamp"):
            Path(str(path) + ".start").write_text(str(int(info["timestamp"])))
    except OSError:
        pass
    return path, title


def _friendly(e):
    text = str(e)
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    low = text.lower()
    if "subscriber" in low or "sub-only" in low or "subscribers" in low:
        return ("Эта запись только для подписчиков. Скачай её другим способом и "
                "нажми «Выбрать файл…».")
    if "404" in low or "not found" in low or "unable to download" in low:
        return ("Не получилось открыть запись. Проверь ссылку: возможно, запись уже "
                "удалена Твичем или закрыта.\n\n" + text[:300])
    if "unsupported url" in low:
        return "Эта ссылка не похожа на запись стрима. Нужна ссылка вида twitch.tv/videos/123456789"
    return "Не получилось скачать запись:\n" + text[:400]
