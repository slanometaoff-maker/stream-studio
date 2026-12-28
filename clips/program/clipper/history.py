"""Память о том, какие отрезки стрима уже нарезаны, чтобы не повторяться."""
import json
from pathlib import Path

from .config import HISTORY_FILE


def video_key(path, duration):
    return f"{Path(path).name}|{int(round(duration))}"


def _load():
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def used_ranges(key):
    return [tuple(r) for r in _load().get(key, [])]


def add_ranges(key, ranges):
    data = _load()
    cur = data.get(key, [])
    cur.extend([[round(a, 2), round(b, 2)] for a, b in ranges])
    data[key] = cur
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def clear(key):
    data = _load()
    if key in data:
        del data[key]
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            pass


def overlaps(a, b, ranges, margin=2.0):
    return any(a < rb + margin and b > ra - margin for ra, rb in ranges)
