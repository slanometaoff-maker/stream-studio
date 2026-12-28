"""Умный отбор через ИИ. Работает с Claude, GPT, Gemini, DeepSeek и любым своим сервером.

Без ключа приложение работает бесплатно на своих правилах. С ключом ИИ читает текст каждого
найденного момента и оценивает: понятен ли он человеку из ленты без контекста, цепляют ли первые
секунды, подходит ли под выбранный тип.
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

CATEGORY_KEYS = "funny, epic, fail, emotion, awkward, smart, story, surreal, unexpected, action"

# kind: формат запросов (anthropic, openai, gemini). OpenAI-формат понимают GPT, DeepSeek и
# большинство сторонних серверов и порталов.
PRESETS = [
    {"id": "claude", "name": "Claude (Anthropic)", "kind": "anthropic",
     "base_url": "https://api.anthropic.com", "model": "claude-haiku-5-5",
     "models": ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"],
     "key_url": "https://console.anthropic.com/settings/keys"},
    {"id": "openai", "name": "GPT (OpenAI)", "kind": "openai",
     "base_url": "https://api.openai.com/v1", "model": "gpt-4.1-mini",
     "models": ["gpt-4.1-mini", "gpt-4o-mini", "gpt-5-mini", "gpt-4.1", "gpt-4o", "gpt-5"],
     "key_url": "https://platform.openai.com/api-keys"},
    {"id": "gemini", "name": "Gemini (Google)", "kind": "gemini",
     "base_url": "https://generativelanguage.googleapis.com", "model": "gemini-2.5-flash",
     "models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
     "key_url": "https://aistudio.google.com/apikey"},
    {"id": "deepseek", "name": "DeepSeek", "kind": "openai",
     "base_url": "https://api.deepseek.com", "model": "deepseek-chat",
     "models": ["deepseek-chat", "deepseek-reasoner"],
     "key_url": "https://platform.deepseek.com/api_keys"},
    {"id": "custom", "name": "Свой сервер", "kind": "openai", "base_url": "", "model": "",
     "models": [], "key_url": ""},
]
PRESET_BY_ID = {p["id"]: p for p in PRESETS}
KINDS = [("openai", "OpenAI (GPT, DeepSeek и большинство серверов)"),
         ("anthropic", "Anthropic (Claude)"), ("gemini", "Google Gemini")]

PROMPT = """Ты помогаешь выбирать моменты из стримов для коротких вертикальных видео (TikTok, Shorts).
Для каждого фрагмента оцени по шкале 0-100:
- clarity: понятен ли смысл человеку из ленты, который не знает стримера и не видел стрим.
  Если речь про неизвестных людей, чат, внутренние шутки или нет начала мысли, ставь низко.
- hook: цепляют ли первые 3 секунды.
- emotion: сильные эмоции, смех, неожиданность.
- fit: насколько фрагмент подходит под нужные типы: {wanted}. Если типы не заданы, оцени, насколько
  фрагмент вообще интересный и самодостаточный.
- category: один из ключей: {keys}.
- reason: одна короткая фраза по-русски.
Текст получен автоматическим распознаванием речи и может содержать ошибки.
Ответь ТОЛЬКО JSON-массивом без пояснений: [{{"id":1,"clarity":0,"hook":0,"emotion":0,"fit":0,"category":"funny","reason":"..."}}]

