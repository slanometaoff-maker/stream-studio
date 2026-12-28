"""Оценка моментов: типы нарезок, границы клипа, название."""
import re
from collections import Counter

from .config import CATEGORY_CAPTION, CATEGORY_LABEL


def _rx(*parts):
    return re.compile("|".join(parts), re.IGNORECASE)


LAUGH = _rx(r"\b(?:а?ха){2,}", r"\bахах", r"\bхаха", r"\bхех", r"\bхихи", r"\bржу", r"\bржак",
            r"\bору\b", r"\bсмешн", r"\bугар", r"\bлол\b", r"\bкек\b", r"\bумор", r"\bприкол",
            r"\bпотеш", r"\bсмеш")
EXCL = _rx(r"\bвау", r"\bого\b", r"ничего себе", r"офигет", r"охренет", r"ахренет", r"\bжесть",
           r"\bкапец", r"\bпипец", r"\bужас", r"\bбоже", r"\bгосподи", r"\bблин", r"\bбля",
           r"\bнахрен", r"\bнифига", r"\bкруто", r"\bимба", r"\bкрасав", r"\bура\b", r"\bпобеда",
           r"\bвыиграл", r"получилось", r"да ладно", r"не может быть", r"невероятн", r"\bкайф",
           r"\bпиздец", r"\bохуе", r"\bнихуя")
FAIL = _rx(r"\bупал", r"\bумер", r"\bсдох", r"\bслил", r"\bпроиграл", r"не получилось",
           r"облажал", r"\bпровал", r"\bфейл", r"\bмимо\b", r"\bпромах", r"\bсломал", r"\bразбил",
           r"\bпотерял", r"\bзря\b", r"\bопять\b", r"\bну нет\b", r"да блин", r"как так",
           r"\bжаль\b", r"не повезло", r"\bвылетел", r"\bкраш", r"\bбаг\b", r"\bлаг")
AWKWARD = _rx(r"неловк", r"кринж", r"\bстыдно", r"\bстыд\b", r"\bмда\b", r"\bэм+\b", r"\bизвин",
              r"проехали", r"не знаю", r"ну такое", r"неудобно", r"\bсмущ")
SMART = _rx(r"потому что", r"например", r"на самом деле", r"получается", r"дело в том",
            r"\bпричин", r"то есть", r"\bсмысл", r"\bлогик", r"\bтеори", r"\bфакт", r"исследован",
            r"оказывается", r"по сути", r"в итоге", r"следовательно", r"\bзначит", r"интересно",
            r"на практике", r"если подумать", r"\bвывод", r"допустим")
STORY = _rx(r"однажды", r"\bкороче\b", r"\bприкинь", r"представляешь", r"в общем", r"а потом",
            r"\bи тут\b", r"\bвдруг\b", r"\bслучай", r"\bистори", r"было дело", r"\bпомню\b",
            r"как-то раз", r"как то раз", r"\bрассказ", r"\bзахожу", r"\bпришел", r"\bпришла",
            r"мне позвонил", r"\bмы с\b")
SURREAL = _rx(r"в смысле", r"\bчто за\b", r"\bэто что\b", r"\bбред", r"\bсюр", r"\bстранн",
              r"\bнепонятн", r"галлюц", r"\bпсих", r"\bдичь", r"\bкто это\b", r"\bоткуда\b",
              r"\bмагия", r"\bаномал", r"\bнереальн", r"\bабсурд", r"что происходит", r"\bшиз",
              r"\bчто это\b", r"\bчё это\b", r"\bче это\b")
UNEXP = _rx(r"\bвнезапно", r"\bнеожиданно", r"\bстоп\b", r"что это было", r"\bскример",
            r"\bиспуга", r"\bстрашно", r"\bжуть", r"\bужас", r"\bай\b", r"\bой\b", r"\bмама\b",
            r"\bаа+", r"\bоо+")

STOPWORDS = set("""
просто вообще сейчас потом короче сегодня когда чтобы который которые которая которое этого
потому очень только можно нужно будет может всегда никогда блин типа значит смотри здесь тоже
чтоб если даже опять снова давай давайте вроде будто почти тогда тогда всего самый самая самое
какой какая какие такой такая такие этот эта эти этом чего чему сказал сказала говорит говорю
знаешь знаю хочу хочет надо ладно нормально конечно пожалуй кстати например наверное походу
""".split())


