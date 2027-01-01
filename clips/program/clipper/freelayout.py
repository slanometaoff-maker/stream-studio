"""Свободная расстановка блоков на вертикальном кадре. Всё в долях кадра 1080x1920: [x, y, ширина, высота]."""
TEMPLATES = {
    "Вебка сверху": {"out": {"cam": [0, .06, 1, .34], "game": [0, .40, 1, .50]}, "sub_y": .38},
    "Вебка снизу": {"out": {"game": [0, .06, 1, .50], "cam": [0, .56, 1, .34]}, "sub_y": .54},
    "Вебка в углу": {"out": {"game": [0, .16, 1, .62], "cam": [.58, .06, .38, .20]}, "sub_y": .74},
    "Игра по центру": {"out": {"game": [.04, .34, .92, .36], "cam": [.18, .07, .64, .24]}, "sub_y": .75},
}
W, H = 1080, 1920


def fix(rect):
    """Рамка не выходит за кадр и не становится меньше 10 процентов."""
    x, y, w, h = (float(v) for v in rect)
    w, h = min(max(w, .1), 1), min(max(h, .1), 1)
    return [round(min(max(x, 0), 1 - w), 4), round(min(max(y, 0), 1 - h), 4), round(w, 4), round(h, 4)]


def blocks(out, sources):
    """sources: {'cam': рамка на стриме или None, 'game': ...}. Вебка кладётся поверх игры."""
    result = []
    for kind in ("game", "cam"):
        if sources.get(kind) and out.get(kind):
            x, y, w, h = fix(out[kind])
            result.append({"kind": kind, "src": sources[kind],
                           "dst": (int(x * W) // 2 * 2, int(y * H) // 2 * 2, int(w * W) // 2 * 2, int(h * H) // 2 * 2)})
    return result
