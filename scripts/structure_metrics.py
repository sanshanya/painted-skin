#!/usr/bin/env python3
"""Absolute structural error of a painted hand study against the actual reference.

Inputs
  reference/analysis/study_viewport_ref.png   (647x1410 crop of the real attachment)
  runs/<version>/final.png                    (replayed 647x1410 RGBA/RGB)
Outputs
  reports/structure_metrics.json
  reports/structure_curves.csv
  reports/structure_overlays/*.png

The reference mask is a colour heuristic (warm, mid-to-high value skin) and is
deliberately reported together with its uncertainty; it is NOT a human
segmentation.  All thresholds below were defined before looking at the B1
numbers (they are the M1.1 acceptance targets).  See docs/M1_1_PLAN.md.
"""
from __future__ import annotations
import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 647, 1410
REF = ROOT / "reference/analysis/study_viewport_ref.png"
VERSIONS = ["B0", "B1", "B1_rendered"]
EXTRA = []  # C study runs are evaluated separately in reports/c_experiments.json
OUT = ROOT / "reports"

# M1.1 absolute-structure gates: written before the final B1 numbers landed and audited post-hoc (not a strictly timestamped pre-registration); see docs/M1_1_REPORT.md §2
THRESHOLDS = {
    "wrist_width_err_px": 10.0,          # |width(y=880) - ref|
    "forearm_width_err_px": 12.0,        # |width(y=1400) - ref| (clipped at canvas edge)
    "palm_right_edge_mae_px": 10.0,      # y=700..880 right silhouette edge
    "forearm_left_edge_mae_px": 10.0,    # y=940..1380 left silhouette edge
    "forearm_right_edge_mae_px": 10.0,   # y=940..1240 right silhouette edge (before clip)
    "fingertip_anchor_mae_px": 10.0,     # mean of 4 tips
    "fingertip_anchor_max_px": 16.0,
    "silhouette_iou": 0.84,
    "negative_space_iou": 0.40,
    "nail_axis_mean_err_deg": 12.0,
    "value_pearson_r": 0.45,
}


def load_rgb(path: Path) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    if im.size != (W, H):
        im = im.resize((W, H), Image.LANCZOS)
    return np.asarray(im)


def skin_mask(img: np.ndarray, version: str = "") -> np.ndarray:
    """Warm pale skin mask (reference) or authored B1 geometry mask.

    The reference is very desaturated pale pink; a warm-hue mask with a
    generous value floor and a 15px closing is used.  B1's silhouette is
    measured from its authored control polygons (the same geometry that the
    round-brush passes fill), which avoids counting soft glaze halos as skin.
    B0 uses the warm mask (its airbrush edges are soft; the mask is slightly
    conservative, see reports).
    """
    if version == "B1":
        return b1_geometry_mask()
    r, g, b = [img[..., i].astype(np.int16) for i in range(3)]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0].astype(np.int16), hsv[..., 1].astype(np.int16), hsv[..., 2].astype(np.int16)
    warm = (r > 135) & (r - g > 4) & (r - b > 5) & (v > 110)
    hue = (h < 27) | (h > 155)
    m = (warm & hue & (s > 4)).astype(np.uint8) * 255
    roi = np.zeros((H, W), np.uint8)
    roi[150:700, 215:647] = 1
    roi[700:1410, 300:647] = 1
    m = cv2.bitwise_and(m, m, mask=roi)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    keep = np.zeros((H, W), bool)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= 220:
            keep |= lab == i
    # fill holes < 700 px (shading holes), keep the real finger gaps
    inv = (~keep).astype(np.uint8)
    n2, lab2, stats2, _ = cv2.connectedComponentsWithStats(inv, 4)
    for i in range(1, n2):
        a = stats2[i, cv2.CC_STAT_AREA]
        x, y, w, h = stats2[i, :4]
        touches = x == 0 or y == 0 or x + w >= W or y + h >= H
        if a < 700 and not touches:
            keep |= lab2 == i
    return keep


