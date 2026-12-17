"""Read-only checks on the context of each automatically found local defect.

An ordinary gradient, a displaced edge and an omitted dot can give the same
signed error at the centre. Compare a 2D neighbourhood, not only one pixel.
The translation is a hypothesis to report; neither input is registered again.
"""

import math
from collections import Counter

import numpy as np

from .detector import blur, luma, shoulder


def offsets(limit):
    return sorted(
        [
            (i, j)
            for i in range(-limit, limit + 1)
            for j in range(-limit, limit + 1)
            if i * i + j * j <= limit * limit
        ],
        key=lambda t: t[0] * t[0] + t[1] * t[1],
    )


def context_fit(ref, art, x, y, r):
    """Robustly compare 2D patches after a single constant brightness offset.

    The offset is estimated only from the outer two rings. Retain the centre
    in the objective so a different nearby mark cannot fill the gap for free.
    """
    if not len(x):
        return {}
    h, w = ref.shape
    step = max(1, round(r / 4))
    limit = max(3, min(6, round(r * 0.84)))
    edge = np.maximum.outer(np.abs(np.arange(-4, 5)), np.abs(np.arange(-4, 5))).ravel()
    collar = edge >= 3
    dx, dy = np.meshgrid(np.arange(-4, 5, dtype="i") * step, np.arange(-4, 5, dtype="i") * step)
    X, Y = x[:, None] + dx.ravel(), y[:, None] + dy.ravel()
    patch = ref[Y.clip(0, h - 1), X.clip(0, w - 1)]
    norm = patch - patch.mean(1, keepdims=True)
    scale = np.sqrt((norm * norm).mean(1))
    best = np.full(len(x), np.inf, "f")
    ux = np.zeros_like(x)
    uy = np.zeros_like(x)
    err = bias0 = raw0 = None
    final = np.zeros_like(best)
    bestbias = np.zeros_like(best)
    for i, j in offsets(limit):
        sample = art[(Y + j).clip(0, h - 1), (X + i).clip(0, w - 1)]
        diff = patch - sample
        bias = diff[:, collar].mean(1)
        diff -= bias[:, None]
        rms = np.sqrt(np.mean(diff * diff, axis=1))
        dist = math.hypot(i, j)
        price = rms + 0.024 * dist * scale + 0.27 * dist
        if not dist:
            err = rms
            bias0 = bias
            raw0 = diff[:, 40]
        ok = price < best
        if not ok.any():
            continue
        ux[ok], uy[ok] = i, j
        best[ok] = price[ok]
        final[ok] = rms[ok]
        bestbias[ok] = bias[ok]
    u = (x + ux).clip(0, w - 1)
    v = (y + uy).clip(0, h - 1)
    matched = art[(Y + uy[:, None]).clip(0, h - 1), (X + ux[:, None]).clip(0, w - 1)]
    changed = matched - matched.mean(1, keepdims=True)
    gain = np.mean(changed * norm, axis=1) / np.maximum(scale * scale, 0.001)
    corr = np.mean(changed * norm, axis=1) / np.maximum(
        scale * np.sqrt(np.mean(changed * changed, axis=1)), 0.001
    )
    return dict(
        x=u,
        y=v,
        err=err,
        final=final,
        initial=raw0,
        remaining=ref[y, x] - art[v, u] - bestbias,
        std=scale,
        gain=gain,
        corr=corr,
        bias=bias0,
        dist=np.hypot(u - x, v - y),
    )


