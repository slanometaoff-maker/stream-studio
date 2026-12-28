"""Обновления внутри приложения: код приложения (быстро и мало) и загрузчик Твича."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import config
from .ffutil import NO_WINDOW
from .version import RUNTIME_API, UPDATE_URL, VERSION, is_newer

YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp"


class UpdateError(Exception):
    pass


def _open(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "NarezkiIzStrima/" + VERSION})
    return urllib.request.urlopen(req, timeout=timeout)


def manifest_url(settings):
    """Адрес latest.json. В настройках можно вписать полный адрес или коротко ЛОГИН/репозиторий."""
    if os.environ.get("NAREZKI_BUNDLED"):
        return ""   # внутри «Стрим Студии» обновляется всё приложение целиком
    raw = ((settings or {}).get("update_url") or "").strip()
    if raw and "://" not in raw and raw.count("/") == 1:
        return f"https://github.com/{raw}/releases/latest/download/latest.json"
    return raw or UPDATE_URL


def check_for_update(settings):
    """Возвращает данные нового выпуска (словарь) или None, если версия последняя."""
    url = manifest_url(settings)
    if not url:
        raise UpdateError("Адрес обновлений не задан. Впиши его в Настройках или в файле version.py.")
    try:
        with _open(url) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        raise UpdateError(f"Не получилось проверить обновления: {str(e)[:150]}")
    if not isinstance(data, dict) or "version" not in data:
        raise UpdateError("Файл обновлений составлен неверно.")
    return data if is_newer(data["version"], VERSION) else None


def update_mode(manifest):
    """code: обновим только код. installer: нужна установка новой версии целиком."""
    if int(manifest.get("min_runtime", 1)) <= RUNTIME_API:
        return "code"
    return "installer"


def download_file(url, dest, progress=None, expected_sha=None):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    try:
        with _open(url, 60) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if progress and total:
                    progress(got / total)
    except Exception as e:  # noqa: BLE001
        raise UpdateError(f"Не получилось скачать обновление: {str(e)[:150]}")
    if expected_sha and h.hexdigest().lower() != str(expected_sha).lower():
        try:
            dest.unlink()
        except Exception:
            pass
        raise UpdateError("Скачанный файл повреждён (не совпала контрольная сумма). Попробуй ещё раз.")
    return dest


def _safe_extract(zip_path, target):
    target = Path(target).resolve()
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            dest = (target / name).resolve()
            if target not in dest.parents and dest != target:
                raise UpdateError("Архив обновления содержит небезопасные пути.")
        z.extractall(target)


def apply_code_update(manifest, progress=None):
    """Скачивает и подменяет код приложения. Перезапуск делает вызывающий."""
    if not config.FROZEN:
        raise UpdateError("Обновление кода работает в установленной версии программы (из exe).")
    work = config.DATA_DIR / "update"
    zip_path = work / "update.zip"
    download_file(manifest["code_url"], zip_path, progress, manifest.get("code_sha256"))
    stage = config.DATA_DIR / "code_new"
    shutil.rmtree(stage, ignore_errors=True)
    _safe_extract(zip_path, stage)
    if not (stage / "clipper" / "version.py").exists() or not (stage / "app.py").exists():
        shutil.rmtree(stage, ignore_errors=True)
        raise UpdateError("В архиве обновления нет нужных файлов.")
    old = config.DATA_DIR / "code_old"
    shutil.rmtree(old, ignore_errors=True)
    try:
        if config.CODE_DIR.exists():
            config.CODE_DIR.rename(old)
        stage.rename(config.CODE_DIR)
    except Exception:
        shutil.copytree(stage, config.CODE_DIR, dirs_exist_ok=True)   # запасной путь
        shutil.rmtree(stage, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    try:
        zip_path.unlink()
    except Exception:
        pass


def download_installer(manifest, progress=None):
    url = manifest.get("installer_url")
    if not url:
        raise UpdateError("В выпуске нет установщика. Скачай новую версию вручную.")
    dest = Path(os.environ.get("TEMP") or "/tmp") / "NarezkiSetup-update.exe"
    return download_file(url, dest, progress, manifest.get("installer_sha256"))


def run_installer_and_exit(path):
    subprocess.Popen([str(path), "/SILENT", "/NORESTART", "/SUPPRESSMSGBOXES"], close_fds=True)
    os._exit(0)


def restart_app():
    """Запускает приложение заново и закрывает текущее."""
    args = [sys.executable] if config.FROZEN else [sys.executable] + sys.argv
    flags = 0x00000008 if os.name == "nt" else 0     # DETACHED_PROCESS
    subprocess.Popen(args, close_fds=True, creationflags=flags)
    os._exit(0)


# ------------------------------------------------------------------ загрузчик Твича

def prefer_updated_libs():
    """Обновлённый загрузчик Твича (yt-dlp) подключается раньше встроенного."""
    p = config.LIB_DIR / "yt-dlp"
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))


def maybe_update_downloader(settings, save):
    """Раз в неделю тихо обновляет yt-dlp."""
    last = settings.get("last_update_check", 0) or 0
    if time.time() - float(last) < 7 * 86400:
        return
    settings["last_update_check"] = time.time()
    save(settings)

    def work():
        try:
            if config.FROZEN:
                tmp = config.LIB_DIR / "yt-dlp.new"
                download_file(YTDLP_URL, tmp)
                if tmp.stat().st_size > 500_000:
                    os.replace(tmp, config.LIB_DIR / "yt-dlp")
            else:
                subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp", "-q",
                                "--disable-pip-version-check"], creationflags=NO_WINDOW, timeout=240,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               stdin=subprocess.DEVNULL)
        except Exception:
            pass

    threading.Thread(target=work, daemon=True).start()
