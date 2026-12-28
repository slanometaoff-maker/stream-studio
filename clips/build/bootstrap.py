"""Точка входа exe. Выбирает самый свежий код (вшитый в установщик или обновлённый приложением)
и запускает приложение. Сам код лежит обычными файлами, поэтому его можно обновлять без новой
установки."""
import os
import re
import sys
from pathlib import Path


def _version(code_dir):
    try:
        text = (code_dir / "clipper" / "version.py").read_text(encoding="utf-8")
        m = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.M)
        nums = [int(x) for x in re.findall(r"\d+", m.group(1))][:3]
        return tuple(nums + [0] * (3 - len(nums)))
    except Exception:
        return (-1, 0, 0)


def pick_paths(base, data):
    """Возвращает (папка с кодом, список папок/файлов для sys.path впереди кода)."""
    bundled = base / "app_code"
    updated = data / "code"
    chosen = updated if _version(updated) > _version(bundled) else bundled
    libs = [p for p in (base / "lib" / "yt-dlp", data / "lib" / "yt-dlp") if p.exists()]
    extra = [max(libs, key=lambda p: p.stat().st_mtime)] if libs else []
    return chosen, extra


def main():
    # у окна без консоли нет stdout/stderr: библиотеки, которые что-то печатают, не должны падать
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    data = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NarezkiIzStrima"
    chosen, extra = pick_paths(base, data)
    sys.path.insert(0, str(chosen))
    for p in extra:
        sys.path.insert(0, str(p))
    import app
    app.main()


if __name__ == "__main__":
    main()
