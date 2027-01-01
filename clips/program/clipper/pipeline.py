"""Конвейер: 1) найти моменты и подготовить план, 2) после правок собрать нарезки и zip."""
import os
import re
import shutil
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import ai, analysis, games, history, scoring, webcam
from .config import CATEGORY_LABEL, OUT_DIR, TMP_DIR, ensure_dirs
from .ffutil import breathe, describe_load, fmt_time, find_ffmpeg, probe
from .plan import ClipPlan, new_text_item
from .render import render_clip
from .speech import Transcriber, load_audio

MIN_RELEVANCE = 0.22
_FEATURE_CACHE = {}


@dataclass
class Options:
    length_auto: bool = True
    length_min: float = 15
    length_max: float = 60
    count_auto: bool = True
    count_min: int = 3
    count_max: int = 8
    categories: tuple = ()      # пусто = любые типы
    caption_on: bool = False
    caption_text: str = ""
    silence: str = "soft"
    sub_style: str = "game"
    sub_anim: str = "pop"
    sub_words: int = 0
    no_repeat: bool = True


@dataclass
class FindResult:
    plans: list
    video: Path
    title: str
    duration: float
    info: object
    key: str
    feat: object
    fmt: str = "tiktok"
    tr: object = None          # распознаватель речи (чтобы не загружать модель заново)


@dataclass
class GameScan:
    games: list
    video: Path
    title: str
    duration: float
    info: object
    source: str
    note: str


from . import chat


def auto_count(duration):
    return int(min(15, max(3, round(duration / 60.0 / 12.0))))


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "", name).strip(" .")
    return name or "Нарезка"


def _layout_region(layout):
    key = "cam" if layout.get("mode") == "split" else "main"
    return tuple(layout[key]) if layout.get(key) else None


def rescore(plan, feat):
    """Пересчитывает оценки после правок (границы, текст)."""
    if feat is None or plan.fmt != "tiktok":
        return
    a, b = plan.start, plan.end
    a_feats = feat.window_stats(a, b)
    t_feats = scoring.text_features(plan.words, a, b)
    scores = scoring.category_scores(a_feats, t_feats)
    rel = scores.get(plan.category, 0.0)
    plan.quality = scoring.clip_quality(plan.words, a, b, feat, scores, rel, plan.category)
    plan.relevance = rel


