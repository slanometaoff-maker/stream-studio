"""Общие настройки, пути и геометрия нарезки."""
from . import secure
import json
import os
import sys
from pathlib import Path

# Папка с кодом приложения (в установленной версии это обновляемая папка code).
APP_DIR = Path(__file__).resolve().parent.parent
FROZEN = bool(getattr(sys, "frozen", False))
# Ресурсы, вшитые в exe (шрифты, иконка).
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
# Данные пользователя: настройки, записи стримов, фото вебки. В установленной версии это
# C:\Users\Имя\AppData\Local\NarezkiIzStrima, на рабочем столе ничего не появляется.
if FROZEN:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NarezkiIzStrima"
else:
    DATA_DIR = APP_DIR


def _first_existing(*paths):
    for p in paths:
        if p.exists():
            return p
    return paths[0]


FONT_DIR = _first_existing(APP_DIR / "fonts", APP_DIR / "res" / "fonts", BUNDLE_DIR / "fonts")
WORK_DIR = DATA_DIR / "work"
VOD_DIR = WORK_DIR / "vod"        # сюда скачиваются записи стримов
OUT_DIR = WORK_DIR / "output"     # сюда складываются готовые zip-файлы
TMP_DIR = WORK_DIR / "tmp"        # временные файлы нарезки
REFS_DIR = DATA_DIR / "refs"          # фото вебки, по которым приложение её узнаёт
HISTORY_FILE = DATA_DIR / "history.json"  # какие отрезки уже нарезаны
SETTINGS_FILE = DATA_DIR / "settings.json"
ERROR_LOG = DATA_DIR / "error.log"
CODE_DIR = DATA_DIR / "code"          # сюда приложение кладёт обновления своего кода
LIB_DIR = DATA_DIR / "lib"            # обновляемые библиотеки (загрузчик Твича)

# Размер готовой нарезки: TikTok и Shorts (вертикально 9:16) или YouTube (Full HD 16:9)
W, H = 1080, 1920
FPS = 30
FORMATS = {
    "tiktok": {"w": 1080, "h": 1920, "label": "TikTok / Shorts"},
    "youtube": {"w": 1920, "h": 1080, "label": "YouTube"},
}


def canvas_size(fmt):
    f = FORMATS.get(fmt, FORMATS["tiktok"])
    return f["w"], f["h"]

# Геометрия раскладки внутри кадра 1080x1920: (x, y, ширина, высота).
# Взята с твоих примеров: вебка сверху, игра снизу, субтитры на стыке,
# ник канала внизу, надпись сверху.
LAYOUTS = {
    "split": {
        "cam": (0, 112, 1080, 873),
        "game": (0, 985, 1080, 665),
        "sub_y": 940,        # центр субтитров по вертикали
        "caption_y": 135,    # верх блока с надписью сверху
        "handle_y": 1745,    # центр строки с ником
    },
    "single": {
        "main": (0, 410, 1080, 1100),
        "sub_y": 1400,
        "caption_y": 190,
        "handle_y": 1745,
    },
}

# Типы нарезок: (ключ, название в окне, надпись сверху по умолчанию)
CATEGORIES = [
    ("funny", "Смешные", "Смешной момент"),
    ("epic", "Эпичные", "Эпичный момент"),
    ("fail", "Фейлы", "Эпичный фейл"),
    ("emotion", "Эмоции и реакции", "Эмоции на максимум"),
    ("awkward", "Неловкие", "Неловкий момент"),
    ("smart", "Умные мысли", "Умная мысль"),
    ("story", "Истории", "История"),
    ("surreal", "Сюр / странное", "Что вообще происходит?"),
    ("unexpected", "Неожиданные", "Никто не ждал"),
    ("action", "Движуха (танцы, экшн)", "Движуха"),
]
CATEGORY_LABEL = {k: label for k, label, _ in CATEGORIES}
CATEGORY_CAPTION = {k: cap for k, _, cap in CATEGORIES}

# Стили субтитров, анимации и прочие списки для окна: (ключ, название)
SUB_STYLES = [
    ("game", "Жирные игровые"),
    ("comic", "Комикс: жёлтый с тенью"),
    ("keywords", "Цветные ключевые слова"),
    ("minimal", "Минималистичные белые"),
    ("karaoke", "Подсветка каждого слова"),
    ("neon_pink", "Неон розовый"),
    ("neon_green", "Неон зелёный"),
    ("neon_blue", "Неон голубой"),
    ("box", "Белый текст на плашке"),
    ("thin", "Тонкий контур"),
    ("rgb", "Цвета по очереди (RGB)"),
    ("gold", "Золото"),
]
WEIGHTS = [("medium", "Обычный"), ("bold", "Жирный"), ("extra", "Очень жирный"),
           ("black", "Сверхжирный")]