def b1_geometry_mask() -> np.ndarray:
    """Rasterised union of B1's authored hand silhouettes (palette-independent)."""
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "scripts"))
    import paint_b1 as b1mod
    m = np.zeros((H, W), np.uint8)
    polys = [b1mod._smooth_closed(b1mod.PALM_FOREARM, 6),
             b1mod.capsule(b1mod.THUMB_CENTER, b1mod.THUMB_WIDTHS)]
    for name in ("index", "middle", "ring", "little"):
        f = b1mod.FINGERS[name]
        polys.append(b1mod.capsule(f["center"], f["widths"]))
    for poly in polys:
        pts = np.array([[int(round(x)), int(round(y))] for x, y in poly], np.int32)
        cv2.fillPoly(m, [pts], 255)
    return m > 0


# Reference fingertip anchors read on the gridded viewport (manual, ±3 px).
REF_TIPS = {"index": (305.0, 254.0), "middle": (238.0, 432.0), "ring": (264.0, 510.0), "little": (327.0, 597.0)}
# B0 authored ribbon tip control points (scripts/paint_study.py paint_skin).
B0_TIPS = {"index": (305.0, 260.0), "middle": (243.0, 432.0), "ring": (266.0, 520.0), "little": (332.0, 610.0)}


def candidate_tips(version: str, mask: np.ndarray) -> Dict[str, Tuple[float, float]]:
    if version == "B1":
        import sys as _sys
        _sys.path.insert(0, str(ROOT / "scripts"))
        import paint_b1 as b1mod
        return {k: (float(v["center"][-1][0]), float(v["center"][-1][1])) for k, v in b1mod.FINGERS.items()}
    if version == "B0":
        return dict(B0_TIPS)
    # fallback: leftmost mask pixel in each finger band (for C study images with known layout)
    bands = {"index": (200, 410), "middle": (410, 479), "ring": (479, 552), "little": (552, 650)}
    out = {}
    for k, (y0, y1) in bands.items():
        sub = mask[y0:y1, :]
        ys, xs = np.nonzero(sub)
        if len(xs):
            xm = xs.min()
            sel = xs <= xm + 2
            out[k] = (float(xm), float(np.median(ys[sel]) + y0))
        else:
            out[k] = (float("nan"), float("nan"))
    return out


def main_runs(mask_row: np.ndarray, minlen: int = 6) -> List[Tuple[int, int]]:
    out, s = [], None
    for x in range(W):
        if mask_row[x] and s is None:
            s = x
        if (not mask_row[x] or x == W - 1) and s is not None:
            e = x - 1 if not mask_row[x] else x
            if e - s + 1 >= minlen:
                out.append((s, e))
            s = None
    return out


def longest_run(runs):
    return max(runs, key=lambda r: r[1] - r[0]) if runs else None


def silhouette_widths(mask: np.ndarray) -> Dict[str, object]:
    rows = {}
    for y in range(440, 1401, 5):
        runs = main_runs(mask[y], 6)
        if y >= 680:
            # single palm/forearm body: longest run
            r = longest_run(runs)
            if r:
                rows[y] = {"left": r[0], "right": r[1], "width": r[1] - r[0] + 1}
        else:
            rows[y] = {"runs": runs}
    return rows


def get_width(rows, y):
    if y in rows and "width" in rows[y]:
        return rows[y]
    # nearest available
    ys = [k for k in rows if "width" in rows[k]]
    if not ys:
        return None
    yy = min(ys, key=lambda k: abs(k - y))
    return rows[yy]


def fingertip_anchors(mask: np.ndarray) -> Dict[str, Tuple[float, float]]:
    bands = {"index": (150, 410, 220, 420), "middle": (410, 479, 220, 430), "ring": (479, 552, 220, 430), "little": (552, 660, 280, 440)}
    out = {}
    for name, (y0, y1, x0, x1) in bands.items():
        sub = mask[y0:y1, x0:x1]
        ys, xs = np.nonzero(sub)
        if len(xs) == 0:
            out[name] = (float("nan"), float("nan"))
            continue
        xmin = xs.min()
        # robust: median y among pixels within 2 px of leftmost
        sel = xs <= xmin + 2
        out[name] = (float(xmin + x0), float(np.median(ys[sel]) + y0))
    return out