def reclassify(ref, art, rows):
    a, b = luma(ref), luma(art)
    h, w = a.shape
    base = blur(a, 0.64)
    trial = blur(b, 0.64)
    for r in sorted({q["radius"] for q in rows}):
        items = [
            q for q in rows if q["radius"] == r and q["evidence"] != "faint" and q["kind"] != "tone"
        ]
        if not items:
            continue
        sigma = max(0.64, r * 0.145)
        ra = base if sigma == 0.64 else blur(a, sigma)
        rb = trial if sigma == 0.64 else blur(b, sigma)
        ref2 = blur(a, max(0.75, r * 0.28))
        art2 = blur(b, max(0.75, r * 0.28))
        for j in range(0, len(items), 3500):
            batch = items[j : j + 3500]
            x, y = np.int32([q["point"] for q in batch]).T
            fit = context_fit(ra, rb, x, y, r)
            # Measure the same mark at a second radius. In particular,
            # distinguish an existing broad reflection from a vanished one.
            sign = np.float32([q["correction"] for q in batch])[:, None]
            l2 = min(2 * r, 24)
            second = shoulder(ref2, x, y, l2, sign)[0]
            other = shoulder(art2, x, y, l2, sign)[0]
            along = second.argmax(1)
            # A long glint loses little or no contrast when travelling
            # along its tangent. A compact glint drops off on every axis.
            ref_axes = shoulder(ra, x, y, r, sign)[0]
            opposite = shoulder(rb, x, y, r, -sign)[0]
            depth = second.max(1)
            existing = other[np.arange(len(x)), along]
            for i, q in enumerate(batch):
                label = q["kind"]
                axial = opposite[i] if q["queue"] == "extra" else ref_axes[i]
                if q["shape"] == "spot" and axial.min() < 0.18 * axial.max():
                    core = q.get("core")
                    if not core or core[0] > core[1] * 1.48:
                        q["shape"] = "ridge"
                u, v = int(fit["x"][i]), int(fit["y"][i])
                er = float(fit["err"][i])
                final = float(fit["final"][i])
                corr = float(fit["corr"][i])
                gain = float(fit["gain"][i])
                dist = float(fit["dist"][i])
                before = abs(float(fit["initial"][i]))
                after = abs(float(fit["remaining"][i]))
                q["context"] = dict(
                    offset=[u - int(x[i]), v - int(y[i])],
                    rms=round(er, 2),
                    tested=round(final, 2),
                    correlation=round(corr, 3),
                )
                primary = q["queue"] == "absent"
                polar = q["correction"]
                p = q["source"] or 0.0
                a2, v2 = float(depth[i]), float(existing[i])
                matched = (
                    dist > 0
                    and corr > 0.79
                    and 0.44 < gain < 1.7
                    and final <= 0.69 * er
                    and after <= before * 0.65
                )
                pair = polar * float(rb[v, u] - ra[v, u]) > max(1.65, 0.12 * min(p, before))
                if matched and (primary or label in ("edge", "extra", "strong")):
                    q["context"]["explained"] = True
                    if pair and dist >= 1.25 and p > 0 and primary:
                        q["kind"] = "shift"
                        q["match"] = [u, v]
                        q["distance"] = round(dist, 2)
                        q["queue"] = "offset"
                    else:
                        q["kind"] = "edge"
                        q["queue"] = "edge"
                        q["evidence"] = "boundary"
                        q["score"] *= 0.48
                elif (
                    label == "missing"
                    and p > 0
                    and a2 > 0.62 * p
                    and v2 > 0.61 * a2
                    and v2 > 0.32 * p
                ):
                    # Evidence at a coarser scale survives: do not tell an
                    # artist to paint a second highlight over an existing one.
                    q["kind"] = "wide"
                    q["coarse"] = [l2, round(a2, 2), round(v2, 2)]
                elif primary and q["span"] > max(20, 3.1 * p) and abs(q["difference"]) > 1.1 * p:
                    q["evidence"] = "attached"
                    q["score"] *= 0.70
                if q["kind"] == "shift" and not pair and corr < 0.55 and q["evidence"] == "primary":
                    q["evidence"] = "attached"
                if q["queue"] == "absent" and before < q["floor"] * 0.6 and er > 0.4 * p:
                    q["evidence"] = "attached"
                q["score"] = round(q["score"], 5)
    return refine_width(base, trial, rows)


def decide(q):
    """Conservative shortlist. Every other record remains searchable."""
    p = (q["source"] if q["queue"] == "absent" else q["observed"]) or q["deficit"]
    if q["queue"] not in ("absent",):
        return False
    if q["evidence"] != "primary":
        return False
    if q.get("width_test"):
        return True
    if q["area"] < 5 or q["deficit"] < 1.55 * q["floor"] or p < 1.65 * q["floor"]:
        return False
    if (
        q["radius"] <= 2
        and len(q["scales"]) < 2
        and q["samples"] < 2
        and p < max(20, 3.8 * q["floor"])
    ):
        return False
    if q["span"] > max(12, p * 3.0):
        return False
    if q.get("core") and q["core"][2] < 3 and p < 3 * q["floor"]:
        return False
    if abs(q["difference"]) < q["floor"]:
        return False
    return True


def family(q):
    if q["queue"] == "offset":
        return "shift"
    if q["queue"] == "extra":
        return "surplus"
    if q["queue"] == "edge" or q["evidence"] == "boundary":
        return "border"
    if q["evidence"] == "attached":
        return "contact"
    if q["evidence"] == "faint":
        return "uncertain"
    if q["shape"] == "spot":
        return "spot"
    if q["radius"] >= 7:
        return "soft"
    return "ridge"


