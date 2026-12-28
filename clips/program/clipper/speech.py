"""Распознавание речи (faster-whisper) и разбивка на субтитры."""
import os
import re
import subprocess
from dataclasses import dataclass

import numpy as np

from .ffutil import cpu_threads, popen

# Фразы, которые Whisper иногда «выдумывает» на тишине и музыке.
HALLUCINATIONS = (
    "субтитры сделал", "субтитры создавал", "редактор субтитров", "корректор",
    "продолжение следует", "спасибо за просмотр", "подписывайтесь на канал",
    "диматорзок", "dimatorzok", "amara.org", "благодарю за внимание",
    "до новых встреч", "всем пока",
)


@dataclass
class Word:
    start: float
    end: float
    text: str


def load_audio(ffmpeg, video, start, duration, cancel):
    """Кусок звука как массив float32, 16 кГц, моно."""
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.3f}",
           "-t", f"{duration:.3f}", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
           "-f", "f32le", "-"]
    proc = popen(cmd, cancel, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                 stdin=subprocess.DEVNULL)
    try:
        data = proc.stdout.read()
    finally:
        cancel.remove(proc)
        proc.wait()
    cancel.check()
    return np.frombuffer(data, dtype=np.float32).copy()


class Transcriber:
    """Распознавание речи. По умолчанию работает на процессоре: это надёжно и не требует
    драйверов. Видеокарта включается в настройках и при любой ошибке отключается сама."""

    def __init__(self, model_name, language, log, device_pref="cpu"):
        self.model_name = model_name
        self.language = None if language in ("", "auto") else language
        self.log = log
        self.device_pref = device_pref
        self.model = None
        self.device = "cpu"

    def _make(self, device):
        from faster_whisper import WhisperModel
        if device == "cuda":
            return WhisperModel(self.model_name, device="cuda", compute_type="float16")
        return WhisperModel(self.model_name, device="cpu", compute_type="int8",
                            cpu_threads=cpu_threads(), num_workers=1)

    def load(self):
        if self.model is not None:
            return
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            raise RuntimeError("Не установлен faster-whisper. Запусти «1_УСТАНОВИТЬ.bat» ещё раз.")
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        self.log(f"Загружаю модель распознавания речи ({self.model_name}). "
                 f"В первый раз это долго: модель скачивается из интернета.")
        if self.device_pref == "gpu":
            try:
                import ctranslate2
                if ctranslate2.get_cuda_device_count() > 0:
                    self.model = self._make("cuda")
                    self.device = "cuda"
            except Exception:
                self.model = None
                self.log("Видеокарта не подошла, работаю на процессоре.")
        if self.model is None:
            self.device = "cpu"
            try:
                self.model = self._make("cpu")
            except Exception as e:
                raise RuntimeError("Не получилось загрузить модель распознавания речи. Проверь "
                                   "интернет (модель скачивается при первом запуске).\n" + str(e)[:300])
        self.log("Модель загружена (" + ("видеокарта" if self.device == "cuda" else "процессор") + ").")

    def _run(self, audio):
        beam = 5 if self.device == "cuda" else 3
        segments, _ = self.model.transcribe(
            audio, language=self.language, task="transcribe", beam_size=beam,
            word_timestamps=True, vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            condition_on_previous_text=False,
        )
        return list(segments)  # генератор считается здесь, ошибки видеокарты вылезают тут

    def transcribe(self, audio, offset):
        """Возвращает слова с абсолютными временами (offset + время в куске)."""
        self.load()
        if len(audio) < 16000:
            return []
        try:
            segments = self._run(audio)
        except Exception:
            if self.device != "cuda":
                raise
            self.log("Видеокарта выдала ошибку (драйверы не нужны, обновлять ничего не надо). "
                     "Продолжаю на процессоре.")
            self.model = self._make("cpu")
            self.device = "cpu"
            segments = self._run(audio)
        words = []
        for seg in segments:
            text = (seg.text or "").strip().lower()
            if any(h in text for h in HALLUCINATIONS):
                continue
            if getattr(seg, "no_speech_prob", 0) > 0.7 and getattr(seg, "avg_logprob", 0) < -1.0:
                continue
            for w in (seg.words or []):
                token = clean_token(w.word)
                if not token:
                    continue
                words.append(Word(float(w.start) + offset, float(w.end) + offset, token))
        return fix_timings(words)


def clean_token(raw):
    t = (raw or "").strip()
    t = re.sub(r"[^\w\-?!.,:;…—]+", "", t, flags=re.UNICODE)
    t = t.lstrip("-_.,:;…—")
    return t.rstrip("-_")


def fix_timings(words):
    """Whisper иногда даёт нулевую длину или перекрытия, поправляем."""
    out = []
    for w in words:
        start, end = w.start, max(w.end, w.start + 0.12)
        if out and start < out[-1].end:
            out[-1].end = max(out[-1].start + 0.05, min(out[-1].end, start))
        out.append(Word(start, end, w.text))
    return out


def make_chunks(words, t0, t1):
    """Субтитры по 1-2 слова. Возвращает [(начало, конец, ТЕКСТ)] от начала нарезки."""
    ws = [w for w in words if w.end > t0 and w.start < t1]
    chunks = []
    i = 0
    while i < len(ws):
        w = ws[i]
        group = [w]
        if i + 1 < len(ws):
            nxt = ws[i + 1]
            if (nxt.start - w.end < 0.35 and len(w.text) + len(nxt.text) + 1 <= 15
                    and len(w.text) <= 9 and len(nxt.text) <= 9):
                group.append(nxt)
        text = " ".join(g.text for g in group).upper()
        start = max(0.0, group[0].start - t0)
        end = min(t1 - t0, group[-1].end - t0)
        chunks.append([start, end, text])
        i += len(group)

    # Показываем слово до следующего, но не дольше паузы; минимум 0.25 с.
    for k, c in enumerate(chunks):
        nxt_start = chunks[k + 1][0] if k + 1 < len(chunks) else None
        end = c[1] + 0.25
        if nxt_start is not None:
            end = min(end, nxt_start) if nxt_start - c[1] < 0.6 else end
            if nxt_start - c[1] < 0.6:
                end = nxt_start
        c[1] = max(end, c[0] + 0.25)
    for k in range(len(chunks) - 1):
        if chunks[k][1] > chunks[k + 1][0]:
            chunks[k][1] = chunks[k + 1][0]
    return [(s, e, t) for s, e, t in chunks if e - s > 0.05]