def _norm(text):
    return text.lower().replace("ё", "е")


def _rate(rx, text, dur, cap_per_10s):
    hits = len(rx.findall(text))
    per10 = hits / max(dur, 1.0) * 10.0
    return min(1.0, per10 / cap_per_10s)


def text_features(words, t0, t1):
    """Признаки по тексту окна."""
    ws = [w for w in words if w.end > t0 and w.start < t1]
    dur = max(t1 - t0, 1.0)
    text = _norm(" ".join(w.text for w in ws))
    # непрерывная речь: самый длинный кусок без пауз больше 1.2 с
    longest = 0.0
    run_start = ws[0].start if ws else 0.0
    prev_end = run_start
    for w in ws:
        if w.start - prev_end > 1.2:
            run_start = w.start
        prev_end = max(prev_end, w.end)
        longest = max(longest, prev_end - run_start)
    return dict(
        n_words=len(ws),
        speech_rate=min(1.0, len(ws) / dur / 3.0),
        mono=min(1.0, longest / 25.0),
        laugh=_rate(LAUGH, text, dur, 1.5),
        excl=_rate(EXCL, text, dur, 2.0),
        fail=_rate(FAIL, text, dur, 1.2),
        awkward=_rate(AWKWARD, text, dur, 1.0),
        smart=_rate(SMART, text, dur, 1.5),
        story=_rate(STORY, text, dur, 1.2),
        surreal=_rate(SURREAL, text, dur, 1.2),
        unexp=_rate(UNEXP, text, dur, 1.2),
    )


def category_scores(a, t):
    """a - признаки звука/движения, t - признаки текста. Возвращает {тип: 0..1}."""
    E, B, M = a["energy"], a["burst"], a["motion"]
    S, mono = t["speech_rate"], t["mono"]
    sc = {
        "funny": 0.35 * t["laugh"] + 0.25 * E + 0.15 * t["excl"] + 0.15 * S + 0.10 * B,
        "epic": 0.35 * E + 0.25 * B + 0.25 * t["excl"] + 0.15 * M,
        "fail": 0.40 * t["fail"] + 0.20 * B + 0.20 * t["excl"] + 0.20 * E,
        "emotion": 0.35 * E + 0.25 * B + 0.25 * t["excl"] + 0.15 * S,
        "awkward": 0.50 * t["awkward"] + 0.20 * S + 0.15 * t["fail"] + 0.15 * (1 - E),
        "smart": 0.45 * t["smart"] + 0.30 * S + 0.25 * mono,
        "story": 0.40 * t["story"] + 0.30 * S + 0.30 * mono,
        "surreal": 0.45 * t["surreal"] + 0.20 * t["excl"] + 0.20 * E + 0.15 * M,
        "unexpected": 0.40 * t["unexp"] + 0.35 * B + 0.25 * E,
        "action": 0.55 * M + 0.25 * E + 0.20 * t["excl"],
    }
    # Без слов в окне нарезка получится «немая»: штрафуем, кроме движухи.
    if t["n_words"] < 6:
        for k in sc:
            if k != "action":
                sc[k] *= 0.5
    return {k: float(min(1.0, v)) for k, v in sc.items()}


def best_category(scores, wanted):
    keys = list(wanted) if wanted else list(scores.keys())
    key = max(keys, key=lambda k: scores.get(k, 0.0))
    return key, scores.get(key, 0.0)