def organise(rows):
    """Give each spatial neighbourhood, sign, strength and shape a turn."""
    balance = Counter()
    groups = Counter()
    for q in sorted(rows, key=lambda q: (-q["score"], q["rank"])):
        q["focus"] = decide(q)
        q["family"] = family(q)
        x, y = q["point"]
        k = q["family"], q["polarity"], q["band"], q["focus"]
        cell = k + (x // 120, y // 120)
        taper = 0.73 if q.get("coarse") else 1.0
        if q["kind"] == "wide" and not q.get("coarse"):
            taper *= 0.86
        scale = min(1.0, q["area"] / 8)
        score = q["score"] * taper * (0.59 + 0.41 * scale) / (1.0 + balance[cell] * 0.65)
        q["priority"] = round(score, 5)
        balance[cell] += 1
    for q in sorted(rows, key=lambda row: (-row["priority"], row["rank"])):
        k = q["family"], q["polarity"], q["band"], q["focus"]
        groups[k] += 1
        q["queue_order"] = groups[k]
    cost = {
        "spot": 1.0,
        "ridge": 1.12,
        "soft": 1.4,
        "contact": 3.0,
        "border": 4.0,
        "shift": 3.0,
        "surplus": 4.0,
        "uncertain": 9.0,
    }
    rows.sort(key=lambda q: (not q["focus"], q["queue_order"] * cost[q["family"]], -q["priority"]))
    for i, q in enumerate(rows, 1):
        q["rank"] = i
    return rows


def refine_width(a, b, rows):
    """Compare the full widths of two co-located peaks, even at equal heights.

    The signed residual can be annular. Re-read profiles through *both* centres
    far enough to include their shoulders. Only accept a common centred peak
    with stable flanks on each side. Keep the original point for auditing.
    """
    from .detector import bilinear, half_width

    h, w = a.shape
    for r in sorted({q["radius"] for q in rows}):
        items = [
            q
            for q in rows
            if q["radius"] == r
            and q["source"]
            and q["observed"]
            and q["kind"] not in ("shift", "extra")
            and q["evidence"] != "faint"
        ]
        if not items:
            continue
        x, y = np.int32([q["point"] for q in items]).T
        dx, dy = np.float32([q["axis"] for q in items]).T
        pol = np.float32([1 if q["polarity"] == "light" else -1 for q in items])
        normal = np.hypot(dx, dy)
        dx /= normal
        dy /= normal
        reach = min(32, max(9, 4 * r))
        t = np.arange(-reach, reach + 1, dtype="f")
        X = x[:, None] + dx[:, None] * t
        Y = y[:, None] + dy[:, None] * t
        valid = (X[:, 0] >= 0) & (X[:, 0] < w) & (X[:, -1] >= 0) & (X[:, -1] < w)
        valid &= (Y[:, 0] >= 0) & (Y[:, 0] < h) & (Y[:, -1] >= 0) & (Y[:, -1] < h)
        # Compare 1D traces along the same normal at a single gentle prefilter.
        u = bilinear(a, X, Y) * pol[:, None]
        v = bilinear(b, X, Y) * pol[:, None]
        widths = []
        heights = []
        for f in (u, v):
            x0 = f[:, reach]
            level = x0 - 0.5 * (f[:, 0] + f[:, -1])
            heights.append(level)
            widths.append(half_width(f, 1.0))
            slack = np.clip(level * 0.055, 0.75, 3.0)
            # Monotonic enough to start at the measured summit; avoid
            # attributing the width of an unrelated adjacent dark line.
            valid &= level >= 5
            valid &= x0 >= f.max(axis=1) - slack
            valid &= abs(f[:, 0] - f[:, -1]) <= np.maximum(4.0, 0.34 * level)
            for wing in (f[:, reach:], f[:, reach::-1]):
                rise = np.max(wing - np.minimum.accumulate(wing, axis=1), axis=1)
                valid &= rise <= np.maximum(3.0, 0.14 * level)
        refw, artw = widths
        refh, arth = heights
        valid &= np.minimum(refh, arth) >= 0.67 * np.maximum(refh, arth)
        valid &= (np.minimum(refw, artw) >= 1.0) & (np.maximum(refw, artw) < 1.5 * reach)
        valid &= abs(refw - artw) > np.maximum(0.79, np.minimum(refw, artw) * 0.31)
        valid &= np.abs(u[:, reach] - v[:, reach]) < np.maximum(7.0, 0.37 * refh)
        for i in np.flatnonzero(valid):
            q = items[i]
            q["kind"] = "wide" if refw[i] < artw[i] else "narrow"
            q["queue"] = "absent"
            q["width"] = [round(float(m[i]), 2) for m in widths]
            q["width_test"] = reach
            q["evidence"] = "primary"
            q["score"] = round(
                max(q["score"], math.log1p(abs(q["difference"]) + q["deficit"]) * 1.3), 4
            )
            q["deficit"] = max(q["deficit"], round(float(np.abs(u[i] - v[i]).max()), 2))
    return rows