Фрагменты:
{items}
"""


class AIError(Exception):
    pass


# ------------------------------------------------------------------ профили

def make_profile(preset_id="claude", key="", model=None, name=None, base_url=None, kind=None):
    p = PRESET_BY_ID.get(preset_id, PRESET_BY_ID["custom"])
    return {
        "id": uuid.uuid4().hex[:8],
        "preset": p["id"],
        "name": name or p["name"],
        "kind": kind or p["kind"],
        "base_url": p["base_url"] if base_url is None else base_url,
        "key": key,
        "model": model if model is not None else p["model"],
    }


def ensure_profiles(settings):
    """Профили ИИ из настроек. Ключ из старой версии переезжает в профиль Claude."""
    profiles = settings.get("ai_profiles")
    if not isinstance(profiles, list):
        profiles = []
        if settings.get("ai_key"):
            profiles.append(make_profile("claude", key=settings["ai_key"],
                                         model=settings.get("ai_model") or None))
        settings["ai_profiles"] = profiles
        settings["ai_active"] = profiles[0]["id"] if profiles else ""
    return profiles


def active_profile(settings):
    profiles = ensure_profiles(settings)
    active = settings.get("ai_active")
    for p in profiles:
        if p.get("id") == active and p.get("key"):
            return p
    for p in profiles:
        if p.get("key"):
            return p
    return None


# ------------------------------------------------------------------ запросы

def normalize_base(url):
    """Чистит адрес: убирает #…, лишний /portal (адрес веб-панели), конечный слэш."""
    url = (url or "").strip()
    if not url:
        return ""
    url = url.split("#", 1)[0]
    if "://" not in url:
        url = "https://" + url
    parts = urllib.parse.urlsplit(url)
    segs = [s for s in parts.path.split("/") if s]
    if "portal" in segs:
        segs = segs[:segs.index("portal")]
    path = "/" + "/".join(segs) if segs else ""
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", "")).rstrip("/")


def _http(url, headers, body=None, timeout=90, method="POST"):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    h = {"content-type": "application/json", "user-agent": "NarezkiIzStrima/ai"}
    h.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise AIError(_explain(e)) from e
    except Exception as e:  # noqa: BLE001
        raise AIError(f"нет связи с сервером ({str(e)[:100]})") from e
    try:
        return json.loads(raw)
    except Exception:
        raise AIError("сервер ответил не в том формате (возможно, адрес указывает на веб-страницу, "
                      "а не на API)")


def _explain(e):
    try:
        body = e.read().decode("utf-8", "replace")
        data = json.loads(body)
        err = data.get("error", data)
        msg = err.get("message") if isinstance(err, dict) else str(err)
    except Exception:
        msg = ""
    if e.code in (401, 403):
        return f"ключ не подошёл (ошибка {e.code}). {msg[:120]}".strip()
    if e.code == 404:
        return f"адрес или модель не найдены (ошибка 404). {msg[:120]}".strip()
    if e.code == 429:
        return f"слишком много запросов или кончились деньги на балансе (ошибка 429). {msg[:100]}".strip()
    return f"ошибка {e.code}. {msg[:150]}".strip()


def _openai_urls(base, suffix):
    base = normalize_base(base)
    if re.search(r"/v\d+(beta)?(/openai)?$", base) or base.endswith("/openai"):
        return [base + suffix]
    return [base + "/v1" + suffix, base + suffix]


def _strip_think(text):
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def complete(profile, prompt, timeout=90):
    kind, key, model = profile["kind"], profile["key"], profile["model"]
    base = normalize_base(profile.get("base_url") or PRESET_BY_ID.get(profile.get("preset"), {}).get(
        "base_url", ""))
    if not base:
        raise AIError("не указан адрес сервера")
    if not model:
        raise AIError("не указана модель")
    if kind == "anthropic":
        data = _http(base + "/v1/messages",
                     {"x-api-key": key, "anthropic-version": "2023-06-01"},
                     {"model": model, "max_tokens": 2000,
                      "messages": [{"role": "user", "content": prompt}]}, timeout)
        return _strip_think("".join(b.get("text", "") for b in data.get("content", [])
                                    if b.get("type") == "text"))
    if kind == "gemini":
        data = _http(f"{base}/v1beta/models/{model}:generateContent", {"x-goog-api-key": key},
                     {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}, timeout)
        try:
            parts = data["candidates"][0]["content"]["parts"]
        except Exception:
            raise AIError("Gemini не вернул ответ (возможно, сработал фильтр)")
        return _strip_think("".join(p.get("text", "") for p in parts))
    # openai-совместимый формат
    last = None
    for url in _openai_urls(base, "/chat/completions"):
        try:
            data = _http(url, {"Authorization": f"Bearer {key}", "x-api-key": key},
                         {"model": model, "messages": [{"role": "user", "content": prompt}]}, timeout)
            return _strip_think(data["choices"][0]["message"]["content"])
        except AIError as e:
            last = e
            if "404" not in str(e):
                break
        except (KeyError, IndexError, TypeError):
            last = AIError("в ответе сервера нет текста")
            break
    raise last or AIError("неизвестная ошибка")


