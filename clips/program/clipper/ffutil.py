"""Работа с ffmpeg: поиск, проверка файла, запуск, отмена."""
import os
import re
import shutil
import subprocess
import threading
import time

from .config import APP_DIR

NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class Cancelled(Exception):
    """Пользователь нажал «Отмена»."""


PAUSE = threading.Event()


def wait_if_paused(cancel=None):
    while PAUSE.is_set() and not (cancel and cancel.cancelled):
        time.sleep(0.3)


class CancelToken:
    def __init__(self):
        self._event = threading.Event()
        self._procs = set()
        self._lock = threading.Lock()

    @property
    def cancelled(self):
        return self._event.is_set()

    def check(self):
        wait_if_paused(self)
        if self._event.is_set():
            raise Cancelled()

    def add(self, proc):
        with self._lock:
            self._procs.add(proc)
        if self._event.is_set():
            self._kill(proc)

    def remove(self, proc):
        with self._lock:
            self._procs.discard(proc)

    def cancel(self):
        self._event.set()
        with self._lock:
            procs = list(self._procs)
        for p in procs:
            self._kill(p)

    @staticmethod
    def _kill(proc):
        try:
            proc.kill()
        except Exception:
            pass


_FFMPEG = None


def find_ffmpeg():
    """Ищет ffmpeg: папка приложения -> системный PATH -> пакет imageio-ffmpeg."""
    global _FFMPEG
    if _FFMPEG:
        return _FFMPEG
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    for cand in (APP_DIR / "ffmpeg" / "bin" / exe, APP_DIR / "ffmpeg" / exe):
        if cand.exists():
            _FFMPEG = str(cand)
            return _FFMPEG
    found = shutil.which("ffmpeg")
    if found:
        _FFMPEG = found
        return _FFMPEG
    try:
        import imageio_ffmpeg
        _FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
        return _FFMPEG
    except Exception:
        pass
    raise RuntimeError(
        "Не найден ffmpeg. Запусти «1_УСТАНОВИТЬ.bat» ещё раз, он поставит всё нужное."
    )


# ------------------------------------------------------------------ нагрузка на компьютер
_ECO = "gentle"
_STREAM_APPS = {"obs64.exe", "obs32.exe", "streamlabs obs.exe", "streamlabs desktop.exe",
                "xsplit.core.exe", "twitchstudio.exe", "prismlivestudio.exe", "obs-studio"}
_detect_cache = [0.0, False]


def set_eco(level):
    global _ECO
    _ECO = level if level in ("stream", "gentle", "full") else "gentle"


def _streaming_app_running():
    now = time.time()
    if now - _detect_cache[0] < 20:
        return _detect_cache[1]
    found = False
    try:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                                 creationflags=NO_WINDOW, timeout=10).stdout
            text = out.decode("cp866", "replace").lower()
        else:
            out = subprocess.run(["ps", "-A", "-o", "comm="], capture_output=True, timeout=10).stdout
            text = out.decode("utf-8", "replace").lower()
        found = any(name in text for name in _STREAM_APPS)
    except Exception:
        found = False
    _detect_cache[0], _detect_cache[1] = now, found
    return found


def eco_level():
    """Уровень нагрузки. Если запущена программа для стрима (OBS и т.п.), берём минимальный."""
    if _ECO != "full" and _streaming_app_running():
        return "stream"
    return _ECO


def cpu_threads():
    n = os.cpu_count() or 4
    lvl = eco_level()
    if lvl == "full":
        return n
    return max(1, n // 2) if lvl == "gentle" else max(1, n // 4)


def thread_args():
    return ["-threads", str(cpu_threads())]


def download_limits():
    """(число потоков загрузки, лимит скорости байт/с или None)."""
    lvl = eco_level()
    if lvl == "full":
        return 4, None
    return (2, 6 * 1024 * 1024) if lvl == "gentle" else (1, 2 * 1024 * 1024)


def _priority_flag():
    if os.name != "nt":
        return 0
    lvl = eco_level()
    if lvl == "stream":
        return 0x00000040      # IDLE_PRIORITY_CLASS
    if lvl == "gentle":
        return 0x00004000      # BELOW_NORMAL_PRIORITY_CLASS
    return 0


def apply_priority():
    """Понижает приоритет самого приложения (дочерние программы наследуют)."""
    flag = _priority_flag()
    try:
        if os.name == "nt":
            import ctypes
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, flag or 0x00000020)  # NORMAL
        elif eco_level() != "full":
            os.nice(10)
    except Exception:
        pass


def breathe(units=1.0):
    wait_if_paused()
    """Короткая пауза между тяжёлыми шагами, чтобы процессор не работал «в полку»."""
    t = {"full": 0.0, "gentle": 0.15, "stream": 0.8}[eco_level()] * units
    if t > 0:
        time.sleep(t)


def describe_load():
    lvl = eco_level()
    n = os.cpu_count() or 4
    names = {"stream": "минимальная нагрузка (обнаружена программа для стрима или выбран режим "
                       "«я стримлю»)", "gentle": "щадящий режим", "full": "максимальная скорость"}
    return f"Нагрузка: {names[lvl]}, использую {cpu_threads()} из {n} ядер."


def popen(cmd, cancel=None, **kw):
    kw["creationflags"] = kw.get("creationflags", NO_WINDOW) | _priority_flag()
    proc = subprocess.Popen(cmd, **kw)
    if cancel is not None:
        cancel.add(proc)
    return proc


def run(cmd, cancel=None):
    """Запускает команду, ждёт завершения. Возвращает (код, текст ошибок)."""
    proc = popen(cmd, cancel, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                 stdin=subprocess.DEVNULL)
    try:
        err = proc.communicate()[1]
    finally:
        if cancel is not None:
            cancel.remove(proc)
    if cancel is not None:
        cancel.check()
    return proc.returncode, err.decode("utf-8", "replace")


class VideoInfo:
    def __init__(self, duration, width, height, has_audio):
        self.duration = duration
        self.width = width
        self.height = height
        self.has_audio = has_audio


def probe(ffmpeg, path):
    p = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-i", str(path)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    )
    text = p.stderr.decode("utf-8", "replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if not m:
        raise RuntimeError("Не удалось прочитать видео. Файл повреждён или это не видео.")
    duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    width = height = 0
    vm = re.search(r"Video:.*?[\s,](\d{2,5})x(\d{2,5})[\s,\[]", text)
    if vm:
        width, height = int(vm.group(1)), int(vm.group(2))
    has_audio = "Audio:" in text
    return VideoInfo(duration, width, height, has_audio)


def fmt_time(seconds):
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
