"""Узнавание вебки по фото.

Ты загружаешь снимки, на которых выделена твоя вебка. Приложение запоминает, как она выглядит
(фон, шкаф, подсветка, ты сам), и в каждом отрывке стрима находит её по этим снимкам,
даже если на экране ещё модель, реакция или другие лица. Рамка вебки определяется точно по
контуру выделенного снимка.
"""
import subprocess
import time

import numpy as np
from PIL import Image

from .config import REFS_DIR
from .ffutil import popen


def list_refs():
    REFS_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(REFS_DIR.glob("*.png"))


def add_reference(src_path, crop=None):
    """Сохраняет снимок вебки. crop = (x, y, w, h) в долях снимка: вырезается только вебка."""
    REFS_DIR.mkdir(parents=True, exist_ok=True)
    img = Image.open(src_path).convert("RGB")
    if crop:
        w, h = img.size
        box = (int(crop[0] * w), int(crop[1] * h), int((crop[0] + crop[2]) * w),
               int((crop[1] + crop[3]) * h))
        img = img.crop(box)
    name = REFS_DIR / f"ref_{int(time.time() * 1000)}.png"
    img.save(name)
    return name


def remove_reference(path):
    try:
        path.unlink()
    except Exception:
        pass


def analysis_size(width, height):
    """Размер кадра для поиска: высота 720, ширина с тем же соотношением сторон."""
    if not width or not height:
        return 1280, 720
    w = int(round(720.0 * width / height / 2.0)) * 2
    return max(w, 2), 720


def grab_gray_frame(ffmpeg, video, t, size, cancel=None):
    w, h = size
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", str(video),
           "-frames:v", "1", "-vf", f"scale={w}:{h}:flags=area", "-f", "rawvideo",
           "-pix_fmt", "gray", "-"]
    proc = popen(cmd, cancel, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                 stdin=subprocess.DEVNULL)
    try:
        data = proc.stdout.read()
    finally:
        if cancel is not None:
            cancel.remove(proc)
        proc.wait()
    if len(data) < w * h:
        return None
    return np.frombuffer(data[:w * h], dtype=np.uint8).reshape(h, w)


class WebcamFinder:
    def __init__(self, ref_paths):
        import cv2
        self.cv2 = cv2
        self.sift = cv2.SIFT_create(nfeatures=2500)
        self.matcher = cv2.BFMatcher(cv2.NORM_L2)
        self.refs = []
        for p in ref_paths:
            try:
                img = cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            except Exception:
                img = None
            if img is None:
                continue
            h, w = img.shape
            k = min(1.0, 800.0 / max(h, w))
            if k < 1.0:
                img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
                h, w = img.shape
            kp, des = self.sift.detectAndCompute(img, None)
            if des is None or len(kp) < 15:
                continue
            self.refs.append({"path": p, "w": w, "h": h, "kp": kp, "des": des})

    @property
    def ready(self):
        return bool(self.refs)

    def locate(self, gray):
        """Ищет вебку на кадре. Возвращает (рамка [x,y,w,h] в долях кадра, число совпадений) или None."""
        cv2 = self.cv2
        if gray is None or not self.refs:
            return None
        kp2, des2 = self.sift.detectAndCompute(gray, None)
        if des2 is None or len(kp2) < 15:
            return None
        fh, fw = gray.shape
        best = None
        for ref in self.refs:
            try:
                knn = self.matcher.knnMatch(ref["des"], des2, k=2)
            except Exception:
                continue
            good = [m for m, n in (p for p in knn if len(p) == 2) if m.distance < 0.75 * n.distance]
            if len(good) < 10:
                continue
            src = np.float32([ref["kp"][m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
            dst = np.float32([kp2[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
            hm, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
            if hm is None or mask is None:
                continue
            inliers = int(mask.sum())
            if inliers < 12:
                continue
            corners = np.float32([[0, 0], [ref["w"], 0], [ref["w"], ref["h"]],
                                  [0, ref["h"]]]).reshape(-1, 1, 2)
            quad = cv2.perspectiveTransform(corners, hm).reshape(4, 2)
            if not self._valid(quad, ref, fw, fh):
                continue
            x0, y0 = np.clip(quad.min(axis=0), 0, [fw, fh])
            x1, y1 = np.clip(quad.max(axis=0), 0, [fw, fh])
            rect = [float(x0 / fw), float(y0 / fh), float((x1 - x0) / fw), float((y1 - y0) / fh)]
            if best is None or inliers > best[1]:
                best = (rect, inliers)
        return best

    def _valid(self, quad, ref, fw, fh):
        cv2 = self.cv2
        if not cv2.isContourConvex(quad.astype(np.float32)):
            return False

        def angle(p, q):
            d = q - p
            return abs(np.degrees(np.arctan2(d[1], d[0])))

        top = angle(quad[0], quad[1])
        left = abs(angle(quad[0], quad[3]) - 90)
        if min(top, 180 - top) > 10 or left > 10:
            return False
        w = np.linalg.norm(quad[1] - quad[0])
        h = np.linalg.norm(quad[3] - quad[0])
        if w < 40 or h < 40:
            return False
        if w * h > 0.8 * fw * fh or (w > 0.9 * fw and h > 0.9 * fh):
            return False   # снимок был не вырезкой вебки, а целым кадром
        ar_ref = ref["w"] / ref["h"]
        ar = w / h
        return 1 / 1.35 < ar / ar_ref < 1.35


def find_for_clip(ffmpeg, video, start, end, info, finder, cancel=None, samples=4):
    """Ищет вебку на нескольких кадрах отрезка. Возвращает рамку (доли кадра) или None."""
    if finder is None or not finder.ready:
        return None
    size = analysis_size(info.width, info.height)
    found = []
    for q in np.linspace(0.12, 0.88, samples):
        if cancel is not None:
            cancel.check()
        gray = grab_gray_frame(ffmpeg, video, start + q * (end - start), size, cancel)
        res = finder.locate(gray)
        if res:
            found.append(res[0])
    if len(found) < max(2, samples // 2):
        return None
    arr = np.array(found)
    return [float(v) for v in np.median(arr, axis=0)]