def clip_range(words, peak, duration, lo, hi, target):
    """Границы клипа вокруг пика: начало и конец подгоняются под фразы."""
    target = min(max(target, lo), hi)
    start = peak - 0.6 * target
    end = start + target
    if start < 0:
        start, end = 0.0, min(duration, target)
    if end > duration:
        end = duration
        start = max(0.0, end - target)

    phrase_starts, phrase_ends = [], []
    for k, w in enumerate(words):
        if k == 0 or w.start - words[k - 1].end >= 0.45:
            phrase_starts.append(w.start)
        if k == len(words) - 1 or words[k + 1].start - w.end >= 0.45:
            phrase_ends.append(w.end)

    def nearest(values, point, radius):
        near = [v for v in values if abs(v - point) <= radius]
        return min(near, key=lambda v: abs(v - point)) if near else None

    s = nearest(phrase_starts, start, 5.0)
    if s is not None and s <= peak - 2:
        start = max(0.0, s - 0.25)
    e = nearest(phrase_ends, end, 5.0)
    if e is not None and e >= peak + 2:
        end = min(duration, e + 0.35)

    # Укладываемся в допустимую длину.
    if end - start > hi:
        later = [v for v in phrase_starts if v >= end - hi and v <= peak - 2]
        start = (min(later) - 0.25) if later else end - hi
        start = max(0.0, start)
        if end - start > hi:
            end = start + hi
    if end - start < lo:
        end = min(duration, start + lo)
        if end - start < lo:
            start = max(0.0, end - lo)
    return max(0.0, start), min(duration, end)


def pick_title(words, t0, t1, fallback):
    """Короткое название из самого заметного слова: «Песок»."""
    tokens = []
    for w in words:
        if w.end <= t0 or w.start >= t1:
            continue
        tok = re.sub(r"[^а-яёa-z]", "", _norm(w.text).replace("ё", "е"))
        if len(tok) >= 5 and tok not in STOPWORDS:
            tokens.append(tok)
    if not tokens:
        return fallback
    counts = Counter(tokens)
    best = max(counts, key=lambda k: (counts[k], len(k)))
    return best.capitalize()


def default_caption(category):
    return CATEGORY_CAPTION.get(category, CATEGORY_LABEL.get(category, ""))


# ====================================================================== умные границы

def utterances(words, gap=0.8):
    """Фразы: слова, между которыми нет паузы длиннее gap секунд."""
    out, cur = [], []
    for w in words:
        if cur and w.start - cur[-1].end >= gap:
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


def clip_range_smart(words, feat, peak, duration, lo, hi, target, cov0, cov1, category):
    """Начало: фраза-подводка перед событием. Конец: реакция и пауза после него.
    Не обрезает сразу после смеха или крика."""
    lo_t, hi_t = max(0.0, cov0), min(duration, cov1)
    inside = [w for w in words if w.start >= lo_t and w.end <= hi_t]
    utts = utterances(inside)
    if not utts:
        a, b = clip_range(words, peak, duration, lo, hi, target)
        return max(a, lo_t), min(b, hi_t)

    k = None
    for i, u in enumerate(utts):
        if u[0].start - 0.3 <= peak <= u[-1].end + 0.5:
            k = i
            break
    if k is None:
        k = min(range(len(utts)),
                key=lambda i: min(abs(utts[i][0].start - peak), abs(utts[i][-1].end - peak)))

    start = utts[k][0].start
    if k > 0:
        prev = utts[k - 1]
        if start - prev[-1].end <= 1.6 and (peak - prev[0].start) <= 0.7 * target:
            start = prev[0].start           # подводка к шутке

    end = max(utts[k][-1].end, peak + 2.0)

    # реакция: пока громко (смех, крик), не обрываем
    span = max(feat.hi - feat.med, 1.0)
    t, limit = end, min(end + 8.0, hi_t)
    while t < limit:
        i0, i1 = feat.window(t, t + 0.5)
        if i1 > i0 and float(feat.db[i0:i1].mean()) > feat.med + 0.30 * span:
            t += 0.5
            end = t
        else:
            break
    # короткая фраза-реакция сразу после события
    if k + 1 < len(utts):
        nxt = utts[k + 1]
        if (nxt[0].start - end <= 1.0 and nxt[-1].end - nxt[0].start <= 5.0
                and nxt[-1].end - start <= hi):
            end = nxt[-1].end
    if category in ("story", "smart"):
        j = k
        while (j + 1 < len(utts) and utts[j + 1][0].start - utts[j][-1].end <= 1.2
               and utts[j + 1][-1].end - start <= target):
            j += 1
            end = max(end, utts[j][-1].end)

    end += 1.0 if category in ("funny", "fail", "awkward", "emotion", "epic", "unexpected") else 0.6
    start -= 0.3
    start, end = max(start, lo_t), min(end, hi_t)

    if end - start > hi:                      # слишком длинно: срезаем начало, сохраняем развязку
        starts = sorted(u[0].start for u in utts if start <= u[0].start <= peak - 2.5)
        for s in starts:
            if end - s <= hi:
                start = max(s - 0.3, lo_t)
                break
        else:
            start = max(lo_t, min(end - hi, peak - 2.5))
        if end - start > hi:
            end = start + hi
    if end - start < lo:                      # слишком коротко: дотягиваем
        need = lo - (end - start)
        e2 = min(hi_t, end + need)
        need -= e2 - end
        end = e2
        if need > 0:
            start = max(lo_t, start - need)
    return start, end


