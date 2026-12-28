"""Поиск интересных моментов по звуку и движению (без нейросетей, бесплатно)."""
import re
import subprocess
import threading

import numpy as np

from .ffutil import Cancelled, breathe, popen, thread_args

HOP = 0.5  # шаг анализа, секунд


class Features:
    """Сигналы стрима с шагом HOP секунд."""

    def __init__(self, db, motion):
        self.db = db                      # громкость в дБ
        self.motion = motion              # движение 0..1
        self.n = len(db)
        valid = db[db > -80]          # цифровая тишина (-100 дБ) не считаем
        if len(valid) < 20:
            valid = db
        self.floor = float(np.percentile(valid, 10))
        self.med = float(np.percentile(valid, 50))
        self.hi = float(np.percentile(valid, 97))

    def idx(self, t):
        return int(min(max(t / HOP, 0), self.n))

    def window(self, t0, t1):
        i0, i1 = self.idx(t0), self.idx(t1)
        if i1 <= i0:
            i1 = min(self.n, i0 + 1)
        return i0, i1

    def window_stats(self, t0, t1):
        """Энергия, всплеск, движение и доля речи в окне, всё в диапазоне 0..1."""
        i0, i1 = self.window(t0, t1)
        db = self.db[i0:i1]
        if len(db) == 0:
            return dict(energy=0.0, burst=0.0, motion=0.0, speech=0.0)
        span = max(self.hi - self.med, 1.0)
        energy = float(np.clip((np.percentile(db, 90) - self.med) / span, 0, 1.2) / 1.2)
        burst = float(np.clip((db.max() - np.median(db)) / 18.0, 0, 1))
        motion = float(np.clip(self.motion[i0:i1].mean(), 0, 1)) if len(self.motion) >= i1 else 0.0
        speech = float((db > self.floor + 8).mean())
        return dict(energy=energy, burst=burst, motion=motion, speech=speech)


def audio_levels(ffmpeg, video, duration, progress, cancel):
    """Громкость всего стрима по кускам HOP секунд."""
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-threads", "1", "-i", str(video), "-vn", "-ac", "1",
           "-ar", "16000", "-f", "s16le", "-"]
    proc = popen(cmd, cancel, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                 stdin=subprocess.DEVNULL)
    hop_samples = int(16000 * HOP)
    block_bytes = hop_samples * 2 * 240  # 2 минуты звука за раз
    chunks = []
    carry = b""
    done_hops = 0
    total_hops = max(1, int(duration / HOP))
    try:
        while True:
            cancel.check()
            data = proc.stdout.read(block_bytes)
            if not data:
                break
            data = carry + data
            n = len(data) // 2 // hop_samples
            if n == 0:
                carry = data
                continue
            usable = n * hop_samples * 2
            x = np.frombuffer(data[:usable], dtype=np.int16).astype(np.float32) / 32768.0
            carry = data[usable:]
            x = x.reshape(n, hop_samples)
            chunks.append(np.sqrt((x * x).mean(axis=1)))
            done_hops += n
            progress(min(0.99, done_hops / total_hops))
            breathe(0.3)
    finally:
        cancel.remove(proc)
        try:
            proc.stdout.close()
        except Exception:
            pass
        proc.wait()
    cancel.check()
    if not chunks:
        raise RuntimeError("В записи нет звука, по такой записи нарезки не сделать.")
    rms = np.concatenate(chunks)
    return 20.0 * np.log10(rms + 1e-5)


