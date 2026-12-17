"""Independent, conservative search for coherent differences on a sloping base.

The ordinary detector asks whether the reference contains a local peak.
Here the weaker claim is only that the *difference* contains one. Opposing
pairs remove a locally linear light gradient. Opposite residuals disqualify
likely displaced contours. No stroke or semantic data enter this search.
"""

import math
from collections import defaultdict

import cv2 as cv
import numpy as np

from .detector import SCALES, STAGE, axes, blur, luma, maxima, shoulder, texture_floor


def contrasts(z, x, y, r):
    dx, dy = axes(r).T
    a = z[y[:, None] + dy, x[:, None] + dx]
    b = z[y[:, None] - dy, x[:, None] - dx]
    return a, b


def measure(a, b, raw, smooth, texture, near, r, sigma):
    """Verify local support on both sides of multiple distinct diameters."""
    h, w = smooth.shape
    outer = round(1.6 * r)
    filtered = blur(smooth, 1.18 * r)
    signed = smooth - filtered
    # Reject the inverted halo of a mark on an otherwise flat background.
    response = np.where(smooth * signed > 0, np.minimum(abs(signed), abs(smooth)), 0.0)
    limit = 0.55 + texture * (3.2 / max(0.8, sigma))
    x, y = maxima(response, limit, r)
    valid = (x >= outer) & (x < w - outer) & (y >= outer) & (y < h - outer)
    x, y = x[valid], y[valid]
    if not x.size:
        return []
    sign = np.where(smooth[y, x] > 0, 1, -1).astype("f")
    take = (near[(sign < 0).astype(int), y, x] == 0) & (raw[y, x] * sign > 0.28)
    x, y, sign = x[take], y[take], sign[take]
    if not x.size:
        return []
    # Estimate the local baseline and its variability on a larger ring.
    u, v = contrasts(smooth, x, y, outer)
    ring = (u + v) * 0.5
    base = np.median(ring, axis=1)
    mad = np.median(abs(ring - base[:, None]), axis=1)
    gain = (smooth[y, x] - base) * sign
    opposing = np.minimum(u * sign[:, None], v * sign[:, None])
    halo = (opposing < (-0.37 * gain)[:, None]).sum(1)
    floor = limit[y, x]
    # The smallest ring is the one most exposed to single-pixel noise.
    good = (gain > np.maximum((1.5 if r == 2 else 1.18) * floor, 4.6 * mad)) & (halo <= 1)
    # Centre vs both endpoints. No inferred continuation beyond the frame.
    paired = shoulder(smooth, x, y, r, sign[:, None])[0]
    peak = paired.max(1)
    fraction = np.maximum(0.38 * gain, 0.55 * floor)
    count = (paired >= fraction[:, None]).sum(1)
    good &= (count >= 3) & (peak >= np.maximum(0.65 * gain, 0.75 * floor))
    # Each response must be confirmed by several real samples before blur.
    k = max(1, round(0.4 * r))
    hits = np.zeros_like(x)
    for j in range(-k, k + 1):
        for i in range(-k, k + 1):
            if i * i + j * j > k * k + 1:
                continue
            hits += raw[y + j, x + i] * sign >= np.maximum(0.28, 0.25 * gain)
    good &= hits >= max(5, round(1.1 * k * k))
    # A broad background change may include opposite slopes. Require the
    # residual crest to survive a second, denser scale as well.
    small = blur(raw, max(0.42, 0.62 * sigma))
    core = shoulder(small, x, y, r, sign[:, None])[0]
    good &= ((core > 0.32 * gain[:, None]) & (paired >= fraction[:, None])).sum(1) >= 3
    ids = np.flatnonzero(good)
    if not len(ids):
        return []
    ref = shoulder(blur(a, sigma), x[ids], y[ids], r, sign[ids, None])[0]
    art = shoulder(blur(b, sigma), x[ids], y[ids], r, sign[ids, None])[0]
    # Prefer an axis on which the source also has a signed local crest.
    axis = (paired[ids] + 0.35 * np.clip(ref, 0, paired[ids].clip(0))).argmax(1)
    found = []
    for j, i in enumerate(ids):
        q = int(axis[j])
        X, Y = int(x[i]), int(y[i])
        p = int(sign[i])
        src, seen = float(ref[j, q]), float(art[j, q])
        strength = float(gain[i])
        snr = strength / float(floor[i] + mad[i])
        rank = (
            math.log1p(strength)
            * min(2.0, math.sqrt(snr / 2.0))
            * (0.45 + 0.55 * int(count[i]) / 8)
        )
        if src < 0.4 * strength:
            rank *= 0.48
        found.append(
            dict(
                point=[X, Y],
                correction=p,
                polarity="light" if p == 1 else "shadow",
                axis=axes(r)[q].tolist(),
                radius=r,
                source=round(max(0.0, src), 2),
                observed=round(max(0.0, seen), 2),
                difference=round(float(smooth[Y, X]), 2),
                deficit=round(strength, 2),
                score=round(rank, 5),
                floor=round(float(floor[i]), 2),
                signals=int(count[i]),
                support=int(hits[i]),
                variation=round(float(mad[i]), 2),
                bias=round(float(base[i]), 2),
            )
        )
    return found


