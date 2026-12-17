"""Read-only, native-coordinate search for small missing light and shadow.

No training, event stream, labelled region, crop or reference-specific
coordinate is needed. Work in opposing pairs, preserving the sign of the
residual. Reference ownership and the nearest plausible match are evaluated
separately from discovery. RGB inputs are sRGB code values in [0, 255].
"""

import math
from collections import Counter, defaultdict

import cv2 as cv
import numpy as np

cv.setNumThreads(1)
# (centre-to-shoulder distance in pixels, prefilter sigma in pixels)
SCALES = ((2, 0.52), (4, 0.94), (7, 1.55), (12, 2.65), (20, 4.4))
TYPES = {
    "missing": "疑似漏画",
    "weak": "反差偏弱",
    "shift": "位置偏移",
    "wide": "偏宽或偏软",
    "narrow": "偏窄",
    "edge": "交界待核",
    "extra": "成画多出",
    "strong": "反差偏强",
    "tone": "局部明度差",
}
POLARITY = {"light": "小高光", "shadow": "小阴影"}
BANDS = {"faint": "淡", "medium": "中", "strong": "强"}
STAGE = {
    "form": (12, 20),
    "light": (7, 12, 20),
    "refine": (4, 7, 12, 20),
    "finish": (2, 4, 7, 12, 20),
}


def as_rgb(image):
    a = np.asarray(image)
    if a.ndim != 3 or a.shape[-1] != 3 or min(a.shape[:2]) < 5 or a.dtype.kind not in "uif":
        raise ValueError("expected a registered RGB image at least 5x5")
    if a.dtype != np.uint8 and (not np.isfinite(a).all() or a.min() < 0 or a.max() > 255):
        raise ValueError("expected finite RGB code values in [0,255]")
    return a


def luma(a):
    return cv.cvtColor(np.ascontiguousarray(a, dtype=np.float32), cv.COLOR_RGB2GRAY)


def blur(z, sigma):
    return cv.GaussianBlur(z, (0, 0), sigma, borderType=cv.BORDER_REFLECT_101)


def noise(z, block=32):
    """Median high-frequency energy by tile. Do not estimate at a crest itself."""
    h, w = z.shape
    block = min(block, h, w)
    bh, bw = math.ceil(h / block), math.ceil(w / block)
    fine = cv.absdiff(z, blur(z, 0.76))
    v = cv.copyMakeBorder(fine, 0, bh * block - h, 0, bw * block - w, cv.BORDER_REPLICATE)
    tiles = v.reshape(bh, block, bw, block).transpose(0, 2, 1, 3).reshape(bh, bw, -1)
    floor = np.median(tiles, axis=2)
    return cv.resize(floor, (bw * block, bh * block), interpolation=cv.INTER_LINEAR)[:h, :w]


def texture_floor(a, b):
    # Shared high-frequency structure (e.g. a narrow eyelash in both images)
    # does not constitute measurement noise. The residual is an independent
    # upper bound on the contribution of texture to the mismatch.
    return np.minimum(np.maximum(noise(a), noise(b)), noise(a - b) + 0.22)


def axes(r):
    v = round(0.70710678 * r)
    a, b = round(0.9238795 * r), round(0.3826834 * r)
    return np.int32([(r, 0), (a, b), (v, v), (b, a), (0, r), (-b, a), (-v, v), (-a, b)])


def relief(z, r):
    """For each sign, take the weaker shoulder on the strongest opposing pair.

    The two endpoints must exist. No reflected samples are treated as data.
    A straight step has zero response in every direction, irrespective of
    which way its gradient points.
    """
    h, w = z.shape
    rise = np.zeros_like(z)
    fall = np.zeros_like(z)
    for dx, dy in axes(r).tolist():
        u, v = abs(dx), abs(dy)
        if 2 * u >= w or 2 * v >= h:
            continue
        sl = np.s_[v : h - v, u : w - u]
        p = z[v + dy : h - v + dy, u + dx : w - u + dx]
        q = z[v - dy : h - v - dy, u - dx : w - u - dx]
        a, b = rise[sl], fall[sl]
        np.maximum(a, z[sl] - np.maximum(p, q), out=a)
        np.maximum(b, np.minimum(p, q) - z[sl], out=b)
    return rise, fall