def motion_levels(ffmpeg, video, n_hops, region, cancel):
    """Движение в кадре (или в области вебки) по ключевым кадрам. Быстро."""
    vf = []
    if region:
        x, y, w, h = region
        vf.append(f"crop=iw*{w:.4f}:ih*{h:.4f}:iw*{x:.4f}:ih*{y:.4f}")
    vf += ["scale=64:36:flags=area", "format=gray", "showinfo"]
    frame_bytes = 64 * 36
    for variant in (["-fps_mode", "passthrough"], ["-vsync", "0"]):
        cmd = [ffmpeg, "-hide_banner", "-nostdin", *thread_args(), "-skip_frame", "nokey",
               "-i", str(video),
               "-an", "-sn"] + variant + ["-vf", ",".join(vf), "-f", "rawvideo",
                                          "-pix_fmt", "gray", "-"]
        times = []
        frames = []
        proc = popen(cmd, cancel, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                     stdin=subprocess.DEVNULL)

        def read_err():
            for line in iter(proc.stderr.readline, b""):
                m = re.search(rb"pts_time:\s*([0-9.]+)", line)
                if m:
                    times.append(float(m.group(1)))

        t = threading.Thread(target=read_err, daemon=True)
        t.start()
        try:
            while True:
                cancel.check()
                buf = proc.stdout.read(frame_bytes)
                if len(buf) < frame_bytes:
                    break
                frames.append(np.frombuffer(buf, dtype=np.uint8).astype(np.float32))
        finally:
            cancel.remove(proc)
            proc.wait()
            t.join(timeout=5)
        if len(frames) >= 3:
            break
    cancel.check()
    n = min(len(frames), len(times))
    if n < 3:
        return np.zeros(n_hops, dtype=np.float32)
    diffs = np.array([np.abs(frames[i] - frames[i - 1]).mean() for i in range(1, n)],
                     dtype=np.float32)
    tt = np.array(times[1:n], dtype=np.float32)
    grid = (np.arange(n_hops) + 0.5) * HOP
    motion = np.interp(grid, tt, diffs).astype(np.float32)
    scale = np.percentile(motion, 95)
    if scale > 1e-6:
        motion = np.clip(motion / scale, 0, 1)
    else:
        motion = np.zeros(n_hops, dtype=np.float32)
    return motion


def _smooth(x, k):
    k = max(1, int(k))
    return np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same")


def _pick_peaks(signal, count, min_sep_hops, min_value):
    sig = signal.copy()
    peaks = []
    for _ in range(count):
        i = int(np.argmax(sig))
        if sig[i] < min_value:
            break
        peaks.append(i)
        lo, hi = max(0, i - min_sep_hops), min(len(sig), i + min_sep_hops)
        sig[lo:hi] = -1e9
    return peaks


def find_candidates(feat, count, speech_count=6):
    """Возвращает список моментов-кандидатов: [{'t': секунда пика, 'src': откуда}]."""
    db = feat.db
    span = max(feat.hi - feat.med, 1.0)
    loud = np.clip((_smooth(db, 4) - feat.med) / span, 0, 1.5) / 1.5
    base = _smooth(db, 60)
    burst = _smooth(np.clip((db - base) / 20.0, 0, 1), 3)
    mot = _smooth(feat.motion[:feat.n], 6) if len(feat.motion) >= feat.n else np.zeros(feat.n)
    excitement = 0.5 * loud + 0.35 * burst + 0.15 * mot

    min_val = float(np.percentile(excitement, 60))
    peaks = _pick_peaks(excitement, count, int(20 / HOP), min_val)
    cands = [{"t": (i + 0.5) * HOP, "src": "peak"} for i in peaks]

    # Спокойные, но «говорливые» участки: истории, рассуждения.
    speech = (db > feat.floor + 8).astype(np.float32)
    run = _smooth(speech, int(40 / HOP))
    sp_peaks = _pick_peaks(run, speech_count, int(60 / HOP), 0.55)
    for i in sp_peaks:
        t = (i + 0.5) * HOP
        if all(abs(t - c["t"]) > 15 for c in cands):
            cands.append({"t": t, "src": "speech"})
    cands.sort(key=lambda c: c["t"])
    return cands


def analyze(ffmpeg, video, duration, webcam_region, progress, cancel):
    """Полный анализ стрима. progress(0..1)."""
    db = audio_levels(ffmpeg, video, duration, lambda f: progress(f * 0.8), cancel)
    progress(0.8)
    try:
        motion = motion_levels(ffmpeg, video, len(db), webcam_region, cancel)
    except Cancelled:
        raise
    except Exception:  # движение - необязательный бонус
        motion = np.zeros(len(db), dtype=np.float32)
    progress(1.0)
    return Features(db, motion)
