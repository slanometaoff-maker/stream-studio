"""Запуск приложения «Нарезки из стрима»."""
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main():
    try:
        from clipper import updater
        updater.prefer_updated_libs()
    except Exception:
        pass
    try:
        from clipper.gui import main as run_gui
        run_gui()
    except Exception:
        tb = traceback.format_exc()
        try:
            from clipper import config
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            config.ERROR_LOG.write_text(tb, encoding="utf-8")
        except Exception:
            try:
                (HERE / "error.log").write_text(tb, encoding="utf-8")
            except Exception:
                pass
        try:
            import tkinter
            from tkinter import messagebox
            root = tkinter.Tk()
            root.withdraw()
            messagebox.showerror(
                "Нарезки из стрима",
                "Приложение не смогло запуститься.\n\nПопробуй переустановить приложение.\n"
                "Подробности записаны в файл error.log (папка данных приложения).\n\n" + tb[-600:])
        except Exception:
            print(tb)


if __name__ == "__main__":
    main()