def find_moments(video, title, opts, settings, log, progress, cancel, transcriber=None):
    """Ищет моменты, думает над границами и оценками. Возвращает FindResult с планами."""
    ensure_dirs()
    layout = settings.get("layout")
    if not layout:
        raise RuntimeError("Сначала настрой раскладку: кнопка «Раскладка: вебка и игра».")
    ffmpeg = find_ffmpeg()
    info = probe(ffmpeg, video)
    duration = info.duration
    if duration < 20:
        raise RuntimeError("Запись слишком короткая для нарезок.")
    log(f"Запись: {fmt_time(duration)}, {info.width}x{info.height}")
    log(describe_load())
    key = history.video_key(video, duration)

    # ----- границы длины и количества
    if opts.length_auto:
        lo, hi = 14.0, 75.0
    else:
        lo = max(5.0, float(opts.length_min))
        hi = max(lo, float(opts.length_max))
    hi = min(hi, duration)
    lo = min(lo, hi)
    if opts.count_auto:
        n_max = auto_count(duration)
        n_min = min(3, n_max)
    else:
        n_min = max(1, int(opts.count_min))
        n_max = max(n_min, int(opts.count_max))
    wanted = tuple(opts.categories)
    used = history.used_ranges(key) if opts.no_repeat else []
    if used:
        log(f"Учту прошлые нарезки этого стрима ({len(used)} шт.): повторов не будет.")

    # ----- 1. анализ звука и движения
    progress(0.0, "Слушаю стрим: ищу громкие и живые моменты…")
    region = _layout_region(layout)
    cache_key = (str(video), os.path.getmtime(video), region)
    feat = _FEATURE_CACHE.get(cache_key)
    if feat is None:
        feat = analysis.analyze(ffmpeg, video, duration, region,
                                lambda f: progress(0.12 * f, "Слушаю стрим: ищу громкие и живые моменты…"),
                                cancel)
        _FEATURE_CACHE.clear()
        _FEATURE_CACHE[cache_key] = feat
    else:
        log("Стрим уже проанализирован, использую прошлый анализ.")

    k = int(_clamp(n_max * 2.5 + 4, 10, 36))
    raw = analysis.find_candidates(feat, k, speech_count=6)
    raw = chat.add_candidates(raw, video, duration, max(3, k // 3), log)
    raw = [c for c in raw if not history.overlaps(c["t"] - 1, c["t"] + 1, used, margin=3.0)]
    if not raw:
        raise RuntimeError("Не нашёл новых интересных моментов. Возможно, всё уже нарезано или "
                           "запись слишком тихая.")
    log(f"Нашёл {len(raw)} моментов-кандидатов, проверяю их по речи.")

    # ----- 2. речь вокруг кандидатов, оценка, границы
    lt0 = _clamp(40.0, lo, hi)
    progress(0.12, "Загружаю модель распознавания речи…")
    tr = transcriber or Transcriber(settings.get("whisper_model", "small"),
                                    settings.get("language", "ru"), log,
                                    settings.get("device", "cpu"))
    tr.load()
    cands = []
    for n, c in enumerate(raw, 1):
        cancel.check()
        progress(0.12 + 0.50 * (n - 1) / len(raw), f"Распознаю речь: момент {n} из {len(raw)}…")
        w0 = max(0.0, c["t"] - 0.65 * lt0 - 7.0)
        w1 = min(duration, c["t"] + 0.45 * lt0 + 7.0)
        audio = load_audio(ffmpeg, video, w0, w1 - w0, cancel)
        words = tr.transcribe(audio, w0)
        breathe()
        core0 = c["t"] - 0.6 * lt0
        core1 = core0 + lt0
        a_feats = feat.window_stats(core0, core1)
        t_feats = scoring.text_features(words, core0, core1)
        scores = scoring.category_scores(a_feats, t_feats)
        cat, rel = scoring.best_category(scores, wanted)
        base = 45.0 if cat in ("story", "smart") else 30.0
        a, b = scoring.clip_range_smart(words, feat, c["t"], duration, lo, hi,
                                        _clamp(base, lo, hi), w0, w1, cat)
        q = scoring.clip_quality(words, a, b, feat, scores, rel, cat)
        n_words = sum(1 for w in words if w.end > a and w.start < b)
        cands.append({"t": c["t"], "w0": w0, "w1": w1, "words": words, "scores": scores,
                      "cat": cat, "rel": rel, "a": a, "b": b, "q": q, "n_words": n_words,
                      "ai_note": ""})

    # ----- 3. по желанию: ИИ читает текст и оценивает понятность
    ai_profile = ai.active_profile(settings) if settings.get("use_ai") else None
    if ai_profile:
        progress(0.62, f"ИИ ({ai_profile.get('name', '')}) читает найденные моменты…")
        ranked = sorted(cands, key=lambda c: -scoring.rank_value(c["rel"], c["q"]))
        top = ranked[:min(len(ranked), n_max * 2 + 2)]
        items = []
        for i, c in enumerate(top, 1):
            txt = " ".join(w.text for w in c["words"] if w.end > c["a"] and w.start < c["b"])
            items.append((i, txt))
        labels = [CATEGORY_LABEL[k2] for k2 in wanted]
        res = ai.judge(items, labels, ai_profile, log)
        for i, c in enumerate(top, 1):
            r = res.get(i)
            if not r:
                continue
            q = c["q"]
            q["clarity"] = int(0.7 * r["clarity"] + 0.3 * q["clarity"])
            q["hook"] = int(0.7 * r["hook"] + 0.3 * q["hook"])
            q["emotion"] = int(0.7 * r["emotion"] + 0.3 * q["emotion"])
            q["overall"] = int(0.25 * q["hook"] + 0.30 * q["emotion"] + 0.30 * q["clarity"]
                               + 0.15 * r["fit"])
            c["rel"] = 0.4 * c["rel"] + 0.6 * r["fit"] / 100.0
            if r["category"] in CATEGORY_LABEL and (not wanted or r["category"] in wanted):
                c["cat"] = r["category"]
            c["ai_note"] = r["reason"]
        log(f"ИИ оценил {len(res)} из {len(items)} моментов.")

    # ----- 4. отбор: только действительно подходящие, без пересечений и повторов
    progress(0.66, "Выбираю лучшие моменты…")
    ranked = sorted(cands, key=lambda c: -scoring.rank_value(c["rel"], c["q"]))
    picked = []
    for pass_no, (min_rel, min_clarity, min_words) in enumerate(
            ((MIN_RELEVANCE, 40, 8), (0.12, 25, 5))):
        for c in ranked:
            if len(picked) >= n_max:
                break
            a, b = c["a"], c["b"]
            if b - a < min(lo, 8.0):
                continue
            if c["rel"] < min_rel or (c["cat"] != "action" and
                                      (c["q"]["clarity"] < min_clarity or c["n_words"] < min_words)):
                continue
            if any(a < pb - 1.0 and b > pa + 1.0 for pa, pb, _ in picked):
                continue
            if history.overlaps(a, b, used, margin=1.0):
                continue
            picked.append((a, b, c))
        if picked:
            if pass_no == 1:
                log("Явно удачных моментов мало, взял лучшие из найденных. Проверь их в редакторе.")
            break
    if not picked:
        raise RuntimeError("Не нашёл моментов, которые стоит показывать. Попробуй оставить «Любые» "
                           "типы нарезок или выбрать другой стрим.")
    if len(picked) < n_min:
        log(f"Нашлось только {len(picked)} достаточно хороших моментов (ты просил минимум {n_min}). "
            f"Слабые не добавляю, чтобы не было мусора.")
    picked.sort(key=lambda p: p[0])

    # ----- 5. планы нарезок
    plans = []
    for i, (a, b, c) in enumerate(picked, 1):
        label = CATEGORY_LABEL.get(c["cat"], c["cat"])
        plan = ClipPlan(
            id=i, start=a, end=b, cov0=c["w0"], cov1=c["w1"], words=c["words"], category=c["cat"],
            relevance=c["rel"], quality=c["q"],
            title=scoring.pick_title(c["words"], a, b, label),
            silence=opts.silence, sub_style=opts.sub_style,
            sub_anim=opts.sub_anim, ai_note=c["ai_note"])
        if opts.sub_words:
            plan.sub_over = {"words": int(opts.sub_words)}
        if opts.caption_on:
            plan.texts = [new_text_item((opts.caption_text or "").strip()
                                        or scoring.default_caption(c["cat"]), cy=260)]
        if settings.get("background_video") and os.path.exists(settings["background_video"]):
            plan.bg_mode = "video"
        plans.append(plan)

    # ----- 6. вебка по фото
    refs = webcam.list_refs()
    if refs:
        progress(0.7, "Ищу твою вебку по фото…")
        finder = None
        try:
            finder = webcam.WebcamFinder(refs)
        except Exception:
            log("Не получилось запустить поиск вебки по фото (нет библиотеки OpenCV). "
                "Использую рамку из настроек раскладки.")
        if finder is not None and finder.ready:
            for n, plan in enumerate(plans, 1):
                cancel.check()
                progress(0.7 + 0.28 * (n - 1) / len(plans), f"Ищу вебку: нарезка {n} из {len(plans)}…")
                rect = webcam.find_for_clip(ffmpeg, video, plan.start, plan.end, info, finder, cancel)
                breathe(0.5)
                if rect:
                    plan.cam_rect, plan.cam_found = rect, True
                else:
                    plan.fallback_full = True
                    plan.note = "Вебку по фото не нашёл: показан весь кадр."
            miss = sum(1 for p in plans if p.fallback_full)
            if miss:
                log(f"Вебку по фото не нашёл в {miss} из {len(plans)} нарезок: там показан весь кадр.")
        elif finder is not None:
            log("Фото вебки не подошли для поиска (слишком мало деталей). Использую рамку из раскладки.")
    for plan in plans:
        label = CATEGORY_LABEL.get(plan.category, plan.category)
        log(f"Момент {plan.id}: {fmt_time(plan.start)}–{fmt_time(plan.end)} "
            f"({int(plan.length)} с), {label.lower()}, оценка {plan.quality.get('overall', 0)}/100")
    progress(1.0, "Моменты найдены. Открываю редактор…")
    return FindResult(plans, Path(video), title, duration, info, key, feat, "tiktok", tr)


def find_games(video, title, settings, log, progress, cancel):
    """YouTube: ищет начало и конец каждой игры на стриме."""
    ensure_dirs()
    ffmpeg = find_ffmpeg()
    info = probe(ffmpeg, video)
    log(f"Запись: {fmt_time(info.duration)}, {info.width}x{info.height}")
    log(describe_load())
    progress(0.1, "Ищу игры на стриме…")
    found, source, note = games.detect_games(ffmpeg, video, info.duration, cancel, log)
    progress(1.0, "Игры найдены")
    log(note)
    return GameScan(found, Path(video), title, info.duration, info, source, note)


def build_game_plans(scan, selected):
    """Планы нарезок для YouTube: по одной на выбранную игру."""
    plans = []
    for i, g in enumerate(selected, 1):
        plan = ClipPlan(id=i, start=g["start"], end=g["end"], cov0=0.0, cov1=scan.duration, words=[],
                        category="game", title=g["title"], fmt="youtube", silence="off",
                        sub_on=False, sub_style="minimal", sub_anim="none")
        plans.append(plan)
    return FindResult(plans, scan.video, scan.title, scan.duration, scan.info, "", None, "youtube", None)


def _get_transcriber(find, settings, log):
    if find.tr is None:
        find.tr = Transcriber(settings.get("whisper_model", "small"), settings.get("language", "ru"),
                              log, settings.get("device", "cpu"))
    find.tr.load()
    return find.tr


def transcribe_range(find, settings, a, b, log, cancel, progress=None):
    """Распознаёт речь на отрезке [a, b] кусками по 5 минут."""
    ffmpeg = find_ffmpeg()
    tr = _get_transcriber(find, settings, log)
    words, t = [], a
    while t < b - 0.5:
        cancel.check()
        t2 = min(b, t + 300.0)
        if progress:
            progress((t - a) / max(b - a, 1.0), f"Распознаю речь для субтитров: {fmt_time(t)}…")
        audio = load_audio(ffmpeg, find.video, t, t2 - t, cancel)
        words += tr.transcribe(audio, t)
        breathe(2)
        t = t2
    return words


def extend_coverage(find, plan, a, b, settings, log, cancel):
    """Нарезку растянули за пределы распознанной речи: докручиваем распознавание."""
    need = []
    if a < plan.cov0 - 0.01:
        need.append((a, plan.cov0))
    if b > plan.cov1 + 0.01:
        need.append((plan.cov1, b))
    for x, y in need:
        plan.words = sorted(plan.words + transcribe_range(find, settings, x, y, log, cancel),
                            key=lambda w: w.start)
    plan.cov0, plan.cov1 = min(plan.cov0, a), max(plan.cov1, b)


def _unique_zip(title):
    stem = _safe_name(f"Нарезки {title}")[:60] + datetime.now().strftime(" %Y-%m-%d %H-%M-%S")
    path = OUT_DIR / (stem + ".zip")
    n = 2
    while path.exists():
        path = OUT_DIR / f"{stem} ({n}).zip"
        n += 1
    return path


def render_plans(find, settings, log, progress, cancel):
    """Собирает все включённые нарезки с их правками и пакует в zip с уникальным именем."""
    ensure_dirs()
    ffmpeg = find_ffmpeg()
    plans = sorted([p for p in find.plans if p.include], key=lambda p: p.start)
    if not plans:
        raise RuntimeError("Не выбрано ни одной нарезки: поставь галочки в редакторе.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    clips_dir = TMP_DIR / f"clips_{stamp}"
    clips_dir.mkdir(parents=True, exist_ok=True)
    files, used_names = [], set()
    total = len(plans)
    for idx, plan in enumerate(plans, 1):
        cancel.check()
        if find.fmt == "youtube":
            name = _safe_name(plan.title)
        else:
            name = _safe_name(f"{plan.title} {idx}")
        base_name, k = name, 2
        while name in used_names:
            name = f"{base_name} ({k})"
            k += 1
        used_names.add(name)
        base = 0.95 * (idx - 1) / total
        span = 0.95 / total
        progress(base, f"Собираю нарезку {idx} из {total}: {name}…")
        log(f"«{name}»: {fmt_time(plan.start)}–{fmt_time(plan.end)} ({fmt_time(plan.length)})")
        if plan.sub_on and not plan.words and find.fmt == "youtube":
            log("   распознаю речь для субтитров, для длинного видео это долго")
            plan.words = transcribe_range(find, settings, plan.start, plan.end, log, cancel,
                                          lambda f, t: progress(base + span * 0.5 * f, t))
        out = clips_dir / f"{name}.mp4"
        n = render_clip(ffmpeg, find.video, plan, settings, out, TMP_DIR, cancel,
                        feat=find.feat, info=find.info)
        if plan.sub_on and n == 0:
            log("   в этом фрагменте не нашлось речи, субтитров нет")
        files.append(out)
        breathe(3)

    progress(0.96, "Упаковываю в zip…")
    zip_path = _unique_zip(find.title)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as z:
        for f in files:
            z.write(f, arcname=f.name)
    shutil.rmtree(clips_dir, ignore_errors=True)
    if find.fmt == "tiktok":
        history.add_ranges(find.key, [(p.start, p.end) for p in plans])
    progress(1.0, "Готово!")
    return {"zip": zip_path, "count": len(files), "names": [f.stem for f in files]}