def list_models(profile):
    """Список моделей, которые видит этот ключ (для выбора в окне)."""
    kind, key = profile["kind"], profile["key"]
    base = normalize_base(profile.get("base_url") or PRESET_BY_ID.get(profile.get("preset"), {}).get(
        "base_url", ""))
    if not base:
        raise AIError("не указан адрес сервера")
    if kind == "anthropic":
        data = _http(base + "/v1/models?limit=100", {"x-api-key": key, "anthropic-version": "2023-06-01"},
                     method="GET", timeout=30)
        return [m["id"] for m in data.get("data", []) if "id" in m]
    if kind == "gemini":
        data = _http(base + "/v1beta/models?pageSize=200", {"x-goog-api-key": key}, method="GET", timeout=30)
        return [m["name"].split("/", 1)[-1] for m in data.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    last = None
    for url in _openai_urls(base, "/models"):
        try:
            data = _http(url, {"Authorization": f"Bearer {key}", "x-api-key": key}, method="GET", timeout=30)
            items = data.get("data", data if isinstance(data, list) else [])
            ids = [m["id"] if isinstance(m, dict) else str(m) for m in items]
            return sorted(set(ids))
        except AIError as e:
            last = e
            if "404" not in str(e):
                break
    raise last or AIError("не удалось получить список моделей")


def test_connection(profile):
    """Возвращает (удалось ли, пояснение)."""
    t0 = time.time()
    try:
        text = complete(profile, "Ответь одним словом: ОК", timeout=60)
    except AIError as e:
        return False, str(e)
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:150]
    return True, f"Работает. Ответ за {time.time() - t0:.1f} с: «{text[:40]}»"


# ------------------------------------------------------------------ отбор моментов

def _parse(text):
    a, b = text.find("["), text.rfind("]")
    if a < 0 or b < a:
        return []
    try:
        return json.loads(text[a:b + 1])
    except Exception:
        return []


def judge(items, wanted_labels, profile, log):
    """items: [(id, текст)]. Возвращает {id: {clarity, hook, emotion, fit, category, reason}}."""
    out = {}
    wanted = ", ".join(wanted_labels) if wanted_labels else "не заданы"
    for i in range(0, len(items), 6):
        batch = items[i:i + 6]
        listing = "\n\n".join(f"[{iid}] {text[:1800]}" for iid, text in batch)
        prompt = PROMPT.format(wanted=wanted, keys=CATEGORY_KEYS, items=listing)
        try:
            reply = complete(profile, prompt)
        except AIError as e:
            log(f"ИИ «{profile.get('name', '')}» недоступен: {e}. Продолжаю без него.")
            return out
        except Exception as e:  # noqa: BLE001
            log(f"ИИ недоступен ({str(e)[:100]}). Продолжаю без него.")
            return out
        for row in _parse(reply):
            try:
                out[int(row["id"])] = {
                    "clarity": float(row.get("clarity", 50)), "hook": float(row.get("hook", 50)),
                    "emotion": float(row.get("emotion", 50)), "fit": float(row.get("fit", 50)),
                    "category": str(row.get("category", "")), "reason": str(row.get("reason", "")),
                }
            except Exception:
                continue
    return out
