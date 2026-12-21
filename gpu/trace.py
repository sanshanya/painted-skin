"""Relate visible color and edge change to individual brush gestures.

Only integer coordinates reach the native worker. Feature type, reference
measurements and expected witness IDs are consulted after rendering.
"""

import csv
import json
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path


def read_points(path):
    if not path:
        return []
    with Path(path).open(encoding="utf-8-sig") as f:
        if Path(path).suffix.lower() == ".csv":
            rows = []
            for r in csv.DictReader(f):
                item = dict(point=[int(r["x"]), int(r["y"])], id=r.get("id"))
                if r.get("change"):
                    if not item["id"]:
                        raise ValueError("a witness change needs a stroke ID")
                    item["expected"] = int(r["change"])
                rows.append(item)
            return rows
        return [json.loads(line) for line in f if line.strip()]


@lru_cache(maxsize=6)
def kernel(radius):
    """Use the analyzer's actual, finite 1-D blur response on float32.

    A unit impulse avoids duplicating the image library's choice of support.
    Normalize to remove a tiny constant-image roundoff in the second axis.
    """
    if radius is None:
        return (1.0,)
    import numpy as np

    from painted_skin.analysis.detector import SCALES, blur

    sigma = dict(SCALES).get(radius)
    if sigma is None:
        raise ValueError(f"unknown detector scale: {radius}")
    n = math.ceil(6 * sigma) + 1
    impulse = np.zeros((1, 2 * n + 1), dtype=np.float32)
    impulse[0, n] = 1
    values = blur(impulse, sigma).ravel()
    weights = values[values > 0].astype(np.float64)
    return tuple(float(v) for v in weights / weights.sum())


def reflect(i, size):
    """OpenCV BORDER_REFLECT_101, including repeated reflections at tiny edges."""
    if size == 1:
        return 0
    j = i % (2 * size - 2)
    return min(j, 2 * size - 2 - j)


def locations(row):
    x, y = row["point"]
    yield x, y
    if "axis" in row:
        dx, dy = row["axis"]
        yield x - dx, y - dy
        yield x + dx, y + dy


def support(row, size):
    """Yield (location, response index, weight) for center and shoulders."""
    weights = kernel(row.get("radius"))
    pad = len(weights) // 2
    for j, (x, y) in enumerate(locations(row)):
        for i, a in enumerate(weights):
            py = reflect(y + i - pad, size[1])
            for k, b in enumerate(weights):
                yield (reflect(x + k - pad, size[0]), py), j, a * b


def pair(value):
    return (
        isinstance(value, (list, tuple)) and len(value) == 2 and all(type(i) is int for i in value)
    )


def coordinates(requests, size):
    w, h = size
    points = {}
    for row in requests:
        if not isinstance(row, dict) or not pair(row.get("point")):
            raise ValueError("expected two integer coordinates")
        if "axis" in row and (
            not pair(row["axis"])
            or not any(row["axis"])
            or row.get("polarity", "light") not in ("light", "shadow")
        ):
            raise ValueError("invalid shoulders or polarity")
        if "radius" in row and ("axis" not in row or type(row["radius"]) is not int):
            raise ValueError("a detector scale needs integer radius and shoulders")
        for x, y in locations(row):
            if not (0 <= x < w and 0 <= y < h):
                raise ValueError(f"expected in-bounds integer coordinates, got {(x, y)}")
        for point, _, _ in support(row, size):
            points[point] = None
        if len(points) > 100_000:
            raise ValueError("split this batch into runs of <=100,000 unique sample points")
    return list(points)


def gray(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def target_score(row):
    profile = row.get("profile")
    target = profile.get("reference") if isinstance(profile, dict) else None
    if type(target) not in (float, int) or not math.isfinite(target):
        return None
    return target


def contribution(row, observations, strokes, size):
    center = observations[tuple(row["point"])]
    sign = -1 if row.get("polarity") == "shadow" else 1
    samples = [observations[p] for p in locations(row)]
    target = target_score(row)

    def contrast(values):
        c, a, b = values
        return min(sign * (c - a), sign * (c - b))

    # Subtract each gesture's signed effect at every support point before
    # taking the min. A removal can change which flank is the limiting one.
    shape = [0.0] * len(samples)
    deltas = defaultdict(lambda: [0.0] * len(samples))
    for p, j, weight in support(row, size):
        sample = observations[p]
        shape[j] += weight * gray(sample["rgba"])
        for n, delta in sample["effects"].items():
            deltas[n][j] += weight * gray(delta)
    if len(samples) == 3:
        raw = [gray(p["rgba"]) for p in samples]
        relief = contrast(shape)
        raw_relief = contrast(raw)
    effects = []
    for n, shifts in deltas.items():
        e = strokes[n - 1]
        d = center["effects"].get(n, [0, 0, 0, 0])
        influence = dict(
            number=n,
            id=e["id"],
            layer=e["layer"],
            stage=e.get("stage", "paint"),
            intent=e.get("intent", ""),
            delta_rgba=d,
            peak_rgb=max(map(abs, d[:3])),
            center=round(gray(d), 4),
        )
        if len(samples) == 3:
            trial = contrast([v - dv for v, dv in zip(shape, shifts)])
            raw_trial = contrast(
                [v - gray(p["effects"].get(n, (0, 0, 0))) for v, p in zip(raw, samples)]
            )
            influence.update(
                contrast=round(relief - trial, 4), raw_contrast=round(raw_relief - raw_trial, 4)
            )
            if target is not None:
                influence["gain_on_omit"] = round(abs(relief - target) - abs(trial - target), 4)
        effects.append(influence)
    effects.sort(
        key=lambda e: (
            abs(e.get("contrast", 0)),
            e["peak_rgb"],
            abs(e["delta_rgba"][3]),
            e["number"],
        ),
        reverse=True,
    )
    res = dict(
        query=row.get("id"),
        point=row["point"],
        rgba=center["rgba"],
        tested_center=center["tested"],
        effects=effects,
    )
    if len(samples) == 3:
        res.update(
            axis=row["axis"],
            polarity=row.get("polarity", "light"),
            radius=row.get("radius"),
            raw_relief=round(raw_relief, 4),
            relief=round(relief, 4),
        )
        if target is not None:
            res.update(reference_relief=target, error=round(abs(relief - target), 4))
    return res


def report(rows, strokes, raw, dest, size):
    observations = {}
    with raw.open() as f:
        for line in f:
            sample = json.loads(line)
            sample["effects"] = {n: delta for _, n, delta in sample["effects"]}
            observations[tuple(sample["point"])] = sample
    checks = 0
    differences = []
    found = 0
    with dest.open("w", encoding="utf8") as f:
        for row in rows:
            item = contribution(row, observations, strokes, size)
            if row.get("expected") is not None:
                checks += 1
                hit = next((e for e in item["effects"] if e["id"] == row["id"]), None)
                actual = hit["peak_rgb"] if hit else 0
                found += int(actual > 0)
                if actual != row["expected"]:
                    differences.append(
                        dict(
                            id=row["id"],
                            point=row["point"],
                            expected=row["expected"],
                            measured=actual,
                        )
                    )
            print(json.dumps(item, ensure_ascii=False, separators=(",", ":")), file=f)
    result = {"queries": len(rows), "distinct_points": len(observations)}
    if checks:
        result.update(
            checked_rgb=checks,
            nonzero_rgb=found,
            exact_rgb=checks - len(differences),
            differences=differences,
        )
    return result
