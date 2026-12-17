"""Connect signed residuals, separate uncertain boundaries and rank by visibility.

Input consists of registered RGB arrays and the detector's local evidence.
Grouping has deliberately no knowledge of the painting, scene or stroke IDs.
"""

import math
from collections import Counter, defaultdict

import cv2 as cv

from .detector import blur, luma, rank, texture_floor


def components(raw, smoothed, datum, texture, sign):
    # Threshold both the physical difference and its high-frequency part.
    # Sign of the unfiltered measurement prevents halos on a flat background
    # and around single-colour omissions from connecting distinct strokes.
    mask = (
        (smoothed * sign > 1.1 + 1.2 * texture)
        & (raw * sign > 0.35)
        & ((smoothed - datum) * sign > 0.90 + 0.86 * texture)
    ).astype("u1")
    n, labels, stats, centers = cv.connectedComponentsWithStats(mask, connectivity=8)
    return labels, stats


def context(row, layer, texture):
    x, y = row["point"]
    r = row["radius"]
    h, w = layer.shape
    k = max(4, round(r * 1.15))
    lo, hi = (
        layer[max(0, y - k) : min(h, y + k + 1), max(0, x - k) : min(w, x + k + 1)].min(),
        layer[max(0, y - k) : min(h, y + k + 1), max(0, x - k) : min(w, x + k + 1)].max(),
    )
    span = float(hi - lo)
    p = row["source"] if row["queue"] not in ("extra", "edge") else row["observed"]
    p = max(p or row["deficit"], 1.0)
    trust = row["evidence"]
    ratio = span / p
    if trust != "boundary" and (
        ratio > 4.1
        and span > 23
        or span >= 40
        and abs(row["difference"]) > 2.25 * p
        or p < 15
        and span >= 32
    ):
        trust = "attached"
    if trust != "boundary" and (
        row["deficit"] < 1.18 * row["floor"]
        or (p < max(2.5, texture[y, x] * 3.2) and row["radius"] < 7)
    ):
        trust = "faint"
    if trust != row["evidence"]:
        row["score"] = round(row["score"] * (0.64 if trust == "attached" else 0.49), 5)
    row["evidence"] = trust
    row["span"] = round(span, 2)
    return row


def geometry(row, residual):
    """Moments of the connected core in a small aperture, independent of the box.

    This avoids giving a long thin stroke a dot label solely because its local
    tangent is between two sampled directions. Never feed a mask to the player.
    """
    x, y = row["point"]
    r = max(7, min(32, 3 * row["radius"]))
    h, w = residual.shape
    l, t = max(0, x - r), max(0, y - r)
    z = residual[t : y + r + 1, l : x + r + 1] * row["correction"]
    level = max(0.7 * row["floor"], min(float(z[y - t, x - l]) * 0.78, 0.46 * row["deficit"]))
    _, lab = cv.connectedComponents((z > level).astype("u1"))
    center = lab[y - t, x - l]
    if not center:
        return
    m = cv.moments((lab == center).astype("u1"), binaryImage=True)
    n = m["m00"]
    if not n:
        return
    width = m["mu20"] / n
    height = m["mu02"] / n
    xy = m["mu11"] / n
    span = math.hypot(2 * xy, width - height)
    major = math.sqrt(max(1, 6 * (width + height + span) + 1.0))
    minor = math.sqrt(max(1, 6 * (width + height - span) + 1.0))
    row["core"] = [round(major, 1), round(minor, 1), int(n)]
    if major > max(2.5, minor * 2.30):
        row["shape"] = "ridge"
    elif major <= minor * 1.55 and n >= 4:
        row["shape"] = "spot"


def group(ref, art, report):
    """Collapse nearby points only if their measured correction is connected.

    A long connected stroke is represented by several bounded windows.
    Every local measurement remains in the raw report for zoom and re-tests.
    """
    a, b = luma(ref), luma(art)
    h, w = a.shape
    raw = a - b
    s = blur(raw, 0.60)
    bg = blur(raw, 8.0)
    texture = texture_floor(a, b)
    smooth = blur(a, 0.55)
    result = []
    mapping = {}
    for sign in (1, -1):
        labels, stats = components(raw, s, bg, texture, sign)
        regions = defaultdict(list)
        for point in report["candidates"]:
            if point["correction"] != sign:
                continue
            row = context(dict(point), smooth, texture)
            x, y = row["point"]
            # When the exact sample falls below threshold, only bridge 1 px.
            c = int(labels[y, x])
            if not c:
                q = labels[max(y - 1, 0) : y + 2, max(x - 1, 0) : x + 2]
                c = int(q.max()) if q.size else 0
            if not c:
                c = -1
            regions[c].append(row)
        for cid, items in regions.items():
            placed = defaultdict(list)
            for q in sorted(items, key=lambda row: (-row["score"], row["rank"])):
                x, y = q["point"]
                cx, cy = x // 40, y // 40
                best = None
                limit = 39 if cid > 0 else 6
                for i in range(cx - 1, cx + 2):
                    for j in range(cy - 1, cy + 2):
                        for cluster in placed.get((i, j), ()):
                            u, v = cluster["point"]
                            d = math.hypot(x - u, y - v)
                            if d > limit:
                                continue
                            if d > 14 and (
                                cluster["queue"] != q["queue"] or cluster["shape"] != q["shape"]
                            ):
                                continue
                            if best is None or d < best[0]:
                                best = d, cluster
                if best is None:
                    target = dict(q, sites=[], subtypes=Counter(), all_radii=set())
                    target["area"] = int(stats[cid, cv.CC_STAT_AREA]) if cid > 0 else 0
                    placed[cx, cy].append(target)
                    result.append(target)
                else:
                    target = best[1]
                target["sites"].append(q["point"])
                target["subtypes"][q["kind"]] += 1
                target["all_radii"].update(q["radii"])
                mapping[q["id"]] = target["id"]
    local = s - bg
    for q in result:
        if q["queue"] == "absent":
            geometry(q, local)
        xs, ys = zip(*q["sites"])
        padding = max(3, q["radius"])
        q["box"] = [
            max(0, min(xs) - padding),
            max(0, min(ys) - padding),
            min(w, max(xs) + padding + 1),
            min(h, max(ys) + padding + 1),
        ]
        q["scales"] = sorted(q.pop("all_radii"))
        q["subtypes"] = dict(q["subtypes"])
        q["samples"] = len(q["sites"])
        q["raw_rank"] = q["rank"]
        if q["area"] < 4 or (q["area"] < 9 and len(q["scales"]) < 2 and q["deficit"] < 10):
            if q["evidence"] != "boundary":
                q["evidence"] = "faint"
        q["score"] = round(q["score"] * (1.0 + 0.07 * min(q["samples"] - 1, 3)), 5)
    rows = rank(sorted(result, key=lambda q: (-q["score"], q["raw_rank"])))
    return rows, mapping
