"""Measure the complete footprint of an edit, including changes outside probes.

Use an earlier queue only for the coordinates, direction and scale. All three
measurements are freshly made. A stored reference value, if present, must
still match. Use compare when the baseline must also be the frozen version.
"""

import json
import math

import numpy as np

from .compare import measured
from .detector import SCALES, as_rgb, blur, luma
from .report import dump, fingerprint, rgb


def footprint(reference, before, after):
    """Compare only changed pixels. Averages here are not full-image scores."""
    h, w = before.shape[:2]
    left, top, right, bottom = w, h, 0, 0
    count = better = worse = cost_a = cost_b = peak = 0
    for y in range(0, h, 128):
        a, b = before[y : y + 128], after[y : y + 128]
        changed = (a != b).any(axis=2)
        if not changed.any():
            continue
        yy, xx = np.nonzero(changed)
        left, top = min(left, int(xx.min())), min(top, y + int(yy.min()))
        right, bottom = max(right, int(xx.max()) + 1), max(bottom, y + int(yy.max()) + 1)
        a, b = a[changed].astype(np.int16), b[changed].astype(np.int16)
        ref = reference[y : y + 128][changed].astype(np.int16)
        peak = max(peak, int(np.abs(a - b).max()))
        old = np.abs(a - ref).sum(axis=1)
        new = np.abs(b - ref).sum(axis=1)
        count += len(old)
        better += int((new < old).sum())
        worse += int((new > old).sum())
        cost_a += int(old.sum())
        cost_b += int(new.sum())
    return dict(
        changed=count,
        bounds=[left, top, right, bottom] if count else None,
        peak_rgb_change=peak,
        better=better,
        worse=worse,
        tied=count - better - worse,
        rgb_mae_before=cost_a / (count * 3) if count else None,
        rgb_mae_after=cost_b / (count * 3) if count else None,
    )


def probe(row, reference, before, after):
    x, y = row["point"]
    dx, dy = map(abs, row["axis"])
    h, w = before.shape[:2]
    if not (
        all(type(v) is int for v in (*row["point"], *row["axis"]))
        and dx <= x < w - dx
        and dy <= y < h - dy
        and dx + dy > 0
        and row["polarity"] in ("light", "shadow")
        and row["radius"] in dict(SCALES)
    ):
        raise ValueError("invalid point, axis, polarity or scale")
    sigma = dict(SCALES)[row["radius"]]
    # Include the complete blur kernel and both shoulders. A crop boundary
    # can affect the probe only if that boundary is also a real canvas edge.
    pad = max(31, max(dx, dy) + math.ceil(sigma * 6) + 1)
    x0, y0 = max(0, x - pad), max(0, y - pad)
    q = dict(row, point=[x - x0, y - y0])

    def score(img):
        crop = img[y0 : y + pad + 1, x0 : x + pad + 1]
        return float(measured(q, blur(luma(crop), sigma)))

    target = score(reference)
    recorded = row.get("profile", {}).get("reference")
    if recorded is not None and (not math.isfinite(recorded) or abs(recorded - target) > 0.011):
        raise ValueError(f"{row['id']}: reference no longer matches the probe")

    def state(img):
        actual = score(img)
        item = dict(relief=actual, error=abs(target - actual))
        for radius in (7, 31):
            region = np.s_[max(0, y - radius) : y + radius + 1, max(0, x - radius) : x + radius + 1]
            diff = img[region].astype(np.int16) - reference[region]
            item[str(2 * radius + 1)] = float(np.abs(diff).mean())
        return item

    return dict(
        id=row["id"],
        point=[x, y],
        axis=row["axis"],
        radius=row["radius"],
        polarity=row["polarity"],
        target=target,
        before=state(before),
        after=state(after),
    )


def assess(rows, reference, before, after):
    arrays = [as_rgb(im) for im in (reference, before, after)]
    if any(img.shape != before.shape or img.dtype != np.uint8 for img in arrays):
        raise ValueError("expected three aligned uint8 RGB images")
    records = [probe(row, *arrays) for row in rows]
    counts = {}
    for key in ("error", "15", "63"):
        differences = [r["after"][key] - r["before"][key] for r in records]
        counts[key] = dict(
            better=sum(v < 0 for v in differences),
            worse=sum(v > 0 for v in differences),
            tied=sum(v == 0 for v in differences),
        )
    return dict(
        size=[before.shape[1], before.shape[0]],
        images={
            name: fingerprint(im) for name, im in zip(("reference", "before", "after"), arrays)
        },
        footprint=footprint(*arrays),
        probes=counts,
        records=records,
    )


def run(args):
    if args.output.exists():
        raise FileExistsError(f"choose a new impact file: {args.output}")
    rows = []
    if args.points:
        rows = [
            json.loads(line)
            for line in args.points.read_text(encoding="utf8").splitlines()
            if line.strip()
        ]
    report = assess(rows, rgb(args.reference), rgb(args.baseline), rgb(args.candidate))
    dump(args.output, report)
    print(json.dumps({k: report[k] for k in ("footprint", "probes")}, indent=2))