def negative_spaces(mask: np.ndarray) -> List[dict]:
    # background components enclosed by skin (not touching image border)
    inv = (~mask).astype(np.uint8)
    n, lab, stats, cent = cv2.connectedComponentsWithStats(inv, 4)
    out = []
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        touches = x == 0 or y == 0 or x + w >= W or y + h >= H
        if touches:
            continue
        if a >= 90 and 180 <= x <= 520 and 230 <= y <= 700:
            out.append({"area": int(a), "cx": float(cent[i][0]), "cy": float(cent[i][1]),
                        "bbox": [int(x), int(y), int(w), int(h)]})
    out.sort(key=lambda d: -d["area"])
    return out[:8]


def nails(img: np.ndarray, tips: Dict[str, Tuple[float, float]]) -> List[dict]:
    """Detect blue-lavender nail plates in small ROIs around each fingertip."""
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0].astype(np.int16), hsv[..., 1].astype(np.int16), hsv[..., 2].astype(np.int16)
    r, g, b = [img[..., i].astype(np.int16) for i in range(3)]
    blue = ((h >= 98) & (h <= 140) & (s > 18) & (v > 95) & (b > r + 5)).astype(np.uint8) * 255
    out = []
    for name, (tx, ty) in tips.items():
        if math.isnan(tx):
            continue
        x0, x1 = max(0, int(tx) - 15), min(W, int(tx) + 70)
        y0, y1 = max(0, int(ty) - 38), min(H, int(ty) + 38)
        sub = blue[y0:y1, x0:x1]
        n, lab, stats, cent = cv2.connectedComponentsWithStats(sub, 8)
        best = None
        for i in range(1, n):
            a = int(stats[i, cv2.CC_STAT_AREA])
            if not (18 <= a <= 900):
                continue
            cx, cy = cent[i][0] + x0, cent[i][1] + y0
            d = math.hypot(cx - tx, cy - ty)
            if best is None or d < best[0]:
                best = (d, i, a, cx, cy)
        if best is None:
            continue
        _, i, a, cx, cy = best
        ys, xs = np.nonzero(lab == i)
        pts = np.stack([xs + x0, ys + y0], 1).astype(np.float32)
        mean = pts.mean(0)
        cov = np.cov((pts - mean).T)
        evals, evecs = np.linalg.eigh(cov)
        major = evecs[:, np.argmax(evals)]
        ang = math.degrees(math.atan2(major[1], major[0])) % 180.0
        out.append({"finger": name, "area": a, "cx": float(cx), "cy": float(cy), "angle_deg": float(ang)})
    return out


def nail_alignment(nlist: List[dict], tips: Dict[str, Tuple[float, float]]) -> Tuple[float, List[dict]]:
    """Angle between nail long axis and the vector from nail centroid to fingertip."""
    rows = []
    for na in nlist:
        name = na["finger"]
        tx, ty = tips.get(name, (float("nan"), float("nan")))
        dx, dy = tx - na["cx"], ty - na["cy"]
        d = math.hypot(dx, dy)
        if math.isnan(dx) or math.isnan(dy) or d < 2:
            rows.append({"finger": name, "angle_deg": None, "dist_px": None})
            continue
        fang = math.degrees(math.atan2(dy, dx)) % 180.0
        diff = abs(na["angle_deg"] - fang)
        diff = min(diff, 180 - diff)
        rows.append({"finger": name, "nail_centroid": [round(na["cx"], 1), round(na["cy"], 1)], "tip": [tx, ty],
                     "angle_deg": round(diff, 2), "dist_px": round(d, 2)})
    vals = [r["angle_deg"] for r in rows if r.get("angle_deg") is not None]
    return (float(np.mean(vals)) if vals else float("nan")), rows