def shoulder(z, x, y, r, sign):
    """Signed contrast against both shoulders along every measured axis."""
    vec = axes(r)
    dx, dy = vec.T
    x, y = x[:, None], y[:, None]
    h, w = z.shape
    ok = (x >= abs(dx)) & (x < w - abs(dx)) & (y >= abs(dy)) & (y < h - abs(dy))

    def sample(t):
        return z[(y + dy * t).clip(0, h - 1), (x + dx * t).clip(0, w - 1)]

    a, b = (z[y, x] - sample(1)) * sign, (z[y, x] - sample(-1)) * sign
    return np.where(ok, np.minimum(a, b), -512.0), np.where(ok, np.maximum(a, b), -512.0)


def maxima(field, threshold, r):
    """Small local suppression only, before final cross-scale clustering."""
    k = max(1, int(round(0.34 * r)))
    k = min(k, max(1, (min(field.shape) - 1) // 2))
    peak = cv.dilate(field, np.ones((2 * k + 1, 2 * k + 1), "u1"))
    valid = (field == peak) & (field > threshold)
    # Ties on long level runs do not depend on the raster traversal direction.
    if not valid.any():
        return np.empty(0, "i"), np.empty(0, "i")
    y, x = np.where(valid)
    return x.astype("i"), y.astype("i")


def seeds(d, peaks, bg, texture, r, sigma, sign):
    """Discover sub-window evidence before any reporting area is even known."""
    # Keep local sign and robust scales independent. A uniform bias vanishes.
    threshold = (1.65 + 0.45 / sigma) + np.minimum(7.0, texture * (2.1 / max(0.8, sigma)))
    gap = (d - bg) * sign
    # A narrow residual can live on a sloping or differently lit base.
    support = np.minimum(peaks, np.maximum(gap, 0.62 * d * sign))
    support = np.maximum(0, support)
    radius = max(1, round(0.36 * r))
    footprint = cv.boxFilter(
        (support >= threshold * 0.62).astype("f"), -1, (2 * radius + 1,) * 2, normalize=False
    )
    raw = blur(support, max(0.47, sigma * 0.45)) * 0.6 + support * 0.4
    x, y = maxima(raw, threshold * 0.72, r)
    ok = (support[y, x] >= threshold[y, x]) & (
        (footprint[y, x] >= 3) | (support[y, x] > 2.55 * threshold[y, x])
    )
    return x[ok], y[ok], threshold[y[ok], x[ok]], support, footprint, raw


def bilinear(a, x, y):
    """Vectorised reads using bounded remap chunks. Invalid sections are masked separately."""
    if x.size == 0:
        return np.empty(x.shape, "f")
    if len(x) > 16000:
        return np.concatenate(
            [bilinear(a, x[i : i + 16000], y[i : i + 16000]) for i in range(0, len(x), 16000)]
        )
    return cv.remap(
        a, x.astype("f"), y.astype("f"), cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE
    )


def half_width(values, step):
    """Local width at half the lower shoulder contrast, no assumed colour of the base."""
    n = values.shape[1] // 2
    a = values[:, n]
    p = np.maximum(0, a - np.maximum(values[:, 0], values[:, -1]))

    def cross(q):
        delta = a[:, None] - q
        hit = delta >= 0.5 * p[:, None]
        i = np.maximum(1, hit.argmax(axis=1))
        k = np.arange(len(i))
        left, right = delta[k, i - 1], delta[k, i]
        t = np.clip((0.5 * p - left) / np.maximum(0.0001, right - left), 0, 1)
        return np.where(hit.any(1), step * (i - 1 + t), n * step)

    return np.where(p > 0.04, cross(values[:, n::-1]) + cross(values[:, n:]), 0)


def sample_line(a, x, y, nx, ny, r, sign):
    # 17 locations are sufficient for a stable interpolated half-height crossing.
    t = np.linspace(-1.0, 1.0, 17, dtype="f")
    raw = bilinear(a, x[:, None] + nx[:, None] * t, y[:, None] + ny[:, None] * t) * sign
    p = np.maximum(0, raw[:, 8] - np.maximum(raw[:, 0], raw[:, -1]))
    return p, half_width(raw, np.hypot(nx, ny) / 8.0)


def locate(ref, art, x, y, dx, dy, r, sign, expected, spot):
    """Search along the normal, and in 2D for compact marks.

    Candidate evidence is measured on the same normal. A neighbouring glint
    already present in the reference cannot explain a different missing one.
    """
    n = len(x)
    best = np.zeros(n, "f")
    actual = np.zeros(n, "f")
    ux, uy = x.copy(), y.copy()
    h, w = art.shape
    m = max(3, min(8, round(0.8 * r)))
    for delta in range(m + 1):
        if delta == 0:
            offsets = [(0, 0)]
        else:
            offsets = [
                (i, j)
                for j in range(-delta, delta + 1)
                for i in range(-delta, delta + 1)
                if max(abs(i), abs(j)) == delta and i * i + j * j <= m * m
            ]
        for i, j in offsets:
            u = x + i
            v = y + j
            within = (u >= abs(dx)) & (u < w - abs(dx)) & (v >= abs(dy)) & (v < h - abs(dy))
            if delta >= 2:
                within &= spot | (np.abs(i * dy - j * dx) <= r * 1.25)
            ix = np.flatnonzero(within)
            if len(ix) == 0:
                continue
            a, b, p, q = u[ix], v[ix], dx[ix], dy[ix]

            def prominence(z):
                return np.maximum(
                    0,
                    np.minimum(
                        z[b, a] * sign - z[b + q, a + p] * sign,
                        z[b, a] * sign - z[b - q, a - p] * sign,
                    ),
                )

            power = prominence(art)
            dist = math.hypot(i, j)
            expected_i = expected[ix]
            merit = np.minimum(power, expected_i * 1.18) * np.maximum(
                0.28, 1.0 - dist * (0.14 if r < 7 else 0.085)
            )
            if delta:
                # Prefer the local mate and suppress borrowing a neighbour's peak.
                orig = prominence(ref)
                merit *= np.where(orig > expected_i * 1.1, 0.26, 1.0)
            win = merit > best[ix] + 0.0001
            if not win.any():
                continue
            k = ix[win]
            best[k], actual[k] = merit[win], power[win]
            ux[k], uy[k] = a[win], b[win]
    return ux, uy, actual


def classify(ref, art, d, bg, texture, r, sigma, peaks, sign):
    """Separate source detail from opposite-polarity additions and edge residuals."""
    x, y, floor, evidence, footprint, scores = seeds(d, peaks, bg, texture, r, sigma, sign)
    if not len(x):
        return []
    n = len(x)
    idx = np.arange(n)
    rv, rs = shoulder(ref, x, y, r, sign)
    inv, ins = shoulder(art, x, y, r, -sign)
    dv, _ = shoulder(d, x, y, r, sign)

    # The strongest reference direction need not be the direction of the
    # residual. Require agreement on both shoulders where possible.
    def evidence_in(v):
        return np.maximum(0, np.minimum(v, 1.45 * np.maximum(dv, 0))) + 0.08 * np.maximum(v, 0)

    er, ei = evidence_in(rv), evidence_in(inv)
    best, alt = er.max(1), ei.max(1)
    direct = (best >= floor * 0.78) & (best >= alt * 0.72)
    inverse = (~direct) & (alt >= floor * 0.78)
    kind = np.where(direct, 1, np.where(inverse, -1, 0))
    axis = np.where(direct, er.argmax(1), np.where(inverse, ei.argmax(1), dv.argmax(1)))
    dx, dy = axes(r)[axis].T
    anchor = np.where(direct, rv[idx, axis], np.where(inverse, inv[idx, axis], dv[idx, axis]))
    opposite = np.where(direct, rs[idx, axis], np.where(inverse, ins[idx, axis], anchor))
    span = np.maximum(0, opposite - anchor)
    directions = np.where(direct[:, None], rv, np.where(inverse[:, None], inv, dv))
    spot = (directions >= anchor[:, None] * 0.58).sum(1) >= 6
    px = x.copy()
    py = y.copy()
    strength = np.zeros(n, "f")
    seen = np.zeros(n, "f")
    side_width = np.zeros(n, "f")
    owner_width = np.zeros(n, "f")
    retained = np.zeros(n, "f")
    moved = np.zeros(n, bool)
    for which, u, v, s in [(1, ref, art, sign), (-1, art, ref, -sign)]:
        j = np.flatnonzero(kind == which)
        if not j.size:
            continue
        a, b, ex, ey = x[j], y[j], dx[j], dy[j]
        nom, owner_width[j] = sample_line(u, a, b, ex, ey, r, s)
        seen[j], initial_width = sample_line(v, a, b, ex, ey, r, s)
        actual = locate(u, v, a, b, ex, ey, r, s, nom, spot[j])
        tx, ty, power = actual
        px[j], py[j] = tx, ty
        strength[j] = power
        _, side_width[j] = sample_line(v, tx, ty, ex, ey, r, s)
        # Equivalent nearby offset? A flat y=const line on its own is not
        # an alternative explanation for an isolated glint.
        frac = power / np.maximum(nom, 0.1)
        shift = np.hypot(tx - a, ty - b)
        width_ratio = side_width[j] / np.maximum(owner_width[j], 0.1)
        centred = seen[j] / np.maximum(nom, 0.1)
        # Misregistration must add pigment at the displaced site as well
        # as lose it at the anchor. A nearby *unchanged* line is not a move.
        opposite = -d[ty, tx] * sign
        pair = opposite >= np.maximum(0.8 * floor[j], np.minimum(nom, power) * 0.10)
        keep = (shift < 1.4) | pair
        strength[j] = np.where(keep, power, seen[j])
        side_width[j] = np.where(keep, side_width[j], initial_width)
        px[j] = np.where(keep, tx, a)
        py[j] = np.where(keep, ty, b)
        retained[j] = np.where(keep, frac, centred)
        moved[j] = (
            pair
            & (shift >= 1.4)
            & (frac >= 0.53)
            & (frac <= 2.15)
            & (width_ratio > 0.36)
            & (width_ratio < 2.55)
            & (centred < 0.71)
        )
    border = np.where(
        (x - abs(dx) >= 0)
        & (x + abs(dx) < ref.shape[1])
        & (y - abs(dy) >= 0)
        & (y + abs(dy) < ref.shape[0]),
        1,
        0,
    )
    assert border.all()
    raw = d[y, x] * sign
    local = evidence[y, x]
    support = footprint[y, x]
    score = scores[y, x]
    sides = dv[idx, axis]
    shift = np.hypot(px - x, py - y)
    # Isolated islands and thin ridges are shown separately in the report.
    records = []
    for i in range(n):
        p = float(anchor[i])
        ratio = float(retained[i])
        a = float(strength[i])
        loss = float(local[i])
        tol = float(floor[i])
        near = float(shift[i])
        rw = float(owner_width[i])
        aw = float(side_width[i])
        spread = float(span[i])
        skew = spread > max(18, p * 2.2)
        # A one-pixel shift with a near-identical profile is expected after
        # rasterisation. Do not call it a lost brush stroke.
        if moved[i]:
            if inverse[i]:
                continue
            label = "shift"
        elif direct[i]:
            if near > 1.4 and ratio > 0.45:
                label = "edge"
            elif ratio < 0.23 and a < max(tol, 0.24 * p):
                label = "missing"
            elif rw > 0.5 and aw > rw * 1.32 and aw - rw >= 0.68 and ratio >= 0.31:
                label = "wide"
            elif rw > 0.5 and aw < rw * 0.70 and rw - aw >= 0.66 and ratio >= 0.44:
                label = "narrow"
            elif ratio < 0.76 and p - a >= tol * 0.64:
                label = "weak"
            elif near <= 1.42 and 0.76 <= ratio <= 1.32 and loss < max(8, p * 0.72):
                continue
            else:
                label = "tone"
        elif inverse[i]:
            if near > 1.4 and ratio > 0.44:
                continue
            if ratio < 0.27:
                label = "extra"
            elif ratio < 0.72:
                label = "strong"
            elif ratio > 0.76 and near <= 1.42 and loss < max(8, p * 0.72):
                continue
            else:
                label = "tone"
        else:
            label = "edge"
        # A contrast change whose only evidence is a large step or a different
        # base luminance remains accessible but never counts as a clear omission.
        if raw[i] < tol * 0.30:
            # A compensated difference against a shifted base is useful
            # evidence, but the correction is not unambiguously signed.
            label = "tone"

        confidence = "primary"
        if label in ("edge", "tone"):
            confidence = "boundary"
        elif skew and (loss > p * 1.6 or p < 0.23 * spread):
            confidence = "attached"
        elif support[i] < 3 or score[i] < tol * 1.24 or p < tol * 1.22:
            confidence = "faint"
        if label in ("weak", "missing") and (
            (sides[i] < tol * 0.4 and skew)
            or (loss > 2.6 * p and spread > 2 * p)
            or (p > 5 * loss and raw[i] < tol)
        ):
            confidence = "attached"
        # A soft clamp on high contrast keeps long dark outlines from
        # monopolising the shortlist. Regions never affect this raw score.
        impact = min(loss, p * 1.45) if kind[i] else loss
        area = min(1.0, float(support[i]) / max(4, (0.63 * r) ** 2))
        snr = impact / max(tol, 1.0)
        salience = math.log1p(impact) * min(1.5, math.sqrt(snr * 0.53)) * (0.62 + 0.38 * area)
        if label in ("missing", "weak", "extra", "strong"):
            salience *= 0.66 + 0.34 * max(0.0, 1.0 - min(ratio, 1.0))
        salience *= min(1.0, float(score[i]) / max(1.0, loss) * 1.17)
        salience /= (r / 2) ** 0.14
        if confidence == "attached":
            salience *= 0.72
        if confidence == "faint":
            salience *= 0.58
        if confidence == "boundary":
            salience *= 0.41
        if near < 0.01 or a < max(0.20 * p, 1.45):
            match = None
        else:
            match = [int(px[i]), int(py[i])]
        sign_for_mark = -sign if inverse[i] else sign
        band = "faint" if p < 12 else "medium" if p < 34 else "strong"
        X, Y = int(x[i]), int(y[i])
        records.append(
            dict(
                point=[X, Y],
                radius=r,
                axis=[int(dx[i]), int(dy[i])],
                polarity="light" if sign_for_mark == 1 else "shadow",
                correction=sign,
                evidence=confidence,
                kind=label,
                shape="spot" if spot[i] else "ridge",
                band=band,
                source=round(p if direct[i] else a, 2) if kind[i] else None,
                observed=round(a if direct[i] else p, 2) if kind[i] else None,
                center=round(float(seen[i]), 2) if kind[i] else None,
                width=[round(rw, 2), round(aw, 2)]
                if direct[i]
                else [round(aw, 2), round(rw, 2)]
                if inverse[i]
                else None,
                match=match,
                distance=round(near, 2) if match is not None else None,
                difference=round(float(d[Y, X]), 2),
                bias=round(float(bg[Y, X]), 2),
                deficit=round(loss, 2),
                opposing=round(float(sides[i]), 2),
                flank_span=round(spread, 2),
                floor=round(tol, 2),
                support=int(round(float(support[i]))),
                score=round(salience, 5),
            )
        )
    return records


def scan_scale(a, b, texture, r, sigma):
    ref, art = blur(a, sigma), blur(b, sigma)
    d = ref - art
    bg = blur(d, r * 1.14)
    positive, negative = relief(d, r)
    return classify(ref, art, d, bg, texture, r, sigma, positive, 1) + classify(
        ref, art, d, bg, texture, r, sigma, negative, -1
    )


def suppress(rows):
    """Fuse nearby answers across scales. Never fuse a light with a dark."""
    bins = defaultdict(list)
    result = []
    for q in sorted(
        rows, key=lambda item: (-item["score"], item["radius"], item["point"][1], item["point"][0])
    ):
        x, y = q["point"]
        p = q["correction"]
        X, Y = x // 24, y // 24
        duplicate = None
        for u in range(X - 1, X + 2):
            for v in range(Y - 1, Y + 2):
                for a in bins.get((u, v, p), ()):
                    i, j = a["point"]
                    if math.hypot(i - x, j - y) <= max(4, 0.91 * max(q["radius"], a["radius"])):
                        duplicate = a
                        break
                if duplicate:
                    break
            if duplicate:
                break
        if duplicate is not None:
            duplicate["radii"].add(q["radius"])
            continue
        q = dict(q, radii={q["radius"]})
        bins[X, Y, p].append(q)
        result.append(q)
    for q in result:
        q["radii"] = sorted(q["radii"])
    return result


def rank(rows):
    """Independent queues by polarity, confidence, contrast and vicinity."""
    nearby = Counter()
    groups = Counter()
    for i, q in enumerate(rows):
        x, y = q["point"]
        primary = q["kind"] in ("missing", "weak", "wide", "narrow")
        more = q["kind"] in ("extra", "strong")
        channel = (
            "absent"
            if primary
            else "extra"
            if more
            else "offset"
            if q["kind"] == "shift"
            else "edge"
        )
        q["queue"] = channel
        k = (channel, q["polarity"], q["band"], q["evidence"])
        cell = k + (x // 96, y // 96)
        q["local_order"] = nearby[cell] + 1
        q["strength_order"] = i + 1
        q["priority"] = round(q["score"] / (1.0 + nearby[cell] * 0.84), 6)
        nearby[cell] += 1
    for q in sorted(rows, key=lambda v: -v["priority"]):
        k = q["queue"], q["polarity"], q["band"], q["evidence"]
        groups[k] += 1
        q["queue_order"] = groups[k]
        tier = {"primary": 1, "attached": 2.9, "faint": 6, "boundary": 9}[q["evidence"]]
        kind = {
            "missing": 1,
            "weak": 1.17,
            "shift": 3,
            "wide": 1.72,
            "narrow": 2,
            "strong": 3.6,
            "extra": 3.6,
            "edge": 6,
            "tone": 6,
        }[q["kind"]]
        q["_order"] = q["queue_order"] * tier * kind
    rows.sort(key=lambda v: (v.pop("_order"), -v["priority"]))
    for i, q in enumerate(rows, 1):
        q["rank"] = i
        x, y = q["point"]
        q["id"] = "%s-%04d-%04d" % ("L" if q["correction"] == 1 else "D", x, y)
    return rows


def scan(reference, image, stage="finish", progress=None):
    """Return every retained site, not just the first review page."""
    if stage not in STAGE:
        raise ValueError("unknown detail stage")
    a, b = as_rgb(reference), as_rgb(image)
    if a.shape != b.shape:
        raise ValueError("registered RGB images must have equal dimensions")
    h, w = a.shape[:2]
    x, y = luma(a), luma(b)
    texture = texture_floor(x, y)
    found = []
    scales = []
    for radius, sigma in SCALES:
        if radius not in STAGE[stage] or 2 * radius >= max(w, h):
            continue
        part = scan_scale(x, y, texture, radius, sigma)
        scales.append(dict(radius=radius, sigma=sigma, before_suppression=len(part)))
        if progress:
            progress(scales[-1])
        found.extend(part)
    rows = rank(suppress(found))
    return dict(
        size=[w, h],
        stage=stage,
        scales=scales,
        total=len(rows),
        counts=dict(Counter(q["kind"] for q in rows)),
        evidence=dict(Counter(q["evidence"] for q in rows)),
        candidates=rows,
    )