# ====================================================================== оценка 1-100

CONNECTIVE = {"и", "а", "но", "ну", "потому", "поэтому", "тогда", "вот", "да", "ага", "типа",
              "значит", "как", "же", "он", "она", "они", "это", "этот", "эта", "тот", "там",
              "тут", "то", "ещё", "еще", "или", "если", "что", "чтобы"}
OPENERS = {"смотри", "смотрите", "представь", "представьте", "слушай", "слушайте", "внимание",
           "кто", "почему", "зачем", "ого", "короче", "знаешь", "прикинь", "представляешь"}
CONTEXT_DEP = _rx(r"кто такой", r"кто такая", r"что такое", r"как зовут", r"тот самый",
                  r"в чате", r"\bчат\b", r"\bдонат", r"подписчик", r"модератор", r"спасибо за",
                  r"привет всем", r"\bдрузья\b")


def clip_quality(words, a, b, feat, scores_cat, relevance, category):
    """Оценки нарезки от 0 до 100: первые секунды, эмоции, понятность без контекста, общая."""
    ws = [w for w in words if w.end > a and w.start < b]
    text = _norm(" ".join(w.text for w in ws))
    n = len(ws)
    st = feat.window_stats(a, b)
    first = feat.window_stats(a, min(b, a + 3.0))
    tf = text_features(words, a, b)

    # --- первые секунды
    first_words = [w for w in ws if w.start < a + 3.0]
    speech_early = 1.0 if ws and ws[0].start < a + 1.2 else 0.0
    tok0 = _norm(ws[0].text).strip("?!.,:;…—-") if ws else ""
    clean_start = 0.0 if tok0 in CONNECTIVE else 1.0
    opener = 1.0 if tok0 in OPENERS or (ws and ws[0].text.endswith("?")) else 0.0
    if category == "action" and not ws:
        hook = 100 * (0.5 * first["motion"] + 0.5 * first["energy"])
    else:
        hook = 100 * (0.35 * speech_early + 0.30 * min(1.0, first["energy"] * 1.3)
                      + 0.20 * clean_start + 0.15 * opener) + (0 if first_words else -10)
    # --- эмоциональность
    emotion = 100 * min(1.0, 0.40 * st["energy"] + 0.25 * st["burst"] + 0.20 * tf["excl"]
                        + 0.15 * tf["laugh"] + 0.10 * st["motion"])
    # --- понятность без контекста
    clarity = 100.0
    utts = utterances(ws)
    if ws and tok0 in CONNECTIVE:
        clarity -= 15
    if utts and ws and abs(ws[0].start - utts[0][0].start) > 0.8:
        clarity -= 10
    hits = len(CONTEXT_DEP.findall(text))
    clarity -= min(30, 10 * hits)
    proper = sum(1 for k, w in enumerate(ws)
                 if k > 0 and len(w.text) > 2 and w.text[0].isupper() and
                 not (ws[k - 1].text.endswith((".", "?", "!"))))
    if n:
        clarity -= min(30, 150 * proper / n)
    if category != "action":
        if n < 12:
            clarity -= 25
        elif n < 20:
            clarity -= 8
    clarity = max(0.0, clarity)

    overall = 0.25 * hook + 0.30 * emotion + 0.30 * clarity + 0.15 * (100 * relevance)
    cl = lambda v: int(max(1, min(100, round(v))))
    return {"hook": cl(hook), "emotion": cl(emotion), "clarity": cl(clarity), "overall": cl(overall)}


def rank_value(relevance, q):
    return 0.50 * relevance + 0.20 * q["clarity"] / 100 + 0.15 * q["hook"] / 100 + \
        0.15 * q["emotion"] / 100
