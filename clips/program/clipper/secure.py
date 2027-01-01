"""Ключи в настройках нарезок шифруются средствами Windows (DPAPI)."""
import base64
import ctypes
import os
from ctypes import wintypes

FIELDS = ("ai_key", "api_key", "key")


class _Blob(ctypes.Structure):
    _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name, data):
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    if not getattr(ctypes.windll.crypt32, name)(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        ctypes.windll.kernel32.LocalFree(out.p)


def _text(value, hide):
    if os.name != "nt" or not value or value.startswith("dpapi:") == hide:
        return value
    try:
        if hide:
            return "dpapi:" + base64.b64encode(_dpapi("CryptProtectData", value.encode())).decode()
        return _dpapi("CryptUnprotectData", base64.b64decode(value[6:])).decode()
    except Exception:
        return value


def walk(data, hide):
    if isinstance(data, dict):
        return {k: _text(v, hide) if k in FIELDS and isinstance(v, str) else walk(v, hide) for k, v in data.items()}
    if isinstance(data, list):
        return [walk(v, hide) for v in data]
    return data