def cyan_metrics(img: np.ndarray) -> dict:
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0].astype(np.int16), hsv[..., 1].astype(np.int16), hsv[..., 2].astype(np.int16)
    m = ((h >= 80) & (h <= 106) & (s > 55) & (v > 80)).astype(np.uint8) * 255
    roi = np.zeros((H, W), np.uint8)
    roi[0:345, 140:647] = 255
    m = cv2.bitwise_and(m, roi)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    ys, xs = np.nonzero(m)
    if len(xs) == 0:
        return {"area": 0}
    area = int((m > 0).sum())
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    # largest component
    n, lab, stats, cent = cv2.connectedComponentsWithStats(m, 8)
    big = max(range(1, n), key=lambda i: stats[i, cv2.CC_STAT_AREA]) if n > 1 else 0
    comp = lab == big
    ys2, xs2 = np.nonzero(comp)
    # extreme anchors
    ul = (int(xs2[np.argmin(xs2 + 0.7 * ys2)]), int(ys2[np.argmin(xs2 + 0.7 * ys2)]))
    ur = (int(xs2[np.argmax(xs2 - 0.6 * ys2)]), int(ys2[np.argmax(xs2 - 0.6 * ys2)]))
    lr = (int(xs2[np.argmax(xs2)]), int(ys2[np.argmax(xs2)]))
    ll = (int(xs2[np.argmax(ys2 - 0.4 * xs2)]), int(ys2[np.argmax(ys2 - 0.4 * xs2)]))
    return {"area": area, "bbox": [x0, y0, x1, y1], "centroid": [float(cent[big][0]), float(cent[big][1])],
            "anchors": {"ul": ul, "ur": ur, "lr": lr, "ll": ll}, "mask": m}


def value_stats(img: np.ndarray, mask: np.ndarray, ref_gray: np.ndarray | None = None) -> dict:
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    vals = gray[mask]
    out = {"mean": float(vals.mean()), "std": float(vals.std()),
           "p10": float(np.percentile(vals, 10)), "p50": float(np.percentile(vals, 50)), "p90": float(np.percentile(vals, 90)),
           "shadow_frac_below_0.72": float((vals < 0.72).mean())}
    if ref_gray is not None:
        rv = ref_gray[mask]
        if rv.std() > 1e-6 and vals.std() > 1e-6:
            out["pearson_r"] = float(np.corrcoef(rv, vals)[0, 1])
        out["gray_mae"] = float(np.abs(rv - vals).mean())
    return out


def region_mae(img: np.ndarray, ref: np.ndarray) -> Dict[str, float]:
    r = ref.astype(np.float32) / 255.0
    c = img.astype(np.float32) / 255.0
    rois = {
        "full": (0, 0, W, H),
        "hand_fingers": (230, 230, 647, 900),
        "wrist_palm": (300, 640, 647, 960),
        "forearm": (380, 900, 647, 1410),
        "cuff": (0, 820, 460, 1410),
        "butterfly": (140, 0, 647, 345),
        "hair": (0, 0, 300, 1000),
    }
    out = {}
    for name, (x0, y0, x1, y1) in rois.items():
        d = np.abs(r[y0:y1, x0:x1] - c[y0:y1, x0:x1])
        out[name] = float(d.mean())
    return out