CASES = [("upper", "ВСЕ ЗАГЛАВНЫЕ"), ("lower", "все строчные"), ("asis", "Как в речи")]
PUNCTS = [("none", "Без знаков"), ("light", "Только ? и !"), ("full", "Все знаки")]
WORDS_CHOICES = [("0", "Как в стиле"), ("1", "1 слово"), ("2", "2 слова"), ("3", "3 слова"),
                 ("4", "4 слова"), ("5", "5 слов"), ("6", "6 слов (фраза)")]
SUB_ANIMS = [("pop", "Увеличение"), ("fade", "Плавное появление"), ("none", "Без анимации")]
SUB_POS = [("auto", "Авто (не закрывать лицо)"), ("seam", "На стыке вебки и игры"),
           ("low", "Внизу"), ("high", "Вверху"), ("custom", "Свободно (двигай мышкой)")]
SILENCE_MODES = [("off", "Не убирать"), ("soft", "Мягко"), ("strong", "Сильно")]
BG_MODES = [("blur", "Размытый кадр"), ("video", "Фоновое видео"), ("black", "Чёрный (без фона)")]
CAM_POS = [("top", "Вебка сверху"), ("bottom", "Вебка снизу")]
CAP_POS = [("top", "Сверху"), ("middle", "По центру"), ("bottom", "Снизу")]
ECO_LEVELS = [
    ("stream", "Я стримлю или играю: минимум нагрузки"),
    ("gentle", "Щадящий (рекомендуется)"),
    ("full", "Максимальная скорость (компьютер будет занят)"),
]
ICON_FILE = _first_existing(APP_DIR / "icon.ico", APP_DIR / "res" / "icon.ico", BUNDLE_DIR / "icon.ico")
ASSETS_DIR = DATA_DIR / "assets"   # твои баннеры и картинки
DEVICES = [("cpu", "Процессор (надёжно)"), ("gpu", "Видеокарта NVIDIA (быстрее, нужны драйверы)")]

WHISPER_MODELS = [
    ("small", "Быстро (small)"),
    ("medium", "Точнее (medium)"),
    ("large-v3", "Максимум (large-v3, нужна мощная видеокарта)"),
]

DEFAULT_SETTINGS = {
    "handle_text": "",             # спросим при первом запуске
    "eco": "gentle",               # stream | gentle | full: сколько нагрузки на компьютер
    "whisper_model": "small",
    "language": "ru",
    "download_height": 1080,
    "background_video": "",
    # layout: None пока не настроено; иначе словарь
    # {"mode": "split"|"single", "cam": [x,y,w,h], "game": [x,y,w,h], "main": [x,y,w,h]}
    # где x,y,w,h - доли от размера кадра стрима (0..1)
    "layout": None,
    "last_url": "",
    "last_seen_version": "",        # для окна «Что нового»
    "auto_update": True,            # проверять обновления при запуске
    "update_url": "",               # свой адрес latest.json (если пусто, берётся из version.py)
    "last_app_update_check": 0,
    "target": "tiktok",            # tiktok | youtube
    "intro_path": "",
    "outro_path": "",
    "no_intro": False,
    "no_outro": False,
    "device": "cpu",              # cpu | gpu
    "no_repeat": True,            # не повторять уже нарезанные отрезки
    "silence": "soft",            # off | soft | strong
    "sub_style": "game",
    "sub_anim": "pop",
    "sub_words": 0,                # 0 = как задано в стиле
    "use_ai": False,              # умный отбор через ИИ (по желанию, нужен ключ API)
    "ai_key": "",                  # старое поле, переезжает в профиль ИИ
    "ai_profiles": None,           # профили ИИ (Claude, GPT, Gemini, DeepSeek, свои серверы)
    "ai_active": "",
    "ai_model": "claude-haiku-5-5",
}


def ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for d in (WORK_DIR, VOD_DIR, OUT_DIR, TMP_DIR, REFS_DIR, ASSETS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_settings():
    data = dict(DEFAULT_SETTINGS)
    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = secure.walk(json.load(f), False)
            if isinstance(saved, dict):
                data.update(saved)
    except Exception:
        pass
    return data


def save_settings(settings):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(secure.walk(settings, True), f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def downloads_dir():
    p = Path.home() / "Downloads"
    return p if p.exists() else Path.home()
