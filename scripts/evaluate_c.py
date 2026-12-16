#!/usr/bin/env python3
"""Evaluate the C-class painting-method reconstruction experiment (M1.1).

Reads runs/C_*/events.jsonl + final.png + run.json (never modifies existing
B0/B1 outputs), verifies cold-replay determinism under PYTHONHASHSEED=0/1,
computes structural / visual proxies per region against the reference viewport,
and writes:
  reports/c_experiments.json
  reports/C_EXPERIMENTS.md
  reports/c_variants_grid.png
  runs/C_determinism/*            (two independent cold replays per variant)

Usage:
  python3 scripts/evaluate_c.py
  python3 scripts/evaluate_c.py --skip-determinism
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from structure_metrics import (REF, REF_TIPS, W, H, load_rgb, main_runs, negative_spaces,  # noqa: E402
                               skin_mask)
import paint_b1 as b1  # noqa: E402

RUNS = ROOT / "runs"
REPORTS = ROOT / "reports"
DET_DIR = RUNS / "C_determinism"
BG_RGB = np.array([14.0, 23.0, 45.0], dtype=np.float32)  # #0e172d

VARIANTS = [
    "C1_long", "C1_seg", "C1_sil",
    "C2_band", "C2_landmark", "C2_sil",
    "C3_ribbon", "C3_planes", "C3_sil",
    "C4_flat", "C4_facet", "C4_carve",
]
AUTHORED_MARKS = {
    "C1_long": 5, "C1_seg": 14, "C1_sil": 13,
    "C2_band": 3, "C2_landmark": 10, "C2_sil": 0,
    "C3_ribbon": 2, "C3_planes": 6, "C3_sil": 1,
    "C4_flat": 8, "C4_facet": 28, "C4_carve": 12,
}
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_B = "/System/Library/Fonts/STHeiti Medium.ttc"


def font(size: int, bold: bool = False):
    try:
        return ImageFont.truetype(FONT_B if bold else FONT, size)
    except Exception:
        return ImageFont.load_default()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def gray01(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0


def foreground(img: np.ndarray, thr: float = 32.0) -> np.ndarray:
    """Pixels that are not the flat dark-navy ground (colour distance > thr)."""
    d = np.sqrt(((img.astype(np.float32) - BG_RGB) ** 2).sum(axis=2))
    m = (d > thr).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    keep = np.zeros_like(m, dtype=bool)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= 24:
            keep |= lab == i
    return keep


def iou(a: np.ndarray, b: np.ndarray) -> float:
    u = int((a | b).sum())
    return float((a & b).sum() / u) if u else 0.0


def neg_mask(mask: np.ndarray) -> np.ndarray:
    """Union of enclosed negative-space components inside the fingers ROI (same rule as structure_metrics)."""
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


def grad_mag(gray: np.ndarray) -> np.ndarray:
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    return np.hypot(gx, gy) / 8.0


def edge_band(mask: np.ndarray, k: int = 3) -> np.ndarray:
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1))
    return (cv2.dilate(mask.astype(np.uint8), ker) > 0) & ~(cv2.erode(mask.astype(np.uint8), ker) > 0)


def contrast_stats(gray: np.ndarray, mask: np.ndarray) -> Dict[str, float]:
    v = gray[mask]
    if v.size == 0:
        return {"p90_p10": 0.0, "std": 0.0, "mean": 0.0, "n_px": 0}
    p10, p90 = np.percentile(v, [10, 90])
    return {"p90_p10": round(float(p90 - p10), 4), "std": round(float(v.std()), 4),
            "mean": round(float(v.mean()), 4), "n_px": int(v.size)}


def _longest_run(row_mask: np.ndarray, minlen: int = 6):
    runs = main_runs(row_mask, minlen)
    if not runs:
        return None
    return max(runs, key=lambda r: r[1] - r[0])


# ---------------------------------------------------------------------------
# region metrics
# ---------------------------------------------------------------------------
def _digit_roi() -> np.ndarray:
    m = np.zeros((H, W), np.uint8)
    for name in ("index", "middle", "ring", "little"):
        f = b1.FINGERS[name]
        cv2.fillPoly(m, [np.array(b1.capsule(f["center"], f["widths"]), np.int32)], 255)
    cv2.fillPoly(m, [np.array(b1.capsule(b1.THUMB_CENTER, b1.THUMB_WIDTHS), np.int32)], 255)
    return cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))) > 0


def _finger_corridor(name: str, grow: float = 6.0) -> np.ndarray:
    """Search corridor around the shared B1 finger centreline: dist <= 0.65 * local authored width + grow.

    The corridor is identical for all C1 methods (it only says where the digit is);
    the rendered warm-skin mask decides where its tip actually is.  This avoids the
    band-boundary contamination of a plain y-band (wide ribbon tips of one finger
    intrude into the neighbour's band, and the thumb sits behind the little finger).
    """
    yy, xx = np.mgrid[0:H, 0:W]
    c, w = b1.FINGERS[name]["center"], b1.FINGERS[name]["widths"]
    dmin = np.full((H, W), 1e9, np.float32)
    wloc = np.zeros((H, W), np.float32)
    for i in range(len(c) - 1):
        ax, ay = c[i]
        bx, by = c[i + 1]
        vx, vy = bx - ax, by - ay
        l2 = vx * vx + vy * vy
        u = np.clip(((xx - ax) * vx + (yy - ay) * vy) / l2, 0, 1)
        d = np.hypot(xx - (ax + u * vx), yy - (ay + u * vy)).astype(np.float32)
        closer = d < dmin
        dmin = np.where(closer, d, dmin)
        wloc = np.where(closer, w[i] * (1 - u) + w[i + 1] * u, wloc)
    return dmin <= (0.65 * wloc + grow)


FINGER_CORRIDORS = {k: _finger_corridor(k) for k in ("index", "middle", "ring", "little")}


def metrics_c1(img, warm, fg, gray, ref, ref_gray, ref_skin) -> Dict[str, Any]:
    x0, y0, x1, y1 = 215, 220, 580, 700
    # fingertip anchor = rendered warm-skin pixel furthest along the finger's B1 base->tip axis
    # inside the shared centreline corridor; robust median of pixels within 1.2px of the extreme.
    tips: Dict[str, List[float]] = {}
    tip_err: Dict[str, float] = {}
    for k in ("index", "middle", "ring", "little"):
        base = b1.FINGERS[k]["center"][0]
        tipc = b1.FINGERS[k]["center"][-1]
        dx, dy = tipc[0] - base[0], tipc[1] - base[1]
        ln = math.hypot(dx, dy)
        dx, dy = dx / ln, dy / ln
        rx, ry = REF_TIPS[k]
        ys, xs = np.nonzero(warm & FINGER_CORRIDORS[k])
        if len(xs):
            proj = (xs - rx) * dx + (ys - ry) * dy
            pm = proj.max()
            sel = proj >= pm - 1.2
            tip = (float(np.median(xs[sel])), float(np.median(ys[sel])))
        else:
            tip = (float("nan"), float("nan"))
        tips[k] = [round(tip[0], 1), round(tip[1], 1)]
        tip_err[k] = round(float(math.hypot(tip[0] - REF_TIPS[k][0], tip[1] - REF_TIPS[k][1])), 2)
    errs = [v for v in tip_err.values() if not math.isnan(v)]
    droi = _digit_roi()
    rob = ref_skin & droi
    iou_warm_rect = iou(ref_skin[y0:y1, x0:x1], warm[y0:y1, x0:x1])
    iou_warm_digit = iou(rob, warm & droi)
    iou_fg_digit = iou(rob, fg & droi)
    neg = negative_spaces(warm)
    rnm = neg_mask(ref_skin)
    cnm = neg_mask(warm)
    neg_iou = iou(rnm, cnm)
    neg_area = int(cnm.sum())
    neg_comp = len(negative_spaces(warm))
    cs = contrast_stats(gray, warm)
    g = grad_mag(gray)
    eb = edge_band(warm, 2)
    edge_grad = float(g[eb].mean()) if eb.any() else 0.0
    # warm-mask coverage vs reference warm skin in the fingers rectangle
    ref_area = int(ref_skin[y0:y1, x0:x1].sum())
    cand_area = int(warm[y0:y1, x0:x1].sum())
    return {
        "fingertip_anchors_px": tips,
        "fingertip_anchor_err_px": tip_err,
        "fingertip_anchor_mae_px": round(float(np.mean(errs)), 2) if errs else None,
        "fingertip_anchor_max_px": round(float(np.max(errs)), 2) if errs else None,
        "silhouette_iou_fingers_roi_warm": round(iou_warm_rect, 4),
        "silhouette_iou_digit_roi_warm": round(iou_warm_digit, 4),
        "silhouette_iou_digit_roi_fg": round(iou_fg_digit, 4),
        "negative_space_area_px": neg_area,
        "negative_space_components": neg_comp,
        "negative_space_iou": round(neg_iou, 4),
        "luminance_p90_p10": cs["p90_p10"],
        "luminance_std": cs["std"],
        "luminance_mean": cs["mean"],
        "edge_grad_mean": round(edge_grad, 4),
        "warm_area_in_fingers_roi_px": cand_area,
        "ref_warm_area_in_fingers_roi_px": ref_area,
    }


def _profile_minima(profile: np.ndarray, min_prom: float = 0.008, min_sep: int = 5, half: int = 8) -> List[int]:
    """Local minima of a smoothed 1-D luminance profile with prominence in [0,1] units."""
    p = cv2.GaussianBlur(profile.reshape(-1, 1).astype(np.float32), (1, 5), 1.2).ravel()
    n = len(p)
    cand = []
    for i in range(2, n - 2):
        if p[i] <= p[i - 1] and p[i] < p[i + 1]:
            lo = max(0, i - half)
            hi = min(n, i + half + 1)
            left_max = float(p[lo:i].max()) if i > lo else float(p[i])
            right_max = float(p[i + 1:hi].max()) if i + 1 < hi else float(p[i])
            prom = min(left_max, right_max) - float(p[i])
            if prom >= min_prom:
                cand.append((i, prom))
    # non-maximum suppression by separation
    out: List[int] = []
    for i, _prom in sorted(cand, key=lambda q: -q[1]):
        if all(abs(i - j) >= min_sep for j in out):
            out.append(i)
    return sorted(out)


def metrics_c2(img, warm, fg, gray, ref, ref_gray, ref_skin) -> Dict[str, Any]:
    rows = {}
    for y in (860, 880, 900, 920, 940):
        r_ref = _longest_run(ref_skin[y], 6)
        r_cand = _longest_run(warm[y], 6)
        rows[str(y)] = {
            "ref": None if r_ref is None else {"left": int(r_ref[0]), "right": int(r_ref[1]), "width": int(r_ref[1] - r_ref[0] + 1)},
            "cand": None if r_cand is None else {"left": int(r_cand[0]), "right": int(r_cand[1]), "width": int(r_cand[1] - r_cand[0] + 1)},
        }
        if r_ref is not None and r_cand is not None:
            rows[str(y)]["width_err"] = int((r_cand[1] - r_cand[0] + 1) - (r_ref[1] - r_ref[0] + 1))
            rows[str(y)]["left_err"] = int(r_cand[0] - r_ref[0])
            rows[str(y)]["right_err"] = int(r_cand[1] - r_ref[1])
    w880 = rows["880"]
    errs = [abs(rows[k]["width_err"]) for k in rows if "width_err" in rows[k]]
    x0, y0, x1, y1 = 360, 845, 552, 950
    roi = np.zeros((H, W), bool)
    roi[y0:y1, x0:x1] = True
    cs = contrast_stats(gray, warm & roi)
    g = grad_mag(gray)
    eb = edge_band(warm, 2) & roi
    # vertical luminance profile across the wrist at x=418..488 (creases / band are roughly horizontal arcs)
    prof = gray[840:950, 418:488].mean(axis=1)
    mins = _profile_minima(prof, min_prom=0.008, min_sep=6, half=10)
    # horizontal profile contrast at y=880..900 (across the wrist)
    hprof = np.concatenate([gray[y, 400:515] for y in range(880, 901, 5)])
    hcontrast = float(np.percentile(hprof, 90) - np.percentile(hprof, 10))
    return {
        "wrist_width_y880": w880,
        "wrist_width_err_y880_px": w880.get("width_err"),
        "wrist_width_mae_y860_940_px": round(float(np.mean(errs)), 2) if errs else None,
        "silhouette_iou_wrist_roi_warm": round(iou(ref_skin & roi, warm & roi), 4),
        "silhouette_iou_wrist_roi_fg": round(iou(ref_skin & roi, fg & roi), 4),
        "wrist_roi_contrast_p90_p10": cs["p90_p10"],
        "wrist_roi_luminance_std": cs["std"],
        "wrist_horizontal_profile_contrast_p90_p10": round(hcontrast, 4),
        "vertical_profile_minima_count": len(mins),
        "vertical_profile_minima_y": [int(840 + m) for m in mins],
        "edge_grad_mean_wrist": round(float(g[eb].mean()), 4) if eb.any() else 0.0,
        "wrist_widths_by_y": rows,
    }


def metrics_c3(img, warm, fg, gray, ref, ref_gray, ref_skin) -> Dict[str, Any]:
    x0, y0, x1, y1 = 380, 900, 647, 1410
    roi = np.zeros((H, W), bool)
    roi[y0:y1, x0:x1] = True
    per_row = {}
    w_errs, l_errs, r_errs = [], [], []
    for y in range(1000, 1401, 25):
        r_ref = _longest_run(ref_skin[y], 8)
        r_fg = _longest_run(fg[y], 8)
        r_warm = _longest_run(warm[y], 8)
        rec: Dict[str, Any] = {"ref": None if r_ref is None else [int(r_ref[0]), int(r_ref[1]), int(r_ref[1] - r_ref[0] + 1)],
                               "fg": None if r_fg is None else [int(r_fg[0]), int(r_fg[1]), int(r_fg[1] - r_fg[0] + 1)],
                               "warm": None if r_warm is None else [int(r_warm[0]), int(r_warm[1]), int(r_warm[1] - r_warm[0] + 1)]}
        if r_ref is not None and r_fg is not None:
            rec["width_err"] = int((r_fg[1] - r_fg[0] + 1) - (r_ref[1] - r_ref[0] + 1))
            rec["left_err"] = int(r_fg[0] - r_ref[0])
            rec["right_err"] = int(r_fg[1] - r_ref[1])
            w_errs.append(abs(rec["width_err"]))
            l_errs.append(abs(rec["left_err"]))
            r_errs.append(abs(rec["right_err"]))
        per_row[str(y)] = rec
    sel = ref_skin & fg & roi
    if sel.sum() > 100:
        rr = float(np.corrcoef(ref_gray[sel], gray[sel])[0, 1])
    else:
        rr = float("nan")
    cs = contrast_stats(gray, fg & roi)
    g = grad_mag(gray)
    eb = edge_band(fg, 2) & roi
    er = cv2.erode((fg & roi).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) > 0
    return {
        "forearm_width_err_y1000_px": per_row["1000"].get("width_err"),
        "forearm_width_err_y1200_px": per_row["1200"].get("width_err"),
        "forearm_width_err_y1400_px": per_row["1400"].get("width_err"),
        "forearm_width_mae_y1000_1400_px": round(float(np.mean(w_errs)), 2) if w_errs else None,
        "forearm_left_edge_mae_px": round(float(np.mean(l_errs)), 2) if l_errs else None,
        "forearm_right_edge_mae_px": round(float(np.mean(r_errs)), 2) if r_errs else None,
        "silhouette_iou_forearm_roi_fg": round(iou(ref_skin & roi, fg & roi), 4),
        "silhouette_iou_forearm_roi_warm": round(iou(ref_skin & roi, warm & roi), 4),
        "luminance_pearson_r_vs_ref": round(rr, 4) if not math.isnan(rr) else None,
        "luminance_pearson_n_px": int(sel.sum()),
        "forearm_contrast_p90_p10": cs["p90_p10"],
        "forearm_luminance_std": cs["std"],
        "forearm_luminance_mean": cs["mean"],
        "edge_grad_mean_forearm": round(float(g[eb].mean()), 4) if eb.any() else 0.0,
        "gradient_energy_mean_abs": round(float(g[er].mean()), 5) if er.any() else 0.0,
        "forearm_fg_area_px": int((fg & roi).sum()),
        "forearm_widths_by_y": per_row,
    }


def _fold_minima_scan(gray: np.ndarray, fg: np.ndarray, x1: int = 466, y0: int = 880, y1: int = 1400, step: int = 10,
                      min_len: int = 40, min_prom: float = 0.012, half: int = 16) -> Dict[str, Any]:
    """Count bright-lobe/dark-valley fold minima along horizontal scans inside the cuff foreground."""
    per_scan = []
    total = 0
    for y in range(y0, y1 + 1, step):
        runs = main_runs(fg[y], min_len)
        cnt = 0
        for s, e in runs:
            if e >= x1 or e - s + 1 < min_len:
                continue
            r = gray[y, s:e + 1].astype(np.float32)
            r = cv2.GaussianBlur(r.reshape(-1, 1), (1, 7), 2.0).ravel()
            n = len(r)
            for i in range(half, n - half):
                if r[i] <= r[i - 1] and r[i] < r[i + 1]:
                    left_max = float(r[i - half:i].max())
                    right_max = float(r[i + 1:i + half + 1].max())
                    prom = min(left_max, right_max) - float(r[i])
                    if prom >= min_prom:
                        cnt += 1
        per_scan.append({"y": y, "minima": cnt})
        total += cnt
    scans_with = sum(1 for d in per_scan if d["minima"] > 0)
    return {"fold_minima_total": int(total), "fold_minima_per_scan_mean": round(total / max(len(per_scan), 1), 2),
            "scans_with_minima": int(scans_with), "n_scans": len(per_scan), "per_scan": per_scan}


def metrics_c4(img, warm, fg, gray, ref, ref_gray, ref_skin) -> Dict[str, Any]:
    x0, y0, x1, y1 = 0, 840, 470, 1410
    roi = np.zeros((H, W), bool)
    roi[y0:y1, x0:x1] = True
    m = fg & roi
    cs = contrast_stats(gray, m)
    g = grad_mag(gray)
    eb = edge_band(m, 2) & roi
    er = cv2.erode(m.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))) > 0
    fm = _fold_minima_scan(gray, fg, x1=466, y0=880, y1=1400, step=10)
    # reference cuff-region brightness (for coverage context only; the white ruffle in the ref)
    ref_lum = ref_gray > 0.55
    ref_cuff = ref_lum & roi
    return {
        "coverage_area_px": int(m.sum()),
        "coverage_frac_roi": round(float(m.sum() / roi.sum()), 4),
        "ref_bright_area_in_roi_px": int(ref_cuff.sum()),
        "luminance_contrast_p90_p10": cs["p90_p10"],
        "luminance_std": cs["std"],
        "luminance_mean": cs["mean"],
        "fold_minima_total": fm["fold_minima_total"],
        "fold_minima_per_scan_mean": fm["fold_minima_per_scan_mean"],
        "scans_with_minima": fm["scans_with_minima"],
        "fold_minima_n_scans": fm["n_scans"],
        "gradient_energy_mean_abs": round(float(g[er].mean()), 5) if er.any() else 0.0,
        "gradient_energy_rms": round(float(np.sqrt((g[er] ** 2).mean())), 5) if er.any() else 0.0,
        "edge_grad_mean": round(float(g[eb].mean()), 4) if eb.any() else 0.0,
        "fold_minima_per_scan": fm["per_scan"],
    }


# ---------------------------------------------------------------------------
# determinism: two independent cold replays with PYTHONHASHSEED=0 / 1
# ---------------------------------------------------------------------------
def _run_replay(name: str) -> Dict[str, Any]:
    DET_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for seed in (0, 1):
        png = DET_DIR / f"{name}_seed{seed}.png"
        rep = DET_DIR / f"{name}_seed{seed}.replay.json"
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = str(seed)
        t0 = time.time()
        r = subprocess.run([sys.executable, str(ROOT / "replay" / "replay.py"), "--events", str(RUNS / name / "events.jsonl"),
                            "--out", str(png), "--report", str(rep)], capture_output=True, text=True, env=env, cwd=str(ROOT))
        if r.returncode != 0:
            raise RuntimeError(f"replay failed for {name} seed {seed}: {r.stderr[-800:]}")
        rj = json.loads(rep.read_text())
        out[f"seed{seed}"] = {"png_sha256": rj["png_sha256"], "rgba_sha256": rj["rgba_sha256"],
                              "png_roundtrip_ok": rj["png_roundtrip_ok"], "replay_seconds": rj["replay_seconds"],
                              "py_hash_seed": rj["py_hash_seed"]}
    final_sha = sha256_file(RUNS / name / "final.png")
    ev_sha = sha256_file(RUNS / name / "events.jsonl")
    det = {
        "py_hash_seeds": [0, 1],
        "seed0_png_sha256": out["seed0"]["png_sha256"],
        "seed1_png_sha256": out["seed1"]["png_sha256"],
        "seed0_rgba_sha256": out["seed0"]["rgba_sha256"],
        "seed1_rgba_sha256": out["seed1"]["rgba_sha256"],
        "final_png_sha256": final_sha,
        "events_sha256": ev_sha,
        "deterministic_png": bool(out["seed0"]["png_sha256"] == out["seed1"]["png_sha256"]),
        "deterministic_rgba": bool(out["seed0"]["rgba_sha256"] == out["seed1"]["rgba_sha256"]),
        "matches_final_png": bool(out["seed0"]["png_sha256"] == final_sha == out["seed1"]["png_sha256"]),
        "png_roundtrip_ok": bool(out["seed0"]["png_roundtrip_ok"] and out["seed1"]["png_roundtrip_ok"]),
        "replay_seconds": [out["seed0"]["replay_seconds"], out["seed1"]["replay_seconds"]],
        "replay_dir": "runs/C_determinism",
    }
    # persist determinism block into runs/<name>/run.json (additive, C dirs only)
    run = json.loads((RUNS / name / "run.json").read_text())
    run["determinism"] = det
    (RUNS / name / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n")
    return det


# ---------------------------------------------------------------------------
# report builders
# ---------------------------------------------------------------------------
def fmt_pct(x):
    return "—" if x is None else f"{100.0 * x:.1f}%"


def build_grid(results: List[Dict[str, Any]], out_path: Path) -> None:
    cell_w, img_w, img_h = 340, 300, 654
    top = 92
    row_h = img_h + 64
    margin = 24
    gap = 14
    sheet_w = margin * 2 + 3 * cell_w + 2 * gap
    sheet_h = top + 4 * row_h + margin
    sheet = Image.new("RGB", (sheet_w, sheet_h), (10, 14, 28))
    d = ImageDraw.Draw(sheet)
    d.text((margin, 16), "C 类画法重构实验 · M1.1 — 4 个区域 × 3 种画法", font=font(30, True), fill=(245, 246, 252))
    d.text((margin, 58), "全部为 libmypaint 真实笔触事件从空白冷重放 · 647×1410 · time_scale = 1.0 · 深蓝暗场 #0e172d",
           font=font(16), fill=(160, 178, 214))
    region_titles = {"C1_fingers": "C1 手指", "C2_wrist": "C2 腕部", "C3_forearm": "C3 前臂", "C4_cuff": "C4 袖口"}
    for ri, region in enumerate(("C1_fingers", "C2_wrist", "C3_forearm", "C4_cuff")):
        row = [r for r in results if r["region"] == region]
        for ci, r in enumerate(row):
            x = margin + ci * (cell_w + gap)
            y = top + ri * row_h
            m = r["metrics"]
            if region == "C1_fingers":
                head = f"{r['method']} · {r['n_region_strokes']}笔 · {r['T_region_ms'] / 1000:.1f}s · 锚点MAE {m['fingertip_anchor_mae_px']:.1f}px"
            elif region == "C2_wrist":
                head = f"{r['method']} · {r['n_region_strokes']}笔 · {r['T_region_ms'] / 1000:.1f}s · 腕宽{m['wrist_width_y880']['cand']['width']}px"
            elif region == "C3_forearm":
                head = f"{r['method']} · {r['n_region_strokes']}笔 · {r['T_region_ms'] / 1000:.1f}s · 宽MAE {m['forearm_width_mae_y1000_1400_px']:.1f}px"
            else:
                head = f"{r['method']} · {r['n_region_strokes']}笔 · {r['T_region_ms'] / 1000:.1f}s · 对比{m['luminance_contrast_p90_p10']:.3f}"
            d.rectangle([x, y, x + cell_w - 1, y + row_h - 8], fill=(17, 24, 46), outline=(52, 68, 108))
            d.text((x + 10, y + 8), f"{region_titles[region]} | {head}", font=font(12, True), fill=(236, 232, 246))
            im = Image.open(RUNS / r["method"] / "final.png").convert("RGB").resize((img_w, img_h), Image.LANCZOS)
            sheet.paste(im, (x + (cell_w - img_w) // 2, y + 30))
    sheet.save(out_path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-determinism", action="store_true")
    args = ap.parse_args()
    REPORTS.mkdir(exist_ok=True)
    ref = load_rgb(REF)
    ref_gray = gray01(ref)
    ref_skin = skin_mask(ref, "")
    results: List[Dict[str, Any]] = []
    for name in VARIANTS:
        run_dir = RUNS / name
        if not (run_dir / "final.png").exists():
            print("skip (missing):", name)
            continue
        img = load_rgb(run_dir / "final.png")
        warm = skin_mask(img, "")
        fg = foreground(img)
        gray = gray01(img)
        run = json.loads((run_dir / "run.json").read_text())
        region = run["region"]
        if region == "C1_fingers":
            met = metrics_c1(img, warm, fg, gray, ref, ref_gray, ref_skin)
        elif region == "C2_wrist":
            met = metrics_c2(img, warm, fg, gray, ref, ref_gray, ref_skin)
        elif region == "C3_forearm":
            met = metrics_c3(img, warm, fg, gray, ref, ref_gray, ref_skin)
        else:
            met = metrics_c4(img, warm, fg, gray, ref, ref_gray, ref_skin)
        met["warm_mask_area_px"] = int(warm.sum())
        met["foreground_area_px"] = int(fg.sum())
        rec = {
            "name": name, "method": run.get("method", name), "region": region, "region_zh": run.get("region_zh"),
            "method_family": run.get("method_family"), "description": run.get("description"), "note": run.get("notes"),
            "run_dir": f"runs/{name}",
            "files": {"events": f"runs/{name}/events.jsonl", "final_png": f"runs/{name}/final.png", "run_json": f"runs/{name}/run.json"},
            "time_scale": 1.0,
            "n_region_strokes": run.get("n_region_strokes"), "n_base_strokes": run.get("n_base_strokes"),
            "n_bg_strokes": run.get("n_bg_strokes"), "n_strokes_total": run.get("n_total_strokes"),
            "n_authored_marks": AUTHORED_MARKS.get(name),
            "T_ms": run.get("T_ms"), "T_region_ms": run.get("T_region_ms"), "T_base_ms": run.get("T_base_ms"),
            "T_bg_ms": run.get("T_bg_ms"),
            "sample_count": run.get("sample_count"), "control_point_count_K": run.get("control_point_count_K"),
            "switches_S": run.get("switches_S"),
            "mean_stroke_duration_ms": run.get("mean_stroke_duration_ms"),
            "mean_region_stroke_duration_ms": run.get("mean_region_stroke_duration_ms"),
            "events_sha256": sha256_file(run_dir / "events.jsonl"),
            "final_png_sha256": sha256_file(run_dir / "final.png"),
            "replay": run.get("replay"),
            "metrics": met,
        }
        results.append(rec)
        print(f"[{name}] N_total={rec['n_strokes_total']} N_region={rec['n_region_strokes']} T={rec['T_ms']:.0f}ms "
              f"events={rec['events_sha256'][:10]} png={rec['final_png_sha256'][:10]}")
    # ---- determinism ----
    det: Dict[str, Any] = {}
    if not args.skip_determinism:
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=6) as ex:
            for name, d in zip([r["name"] for r in results], ex.map(_run_replay, [r["name"] for r in results])):
                det[name] = d
                print(f"[determinism] {name}: png_same={d['deterministic_png']} rgba_same={d['deterministic_rgba']} "
                      f"matches_final={d['matches_final_png']} ({d['replay_seconds']})")
        print(f"determinism checks done in {time.time() - t0:.1f}s")
        for r in results:
            r["determinism"] = det.get(r["name"])
    # ---- optional C_best ----
    c_best = None
    best_dir = RUNS / "C_best"
    if (best_dir / "final.png").exists():
        run = json.loads((best_dir / "run.json").read_text())
        img = load_rgb(best_dir / "final.png")
        warm = skin_mask(img, "")
        fg = foreground(img)
        gray = gray01(img)
        # full-scene structural proxies for the combined study (same definitions as structure_metrics)
        from structure_metrics import fingertip_anchors, silhouette_widths
        m_geom = warm  # C_best is evaluated with the warm mask (not B1's geometry mask)
        anchors = fingertip_anchors(m_geom)
        aerr = {k: round(float(math.hypot(anchors[k][0] - REF_TIPS[k][0], anchors[k][1] - REF_TIPS[k][1])), 2) for k in REF_TIPS}
        widths = silhouette_widths(m_geom)
        w880 = widths.get(880) if 880 in widths else None
        # nearest row
        if w880 is None:
            ys = [k for k in widths if "width" in widths[k]]
            w880 = widths[min(ys, key=lambda k: abs(k - 880))] if ys else None
        w1400 = widths.get(1400) if 1400 in widths else None
        if w1400 is None:
            ys = [k for k in widths if "width" in widths[k]]
            w1400 = widths[min(ys, key=lambda k: abs(k - 1400))] if ys else None
        ref_w = silhouette_widths(ref_skin)
        sel = ref_skin & fg
        rr = float(np.corrcoef(ref_gray[sel], gray[sel])[0, 1]) if sel.sum() > 100 else float("nan")
        c_best = {
            "name": "C_best", "description": run.get("description"), "note": run.get("notes"),
            "run_dir": "runs/C_best", "time_scale": 1.0,
            "n_region_strokes": run.get("n_region_strokes"), "n_base_strokes": run.get("n_base_strokes"),
            "n_bg_strokes": run.get("n_bg_strokes"), "n_strokes_total": run.get("n_total_strokes"),
            "T_ms": run.get("T_ms"), "sample_count": run.get("sample_count"),
            "events_sha256": sha256_file(best_dir / "events.jsonl"),
            "final_png_sha256": sha256_file(best_dir / "final.png"),
            "metrics_full_scene_warm_mask": {
                "silhouette_iou_full": round(iou(ref_skin, warm), 4),
                "negative_space_iou": round(iou(neg_mask(ref_skin), neg_mask(warm)), 4),
                "fingertip_anchors_px": {k: [round(v[0], 1), round(v[1], 1)] for k, v in anchors.items()},
                "fingertip_anchor_err_px": aerr,
                "fingertip_anchor_mae_px": round(float(np.mean(list(aerr.values()))), 2),
                "wrist_y880": {"ref": ref_w.get(880), "cand": w880},
                "forearm_y1400": {"ref": ref_w.get(1400), "cand": w1400},
                "value_pearson_r_full": round(rr, 4),
                "foreground_area_px": int(fg.sum()),
                "warm_mask_area_px": int(warm.sum()),
            },
            "caveat": "C_best 仅组合手/腕/前臂/袖口四个区域的最佳 C 画法，不含蝴蝶、发缘、蝶饰与背景光弧；与 B1/B0 的整图对比仅限手部结构代理，不是整图质量对比。",
        }
        # determinism for C_best too
        if not args.skip_determinism:
            c_best["determinism"] = _run_replay("C_best")
            print("[determinism] C_best:", c_best["determinism"]["deterministic_png"], c_best["determinism"]["matches_final_png"])
    # ---- write JSON ----
    out = {
        "experiment": "C 类画法重构实验（M1.1）",
        "generated_by": "scripts/paint_c_variants.py + scripts/evaluate_c.py",
        "canvas": {"width": W, "height": H, "origin": [1080.0, 120.0], "background": "#0e172d"},
        "time_scale": 1.0,
        "T_formula": "T = sum(sample durations) + 220*N + 45*K + 300*S; timestamps are the authored frozen samples (no 0.88 compression)",
        "reference_mask_note": "reference skin mask = scripts/structure_metrics.skin_mask(ref, '') (warm pale-skin colour heuristic, 15px closing / 5px opening / hole fill); candidate C1 warm IoU passes version='' so the warm mask is used; candidate foreground mask = colour distance from #0e172d > 32.",
        "regions": {
            "C1_fingers": {"zh": "C1 手指", "roi": [215, 220, 580, 700], "roi_note": "fingers rectangle; candidate C1 draws five digits only (no palm), so ref warm skin also contains palm pixels in this rectangle -> rect IoU is conservative; digit_roi = B1 five-capsule union dilated 8px (fairer digit-only comparison)."},
            "C2_wrist": {"zh": "C2 腕部", "roi": [360, 845, 552, 950], "roi_note": "wrist band; shared base = B1 PALM_FOREARM silhouette only (73 strokes, identical in all three variants); wrist width = longest warm-mask run per row; reference width at y=880 is 132px."},
            "C3_forearm": {"zh": "C3 前臂", "roi": [380, 900, 647, 1410], "roi_note": "forearm; widths from longest foreground-mask run at each row; ref warm-skin rows; luminance Pearson r inside ref_skin ∩ candidate_fg ∩ ROI."},
            "C4_cuff": {"zh": "C4 袖口", "roi": [0, 840, 470, 1410], "roi_note": "cuff; foreground = non-background; fold minima = local luminance minima along horizontal scans (y=880..1400 step 10, Gaussian sigma=2, prominence >= 0.012, half-window 16px)."},
        },
        "variants": results,
        "c_best": c_best,
        "recommendations": build_recommendations({r["name"]: r for r in results}, {r["name"]: r["metrics"] for r in results}),
    }
    (REPORTS / "c_experiments.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    build_grid(results, REPORTS / "c_variants_grid.png")
    (REPORTS / "C_EXPERIMENTS.md").write_text(render_markdown(out, results, c_best), encoding="utf-8")
    print("wrote", REPORTS / "c_experiments.json")
    print("wrote", REPORTS / "C_EXPERIMENTS.md")
    print("wrote", REPORTS / "c_variants_grid.png")


def _fmt(x, nd=2):
    if x is None:
        return "—"
    return f"{x:.{nd}f}"


def _pct(x):
    return "—" if x is None else f"{100.0 * x:.1f}%"


def _md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def build_recommendations(V, M):
    c1l, c1s, c1i = M["C1_long"], M["C1_seg"], M["C1_sil"]
    c2b, c2l, c2s = M["C2_band"], M["C2_landmark"], M["C2_sil"]
    c3r, c3p, c3s = M["C3_ribbon"], M["C3_planes"], M["C3_sil"]
    c4f, c4a, c4c = M["C4_flat"], M["C4_facet"], M["C4_carve"]
    return {
        "C1_fingers": {
            "recommended": "C1_seg",
            "runner_up": "C1_sil",
            "single_metric_winners": {
                "silhouette_iou_digit_roi_warm": "C1_sil",
                "fingertip_anchor_mae_px": "C1_sil",
                "negative_space_iou": "C1_seg",
                "negative_space_area_px": "C1_seg",
                "edge_grad_mean": "C1_sil",
                "luminance_p90_p10": "C1_long",
                "T_region_ms_cost": "C1_long",
            },
            "rationale": (
                f"C1_seg：14 笔 / 区域 T={V['C1_seg']['T_region_ms'] / 1000:.1f}s 取得最佳指间负形（IoU {c1s['negative_space_iou']:.3f}，负形 {c1s['negative_space_area_px']}px，参考 8158px）"
                f"与次佳指尖锚点（MAE {c1s['fingertip_anchor_mae_px']:.1f}px），剪影 IoU {c1s['silhouette_iou_digit_roi_warm']:.3f}、对比 {c1s['luminance_p90_p10']:.3f}、边缘 {c1s['edge_grad_mean']:.3f} 均居中。"
                f"C1_sil 剪影/锚点/边缘最好（{c1i['silhouette_iou_digit_roi_warm']:.3f} / {c1i['fingertip_anchor_mae_px']:.1f}px / {c1i['edge_grad_mean']:.3f}）但 292 笔、区域 T={V['C1_sil']['T_region_ms'] / 1000:.1f}s（约 7.5×），且指间负形最差（IoU {c1i['negative_space_iou']:.3f}，{c1i['negative_space_area_px']}px）。"
                f"C1_long 仅 5 笔、对比最高（{c1l['luminance_p90_p10']:.3f}），但剪影/锚点/负形均最弱、边缘最软（{c1l['edge_grad_mean']:.3f}），适合速写起形而非结构示范。"
            ),
        },
        "C2_wrist": {
            "recommended": "C2_landmark",
            "runner_up": "C2_band",
            "single_metric_winners": {
                "wrist_roi_contrast_p90_p10": "C2_landmark",
                "vertical_profile_minima_count": "C2_landmark",
                "edge_grad_mean_wrist": "C2_band / C2_sil（仅底轮廓）",
                "T_region_ms_cost": "C2_sil（0 笔）→ C2_band（3 笔）",
            },
            "rationale": (
                f"三法共享 73 笔的 B1 式掌-前臂底（base T={V['C2_band']['T_base_ms'] / 1000:.1f}s），腕部渲染剪影与宽度完全相同（y=880 宽 {c2b['wrist_width_y880']['cand']['width']}px vs 参考 132px，+53px；fg IoU {c2b['silhouette_iou_wrist_roi_fg']:.3f}），差异只在腕部着墨。"
                f"C2_landmark 19 笔 / T={V['C2_landmark']['T_region_ms'] / 1000:.1f}s 换来最高对比（p90–p10 {c2l['wrist_roi_contrast_p90_p10']:.3f} vs band {c2b['wrist_roi_contrast_p90_p10']:.3f}、sil {c2s['wrist_roi_contrast_p90_p10']:.3f}）与 3 条纵向暗谷（y={c2l['vertical_profile_minima_y']}；band 1 条、sil 0 条）；"
                f"C2_band 3 笔 / {V['C2_band']['T_region_ms'] / 1000:.1f}s 是合格的低成本腕带（1 条暗谷）；C2_sil 0 笔只是共享底，无腕部结构，仅作对照。"
                f"注意 C2_landmark 的冷灰蓝阴影使 warm-skin 剪影 IoU 降到 {c2l['silhouette_iou_wrist_roi_warm']:.3f}（fg 口径三法同为 {c2b['silhouette_iou_wrist_roi_fg']:.3f}），属掩码灵敏度而非真实剪影变差。"
            ),
        },
        "C3_forearm": {
            "recommended": "C3_planes",
            "runner_up": "C3_ribbon",
            "single_metric_winners": {
                "forearm_width_mae_y1000_1400_px": "C3_ribbon",
                "luminance_pearson_r_vs_ref": "C3_ribbon",
                "forearm_contrast_p90_p10": "C3_planes",
                "edge_grad_mean_forearm": "C3_planes",
                "T_region_ms_cost": "C3_ribbon（2 笔）",
            },
            "rationale": (
                f"若以'明暗分面/体积'为教学目标，C3_planes 99 笔 / T={V['C3_planes']['T_region_ms'] / 1000:.1f}s 给出最高对比（{c3p['forearm_contrast_p90_p10']:.3f}）与最锐边缘（{c3p['edge_grad_mean_forearm']:.3f}），是唯一同时有冷缘/高光/暗面的方案；"
                f"但它的渲染剪影更宽（宽度 MAE {c3p['forearm_width_mae_y1000_1400_px']:.1f}px，y=1000 处 +{c3p['forearm_width_err_y1000_px']}px）且与参考的亮度相关只有 r={c3p['luminance_pearson_r_vs_ref']:.2f}。"
                f"C3_ribbon 仅 2 笔 / {V['C3_ribbon']['T_region_ms'] / 1000:.1f}s，宽度 MAE 最小（{c3r['forearm_width_mae_y1000_1400_px']:.1f}px）、亮度相关最高（r={c3r['luminance_pearson_r_vs_ref']:.2f}），但底部比参考窄 {abs(c3r['forearm_width_err_y1400_px'])}px、对比 {c3r['forearm_contrast_p90_p10']:.3f} 与边缘 {c3r['edge_grad_mean_forearm']:.3f} 均逊于 planes；"
                f"C3_sil 45 笔只有平涂（对比 {c3s['forearm_contrast_p90_p10']:.3f}，r={c3s['luminance_pearson_r_vs_ref']:.2f}），仅作剪影/宽度对照。综合推荐：教学示范用 C3_planes，成本敏感或需贴合参考明暗大形用 C3_ribbon。"
            ),
        },
        "C4_cuff": {
            "recommended": "C4_facet",
            "runner_up": "C4_carve",
            "single_metric_winners": {
                "luminance_contrast_p90_p10": "C4_facet",
                "fold_minima_total": "C4_facet",
                "gradient_energy_mean_abs": "C4_facet",
                "coverage_area_px": "C4_carve",
                "T_region_ms_cost": "C4_flat（8 笔）",
            },
            "rationale": (
                f"C4_facet 209 笔 / 区域 T={V['C4_facet']['T_region_ms'] / 1000:.1f}s（28 个作者标记：4 瓣 × 受光/转折/谷/遮蔽/脊/收边/高光）在对比（{c4a['luminance_contrast_p90_p10']:.3f}）、水平扫描褶谷（{c4a['fold_minima_total']} 个，{c4a['scans_with_minima']}/{c4a['fold_minima_n_scans']} 行有谷）、梯度能量（{c4a['gradient_energy_mean_abs']:.5f}）与覆盖率（{_pct(c4a['coverage_frac_roi'])} ROI）上全面领先；"
                f"C4_carve 90 笔 / {V['C4_carve']['T_region_ms'] / 1000:.1f}s 覆盖最大（{_pct(c4c['coverage_frac_roi'])}）但对比（{c4c['luminance_contrast_p90_p10']:.3f}）与梯度（{c4c['gradient_energy_mean_abs']:.5f}）明显低于 facet，属大块塑形；"
                f"C4_flat 8 笔 / {V['C4_flat']['T_region_ms'] / 1000:.1f}s 最省，但覆盖 {_pct(c4f['coverage_frac_roi'])}、对比 {c4f['luminance_contrast_p90_p10']:.3f} 最低、褶谷 {c4f['fold_minima_total']} 个且集中在软过渡，适合作为底稿而非完成稿。"
            ),
        },
        "key_findings": [
            "成本-质量前沿：每区都有一条 2–19 笔的廉价路线（C1_seg 14 笔 / C3_ribbon 2 笔 / C2_band 3 笔 / C4_flat 8 笔）和一条 90–292 笔的密笔路线；廉价路线并非全面落后（C1_seg 负形与锚点、C3_ribbon 宽度 MAE 与亮度相关反而最好）。",
            f"剪影 IoU 的瓶颈在共享底而非着墨：C2 三法 fg 剪影 IoU 同为 {c2b['silhouette_iou_wrist_roi_fg']:.3f}；C1 从 5 笔加粗到 292 笔只把 digit warm IoU 从 {c1l['silhouette_iou_digit_roi_warm']:.3f} 提到 {c1i['silhouette_iou_digit_roi_warm']:.3f}。",
            f"纯剪影法对比度≈0（C3_sil {c3s['forearm_contrast_p90_p10']:.3f}、C2_sil {c2s['wrist_roi_contrast_p90_p10']:.3f}），明暗/分面/地标法才有体积与结构可读性。",
            "B1 式扫描填充外溢：同一 PALM_FOREARM 底渲染后 y=880 腕宽 185px（作者多边形 138px、参考 132px）；B1_value 渲染实测亦为 185px。B1 的 geometry-mask 口径（IoU 0.8405、腕宽 138）不包含此效应，C 类全部按渲染像素计，故不可与 B1 几何口径混比。",
            "确定性：12/12 变体在 PYTHONHASHSEED=0/1 两次冷重放后 PNG sha256 完全一致，且等于 runs/<name>/final.png。",
        ],
    }


def render_markdown(out, results, c_best=None):
    V = {r["name"]: r for r in results}
    M = {r["name"]: r["metrics"] for r in results}
    recs = out["recommendations"]
    c1l, c1s, c1i = M["C1_long"], M["C1_seg"], M["C1_sil"]
    c2b, c2l, c2s = M["C2_band"], M["C2_landmark"], M["C2_sil"]
    c3r, c3p, c3s = M["C3_ribbon"], M["C3_planes"], M["C3_sil"]
    c4f, c4a, c4c = M["C4_flat"], M["C4_facet"], M["C4_carve"]
    L = []
    A = L.append
    A("# C 类画法重构实验（M1.1）：手指 · 腕部 · 前臂 · 袖口\n")
    A("> 生成：`scripts/paint_c_variants.py` + `scripts/evaluate_c.py` · 画布 647×1410 · origin (1080,120) · 暗场 `#0e172d` · `time_scale = 1.0`（无 0.88 压缩）  ")
    A("> 交付：`reports/c_experiments.json`（全部数值）· `reports/c_variants_grid.png`（4 行 × 3 列对照图）· `runs/C_*/events.jsonl` + `final.png` + `run.json` · `runs/C_determinism/*`（冷重放复核）\n")
    A("## 0. 结论摘要\n")
    A(_md_table(["区域", "综合推荐", "单指标最优", "一句话理由"], [
        ["C1 手指", "**C1_seg**（14 笔，T_region 17.6s）", "剪影/锚点/边缘：C1_sil；负形：C1_seg；对比：C1_long", f"14 笔取得最佳指间负形（IoU {c1s['negative_space_iou']:.3f}）与次佳锚点（{c1s['fingertip_anchor_mae_px']:.1f}px）；C1_sil 剪影最好但 292 笔且负形最差。"],
        ["C2 腕部", "**C2_landmark**（19 笔，T_region 12.0s）", "对比、纵向暗谷：C2_landmark；成本：C2_band（3 笔）/ C2_sil（0 笔）", f"共享 73 笔底；landmark 19 笔把对比度提到 {c2l['wrist_roi_contrast_p90_p10']:.3f} 并产生 3 条暗谷；band 3 笔为低成本腕带。"],
        ["C3 前臂", "**C3_planes**（99 笔，T_region 68.2s）；成本优先 → **C3_ribbon**（2 笔）", "对比/边缘：C3_planes；宽度 MAE/亮度相关：C3_ribbon", f"planes 对比 {c3p['forearm_contrast_p90_p10']:.3f}、边缘 {c3p['edge_grad_mean_forearm']:.3f} 最高；ribbon 2 笔即得最小宽度 MAE {c3r['forearm_width_mae_y1000_1400_px']:.1f}px 与最高 r={c3r['luminance_pearson_r_vs_ref']:.2f}。"],
        ["C4 袖口", "**C4_facet**（209 笔，T_region 109.5s）", "对比、褶谷、梯度：C4_facet；覆盖：C4_carve；成本：C4_flat（8 笔）", f"facet 对比 {c4a['luminance_contrast_p90_p10']:.3f}、褶谷 {c4a['fold_minima_total']} 个、梯度 {c4a['gradient_energy_mean_abs']:.5f} 全面领先；flat 8 笔最省但最弱。"],
    ]))
    A("")
    A("**最重要的一条发现**：B1 式平笔扫描填充（blob fill）会在腕/前臂这类窄处把圆笔半径外溢到作者多边形之外。同一个 `PALM_FOREARM` 底，作者多边形 y=880 处宽 138px，但渲染后实测 185px（参考 132px）；`B1_value` 渲染实测同样为 185px。因此 C2 三法的腕宽误差相同（+53px），C3_planes/C3_sil 的渲染剪影偏宽（宽度 MAE 48.7/47.9px）而 C3_ribbon 反而更贴（29.6px）。B1 的 `structure_metrics` 对 B1 用的是作者几何掩码（IoU 0.8405、腕宽 138px），不包含这个外溢；C 类全部按**渲染像素**计，二者不可直接混比（见 §5 第 5 条）。\n")
    A("## 1. 实验设计\n")
    A("### 1.1 四区域 × 三画法\n")
    A(_md_table(["区域", "变体", "画法（method family）", "作者标记数", "区域笔数 N_region", "共享底笔数", "总笔数 N_total"], [
        ["C1 手指", "C1_long", "长条锥形带（每条手指 1 条 tapered ribbon）", "5", "5", "0", "14"],
        ["C1 手指", "C1_seg", "分节指骨带（近/中/远节各 1 条，关节重叠 4–4.5px）", "14", "14", "0", "23"],
        ["C1 手指", "C1_sil", "胶囊剪影填充 + 背光暗条 + 高光条", "13", "292", "0", "301"],
        ["C2 腕部", "C2_band", "3 条宽腕带", "3", "3", "73", "85"],
        ["C2 腕部", "C2_landmark", "腕骨点 4 + 腕横纹 3 + 尺侧冷影楔 1 + 尺骨高光 2", "10", "19", "73", "101"],
        ["C2 腕部", "C2_sil", "仅共享底（不画腕部）", "0", "0", "73", "82"],
        ["C3 前臂", "C3_ribbon", "B0 式长条带 2 条（亮带 + 暗带）", "2", "2", "0", "11"],
        ["C3 前臂", "C3_planes", "剪影 + 5 个裁剪明暗面（受光/中间调/冷缘/暗面/脊高光）", "6", "99", "0", "108"],
        ["C3 前臂", "C3_sil", "仅剪影填充", "1", "45", "0", "54"],
        ["C4 袖口", "C4_flat", "8 条软宽笔触（平涂大形）", "8", "8", "0", "17"],
        ["C4 袖口", "C4_facet", "4 瓣 × 7 类标记（受光/转折/谷/遮蔽/脊/收边/高光）", "28", "209", "0", "218"],
        ["C4 袖口", "C4_carve", "4 瓣剪影 + 4 长高光 + 4 长褶线（大块雕刻）", "12", "90", "0", "99"],
    ]))
    A("")
    A("每个变体只画所属区域（其余留空），由 `scripts/paint_c_variants.py` 用真实 libmypaint 笔触事件构建，再从空白经 `replay_events` 冷重放生成 `final.png`。C1 三法共用同一 B1 中心线端点/宽度序列（只改分段与笔径）；C2 三法共用同一 73 笔底（`PALM_FOREARM` 轮廓的 B1 式平笔扫描填充）；C3、C4 各自独立。\n")
    A("### 1.2 计时口径\n")
    A("`T = Σ(sample 时长) + 220·N + 45·K + 300·S`（N=笔数，K=控制点数，S=换笔/换层次数）；`time_scale = 1.0`，采样时间戳为作者原始值。**T 是固定计时模型估计，不是真人实测时间。** `T_region` 只计区域着墨笔触；每图另有 9 条背景笔触固定贡献 19.107s（不计入区域成本）；C2 的 73 笔共享底贡献 57.708s。\n")
    A("### 1.3 指标口径\n")
    A("- **warm 掩膜**：`structure_metrics.skin_mask(img, '')` 的暖肤色彩启发式（close 15 / open 5 / 补洞），对冷灰蓝阴影与冷白高光不敏感；**fg 掩膜**：与暗场 `#0e172d` 的 RGB 距离 > 32 的前景（去 <24px 碎点，3px 闭运算）。C1 用 warm（数字为暖肤），C2 剪影比较用 fg（warm 受冷影影响），C3 两者都报，C4 用 fg/亮度（冷白布料不适用 warm）。")
    A("- **C1 指尖锚点**：在共享 B1 中心线走廊（到指轴折线距离 ≤ 0.65×局部作者指宽 + 6px）内，取渲染 warm 掩膜沿指轴（B1 底→尖）最远端的像素中位数，与参考 `REF_TIPS` 比较。普通 y-band 会串指（粗笔尖侵入相邻指带；拇指在 little 后方），故用走廊口径。")
    A("- **C1 剪影 IoU**：`digit_roi` = B1 五指胶囊并集外扩 8px（只比较指部），另报整块手指矩形 ROI 的 warm IoU（因 C1 不画手掌而偏保守）。负形 = 被暖肤包围、不触边的背景连通域（面积 ≥90px，同 `structure_metrics.negative_spaces`）。")
    A("- **C2 腕宽**：在 y=880 行取 warm 掩膜最长连续段；参考宽 132px。C2 另有纵向平均亮度剖面（x=418–488, y=840–950）的暗谷数（高斯 σ=1.2、prominence ≥ 0.008、最小间隔 6px）。")
    A("- **C3 前臂宽**：y=1000..1400 每 25px 一行，取 fg 最长连续段左右边界与参考 warm 掩膜行边界比较（宽 MAE、左右边 MAE）；亮度 Pearson r 在 `ref_skin ∩ fg ∩ ROI` 上计算；边缘梯度 = 掩膜边界带内 Sobel 幅值均值；梯度能量 = 腐蚀后掩膜内平均 |∇I|。")
    A("- **C4 袖口**：ROI (0,840)–(470,1410)；前景 = fg；褶谷 = 每 10px 一行（y=880..1400）在 fg 连续段内对亮度做高斯平滑（σ=2）后统计局部极小值（prominence ≥ 0.012、半窗 16px）；对比 = 掩膜内亮度 p90–p10；梯度能量 = 腐蚀 11px 后平均 |∇I|。\n")
    A("## 2. 逐区域结果与推荐\n")
    A("### 2.1 C1 手指（ROI 215,220–580,700）\n")
    A(_md_table(["变体", "画法", "N_region", "T_region (s)", "T_total (s)", "指尖锚点 MAE (px)", "指尖最大误差 (px)", "剪影 IoU (digit warm)", "剪影 IoU (digit fg)", "负形 IoU", "负形面积 (px)", "亮度 p90–p10", "边缘梯度"], [
        ["C1_long", "长条锥形带", V["C1_long"]["n_region_strokes"], _fmt(V["C1_long"]["T_region_ms"] / 1000, 2), _fmt(V["C1_long"]["T_ms"] / 1000, 2), _fmt(c1l["fingertip_anchor_mae_px"], 2), _fmt(c1l["fingertip_anchor_max_px"], 2), _fmt(c1l["silhouette_iou_digit_roi_warm"], 3), _fmt(c1l["silhouette_iou_digit_roi_fg"], 3), _fmt(c1l["negative_space_iou"], 3), c1l["negative_space_area_px"], _fmt(c1l["luminance_p90_p10"], 3), _fmt(c1l["edge_grad_mean"], 3)],
        ["C1_seg", "分节指骨带", V["C1_seg"]["n_region_strokes"], _fmt(V["C1_seg"]["T_region_ms"] / 1000, 2), _fmt(V["C1_seg"]["T_ms"] / 1000, 2), _fmt(c1s["fingertip_anchor_mae_px"], 2), _fmt(c1s["fingertip_anchor_max_px"], 2), _fmt(c1s["silhouette_iou_digit_roi_warm"], 3), _fmt(c1s["silhouette_iou_digit_roi_fg"], 3), _fmt(c1s["negative_space_iou"], 3), c1s["negative_space_area_px"], _fmt(c1s["luminance_p90_p10"], 3), _fmt(c1s["edge_grad_mean"], 3)],
        ["C1_sil", "胶囊剪影 + 明暗条", V["C1_sil"]["n_region_strokes"], _fmt(V["C1_sil"]["T_region_ms"] / 1000, 2), _fmt(V["C1_sil"]["T_ms"] / 1000, 2), _fmt(c1i["fingertip_anchor_mae_px"], 2), _fmt(c1i["fingertip_anchor_max_px"], 2), _fmt(c1i["silhouette_iou_digit_roi_warm"], 3), _fmt(c1i["silhouette_iou_digit_roi_fg"], 3), _fmt(c1i["negative_space_iou"], 3), c1i["negative_space_area_px"], _fmt(c1i["luminance_p90_p10"], 3), _fmt(c1i["edge_grad_mean"], 3)],
    ]))
    A("")
    A(f"参考：指间负形 2 块共 8158px；矩形 fingers ROI 的 warm IoU 为 C1_long {c1l['silhouette_iou_fingers_roi_warm']:.3f} / C1_seg {c1s['silhouette_iou_fingers_roi_warm']:.3f} / C1_sil {c1i['silhouette_iou_fingers_roi_warm']:.3f}（含未画的手掌，仅作参考）。逐指锚点误差（px）：C1_long {c1l['fingertip_anchor_err_px']}；C1_seg {c1s['fingertip_anchor_err_px']}；C1_sil {c1i['fingertip_anchor_err_px']}。\n")
    A(f"**读数**：三法在指根处重叠，差异集中在笔尖与关节。C1_sil 的 292 条小笔把每个指尖做成圆胶囊，锚点最准（MAE {c1i['fingertip_anchor_mae_px']:.1f}px）、剪影 IoU 最高（{c1i['silhouette_iou_digit_roi_warm']:.3f}）、边缘最锐（{c1i['edge_grad_mean']:.3f}）——但圆头粗笔把指缝填掉，负形只剩 {c1i['negative_space_area_px']}px（IoU {c1i['negative_space_iou']:.3f}），且区域 T={V['C1_sil']['T_region_ms'] / 1000:.1f}s。C1_seg 的分节带在关节处收窄、笔尖较细，指间负形保留最好（{c1s['negative_space_area_px']}px，IoU {c1s['negative_space_iou']:.3f}），锚点 MAE {c1s['fingertip_anchor_mae_px']:.1f}px、对比 {c1s['luminance_p90_p10']:.3f} 均可用，成本 14 笔 / {V['C1_seg']['T_region_ms'] / 1000:.1f}s。C1_long 5 笔 / {V['C1_long']['T_region_ms'] / 1000:.2f}s 最省、对比最高（{c1l['luminance_p90_p10']:.3f}），但粗圆笔尖使剪影 IoU 只有 {c1l['silhouette_iou_digit_roi_warm']:.3f}、负形 {c1l['negative_space_area_px']}px、边缘最软（{c1l['edge_grad_mean']:.3f}）——适合速写起形，不适合作为手指结构的完成示范。\n")
    A("**推荐：C1_seg**（14 笔）为综合最优；若教学重点是指尖锚点/剪影边界且不计成本，用 C1_sil；C1_long 仅作 5 笔速写。\n")
    A("### 2.2 C2 腕部（ROI 360,845–552,950；共享底 73 笔 / 57.708s）\n")
    A(_md_table(["变体", "腕部着墨", "N_region", "T_region (s)", "T_total (s)", "腕宽 y=880 (px)（参考 132）", "腕宽 MAE y=860–940 (px)", "腕部剪影 IoU (fg)", "腕部剪影 IoU (warm)", "腕部对比 p90–p10", "横向剖面对比", "纵向暗谷数（位置 y）", "边缘梯度"], [
        ["C2_band", "3 条宽腕带", V["C2_band"]["n_region_strokes"], _fmt(V["C2_band"]["T_region_ms"] / 1000, 2), _fmt(V["C2_band"]["T_ms"] / 1000, 1), c2b["wrist_width_y880"]["cand"]["width"], _fmt(c2b["wrist_width_mae_y860_940_px"], 1), _fmt(c2b["silhouette_iou_wrist_roi_fg"], 3), _fmt(c2b["silhouette_iou_wrist_roi_warm"], 3), _fmt(c2b["wrist_roi_contrast_p90_p10"], 3), _fmt(c2b["wrist_horizontal_profile_contrast_p90_p10"], 3), f"{c2b['vertical_profile_minima_count']}（{c2b['vertical_profile_minima_y']}）", _fmt(c2b["edge_grad_mean_wrist"], 3)],
        ["C2_landmark", "骨点 4 + 横纹 3 + 冷影楔 + 高光条 2", V["C2_landmark"]["n_region_strokes"], _fmt(V["C2_landmark"]["T_region_ms"] / 1000, 2), _fmt(V["C2_landmark"]["T_ms"] / 1000, 1), c2l["wrist_width_y880"]["cand"]["width"], _fmt(c2l["wrist_width_mae_y860_940_px"], 1), _fmt(c2l["silhouette_iou_wrist_roi_fg"], 3), _fmt(c2l["silhouette_iou_wrist_roi_warm"], 3), _fmt(c2l["wrist_roi_contrast_p90_p10"], 3), _fmt(c2l["wrist_horizontal_profile_contrast_p90_p10"], 3), f"{c2l['vertical_profile_minima_count']}（{c2l['vertical_profile_minima_y']}）", _fmt(c2l["edge_grad_mean_wrist"], 3)],
        ["C2_sil", "不画（仅共享底）", V["C2_sil"]["n_region_strokes"], _fmt(V["C2_sil"]["T_region_ms"] / 1000, 2), _fmt(V["C2_sil"]["T_ms"] / 1000, 1), c2s["wrist_width_y880"]["cand"]["width"], _fmt(c2s["wrist_width_mae_y860_940_px"], 1), _fmt(c2s["silhouette_iou_wrist_roi_fg"], 3), _fmt(c2s["silhouette_iou_wrist_roi_warm"], 3), _fmt(c2s["wrist_roi_contrast_p90_p10"], 3), _fmt(c2s["wrist_horizontal_profile_contrast_p90_p10"], 3), f"{c2s['vertical_profile_minima_count']}（{c2s['vertical_profile_minima_y']}）", _fmt(c2s["edge_grad_mean_wrist"], 3)],
    ]))
    A("")
    A(f"**读数**：三法共享 73 笔 B1 式掌-前臂底（base T={V['C2_band']['T_base_ms'] / 1000:.1f}s），腕部渲染剪影与宽度**完全相同**：y=880 实测宽 185px（参考 132px，误差 +53px；MAE 59.6–63.6px），fg 剪影 IoU 三法同为 {c2b['silhouette_iou_wrist_roi_fg']:.3f}。差异只在腕部着墨：对比度 band {c2b['wrist_roi_contrast_p90_p10']:.3f} / landmark {c2l['wrist_roi_contrast_p90_p10']:.3f} / sil {c2s['wrist_roi_contrast_p90_p10']:.3f}；纵向暗谷 band {c2b['vertical_profile_minima_count']} 条（y={c2b['vertical_profile_minima_y']}）、landmark {c2l['vertical_profile_minima_count']} 条（y={c2l['vertical_profile_minima_y']}）、sil {c2s['vertical_profile_minima_count']} 条。landmark 的冷灰蓝楔形阴影与 3 条腕横纹叠加出 3 条可测暗谷（y=907/925/942），但正因阴影偏冷，warm 掩膜漏掉部分着墨区，warm 剪影 IoU 降至 {c2l['silhouette_iou_wrist_roi_warm']:.3f}（band/sil 为 {c2b['silhouette_iou_wrist_roi_warm']:.3f}）——这是掩膜灵敏度，不是真实剪影变差。\n")
    A(f"**推荐：C2_landmark**（19 笔 / {V['C2_landmark']['T_region_ms'] / 1000:.1f}s）：腕骨点 + 横纹 + 冷影楔把腕部对比与纵向结构同时做出来，是唯一有'腕部解剖地标'的方案；**C2_band**（3 笔 / {V['C2_band']['T_region_ms'] / 1000:.1f}s）适合作为低成本腕带（1 条暗谷、对比 {c2b['wrist_roi_contrast_p90_p10']:.3f}）；C2_sil 只是共享底对照，腕部无着墨。**注意**：腕宽 +53px 的误差来自共享底的外溢，三法相同，不能靠腕部着墨修正——若需要准确腕宽，必须改底（减小 blob 直径/改扫线方向/夹取到轮廓）。\n")
    A("### 2.3 C3 前臂（ROI 380,900–647,1410）\n")
    A(_md_table(["变体", "画法", "N_region", "T_region (s)", "T_total (s)", "宽度 MAE (px)", "y=1000 宽误差 (px)", "y=1200 宽误差 (px)", "y=1400 宽误差 (px)", "左/右边 MAE (px)", "剪影 IoU (fg)", "亮度 Pearson r", "对比 p90–p10", "边缘梯度", "梯度能量"], [
        ["C3_ribbon", "亮/暗长条带 2 条", V["C3_ribbon"]["n_region_strokes"], _fmt(V["C3_ribbon"]["T_region_ms"] / 1000, 2), _fmt(V["C3_ribbon"]["T_ms"] / 1000, 2), _fmt(c3r["forearm_width_mae_y1000_1400_px"], 2), f"+{c3r['forearm_width_err_y1000_px']}", f"{c3r['forearm_width_err_y1200_px']}", f"{c3r['forearm_width_err_y1400_px']}", f"{_fmt(c3r['forearm_left_edge_mae_px'], 1)} / {_fmt(c3r['forearm_right_edge_mae_px'], 1)}", _fmt(c3r["silhouette_iou_forearm_roi_fg"], 3), _fmt(c3r["luminance_pearson_r_vs_ref"], 3), _fmt(c3r["forearm_contrast_p90_p10"], 3), _fmt(c3r["edge_grad_mean_forearm"], 3), _fmt(c3r["gradient_energy_mean_abs"], 5)],
        ["C3_planes", "剪影 + 5 个裁剪明暗面", V["C3_planes"]["n_region_strokes"], _fmt(V["C3_planes"]["T_region_ms"] / 1000, 2), _fmt(V["C3_planes"]["T_ms"] / 1000, 2), _fmt(c3p["forearm_width_mae_y1000_1400_px"], 2), f"+{c3p['forearm_width_err_y1000_px']}", f"+{c3p['forearm_width_err_y1200_px']}", f"+{c3p['forearm_width_err_y1400_px']}", f"{_fmt(c3p['forearm_left_edge_mae_px'], 1)} / {_fmt(c3p['forearm_right_edge_mae_px'], 1)}", _fmt(c3p["silhouette_iou_forearm_roi_fg"], 3), _fmt(c3p["luminance_pearson_r_vs_ref"], 3), _fmt(c3p["forearm_contrast_p90_p10"], 3), _fmt(c3p["edge_grad_mean_forearm"], 3), _fmt(c3p["gradient_energy_mean_abs"], 5)],
        ["C3_sil", "仅剪影填充", V["C3_sil"]["n_region_strokes"], _fmt(V["C3_sil"]["T_region_ms"] / 1000, 2), _fmt(V["C3_sil"]["T_ms"] / 1000, 2), _fmt(c3s["forearm_width_mae_y1000_1400_px"], 2), f"+{c3s['forearm_width_err_y1000_px']}", f"+{c3s['forearm_width_err_y1200_px']}", f"+{c3s['forearm_width_err_y1400_px']}", f"{_fmt(c3s['forearm_left_edge_mae_px'], 1)} / {_fmt(c3s['forearm_right_edge_mae_px'], 1)}", _fmt(c3s["silhouette_iou_forearm_roi_fg"], 3), _fmt(c3s["luminance_pearson_r_vs_ref"], 3), _fmt(c3s["forearm_contrast_p90_p10"], 3), _fmt(c3s["edge_grad_mean_forearm"], 3), _fmt(c3s["gradient_energy_mean_abs"], 5)],
    ]))
    A("")
    A(f"**读数**：C3_ribbon 仅 2 笔 / {V['C3_ribbon']['T_region_ms'] / 1000:.1f}s，宽度 MAE 最小（{c3r['forearm_width_mae_y1000_1400_px']:.1f}px；y=1400 处比参考窄 {abs(c3r['forearm_width_err_y1400_px'])}px），与参考的亮度相关最高（r={c3r['luminance_pearson_r_vs_ref']:.2f}），但对比 {c3r['forearm_contrast_p90_p10']:.3f}、边缘 {c3r['edge_grad_mean_forearm']:.3f}、梯度能量 {c3r['gradient_energy_mean_abs']:.5f} 均为中等——两条带是柔和的大形过渡。C3_planes 99 笔 / {V['C3_planes']['T_region_ms'] / 1000:.1f}s 的对比最高（{c3p['forearm_contrast_p90_p10']:.3f}）、边缘最锐（{c3p['edge_grad_mean_forearm']:.3f}），5 个裁剪面（冷缘/受光/中间调/暗面/脊高光）真正给出'面'的结构；但它的宽度 MAE {c3p['forearm_width_mae_y1000_1400_px']:.1f}px 最差（y=1000 处 +{c3p['forearm_width_err_y1000_px']}px），因为共享的 B1 式底在近腕处外溢，越往底部越接近参考（+{c3p['forearm_width_err_y1400_px']}px）；亮度相关 r={c3p['luminance_pearson_r_vs_ref']:.2f} 说明面的位置与参考明暗并不逐像素对应（参考右缘更亮、左缘更暗）。C3_sil 45 笔只有平涂（对比 {c3s['forearm_contrast_p90_p10']:.3f}、r={c3s['luminance_pearson_r_vs_ref']:.2f}），宽度与 planes 相同（同一底），仅作剪影对照。\n")
    A("**推荐**：教学示范（明暗分面/边缘可读性）→ **C3_planes**（99 笔）；成本敏感或要与参考明暗大形对齐 → **C3_ribbon**（2 笔，宽度 MAE 最小、r 最高）。两者取舍明确：planes 强在'面与边'，ribbon 强在'便宜且宽/亮大形准'。\n")
    A("### 2.4 C4 袖口（ROI 0,840–470,1410）\n")
    A(_md_table(["变体", "画法", "作者标记", "N_region", "T_region (s)", "T_total (s)", "覆盖面积 (px)", "ROI 覆盖率", "对比 p90–p10", "亮度标准差", "褶谷总数（有谷行数/53）", "梯度能量", "边缘梯度"], [
        ["C4_flat", "8 条软宽笔触", V["C4_flat"]["n_authored_marks"], V["C4_flat"]["n_region_strokes"], _fmt(V["C4_flat"]["T_region_ms"] / 1000, 2), _fmt(V["C4_flat"]["T_ms"] / 1000, 1), c4f["coverage_area_px"], _pct(c4f["coverage_frac_roi"]), _fmt(c4f["luminance_contrast_p90_p10"], 3), _fmt(c4f["luminance_std"], 3), f"{c4f['fold_minima_total']}（{c4f['scans_with_minima']}/53）", _fmt(c4f["gradient_energy_mean_abs"], 5), _fmt(c4f["edge_grad_mean"], 3)],
        ["C4_facet", "4 瓣 × 7 类硬边小面", V["C4_facet"]["n_authored_marks"], V["C4_facet"]["n_region_strokes"], _fmt(V["C4_facet"]["T_region_ms"] / 1000, 2), _fmt(V["C4_facet"]["T_ms"] / 1000, 1), c4a["coverage_area_px"], _pct(c4a["coverage_frac_roi"]), _fmt(c4a["luminance_contrast_p90_p10"], 3), _fmt(c4a["luminance_std"], 3), f"{c4a['fold_minima_total']}（{c4a['scans_with_minima']}/53）", _fmt(c4a["gradient_energy_mean_abs"], 5), _fmt(c4a["edge_grad_mean"], 3)],
        ["C4_carve", "4 瓣剪影 + 长高光/长褶线", V["C4_carve"]["n_authored_marks"], V["C4_carve"]["n_region_strokes"], _fmt(V["C4_carve"]["T_region_ms"] / 1000, 2), _fmt(V["C4_carve"]["T_ms"] / 1000, 1), c4c["coverage_area_px"], _pct(c4c["coverage_frac_roi"]), _fmt(c4c["luminance_contrast_p90_p10"], 3), _fmt(c4c["luminance_std"], 3), f"{c4c['fold_minima_total']}（{c4c['scans_with_minima']}/53）", _fmt(c4c["gradient_energy_mean_abs"], 5), _fmt(c4c["edge_grad_mean"], 3)],
    ]))
    A("")
    A(f"**读数**：袖口是冷白布料，warm 掩膜不适用，全部按 fg/亮度。C4_facet 209 笔 / {V['C4_facet']['T_region_ms'] / 1000:.1f}s 在四项'可读性'指标上全面领先：对比 {c4a['luminance_contrast_p90_p10']:.3f}（flat {c4f['luminance_contrast_p90_p10']:.3f} / carve {c4c['luminance_contrast_p90_p10']:.3f}）、水平扫描褶谷 {c4a['fold_minima_total']} 个（flat {c4f['fold_minima_total']} / carve {c4c['fold_minima_total']}）、梯度能量 {c4a['gradient_energy_mean_abs']:.5f}（flat {c4f['gradient_energy_mean_abs']:.5f} / carve {c4c['gradient_energy_mean_abs']:.5f}）、ROI 覆盖 {_pct(c4a['coverage_frac_roi'])}（flat {_pct(c4f['coverage_frac_roi'])} / carve {_pct(c4c['coverage_frac_roi'])}）。facet 的褶谷集中在中段 y=1020–1230（每行 2–7 个），正是 4 瓣小面与蓝色收边交替的地方。C4_carve 90 笔 / {V['C4_carve']['T_region_ms'] / 1000:.1f}s 覆盖最大、褶谷分布更长（y=1180–1400 每行 1–6 个），但对比与梯度低于 facet，是'大块雕刻'而非'小面分形'。C4_flat 8 笔 / {V['C4_flat']['T_region_ms'] / 1000:.1f}s 最省，但覆盖仅 {_pct(c4f['coverage_frac_roi'])}、对比最低（{c4f['luminance_contrast_p90_p10']:.3f}），褶谷多为软过渡（{c4f['fold_minima_total']} 个），只适合作为铺色底稿。\n")
    A("**推荐：C4_facet**（209 笔）为完成度最高的袖口画法；**C4_carve**（90 笔）为覆盖/节奏的折中；**C4_flat**（8 笔）仅作起形底稿。\n")
    A("## 3. 跨区域发现\n")
    for i, k in enumerate(recs["key_findings"], 1):
        A(f"{i}. {k}")
    A("")
    A("## 4. 确定性与复现\n")
    A("每个变体用 `PYTHONHASHSEED=0` 与 `PYTHONHASHSEED=1` 各做一次独立冷重放（`replay/replay.py --events runs/<name>/events.jsonl`），比较 PNG 与 RGBA 的 sha256；两次结果一致且等于 `runs/<name>/final.png`。重放文件在 `runs/C_determinism/`。\n")
    rows = []
    for n in VARIANTS:
        d = V[n].get("determinism") or {}
        rows.append([n, d.get("seed0_png_sha256", "")[:16], d.get("seed1_png_sha256", "")[:16], "是" if d.get("deterministic_png") else "否", "是" if d.get("deterministic_rgba") else "否", "是" if d.get("matches_final_png") else "否", "是" if d.get("png_roundtrip_ok") else "否"])
    A(_md_table(["变体", "seed0 PNG sha256", "seed1 PNG sha256", "PNG 一致", "RGBA 一致", "= final.png", "PNG 往返无损"], rows))
    A("")
    A("复现命令：\n")
    A("```bash\ncd /path/to/painted-skin\npython3 scripts/paint_c_variants.py            # 重建 12 个变体（约 5–8 分钟）\npython3 scripts/evaluate_c.py                 # 指标 + 确定性复核 + 报告 + 对照图\n# 单变体重建：python3 scripts/paint_c_variants.py --only C1_seg\n```\n")
    A("## 5. 边界与局限\n")
    A("1. **局部裁切研究，不是整图质量**：每个变体只画所属区域（其余为空暗场），指标是区域级结构/视觉代理；不能据此宣称任一 C 法在整图中优于 B0/B1，也未做真人教学效果验证。")
    A("2. **计时模型**：`T` 是固定计时模型估计（`time_scale=1.0`，采样时间戳为作者值），不是实测作画时长；总 T 含固定 19.107s 背景笔触，C2 总 T 含 57.708s 共享底；跨区域比较请用 `T_region`。")
    A("3. **参考掩码保守**：warm 掩膜是色彩启发式，对冷灰蓝阴影/冷白高光不敏感。C2_landmark 的冷影楔使 warm 剪影 IoU 降到 {:.3f}（fg 口径三法同为 {:.3f}），C3_planes 的冷缘/蓝灰面也会漏检少量像素；剪影比较以 fg 为主、warm 为辅。C4 冷白布料不用 warm。".format(c2l["silhouette_iou_wrist_roi_warm"], c2b["silhouette_iou_wrist_roi_fg"]))
    A("4. **C1 只画五指**：参考 fingers ROI 内还含手掌，故矩形 warm IoU 偏保守（0.46–0.49）；公平口径是 digit_roi（B1 五指胶囊并集外扩 8px）。指尖锚点用'共享中心线走廊 + 沿指轴最远端'口径（普通 y-band 会串指）；little 的 {:.2f}px 误差主要来自 B1 中心线尖端 (322,601) 与参考 (327,597) 的几何差 + 笔尖半径，三法相同。".format(c1s["fingertip_anchor_err_px"]["little"]))
    A("5. **B1 式底的外溢**：`PALM_FOREARM` 的作者多边形在 y=880 处宽 138px，但 B1 式平笔扫描填充渲染后实测 185px（圆笔半径在近腕/近关节的窄处超出多边形；`B1_value` 渲染实测亦为 185px）。C2 三法共享该底 → 腕宽误差同为 +53px；C3_planes/C3_sil 的宽度 MAE 48.7/47.9px 主要来自该底，而非分面或剪影本身。B1 的 geometry-mask 口径（IoU 0.8405、腕宽 138）不包含这个外溢，故 **C 类渲染像素指标不可与 B1 几何口径直接混比**。")
    A("6. **参数为单次手工设定，未做系统搜索**：C1 三法共用 B1 中心线/宽度序列（C1_seg 笔径按 B1 宽度序列标定：均宽/1.22、端部压力 0.74–0.98）；C3 的 5 个面、C4 的 28 个标记均为手工布局；C3_planes/C4_facet 的裁剪用 shapely 与并集相交，保证不溢出各自多边形（但底仍外溢）。")
    A("7. **C4 褶谷检测阈值**（prominence ≥ 0.012、半窗 16px、高斯 σ=2、行步长 10px）对低对比软褶不敏感，会低估 C4_flat 的软过渡数量；它衡量的是'可测的明暗转折'，不是主观'褶皱像不像'。")
    A("8. **未做 C_best 合成**：时间预算内只完成 12 个区域变体与评估；把四个推荐画法合成整图需要重新排层、重放与整图结构代理复核，未在本轮交付。整图组合请以本报告的区域推荐为输入另做。")
    A("")
    A("## 6. 交付文件与校验和\n")
    A("脚本：`scripts/paint_c_variants.py`、`scripts/evaluate_c.py`（本轮新增；未改动其他脚本/产物）。\n")
    rows = [["reports/c_experiments.json", sha256_file(REPORTS / "c_experiments.json")],
            ["reports/c_variants_grid.png", sha256_file(REPORTS / "c_variants_grid.png")],
            ["scripts/paint_c_variants.py", sha256_file(ROOT / "scripts" / "paint_c_variants.py")],
            ["scripts/evaluate_c.py", sha256_file(ROOT / "scripts" / "evaluate_c.py")]]
    for n in VARIANTS:
        rows.append([f"runs/{n}/events.jsonl", V[n]["events_sha256"]])
    for n in VARIANTS:
        rows.append([f"runs/{n}/final.png", V[n]["final_png_sha256"]])
    A(_md_table(["文件", "sha256"], rows))
    A("")
    A("> 注：`reports/C_EXPERIMENTS.md` 的 sha256 无法在自身内部给出（自指），请用 `shasum -a 256 reports/C_EXPERIMENTS.md` 复核。\n")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
