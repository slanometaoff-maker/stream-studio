# -*- mode: python ; coding: utf-8 -*-
# Сборка exe: pyinstaller --noconfirm --clean --distpath dist --workpath buildtmp build\narezki.spec
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent          # корень проекта (там папки program и build)
PROG = ROOT / "program"
ytdlp = ROOT / "build" / "yt-dlp"      # загрузчик Твича одним файлом (его же приложение обновляет само)

datas, binaries, hidden = [], [], []


def lean(pkg):
    """Всё нужное из пакета, но без папок с тестами, исходников на C и лишних заглушек.
    На работу приложения это не влияет, зато установщик заметно легче."""
    try:
        d = collect_data_files(pkg, excludes=["**/tests/**", "**/test/**", "**/testing/**",
                                              "**/__pycache__/**", "**/*.pyi", "**/*.c", "**/*.h",
                                              "**/*.pxd", "**/*.pyx"])
        b = collect_dynamic_libs(pkg)
        h = collect_submodules(pkg, filter=lambda n: ".tests" not in n and ".test." not in n
                               and not n.endswith(".test") and ".testing" not in n)
    except Exception:
        return [], [], []
    return d, b, h


for pkg in ("faster_whisper", "ctranslate2", "onnxruntime", "av", "cv2", "imageio_ffmpeg",
            "tokenizers", "huggingface_hub"):
    d, b, h = lean(pkg)
    if pkg == "cv2":
        # у OpenCV есть свой встроенный ffmpeg для чтения видео (около 30 МБ). Мы его не используем:
        # видео читает отдельный ffmpeg, поэтому файл не нужен.
        b = [x for x in b if "opencv_videoio_ffmpeg" not in x[0]]
    datas += d
    binaries += b
    hidden += h

# yt-dlp кладём одним файлом (он же обновляется сам). Если файла нет, берём из библиотек.
if not ytdlp.exists():
    d, b, h = lean("yt_dlp")
    datas += d
    binaries += b
    hidden += h

# Код приложения лежит как обычные файлы (его обновляют без новой установки), поэтому
# PyInstaller не видит его импорты. Подключаем стандартную библиотеку и нужные модули.
skip = ("test", "idlelib", "turtledemo", "turtle", "lib2to3", "pydoc_data", "ensurepip", "distutils")
hidden += [m for m in sys.stdlib_module_names
           if not m.startswith("_") and not m.startswith(skip)]
hidden += ["numpy", "PIL", "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont", "PIL.ImageFilter",
           "PIL.ImageOps", "PIL.ImageTk", "PIL._tkinter_finder",
           "tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.messagebox",
           "tkinter.colorchooser", "tkinter.simpledialog"]

datas += [
    (str(PROG / "clipper"), "app_code/clipper"),
    (str(PROG / "app.py"), "app_code"),
    (str(PROG / "fonts"), "fonts"),
    (str(PROG / "icon.ico"), "."),
]
if ytdlp.exists():
    datas.append((str(ytdlp), "lib"))

a = Analysis(
    [str(ROOT / "build" / "bootstrap.py")],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "pytest", "IPython", "torch", "scipy", "pandas", "tkinter.test",
              "numpy.tests", "numpy.testing.tests", "PIL.tests"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NarezkiIzStrima",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(PROG / "icon.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="NarezkiIzStrima")