def additional(ref, art, main, stage="finish"):
    """Return only previously unreported locations of a given sign."""
    a, b = luma(ref), luma(art)
    raw = a - b
    h, w = a.shape
    near = np.zeros((2, h, w), "u1")
    for q in main:
        x, y = q["point"]
        near[int(q["correction"] < 0), y, x] = 1
    j, i = np.ogrid[-3:4, -3:4]
    for s in range(2):
        near[s] = cv.dilate(near[s], np.uint8(i * i + j * j <= 9))
    texture = texture_floor(a, b)
    proposals = []
    for radius, sigma in SCALES:
        if radius not in STAGE[stage] or 2 * round(1.6 * radius) >= min(w, h):
            continue
        proposals += measure(a, b, raw, blur(raw, sigma), texture, near, radius, sigma)
    # One location per previously unreported island. A long glint already
    # represented in the main list must not return as dozens of small alerts.
    fine = blur(raw, 0.65)
    base = blur(raw, 8.0)
    islands = []
    covered = []
    for k, p in enumerate((1, -1)):
        area = (
            (fine * p > 0.35) & (raw * p > 0.1) & ((fine - base) * p > 0.44 + 0.67 * texture)
        ).astype("u1")
        _, labels = cv.connectedComponents(area, connectivity=8)
        islands.append(labels)
        covered.append(set(np.unique(labels[near[k] > 0]).tolist()) | {0})
    # Greedy cross-scale suppression is isolated from the main queue.
    cells = defaultdict(list)
    result = []
    for q in sorted(proposals, key=lambda q: (-q["score"], q["radius"], q["point"])):
        x, y = q["point"]
        r = q["radius"]
        p = q["correction"]
        k = int(p < 0)
        region = int(islands[k][y, x])
        if region in covered[k]:
            continue
        s, t = x // 24, y // 24
        previous = (
            a
            for i in range(s - 1, s + 2)
            for j in range(t - 1, t + 2)
            for a in cells.get((i, j, p), ())
        )
        if any(math.dist(q["point"], v["point"]) <= max(4, r, v["radius"]) for v in previous):
            continue
        covered[k].add(region)
        cells[s, t, p].append(q)
        q.update(
            id=("S-L" if p == 1 else "S-D") + f"-{x:04d}-{y:04d}",
            rank=len(result) + 1,
            box=[x - r, y - r, x + r + 1, y + r + 1],
            reference=ref[y, x].tolist(),
            painting=art[y, x].tolist(),
            queue="signal",
            focus=False,
            kind="signal",
            family="signal",
            evidence="signal",
            band="faint" if q["deficit"] < 12 else "medium" if q["deficit"] < 34 else "strong",
        )
        result.append(q)
    return result
