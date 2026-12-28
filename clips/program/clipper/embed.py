"""Нарезки внутри окна «Стрим Студии»: без рамки, точно поверх своей области.
Пока открыт другой раздел, окно спрятано, а работа идёт дальше."""
import ctypes
import json
import os
from ctypes import wintypes


def attach(root):
    state_file = os.environ.get("NAREZKI_VIEW")
    owner = int(os.environ.get("NAREZKI_OWNER") or 0)
    if not state_file or not owner or os.name != "nt":
        return
    user32 = ctypes.windll.user32
    user32.GetParent.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    set_owner = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    set_owner.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    root.withdraw()
    root.minsize(1, 1)
    root.overrideredirect(True)
    last = [None]

    def poll():
        if not user32.IsWindow(owner):
            os._exit(0)
        try:
            with open(state_file, encoding="utf-8") as f:
                s = json.load(f)
        except Exception:
            s = None
        if s and s != last[0]:
            last[0] = s
            if s["visible"]:
                root.geometry("%dx%d+%d+%d" % (s["w"], s["h"], s["x"], s["y"]))
                root.deiconify()
                root.update_idletasks()
                hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
                set_owner(hwnd, -8, owner)   # окно держится над приложением и сворачивается с ним
            else:
                root.withdraw()
        root.after(120, poll)

    poll()
