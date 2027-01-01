"""Всплески чата. Время сообщений записывает бот Stream Studio, пока идёт стрим."""
import os
from pathlib import Path

STEP = 15


def load(log_file, start, duration):
    """Число сообщений по отрезкам записи; смех считается втрое."""
    bins = [0] * (int(duration // STEP) + 1)
    total = 0
    for name in (str(log_file) + ".1", str(log_file)):
        try:
            with open(name, encoding="utf-8") as f:
                for line in f:
                    try:
                        t, laugh = line.split()
                        offset = int(t) - start
                    except ValueError:
                        continue
                    if 0 <= offset < duration:
                        bins[int(offset // STEP)] += 3 if laugh == "1" else 1
                        total += 1
        except OSError:
            pass
    return bins, total


def peaks(bins, count):
    """Секунды, где чат оживился вдвое сильнее обычного. Чат отвечает с задержкой, берём чуть раньше."""
    mean = sum(bins) / max(len(bins), 1)
    order = sorted(range(len(bins)), key=lambda i: -bins[i])
    return [max(i * STEP - 5, 1) for i in order if bins[i] >= max(2 * mean, 5)][:count]


def add_candidates(cands, video, duration, count, log):
    folder = os.environ.get("NAREZKI_DATA") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "NarezkiIzStrima")
    try:
        start = int(float(Path(str(video) + ".start").read_text()))
    except (OSError, ValueError):
        return cands      # свой файл или старая загрузка: время начала неизвестно
    bins, total = load(Path(folder) / "chat-activity.log", start, duration)
    if total < 30:
        log("Активность чата для этой записи не сохранена, ищу по звуку и движению.")
        return cands
    added = [{"t": t, "src": "peak"} for t in peaks(bins, count) if all(abs(t - c["t"]) > 15 for c in cands)]
    log(f"По всплескам чата добавлено моментов: {len(added)}")
    return sorted(cands + added, key=lambda c: c["t"])
