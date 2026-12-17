"""Compare registered paintings on fixed areas and search for local regressions."""

import json
import cv2 as cv
import numpy as np

from .detector import luma
from .report import rgb


def errors(ref, art):
    delta = art.astype("f") - ref
    y = luma(delta)
    edge = sum(abs(cv.Sobel(y, -1, i, 1 - i, scale=0.125)) for i in (0, 1)) / 2
    return dict(rgb=np.abs(delta).mean(axis=2), edge=edge)


def measure(ref, baseline, candidate, areas, window=16):
    if ref.shape != baseline.shape or ref.shape != candidate.shape:
        raise ValueError("aligned RGB images of equal size required")
    if not isinstance(areas, dict) or not areas or window < 1:
        raise ValueError("provide named areas and a positive window size")
    h, w = ref.shape[:2]
    old, new = errors(ref, baseline), errors(ref, candidate)
    report = {}
    for name, box in areas.items():
        if not isinstance(box, (list, tuple)) or len(box) != 4 or any(type(v) is not int for v in box):
            raise ValueError(f"invalid area {name}")
        x, y, u, v = box
        if not (0 <= x < u <= w and 0 <= y < v <= h):
            raise ValueError(f"out of bounds area {name}")
        item = report[name] = dict(box=box)
        width, height = min(window, u - x), min(window, v - y)
        for key in old:
            a, b = old[key][y:v, x:u], new[key][y:v, x:u]
            delta = cv.boxFilter(b - a, cv.CV_64F, (width, height), anchor=(0, 0))[
                : v - y - height + 1, : u - x - width + 1
            ]
            j, i = map(int, np.unravel_index(delta.argmax(), delta.shape))
            peak = float(delta[j, i])
            item[key] = dict(
                before=float(a.mean(dtype="d")),
                after=float(b.mean(dtype="d")),
                worst=dict(box=[x + i, y + j, x + i + width, y + j + height], increase=peak)
                if peak > 1e-7
                else None,
            )
    return report


def run(args):
    areas = json.loads(args.areas.read_text(encoding="utf-8"))
    result = measure(
        rgb(args.reference), rgb(args.baseline), rgb(args.candidate), areas, args.window
    )
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