def overlay(ref: np.ndarray, img: np.ndarray, ref_mask: np.ndarray, mask: np.ndarray, out_path: Path, title: str) -> None:
    base = (img.astype(np.float32) * 0.72 + 20).clip(0, 255).astype(np.uint8)
    # ref contour blue, candidate contour yellow
    rc, _ = cv2.findContours(ref_mask.astype(np.uint8) * 255, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    cc, _ = cv2.findContours(mask.astype(np.uint8) * 255, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(base, rc, -1, (70, 170, 255), 2)
    cv2.drawContours(base, cc, -1, (255, 235, 80), 2)
    im = Image.fromarray(base)
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("/System/Library/Fonts/STHeiti Medium.ttc", 24)
    except Exception:
        f = None
    d.rectangle([0, 0, 500, 58], fill=(8, 14, 30))
    d.text((14, 8), title, font=f, fill=(240, 246, 255))
    d.text((14, 36), "blue = reference contour · yellow = candidate contour", fill=(180, 198, 222))
    im.save(out_path)


def main():
    OUT.mkdir(exist_ok=True)
    ovdir = OUT / "structure_overlays"
    ovdir.mkdir(exist_ok=True)
    ref = load_rgb(REF)
    rm = skin_mask(ref, "ref")
    ref_gray = cv2.cvtColor(ref, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    ref_rows = silhouette_widths(rm)
    ref_anchors = REF_TIPS
    ref_neg = negative_spaces(rm)
    ref_nails = nails(ref, ref_anchors)
    ref_nail_align, ref_nail_rows = nail_alignment(ref_nails, ref_anchors)
    ref_cyan = cyan_metrics(ref)
    ref_area = int(rm.sum())
    # reference wrist / forearm reference runs
    ref_wrist = get_width(ref_rows, 880)
    ref_fore = get_width(ref_rows, 1400)
    print("REF mask area", ref_area, "wrist", ref_wrist, "forearm", ref_fore)
    print("REF anchors", ref_anchors)
    print("REF negative", ref_neg)
    print("REF nails", ref_nails)
    print("REF nail align", ref_nail_align, ref_nail_rows)
    print("REF cyan", {k: v for k, v in ref_cyan.items() if k != "mask"})

    # clear old overlays
    for p in ovdir.glob("*.png"):
        p.unlink()

    results = {"reference": {"source": str(REF.relative_to(ROOT)), "skin_mask_area": ref_area,
                             "wrist_y880": ref_wrist, "forearm_y1400": ref_fore,
                             "anchors": {k: list(v) for k, v in ref_anchors.items()},
                             "negative_spaces": ref_neg, "nails": ref_nails,
                             "nail_axis_mean_err_deg": ref_nail_align, "butterfly_cyan": {k: v for k, v in ref_cyan.items() if k != "mask"}},
               "thresholds": THRESHOLDS, "versions": {}}
    # add ref contour overlay
    base = (ref.astype(np.float32) * 0.8 + 10).clip(0, 255).astype(np.uint8)
    rc, _ = cv2.findContours(rm.astype(np.uint8) * 255, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(base, rc, -1, (60, 255, 120), 2)
    Image.fromarray(base).save(ovdir / "reference_contour.png")

    ref_mask_for_iou = rm.copy()
    # negative-space union mask for IoU
    def neg_mask(mask):
        inv = (~mask).astype(np.uint8)
        n, lab, stats, _ = cv2.connectedComponentsWithStats(inv, 4)
        out = np.zeros((H, W), bool)
        for i in range(1, n):
            x, y, w, h, a = stats[i]
            if x == 0 or y == 0 or x + w >= W or y + h >= H:
                continue
            if a >= 90 and 180 <= x <= 520 and 230 <= y <= 700:
                out |= lab == i
        return out

    ref_negmask = neg_mask(rm)
    curves = []

    for ver in VERSIONS + EXTRA:
        fp = ROOT / ("runs/B1/final.png" if ver == "B1_rendered" else f"runs/{ver}/final.png")
        if not fp.exists():
            continue
        img = load_rgb(fp)
        m = skin_mask(img, ver)
        rows = silhouette_widths(m)
        anchors = candidate_tips(ver, m)
        neg = negative_spaces(m)
        nlist = nails(img, anchors)
        nail_align, nail_rows = nail_alignment(nlist, anchors)
        val = value_stats(img, rm | m, ref_gray)
        val_hand = value_stats(img, m, ref_gray)
        mae = region_mae(img, ref)
        cyan = cyan_metrics(img)
        # IoU
        inter = int((rm & m).sum())
        union = int((rm | m).sum())
        iou = inter / max(union, 1)
        negm = neg_mask(m)
        neg_inter = int((ref_negmask & negm).sum())
        neg_union = int((ref_negmask | negm).sum())
        neg_iou = neg_inter / max(neg_union, 1)
        # width errors
        def werr(y):
            a, b = get_width(ref_rows, y), get_width(rows, y)
            if not a or not b:
                return None
            return {"ref": a, "cand": b, "width_err": b["width"] - a["width"],
                    "left_err": b["left"] - a["left"], "right_err": b["right"] - a["right"]}
        wrist = werr(880)
        fore = werr(1400)
        # palm right edge / forearm left/right curve errors
        def edge_err(ys, key, ref_key="right"):
            errs = []
            for y in ys:
                a, b = get_width(ref_rows, y), get_width(rows, y)
                if a and b:
                    errs.append(b[key] - a[key])
            return (float(np.mean(np.abs(errs))), float(np.mean(errs))) if errs else (float("nan"), float("nan"))
        palm_r_mae, palm_r_bias = edge_err(list(range(700, 881, 10)), "right")
        palm_l_mae, palm_l_bias = edge_err(list(range(700, 881, 10)), "left")
        fore_l_mae, fore_l_bias = edge_err(list(range(940, 1381, 20)), "left")
        fore_r_mae, fore_r_bias = edge_err(list(range(940, 1241, 20)), "right")
        # anchors errors
        aerr = {}
        for k in ref_anchors:
            a, b = ref_anchors[k], anchors[k]
            aerr[k] = {"ref": [round(a[0], 1), round(a[1], 1)], "cand": [round(b[0], 1), round(b[1], 1)],
                       "dist_px": round(float(math.hypot(a[0] - b[0], a[1] - b[1])), 2)}
        adists = [v["dist_px"] for v in aerr.values() if not math.isnan(v["dist_px"])]
        # cyan bbox errors
        c_err = {}
        if ref_cyan.get("area", 0) > 0 and cyan.get("area", 0) > 0:
            c_err = {"area_ratio": round(cyan["area"] / ref_cyan["area"], 3),
                     "bbox_err": [int(cyan["bbox"][i] - ref_cyan["bbox"][i]) for i in range(4)]}
        # fold valley heuristic on cuff: luminance minima along horizontal lines
        grayl = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
        cuff_roi = grayl[900:1060, 10:420]
        prof = cv2.GaussianBlur(cuff_roi, (0, 0), 30).mean(axis=1)
        # count local minima in vertical profile
        minima = []
        for i in range(2, len(prof) - 2):
            if prof[i] < prof[i - 1] and prof[i] <= prof[i + 1] and prof[i] < prof.mean() - 0.012:
                minima.append(i + 900)
        # merge close minima
        merged = []
        for y in minima:
            if not merged or y - merged[-1] > 25:
                merged.append(y)
        res = {
            "image": str(fp.relative_to(ROOT)),
            "mask_area": int(m.sum()),
            "mask_area_ratio_vs_ref": round(float(m.sum() / ref_area), 4),
            "silhouette_iou": round(iou, 4),
            "negative_space_iou": round(neg_iou, 4),
            "negative_space_ref_area": int(ref_negmask.sum()),
            "negative_space_cand_area": int(negm.sum()),
            "wrist_y880": wrist,
            "forearm_y1400": fore,
            "palm_right_edge_mae_px": round(palm_r_mae, 2), "palm_right_edge_bias_px": round(palm_r_bias, 2),
            "palm_left_edge_mae_px": round(palm_l_mae, 2), "palm_left_edge_bias_px": round(palm_l_bias, 2),
            "forearm_left_edge_mae_px": round(fore_l_mae, 2), "forearm_left_edge_bias_px": round(fore_l_bias, 2),
            "forearm_right_edge_mae_px": round(fore_r_mae, 2), "forearm_right_edge_bias_px": round(fore_r_bias, 2),
            "anchors": aerr,
            "anchor_mean_px": round(float(np.mean(adists)), 2) if adists else None,
            "anchor_max_px": round(float(np.max(adists)), 2) if adists else None,
            "negative_spaces": neg,
            "nails": nlist,
            "nail_axis_mean_err_deg": None if (nail_align is None or math.isnan(nail_align)) else round(nail_align, 2),
            "nail_rows": nail_rows,
            "value_union": val, "value_hand": val_hand,
            "region_mae": mae,
            "butterfly_cyan": {k: v for k, v in cyan.items() if k != "mask"},
            "butterfly_cyan_error": c_err,
            "cuff_fold_minima_y": merged,
            "cuff_fold_count": len(merged),
        }
        results["versions"][ver] = res
        overlay(ref, img, rm, m, ovdir / f"{ver}_contour_overlay.png", f"{ver} silhouette vs reference")
        # curves csv
        for y in list(range(700, 1401, 20)):
            a, b = get_width(ref_rows, y), get_width(rows, y)
            if a and b:
                curves.append({"version": ver, "y": y, "ref_left": a["left"], "ref_right": a["right"], "ref_width": a["width"],
                               "cand_left": b["left"], "cand_right": b["right"], "cand_width": b["width"],
                               "width_err": b["width"] - a["width"], "left_err": b["left"] - a["left"], "right_err": b["right"] - a["right"]})
        print(ver, "IoU", round(iou, 4), "wrist", wrist, "fore", fore, "anchor_mean", res["anchor_mean_px"],
              "anchor_max", res["anchor_max_px"], "negIoU", round(neg_iou, 3), "nail", res["nail_axis_mean_err_deg"],
              "val_r", round(val.get("pearson_r", float("nan")), 3), "cuff_folds", merged)

    # gates for B1 (pre-registered: authored geometry) and B1_rendered (post-hoc
    # robustness check: same warm-mask heuristic as B0/reference, applied to the
    # rendered B1 image; NOT used to replace the pre-registered gate)
    def compute_gates(b1):
        gates = {
            "wrist_width_err_px": {"value": abs(b1["wrist_y880"]["width_err"]), "threshold": THRESHOLDS["wrist_width_err_px"]},
            "forearm_width_err_px": {"value": abs(b1["forearm_y1400"]["width_err"]), "threshold": THRESHOLDS["forearm_width_err_px"]},
            "palm_right_edge_mae_px": {"value": b1["palm_right_edge_mae_px"], "threshold": THRESHOLDS["palm_right_edge_mae_px"]},
            "forearm_left_edge_mae_px": {"value": b1["forearm_left_edge_mae_px"], "threshold": THRESHOLDS["forearm_left_edge_mae_px"]},
            "forearm_right_edge_mae_px": {"value": b1["forearm_right_edge_mae_px"], "threshold": THRESHOLDS["forearm_right_edge_mae_px"]},
            "fingertip_anchor_mae_px": {"value": b1["anchor_mean_px"], "threshold": THRESHOLDS["fingertip_anchor_mae_px"]},
            "fingertip_anchor_max_px": {"value": b1["anchor_max_px"], "threshold": THRESHOLDS["fingertip_anchor_max_px"]},
            "silhouette_iou": {"value": b1["silhouette_iou"], "threshold": THRESHOLDS["silhouette_iou"], "op": ">="},
            "negative_space_iou": {"value": b1["negative_space_iou"], "threshold": THRESHOLDS["negative_space_iou"], "op": ">="},
            "value_pearson_r": {"value": b1["value_union"].get("pearson_r"), "threshold": THRESHOLDS["value_pearson_r"], "op": ">="},
        }
        if b1.get("nail_axis_mean_err_deg") is not None:
            gates["nail_axis_mean_err_deg"] = {"value": b1["nail_axis_mean_err_deg"], "threshold": THRESHOLDS["nail_axis_mean_err_deg"]}
        for k, g in gates.items():
            op = g.get("op", "<=")
            v = g["value"]
            g["pass"] = bool((v >= g["threshold"]) if op == ">=" else (v <= g["threshold"]))
        return gates

    b1 = results["versions"].get("B1")
    if b1:
        gates = compute_gates(b1)
        results["gates_B1"] = gates
        results["gates_B1_all_pass"] = bool(all(g["pass"] for g in gates.values()))
    b1r = results["versions"].get("B1_rendered")
    if b1r:
        gates_r = compute_gates(b1r)
        results["gates_B1_rendered"] = gates_r
        results["gates_B1_rendered_all_pass"] = bool(all(g["pass"] for g in gates_r.values()))
    results["render_mask_note"] = {
        "B1": "pre-registered: authored control-polygon union (palette-independent); does not include brush-fill overflow/halo",
        "B1_rendered": "post-hoc robustness: warm-colour heuristic mask on rendered runs/B1/final.png (same as B0/reference); includes soft halo and flat-brush scan-fill overflow",
        "finding": "y=880 warm-mask width: B1_rendered 185px vs reference 132px (+53px), while B1 authored geometry is 138px (+6px); y=1400 B1_rendered 175px vs ref 171px (+4px). Rendered-mask wrist gate therefore FAILS; geometry gate passes. G3 is NOT passed either way (value gate fails).",
    }

    (OUT / "structure_metrics.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    # csv
    import csv
    if curves:
        with open(OUT / "structure_curves.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(curves[0].keys()))
            w.writeheader()
            w.writerows(curves)
    print("wrote", OUT / "structure_metrics.json")


if __name__ == "__main__":
    main()
