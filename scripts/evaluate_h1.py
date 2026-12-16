#!/usr/bin/env python3
"""M1.2 H1 evaluation: rendered-canvas structure metrics + reference-seeded fingertip probes.

Scope (frozen inputs, never modified here)
  reference/analysis/study_viewport_ref.png   647x1410 reference viewport
  runs/H1/final.png                            647x1410 rendered H1 canvas (sha256 frozen)
  runs/H1/events.jsonl                         H1 event stream (cold-replayed for consistency)
  reference/analysis/anchors.json              manual reference anchors (local_xy)
  reports/structure_metrics.json               M1.1 B0/B1 numbers (read-only, for comparison)

Outputs (regenerated on every run)
  reports/h1_metrics.json
  reports/h1_anchor_probes.json
  reports/H1_METRICS.md
  reports/h1_anchor_overlay.png

Warm mask
  structure_metrics.skin_mask(candidate) == M1.1 warm-colour heuristic.  It is a
  colour heuristic (pale warm skin + warm shadow/halo pixels), NOT a human
  segmentation.  B1_rendered (M1.1) used exactly the same heuristic, so H1 vs
  B1_rendered is apples-to-apples; B1 "authored geometry" is a different mask and
  is only shown as a diagnostic.

Fingertip probe (B5) -- deliberately NOT the buggy M1.1 detector
  The legacy detector (structure_metrics.fingertip_anchors) took the leftmost
  warm pixel inside a fixed-height band; on B1_rendered that returned (265,409)
  for the index finger, 160px away from the reference (305,254).
  Here every finger gets its own reference-seeded ray:
    * axis  = unit(anchor -> proximal centreline landmark read on the reference
              bright silhouette), i.e. the reference "tip -> finger root" chord;
    * start = anchor displaced 24px OUTWARD along the finger's distal direction;
    * march = 1px steps inward; the first warm pixel of the H1 mask is the
              detected candidate tip;
    * fallback (only if the 24px primary probe misses): (a) extend the same ray
              up to 48px from the start (24px inside the anchor); (b) if that
              still misses, a fan of +/-3..15 deg around the axis, again up to
              48px; the fallback actually used is recorded;
    * a hit that lies on an adjacent finger is NOT a fingertip measurement:
              the finger is marked not_measured and the raw hit is kept.
  The probe is reference-seeded: it measures tip localisation / warm-mask
  coverage along the reference axis, not blind finger detection.

Exit code 0 on success (NOT PASSED is a valid evaluation result, not an error).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from structure_metrics import (  # noqa: E402
    REF as REF_PATH,
    load_rgb,
    skin_mask,
    main_runs,
    negative_spaces,
    value_stats,
    fingertip_anchors,
)
from src.engine import read_events_jsonl, replay_events  # noqa: E402

W, H = 647, 1410
H1_PATH = ROOT / "runs/H1/final.png"
H1_EVENTS = ROOT / "runs/H1/events.jsonl"
H1_RUN = ROOT / "runs/H1/run.json"
ANCHORS_PATH = ROOT / "reference/analysis/anchors.json"
M1_1_METRICS = ROOT / "reports/structure_metrics.json"
OUT_DIR = ROOT / "reports"
OUT_JSON = OUT_DIR / "h1_metrics.json"
OUT_PROBES = OUT_DIR / "h1_anchor_probes.json"
OUT_MD = OUT_DIR / "H1_METRICS.md"
OUT_OVERLAY = OUT_DIR / "h1_anchor_overlay.png"

EXPECTED_SHA256 = "7c3076acf454e198695c200e6fddaa8fdb5974d707efcc1a16b59dd3a823289f"
ORIGIN = (1080.0, 120.0)

# M1.2 pre-registered gates (docs/M1_2_PLAN.md section 2.B)
GATE = {
    "wrist_y": 880,
    "wrist_width_px": 132,
    "wrist_tol_px": 12,
    "forearm_y": 1400,
    "forearm_width_px": 171,
    "forearm_tol_px": 14,
    "iou_min": 0.78,
    "neg_iou_min": 0.35,
    "value_r_min": 0.45,
    "anchor_mean_max_px": 10.0,
    "anchor_max_max_px": 16.0,
}
WRIST_SEGMENT = list(range(780, 901, 10))
FOREARM_SEGMENT = list(range(1200, 1401, 10))
WIDTH_ROWS = list(range(300, 1401, 10))

# ---------------------------------------------------------------------------
# Reference-seeded finger axes.
# anchor       : reference/analysis/anchors.json  local_xy (manual, unchanged)
# axis_base_xy : proximal centreline landmark read on the reference bright
#                hand silhouette (HSV V>170; skin is pale/high-value, backdrop
#                is dark blue).  The axis is the unit chord anchor -> base.
#                Support fraction of that chord inside the V>170 mask is
#                computed and reported below as an audit of the landmark.
# ---------------------------------------------------------------------------
FINGER_SPECS: List[Dict[str, Any]] = [
    {
        "key": "index", "anchor_id": "index_tip", "name_zh": "食指", "name_en": "index",
        "axis_base_xy": [410.0, 345.0],
        "axis_base_note": "reference V>170 centreline at y=345 (run x=383..437)",
        "verdict_note": "Detected point sits on the H1 index-fingertip warm boundary (tip cap); correct finger.",
    },
    {
        "key": "middle", "anchor_id": "middle_tip", "name_zh": "中指", "name_en": "middle",
        "axis_base_xy": [360.0, 436.5],
        "axis_base_note": "reference V>170 centreline at x=360 (run y=419..454)",
        "verdict_note": "Detected point sits on the H1 middle-fingertip warm boundary; correct finger.",
    },
    {
        "key": "ring", "anchor_id": "ring_tip", "name_zh": "无名指", "name_en": "ring",
        "axis_base_xy": [360.0, 525.5],
        "axis_base_note": "reference V>170 centreline at x=360 (run y=510..541)",
        "verdict_note": "Detected point (270,519) sits on the lower-left warm boundary of the H1 ring-fingertip cap; correct finger (reached only via the direction-fan fallback).",
    },
    {
        "key": "little", "anchor_id": "little_tip", "name_zh": "小指", "name_en": "little",
        "axis_base_xy": [400.0, 592.5],
        "axis_base_note": "reference V>170 centreline at x=400 (run y=577..608)",
        "verdict_note": (
            "Raw warm hit (310,616) lies on the left edge of the adjacent vertical thumb/palm band, "
            "not on the little finger; the H1 little-fingertip warm region is merged with that band "
            "(painted H1 little tip is ~(320,598)), so the warm-mask probe cannot isolate the little "
            "fingertip -> not_measured."
        ),
    },
]

PROBE_OUT_PX = 24.0
PRIMARY_STEPS = 24
EXTEND_MAX_T = 48
FAN_DEG = [-3, 3, -6, 6, -9, 9, -12, 12, -15, 15]


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _clean(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if (math.isnan(f) or math.isinf(f)) else f
    return o


def _r(x: float, nd: int = 4) -> float:
    return float(round(float(x), nd))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _round_px(x: float, y: float) -> Tuple[int, int]:
    return int(math.floor(x + 0.5)), int(math.floor(y + 0.5))


def _summarize_runs(runs: List[Tuple[int, int]]) -> Optional[Dict[str, Any]]:
    """M1.1 convention: runs of >=6 warm px per row; 'main' = longest run."""
    if not runs:
        return None
    main = max(runs, key=lambda r: r[1] - r[0])
    return {
        "runs": [[int(a), int(b)] for a, b in runs],
        "main": {"left": int(main[0]), "right": int(main[1]), "width": int(main[1] - main[0] + 1)},
        "total_width": int(sum(b - a + 1 for a, b in runs)),
        "span": int(max(b for _, b in runs) - min(a for a, _ in runs) + 1),
    }


def _enclosed_components(mask: np.ndarray) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    """All 4-connected background components that do NOT touch the canvas border."""
    inv = (~mask).astype(np.uint8)
    n, lab, stats, cent = cv2.connectedComponentsWithStats(inv, 4)
    comps: List[Dict[str, Any]] = []
    for i in range(1, n):
        x, y, w, h, a = [int(v) for v in stats[i]]
        touches = x == 0 or y == 0 or x + w >= W or y + h >= H
        comps.append({
            "label": i, "area": a, "bbox_xywh": [x, y, w, h],
            "cx": float(cent[i][0]), "cy": float(cent[i][1]), "touches_border": bool(touches),
        })
    return lab, comps


def _neg_mask_from(lab: np.ndarray, comps: List[Dict[str, Any]], min_area: int = 90) -> np.ndarray:
    """Same filter as structure_metrics.negative_spaces / M1.1 neg_mask."""
    out = np.zeros((H, W), bool)
    for c in comps:
        if c["touches_border"]:
            continue
        x, y, w, h = c["bbox_xywh"]
        if c["area"] >= min_area and 180 <= x <= 520 and 230 <= y <= 700:
            out |= lab == c["label"]
    return out


def _support_fraction(mask: np.ndarray, ax: float, ay: float, ux: float, uy: float, length: float) -> float:
    n = int(math.floor(length)) + 1
    if n <= 0:
        return float("nan")
    ins = 0
    for t in range(n):
        xi, yi = _round_px(ax + ux * t, ay + uy * t)
        if 0 <= xi < W and 0 <= yi < H and mask[yi, xi]:
            ins += 1
    return ins / n


# ---------------------------------------------------------------------------
# reference-seeded fingertip probe
# ---------------------------------------------------------------------------
def _march(mask: np.ndarray, ax: float, ay: float, ux: float, uy: float, t0: int, t1: int) -> Optional[Dict[str, Any]]:
    """March 1px steps t=t0..t1 along unit direction u from (anchor - 24u)."""
    sx, sy = ax - PROBE_OUT_PX * ux, ay - PROBE_OUT_PX * uy
    for t in range(t0, t1 + 1):
        x, y = sx + ux * t, sy + uy * t
        xi, yi = _round_px(x, y)
        if 0 <= xi < W and 0 <= yi < H and bool(mask[yi, xi]):
            return {"t": int(t), "xy": [xi, yi], "subpixel_xy": [_r(x, 2), _r(y, 2)]}
    return None


def _nearest_warm(mask: np.ndarray, ax: float, ay: float) -> Dict[str, Any]:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return {"px": None, "xy": None}
    d2 = (xs - ax) ** 2 + (ys - ay) ** 2
    i = int(np.argmin(d2))
    return {"px": _r(math.sqrt(float(d2[i])), 2), "xy": [int(xs[i]), int(ys[i])]}


def run_probe(mask: np.ndarray, bright_ref: np.ndarray, anchors: Dict[str, Tuple[float, float]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for spec in FINGER_SPECS:
        key = spec["key"]
        ax, ay = [float(v) for v in anchors[spec["anchor_id"]]]
        bx, by = [float(v) for v in spec["axis_base_xy"]]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        theta = math.atan2(uy, ux)
        theta_deg = math.degrees(theta)
        primary_start = [ax - PROBE_OUT_PX * ux, ay - PROBE_OUT_PX * uy]

        primary = _march(mask, ax, ay, ux, uy, 0, PRIMARY_STEPS)
        fallback: Optional[Dict[str, Any]] = None
        hit = primary
        used_ux, used_uy = ux, uy
        used_start = primary_start

        if hit is None:
            ext = _march(mask, ax, ay, ux, uy, PRIMARY_STEPS + 1, EXTEND_MAX_T)
            if ext is not None:
                hit = ext
                fallback = {
                    "kind": "extend_ray_along_axis", "delta_deg": 0.0,
                    "max_t": EXTEND_MAX_T, "note": "primary 24px probe missed; same axis ray extended inward to 48px from start",
                }
            else:
                for dlt in FAN_DEG:
                    th2 = theta + math.radians(dlt)
                    ux2, uy2 = math.cos(th2), math.sin(th2)
                    r2 = _march(mask, ax, ay, ux2, uy2, 0, EXTEND_MAX_T)
                    if r2 is not None:
                        hit = r2
                        used_ux, used_uy = ux2, uy2
                        used_start = [ax - PROBE_OUT_PX * ux2, ay - PROBE_OUT_PX * uy2]
                        fallback = {
                            "kind": "direction_fan", "delta_deg": float(dlt),
                            "max_t": EXTEND_MAX_T,
                            "note": "primary 24px ray and its 48px extension missed; fan ray at axis+delta hit",
                        }
                        break

        on_correct = bool(spec.get("on_correct_finger", True))
        # visual verdicts: only the little-finger raw hit is on the wrong finger
        if key == "little":
            on_correct = False
        status = "measured" if (hit is not None and on_correct) else "not_measured"

        rec: Dict[str, Any] = {
            "anchor_id": spec["anchor_id"],
            "finger": key,
            "finger_zh": spec["name_zh"],
            "reference_local_xy": [int(ax), int(ay)],
            "axis": {
                "base_xy_reference_read": [int(bx) if bx == int(bx) else bx, int(by) if by == int(by) else by],
                "base_note": spec["axis_base_note"],
                "inward_unit_xy": [_r(ux, 5), _r(uy, 5)],
                "inward_angle_deg_screen": _r(theta_deg, 2),
                "outward_unit_xy": [_r(-ux, 5), _r(-uy, 5)],
                "chord_len_px": _r(length, 1),
                "chord_support_in_ref_bright_mask_frac": _r(_support_fraction(bright_ref, ax, ay, ux, uy, length), 3),
            },
            "probe": {
                "outward_offset_px": PROBE_OUT_PX,
                "primary_start_xy": [_r(primary_start[0], 2), _r(primary_start[1], 2)],
                "primary_steps": PRIMARY_STEPS,
                "step_px": 1,
                "fallback_used": fallback,
                "used_start_xy": [_r(used_start[0], 2), _r(used_start[1], 2)],
                "used_axis_unit_xy": [_r(used_ux, 5), _r(used_uy, 5)],
            },
            "primary_24px_hit": None if primary is None else {
                "steps": primary["t"], "detected_xy": primary["xy"], "error_px": _r(math.hypot(primary["subpixel_xy"][0] - ax, primary["subpixel_xy"][1] - ay), 2),
            },
            "raw_warm_hit": None if hit is None else {
                "detected_xy": hit["xy"], "subpixel_xy": hit["subpixel_xy"],
                "steps_from_start": hit["t"], "error_px": _r(math.hypot(hit["subpixel_xy"][0] - ax, hit["subpixel_xy"][1] - ay), 2),
            },
            "detected_xy": (hit["xy"] if (hit is not None and on_correct) else None),
            "steps": (hit["t"] if (hit is not None and on_correct) else None),
            "error_px": (_r(math.hypot(hit["subpixel_xy"][0] - ax, hit["subpixel_xy"][1] - ay), 2) if (hit is not None and on_correct) else None),
            "hit": bool(hit is not None),
            "on_correct_finger": on_correct,
            "status": status,
            "warm_nearest_px_from_anchor": _nearest_warm(mask, ax, ay),
            "verdict_note": spec["verdict_note"],
        }
        if status == "not_measured" and hit is not None:
            rec["not_measured_reason"] = spec["verdict_note"]
        out[key] = rec
    return out


# ---------------------------------------------------------------------------
# overlay drawing
# ---------------------------------------------------------------------------
def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in (
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _text(d: ImageDraw.ImageDraw, xy: Tuple[int, int], s: str, font, fill=(238, 244, 255), bg=(8, 14, 30), pad: int = 3) -> None:
    x, y = xy
    bb = d.textbbox((x, y), s, font=font)
    if bg is not None:
        d.rectangle([bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad], fill=bg)
    d.text((x, y), s, font=font, fill=fill)


def _wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: int) -> List[str]:
    """Greedy wrap; prefers breaking at spaces so Latin words are not split mid-word."""
    lines: List[str] = []
    cur = ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if cur and d.textlength(cur + ch, font=font) > max_w:
            if " " in cur and ch != " ":
                head, tail = cur.rsplit(" ", 1)
                if d.textlength(tail, font=font) < max_w * 0.6:
                    lines.append(head)
                    cur = tail + ch
                    continue
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def _ring(d, x, y, r, color, w=2):
    d.ellipse([x - r, y - r, x + r, y + r], outline=color, width=w)


def _cross(d, x, y, r, color, w=2):
    d.line([x - r, y, x + r, y], fill=color, width=w)
    d.line([x, y - r, x, y + r], fill=color, width=w)


def _dashed(d, p0, p1, color, w=2, dash=7, gap=5):
    x0, y0 = p0
    x1, y1 = p1
    L = math.hypot(x1 - x0, y1 - y0)
    if L < 1e-6:
        return
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    t = 0.0
    while t < L:
        a = (x0 + ux * t, y0 + uy * t)
        b = (x0 + ux * min(t + dash, L), y0 + uy * min(t + dash, L))
        d.line([a, b], fill=color, width=w)
        t += dash + gap


def _arrow(d, p0, p1, color, w=3, head=10):
    x0, y0 = p0
    x1, y1 = p1
    d.line([p0, p1], fill=color, width=w)
    ang = math.atan2(y1 - y0, x1 - x0)
    for s in (+1, -1):
        a = ang + s * math.radians(26)
        d.line([p1, (x1 - head * math.cos(a), y1 - head * math.sin(a))], fill=color, width=w)


def _draw_contour(d, mask: np.ndarray, crop: Tuple[int, int, int, int], scale: float, color, width: int = 1, ox: int = 0, oy: int = 0):
    x0, y0, x1, y1 = crop
    sub = mask[y0:y1, x0:x1].astype(np.uint8) * 255
    cs = cv2.findContours(sub, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]
    for c in cs:
        pts = [(int(round(ox + x * scale)), int(round(oy + y * scale))) for x, y in c.reshape(-1, 2)]
        if len(pts) >= 2:
            d.line(pts + [pts[0]], fill=color, width=width)


CROPS: Dict[str, Tuple[int, int, int, int]] = {
    "index": (265, 205, 505, 405),
    "middle": (205, 380, 445, 580),
    "ring": (215, 465, 455, 665),
    "little": (255, 545, 495, 745),
}
COL = {
    "bg": (12, 17, 30),
    "panel": (18, 25, 44),
    "anchor": (255, 96, 96),        # red: reference anchor
    "detected": (70, 235, 255),     # cyan: detected candidate tip
    "axis": (255, 180, 70),         # orange: finger axis (anchor -> base)
    "probe": (130, 255, 140),       # green: probe march
    "ref_cont": (90, 170, 255),     # blue: reference warm-mask contour
    "h1_cont": (255, 228, 70),      # yellow: H1 warm-mask contour
    "text": (238, 244, 255),
    "dim": (150, 168, 196),
    "pass": (120, 240, 150),
    "fail": (255, 120, 120),
}


def draw_overlay(ref: np.ndarray, h1: np.ndarray, rm: np.ndarray, hm: np.ndarray, probes: Dict[str, Any], gates: Dict[str, Any], out_path: Path) -> None:
    PW, PH = 1700, 2930
    im = Image.new("RGB", (PW, PH), COL["bg"])
    d = ImageDraw.Draw(im)

    f_title = _font(34)
    f_sub = _font(17)
    f_sec = _font(23)
    f_lab = _font(17)
    f_small = _font(15)
    f_row = _font(22)
    f_note = _font(16)
    f_val = _font(16)

    # ---------------- header ----------------
    d.text((24, 14), "H1 指尖锚点探针 · 参考种子逐指探针（reference-seeded per-finger probe）", font=f_title, fill=COL["text"])
    head = [
        "RED ring = reference anchor (anchors.json local_xy)   ·   CYAN cross = probe-detected candidate tip on H1 warm mask   ·   ORANGE arrow = finger axis (anchor → reference-read proximal landmark)",
        "GREEN dashed = probe march (start 24 px outside → inward, 1 px steps)   ·   thin contour = warm heuristic mask (structure_metrics.skin_mask; NOT a human segmentation)",
    ]
    hy_ = 60
    for ln in head:
        for wl in _wrap(d, ln, f_sub, PW - 48):
            d.text((24, hy_), wl, font=f_sub, fill=COL["dim"])
            hy_ += 23
    oy = hy_ + 10

    # ---------------- full-canvas side by side ----------------
    s0 = 0.62
    pw, ph = int(W * s0), int(H * s0)
    ox_ref = 24
    ox_h1 = 24 + pw + 18
    ref_img = Image.fromarray(ref).resize((pw, ph), Image.LANCZOS)
    h1_img = Image.fromarray(h1).resize((pw, ph), Image.LANCZOS)
    im.paste(ref_img, (ox_ref, oy))
    im.paste(h1_img, (ox_h1, oy))
    _text(d, (ox_ref + 6, oy + 5), "REFERENCE 647×1410", f_lab, fill=COL["ref_cont"])
    _text(d, (ox_h1 + 6, oy + 5), "H1 RENDERED runs/H1/final.png", f_lab, fill=COL["h1_cont"])

    rmc = cv2.resize(rm.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST) * 255
    hmc = cv2.resize(hm.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST) * 255
    for c in cv2.findContours(rmc, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
        pts = [(int(ox_ref + x), int(oy + y)) for x, y in c.reshape(-1, 2)]
        if len(pts) >= 2:
            d.line(pts + [pts[0]], fill=COL["ref_cont"], width=1)
    for c in cv2.findContours(hmc, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
        pts = [(int(ox_h1 + x), int(oy + y)) for x, y in c.reshape(-1, 2)]
        if len(pts) >= 2:
            d.line(pts + [pts[0]], fill=COL["h1_cont"], width=1)

    for spec in FINGER_SPECS:
        key = spec["key"]
        p = probes[key]
        ax, ay = p["reference_local_xy"]
        bx, by = p["axis"]["base_xy_reference_read"]
        ux, uy = p["axis"]["inward_unit_xy"]
        rx, ry = ox_ref + ax * s0, oy + ay * s0
        _ring(d, rx, ry, 7, COL["anchor"], 2)
        _cross(d, rx, ry, 4, COL["anchor"], 1)
        _arrow(d, (ox_ref + (ax - 30 * ux) * s0, oy + (ay - 30 * uy) * s0), (ox_ref + bx * s0, oy + by * s0), COL["axis"], 2, 7)
        _text(d, (int(rx - 68), int(ry - 28)), spec["name_en"], f_small, fill=COL["anchor"])
        hx, hy = ox_h1 + ax * s0, oy + ay * s0
        _ring(d, hx, hy, 7, COL["anchor"], 2)
        if p["detected_xy"] is not None:
            dx_, dy_ = p["detected_xy"]
            tx, ty = ox_h1 + dx_ * s0, oy + dy_ * s0
            _dashed(d, (ox_h1 + p["probe"]["used_start_xy"][0] * s0, oy + p["probe"]["used_start_xy"][1] * s0), (tx, ty), COL["probe"], 1, 4, 3)
            _cross(d, tx, ty, 8, COL["detected"], 2)
            _ring(d, tx, ty, 4, COL["detected"], 1)
            _text(d, (int(tx + 10), int(ty - 24)), f"{spec['name_en']}  {p['error_px']:.1f}px", f_small, fill=COL["detected"])
        else:
            raw = p["raw_warm_hit"]
            if raw is not None:
                tx, ty = ox_h1 + raw["detected_xy"][0] * s0, oy + raw["detected_xy"][1] * s0
                _cross(d, tx, ty, 8, (255, 150, 80), 2)
                _text(d, (int(tx - 168), int(ty + 16)), f"{spec['name_en']} raw {raw['error_px']:.1f}px — wrong finger, not measured", f_small, fill=(255, 150, 80))

    # ---------------- notes panel (right of full canvases) ----------------
    nx = ox_h1 + pw + 20
    ny = oy + 4
    _text(d, (nx, ny), "探针结果（B5）", f_sec, fill=COL["text"]); ny += 36
    for spec in FINGER_SPECS:
        p = probes[spec["key"]]
        if p["status"] == "measured":
            fb = p["probe"]["fallback_used"]
            fb_txt = "primary 24px" if fb is None else ("ray extended" if fb["kind"].startswith("extend") else f"fan {fb['delta_deg']:+.0f}°")
            line = f"{spec['name_en']:6s}  anchor ({p['reference_local_xy'][0]},{p['reference_local_xy'][1]})  →  ({p['detected_xy'][0]},{p['detected_xy'][1]})   err {p['error_px']:.1f}px   [{fb_txt}]"
            _text(d, (nx, ny), line, f_lab, fill=COL["pass"] if p["error_px"] <= GATE["anchor_max_max_px"] else COL["fail"]); ny += 28
        else:
            raw = p["raw_warm_hit"]
            _text(d, (nx, ny), f"{spec['name_en']:6s}  anchor ({p['reference_local_xy'][0]},{p['reference_local_xy'][1]})  →  NOT MEASURED", f_lab, fill=(255, 170, 90)); ny += 28
            _text(d, (nx, ny), f"          raw warm hit ({raw['detected_xy'][0]},{raw['detected_xy'][1]}) err {raw['error_px']:.1f}px = adjacent vertical band, not little finger", f_small, fill=COL["dim"]); ny += 24
    ny += 8
    _text(d, (nx, ny), "B5 gates", f_sec, fill=COL["text"]); ny += 34
    b5 = gates["B5"]
    _text(d, (nx, ny), f"measured 3 fingers: mean {b5['mean_err_px']:.1f}px (≤10) · max {b5['max_err_px']:.1f}px (≤16)  →  PASS on measurable fingers", f_lab, fill=COL["pass"]); ny += 28
    _text(d, (nx, ny), "little_tip: NOT MEASURED (explicitly annotated) — strict 4/4 certification: NOT available", f_lab, fill=(255, 170, 90)); ny += 28
    _text(d, (nx, ny), f"sensitivity: if the little raw hit were counted → mean {b5['sensitivity_if_little_raw_hit_counted']['mean_err_px']:.1f}px, max {b5['sensitivity_if_little_raw_hit_counted']['max_err_px']:.1f}px → FAIL", f_small, fill=COL["dim"]); ny += 34
    _text(d, (nx, ny), "其余门（详见 reports/H1_METRICS.md）", f_sec, fill=COL["text"]); ny += 36
    lines = [
        f"B1 腕宽 y=880: H1 {gates['B1']['h1_width_px']}px vs ref {gates['B1']['ref_width_px']}px  |Δ|={gates['B1']['abs_err_px']}px (≤12)  → {'PASS' if gates['B1']['pass'] else 'FAIL'}",
        f"B2 前臂 y=1400: H1 {gates['B2']['h1_width_px']}px vs ref {gates['B2']['ref_width_px']}px  |Δ|={gates['B2']['abs_err_px']}px (≤14)  → {'PASS' if gates['B2']['pass'] else 'FAIL'}",
        f"B3 剪影 IoU {gates['B3_iou']['value']:.4f} (≥0.78)  → {'PASS' if gates['B3_iou']['pass'] else 'FAIL'}",
        f"B3 负形 IoU {gates['B3_negative_iou']['value']:.4f} (≥0.35, global gap mask)  → {'PASS' if gates['B3_negative_iou']['pass'] else 'FAIL'}",
        f"B4 明暗 Pearson r {gates['B4']['value']:.4f} (≥0.45, intersection mask)  → {'PASS' if gates['B4']['pass'] else 'FAIL'}",
    ]
    for ln in lines:
        ok = "PASS" in ln and "FAIL" not in ln
        _text(d, (nx, ny), ln, f_lab, fill=COL["pass"] if ok else COL["fail"]); ny += 27
    ny += 10
    _text(d, (nx, ny), f"OVERALL painting_quality_pass = {gates['overall_painting_quality_pass']}  (failed: {', '.join(gates['failed_gates'])})", _font(22), fill=COL["fail"]); ny += 34
    ny += 6
    _text(d, (nx, ny), "How to read the probe", f_sec, fill=COL["text"]); ny += 34
    for txt in [
        "1) 参考锚点取自 anchors.json 的 local_xy（人工读图）；轴线 = 锚点 → 参考亮色剪影上的近端中心线地标（见各行 base）。",
        "2) 探针起点 = 锚点沿远端方向外移 24px；沿轴以 1px 步进向内，H1 暖色蒙版首个命中像素即候选指尖。",
        "3) 24px 内未命中时：先沿同轴延长到 48px；仍不中则用 ±3°…±15° 方向扇（同样最多 48px）。实际用到的回退逐指记录。",
        "4) 命中点若落在相邻手指上，不算指尖测量：记 not_measured 并保留原始命中。",
        "5) 探针以参考锚点为种子，只测“沿参考轴的指尖定位/暖色蒙版覆盖”，不是盲检手指；暖色蒙版是颜色启发式，非人工分割。",
    ]:
        for ln in _wrap(d, txt, f_note, 760):
            _text(d, (nx, ny), ln, f_note, fill=COL["dim"]); ny += 24
        ny += 4

    # ---------------- zoom rows ----------------
    row_top = oy + ph + 20
    zs = 2.0
    zw, zh = 480, 400
    short_verdict = {
        "index": "on H1 index-fingertip warm boundary (tip cap)",
        "middle": "on H1 middle-fingertip warm boundary",
        "ring": "on H1 ring-fingertip warm boundary (lower-left edge)",
        "little": "raw hit lies on the adjacent vertical thumb/palm band, NOT on the little finger",
    }
    for i, spec in enumerate(FINGER_SPECS):
        key = spec["key"]
        p = probes[key]
        x0, y0, x1, y1 = CROPS[key]
        ry0 = row_top + i * 470
        d.rectangle([16, ry0 - 8, PW - 16, ry0 + 462], outline=(38, 52, 82), width=1)
        _text(d, (24, ry0 + 1), f"{i + 1}. {spec['name_zh']}  {spec['name_en']}  ({spec['anchor_id']})", f_row, fill=COL["text"])
        py = ry0 + 34
        rc_ = Image.fromarray(ref[y0:y1, x0:x1]).resize((zw, zh), Image.LANCZOS)
        hc_ = Image.fromarray(h1[y0:y1, x0:x1]).resize((zw, zh), Image.LANCZOS)
        im.paste(rc_, (24, py))
        im.paste(hc_, (24 + zw + 12, py))
        _text(d, (30, py + 4), "REFERENCE", f_small, fill=COL["ref_cont"])
        _text(d, (24 + zw + 18, py + 4), "H1 RENDERED", f_small, fill=COL["h1_cont"])

        def P(x, y, ox):
            return (ox + (x - x0) * zs, py + (y - y0) * zs)

        _draw_contour(d, rm, (x0, y0, x1, y1), zs, COL["ref_cont"], 1, 24, py)
        _draw_contour(d, hm, (x0, y0, x1, y1), zs, COL["h1_cont"], 1, 24 + zw + 12, py)

        ax, ay = p["reference_local_xy"]
        bx, by = p["axis"]["base_xy_reference_read"]
        ux, uy = p["axis"]["inward_unit_xy"]
        ax0, ay0 = P(ax, ay, 24)
        _arrow(d, P(ax - 30 * ux, ay - 30 * uy, 24), P(bx, by, 24), COL["axis"], 3, 10)
        _ring(d, ax0, ay0, 10, COL["anchor"], 3)
        _cross(d, ax0, ay0, 6, COL["anchor"], 2)
        _text(d, (int(ax0 + 14), int(ay0 - 34)), f"ref anchor ({ax},{ay})", f_lab, fill=COL["anchor"])
        _pb = P(bx, by, 24)
        _lbx = _pb[0] + 10 if _pb[0] + 190 <= 504 else _pb[0] - 190
        _lby = _pb[1] - 28 if key == "little" else _pb[1] - 26
        _text(d, (int(_lbx), int(_lby)), f"axis base ({bx:g},{by:g})", f_small, fill=COL["axis"])

        hx0, hy0 = P(ax, ay, 24 + zw + 12)
        _ring(d, hx0, hy0, 10, COL["anchor"], 2)
        _cross(d, hx0, hy0, 6, COL["anchor"], 1)
        _text(d, (int(hx0 + 14), int(hy0 - 36)), f"ref anchor ({ax},{ay})", f_lab, fill=COL["anchor"])
        sx, sy = p["probe"]["used_start_xy"]
        st = P(sx, sy, 24 + zw + 12)
        d.polygon([(st[0], st[1] - 8), (st[0] - 8, st[1] + 6), (st[0] + 8, st[1] + 6)], fill=COL["probe"], outline=(0, 40, 0))
        if p["detected_xy"] is not None:
            dx_, dy_ = p["detected_xy"]
            tx, ty = P(dx_, dy_, 24 + zw + 12)
            _dashed(d, st, (tx, ty), COL["probe"], 2, 7, 4)
            _cross(d, tx, ty, 12, COL["detected"], 3)
            _ring(d, tx, ty, 6, COL["detected"], 2)
            _text(d, (int(tx - 62), int(ty + 18)), f"detected ({dx_},{dy_})  err {p['error_px']:.1f}px", f_lab, fill=COL["detected"])
        else:
            raw = p["raw_warm_hit"]
            rx_, ry_ = raw["detected_xy"]
            tx, ty = P(rx_, ry_, 24 + zw + 12)
            _dashed(d, st, (tx, ty), (255, 150, 80), 2, 7, 4)
            _cross(d, tx, ty, 12, (255, 150, 80), 3)
            _ring(d, tx, ty, 6, (255, 150, 80), 2)
            _text(d, (int(tx + 14), int(ty - 24)), f"raw warm hit ({rx_},{ry_}) — WRONG FINGER", f_lab, fill=(255, 150, 80))
            vx, vy = P(320, 598, 24 + zw + 12)
            _ring(d, vx, vy, 9, (200, 170, 255), 2)
            _text(d, (int(vx + 14), int(vy - 48)), "painted tip ≈(320,598)", f_small, fill=(200, 170, 255))

        # ---- text block on the right ----
        tx0 = 24 + 2 * zw + 24
        ty0 = py + 2
        _text(d, (tx0, ty0), f"{spec['name_zh']} {spec['name_en']}  ·  {spec['anchor_id']}", f_row, fill=COL["text"]); ty0 += 34
        lw = 196
        vw = PW - 24 - (tx0 + lw) - 6

        def _row(k, v, vfill=None):
            nonlocal ty0
            d.text((tx0, ty0), k, font=f_small, fill=COL["dim"])
            for ln in _wrap(d, v, f_val, vw):
                d.text((tx0 + lw, ty0), ln, font=f_val, fill=vfill or COL["text"])
                ty0 += 21
            ty0 += 3

        _row("reference anchor", f"({ax}, {ay})   [anchors.json local_xy]")
        _row("axis base (ref-read)", f"({bx:g}, {by:g})   {spec['axis_base_note']}")
        _row("inward axis", f"{p['axis']['inward_angle_deg_screen']:.2f}° screen (+y down), unit ({ux:.3f}, {uy:.3f})")
        _row("chord support", f"{p['axis']['chord_support_in_ref_bright_mask_frac']:.2f}  (anchor→base chord inside ref V>170 bright mask)")
        _row("probe start", f"({p['probe']['used_start_xy'][0]:.1f}, {p['probe']['used_start_xy'][1]:.1f})  = anchor − 24px along axis")
        if p["primary_24px_hit"] is None:
            _row("primary 24px probe", "miss (no warm pixel within 24px of the start)")
        else:
            _row("primary 24px probe", f"hit t={p['primary_24px_hit']['steps']} at {tuple(p['primary_24px_hit']['detected_xy'])}  err {p['primary_24px_hit']['error_px']}px")
        fb = p["probe"]["fallback_used"]
        if fb is None:
            _row("fallback", "not used (primary probe hit)")
        elif fb["kind"].startswith("extend"):
            _row("fallback", f"ray extended along axis to {fb['max_t']}px from start → hit t={p['raw_warm_hit']['steps_from_start']}")
        else:
            _row("fallback", f"direction fan {fb['delta_deg']:+.0f}° around axis, max {fb['max_t']}px → hit t={p['raw_warm_hit']['steps_from_start']}")
        if p["status"] == "measured":
            _row("detected candidate tip", f"({p['detected_xy'][0]}, {p['detected_xy'][1]})", COL["detected"])
            _row("error vs anchor", f"{p['error_px']:.2f} px   (steps from start: {p['steps']})", COL["detected"])
            _row("on correct finger", "YES — " + short_verdict[key], COL["pass"])
            _row("warm nearest px", f"{p['warm_nearest_px_from_anchor']['px']:.2f}px at {tuple(p['warm_nearest_px_from_anchor']['xy'])}  (sanity check)")
        else:
            _row("detected candidate tip", "— not measured —", (255, 170, 90))
            _row("error vs anchor", f"raw warm hit error {p['raw_warm_hit']['error_px']:.2f}px (invalid as fingertip)", (255, 170, 90))
            _row("on correct finger", "NO — " + short_verdict[key], COL["fail"])
            _row("warm nearest px", f"{p['warm_nearest_px_from_anchor']['px']:.2f}px at {tuple(p['warm_nearest_px_from_anchor']['xy'])}  (anchor inside merged blob — not evidence of little finger)")
            _row("painted H1 little tip", "≈ (320, 598) violet ring — visual estimate; ≈15–18px from anchor, at/over the 16px max gate")

    im.save(out_path)
# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    OUT_DIR.mkdir(exist_ok=True)

    anchors_doc = json.loads(ANCHORS_PATH.read_text())
    anchors = {a["id"]: tuple(float(v) for v in a["local_xy"]) for a in anchors_doc["anchors"]}
    ref = load_rgb(REF_PATH)
    h1 = load_rgb(H1_PATH)

    # ---------------- 0. replay consistency ----------------
    sha = _sha256(H1_PATH)
    events = read_events_jsonl(H1_EVENTS)
    replay_rgba = np.asarray(replay_events(W, H, ORIGIN, events))
    final_rgba = np.asarray(Image.open(H1_PATH))
    if replay_rgba.shape == final_rgba.shape:
        diff = np.abs(replay_rgba.astype(np.int16) - final_rgba.astype(np.int16))
        n_diff = int((diff > 0).any(axis=-1).sum())
        max_diff = int(diff.max())
    else:
        n_diff, max_diff = -1, -1
    replay = {
        "events_file": str(H1_EVENTS.relative_to(ROOT)),
        "events_total": len(events),
        "events_by_op": {op: int(sum(1 for e in events if e.get("op") == op)) for op in sorted({str(e.get("op")) for e in events})},
        "stroke_count": int(sum(1 for e in events if e.get("op") == "stroke")),
        "replay_call": "src.engine.replay_events(647, 1410, (1080, 120), events)",
        "replay_shape": list(replay_rgba.shape),
        "final_shape": list(final_rgba.shape),
        "pixel_exact": bool(n_diff == 0),
        "n_diff_pixels": n_diff,
        "max_abs_diff": max_diff,
        "sha256_final_png": sha,
        "sha256_expected_frozen": EXPECTED_SHA256,
        "sha256_match": bool(sha == EXPECTED_SHA256),
    }

    # ---------------- 1. warm masks ----------------
    rm = skin_mask(ref)
    hm = skin_mask(h1)
    inter = rm & hm
    union = rm | hm
    area_ref, area_h1 = int(rm.sum()), int(hm.sum())
    iou = float(inter.sum()) / float(union.sum())

    ref_lab, ref_comps = _enclosed_components(rm)
    h1_lab, h1_comps = _enclosed_components(hm)
    ref_holes = [c for c in ref_comps if not c["touches_border"]]
    h1_holes = [c for c in h1_comps if not c["touches_border"]]

    def _warm_components(mask: np.ndarray):
        """Connected components OF THE WARM MASK itself (8-connectivity)."""
        n, lab, stats, _cent = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
        comps = []
        for i in range(1, n):
            x, y, w, h, a = [int(v) for v in stats[i]]
            comps.append({"label": i, "area": a, "bbox_xywh": [x, y, w, h], "touches_border": bool(x == 0 or y == 0 or x + w >= W or y + h >= H)})
        return lab, sorted(comps, key=lambda c: -c["area"])

    ref_wlab, ref_wcomps = _warm_components(rm)
    h1_wlab, h1_wcomps = _warm_components(hm)
    ref_main_comp = ref_wcomps[0]
    ref_small_comps = ref_wcomps[1:]
    ref_small_area = int(sum(c["area"] for c in ref_small_comps))
    h1_main_comp = h1_wcomps[0]
    assert sum(c["area"] for c in ref_wcomps) == area_ref
    assert sum(c["area"] for c in h1_wcomps) == area_h1

    # diagnostic: hand ROI from anchors.json protection zones
    roi_hand = anchors_doc.get("protection_zones_xyxy", {}).get("roi_hand", [230, 240, 590, 910])
    roi_forearm = anchors_doc.get("protection_zones_xyxy", {}).get("roi_forearm", [390, 900, 647, 1410])
    hand_roi = np.zeros((H, W), bool)
    hand_roi[roi_hand[1]:roi_hand[3], roi_hand[0]:roi_hand[2]] = True
    hand_fore_roi = hand_roi.copy()
    hand_fore_roi[roi_forearm[1]:roi_forearm[3], roi_forearm[0]:roi_forearm[2]] = True

    def _iou_in(m: np.ndarray) -> float:
        u = int(((rm | hm) & m).sum())
        return float((inter & m).sum()) / float(u) if u else float("nan")

    # reference mask excluding the 2 small warm cuff-cloth blobs (diagnostic)
    smalls_mask = np.isin(ref_wlab, [c["label"] for c in ref_small_comps])
    cuff_excl_union = int((union & ~smalls_mask).sum())
    iou_excl_cuff = float(inter.sum()) / float(cuff_excl_union) if cuff_excl_union else float("nan")
    cuff_excl_inter = int((inter & smalls_mask).sum())

    masks: Dict[str, Any] = {
        "heuristic": "structure_metrics.skin_mask (warm colour heuristic; same as M1.1; includes warm shadow/halo pixels; NOT a human segmentation)",
        "ref_area_px": area_ref,
        "h1_area_px": area_h1,
        "intersection_px": int(inter.sum()),
        "union_px": int(union.sum()),
        "h1_over_ref_area_ratio": _r(area_h1 / area_ref, 4),
        "silhouette_iou_full_canvas": _r(iou, 4),
        "ref_components": [
            {"area": c["area"], "bbox_xywh": c["bbox_xywh"], "touches_border": c["touches_border"]} for c in ref_wcomps
        ],
        "h1_components": [
            {"area": c["area"], "bbox_xywh": c["bbox_xywh"], "touches_border": c["touches_border"]} for c in h1_wcomps
        ],
        "warm_components_definition": "8-connected components of the warm mask itself (not background holes); 'touches_border' flags components touching the canvas edge",
        "ref_main_component_area": int(ref_main_comp["area"]),
        "ref_small_warm_components_area": ref_small_area,
        "ref_small_warm_components_note": "2 small warm blobs on the white cuff cloth (bbox [302,1124,30,33] and [331,1171,40,27]); they are NOT hand. Main hand+wrist+forearm component = 99.35% of the mask.",
        "h1_single_component_area": int(h1_main_comp["area"]),
        "hand_only_note": (
            "H1 paints only hand+wrist+forearm, so its full-canvas warm mask is hand-only (single component). "
            "The reference warm mask is also essentially hand-only (single main hand+wrist+forearm component 171,535px = 99.35%; "
            "plus 1,116px=0.65% of warm cuff-cloth blobs; no butterfly/hair/ornament warm pixels). "
            "However the reference warm mask EXCLUDES the index fingertip top (y<359) because butterfly glow washes it out to cool blue-white; "
            "H1's index finger extends up to y=248. This is a known heuristic limitation, not a painted mismatch."
        ),
        "diagnostic_hand_roi_xyxy": roi_hand,
        "diagnostic_hand_roi_iou": _r(_iou_in(hand_roi), 4),
        "diagnostic_hand_plus_forearm_roi_iou": _r(_iou_in(hand_fore_roi), 4),
        "diagnostic_iou_excluding_ref_cuff_blobs": _r(iou_excl_cuff, 4),
    }

    # ---------------- 2. per-row silhouette widths ----------------
    curve: List[Dict[str, Any]] = []
    for y in WIDTH_ROWS:
        r = _summarize_runs(main_runs(rm[y], 6))
        c = _summarize_runs(main_runs(hm[y], 6))
        row: Dict[str, Any] = {"y": int(y), "ref": r, "h1": c}
        if r is not None and c is not None:
            row["width_err_main"] = int(c["main"]["width"] - r["main"]["width"])
            row["left_err"] = int(c["main"]["left"] - r["main"]["left"])
            row["right_err"] = int(c["main"]["right"] - r["main"]["right"])
            row["total_width_err"] = int(c["total_width"] - r["total_width"])
            row["span_err"] = int(c["span"] - r["span"])
        else:
            row["width_err_main"] = None
            row["left_err"] = None
            row["right_err"] = None
            row["total_width_err"] = None
            row["span_err"] = None
        curve.append(row)
    by_y = {row["y"]: row for row in curve}

    def _seg_stats(ys: List[int]) -> Dict[str, Any]:
        rows = [by_y[y] for y in ys if by_y[y]["width_err_main"] is not None]
        w = np.array([abs(r["width_err_main"]) for r in rows], float)
        wb = np.array([r["width_err_main"] for r in rows], float)
        le = np.array([r["left_err"] for r in rows], float)
        re = np.array([r["right_err"] for r in rows], float)
        te = np.array([abs(r["total_width_err"]) for r in rows], float)
        return {
            "rows": [int(y) for y in ys], "n_rows": int(len(rows)),
            "width_mae_px": _r(w.mean(), 2), "width_bias_px": _r(wb.mean(), 2), "width_max_abs_err_px": _r(w.max(), 1),
            "left_mae_px": _r(np.abs(le).mean(), 2), "left_bias_px": _r(le.mean(), 2),
            "right_mae_px": _r(np.abs(re).mean(), 2), "right_bias_px": _r(re.mean(), 2),
            "total_width_mae_px": _r(te.mean(), 2),
        }

    wrist_row = by_y[GATE["wrist_y"]]
    forearm_row = by_y[GATE["forearm_y"]]
    w_ref = wrist_row["ref"]["main"]["width"]
    w_h1 = wrist_row["h1"]["main"]["width"]
    f_ref = forearm_row["ref"]["main"]["width"]
    f_h1 = forearm_row["h1"]["main"]["width"]
    wrist_err = w_h1 - GATE["wrist_width_px"]
    forearm_err = f_h1 - GATE["forearm_width_px"]

    silhouette: Dict[str, Any] = {
        "definition": "per-row warm-mask runs (>=6px); width = longest run (M1.1 silhouette_widths convention); rows y=300..1400 step 10; rows <680 may contain several finger runs (all runs + total + span also recorded in curve)",
        "rows_missing_ref_warm_mask": [int(r["y"]) for r in curve if r["ref"] is None],
        "rows_missing_h1_warm_mask": [int(r["y"]) for r in curve if r["h1"] is None],
        "missing_note": "y=300..350: the reference warm mask has NO run (index fingertip washed out by butterfly glow; reference warm mask starts at y=359); H1 has the index finger there (width 49..59px). Width errors are undefined for those rows and excluded from segment MAE.",
        "key_rows": {
            "wrist_y880": {
                "y": 880, "ref": wrist_row["ref"]["main"], "h1": wrist_row["h1"]["main"],
                "width_err_px": int(wrist_err), "abs_width_err_px": int(abs(wrist_err)),
                "left_err_px": wrist_row["left_err"], "right_err_px": wrist_row["right_err"],
                "target_width_px": GATE["wrist_width_px"], "tol_px": GATE["wrist_tol_px"],
            },
            "forearm_y1400": {
                "y": 1400, "ref": forearm_row["ref"]["main"], "h1": forearm_row["h1"]["main"],
                "width_err_px": int(forearm_err), "abs_width_err_px": int(abs(forearm_err)),
                "left_err_px": forearm_row["left_err"], "right_err_px": forearm_row["right_err"],
                "target_width_px": GATE["forearm_width_px"], "tol_px": GATE["forearm_tol_px"],
            },
        },
        "wrist_segment_y780_900": _seg_stats(WRIST_SEGMENT),
        "forearm_segment_y1200_1400": _seg_stats(FOREARM_SEGMENT),
        "diagnostic_subsegments": {
            "wrist_780_830": _seg_stats(list(range(780, 831, 10))),
            "wrist_840_900": _seg_stats(list(range(840, 901, 10))),
            "forearm_1200_1300": _seg_stats(list(range(1200, 1301, 10))),
            "forearm_1310_1400": _seg_stats(list(range(1310, 1401, 10))),
        },
        "curve": curve,
        "notes": [
            "B1 single-row gate passes (|136-132|=4 <= 12), but the y=780-900 segment MAE is 17.23px: H1 is 15-42px wider than the reference at y=780-830 (upper wrist/palm heel), where the reference warm mask is pinched; the right edge is ~10-12px too far right through the whole wrist segment.",
            "B2 single-row gate passes (|168-171|=3 <= 14); forearm segment y=1200-1400 MAE 12.38px because H1 is 19-40px wider at y=1260-1300 (reference warm run is split/narrower there); y=1310-1400 is nearly exact (MAE 3.3px).",
        ],
    }

    # ---------------- 3. negative spaces (finger gaps) ----------------
    ref_neg = [c for c in ref_holes if c["area"] >= 90 and 180 <= c["bbox_xywh"][0] <= 520 and 230 <= c["bbox_xywh"][1] <= 700]
    h1_neg = [c for c in h1_holes if c["area"] >= 90 and 180 <= c["bbox_xywh"][0] <= 520 and 230 <= c["bbox_xywh"][1] <= 700]
    ref_neg_mask = _neg_mask_from(ref_lab, ref_comps)
    h1_neg_mask = _neg_mask_from(h1_lab, h1_comps)
    neg_inter = int((ref_neg_mask & h1_neg_mask).sum())
    neg_union = int((ref_neg_mask | h1_neg_mask).sum())
    neg_iou_global = float(neg_inter) / float(neg_union) if neg_union else float("nan")

    # per-gap matched IoU, greedy one-to-one by IoU descending
    pairs: List[Tuple[float, int, int, int, int]] = []
    for i, rc_ in enumerate(ref_neg):
        rm_ = ref_lab == rc_["label"]
        for j, hc_ in enumerate(h1_neg):
            hm_ = h1_lab == hc_["label"]
            i_ = int((rm_ & hm_).sum())
            u_ = int((rm_ | hm_).sum())
            pairs.append((float(i_) / float(u_) if u_ else 0.0, i, j, i_, u_))
    pairs.sort(key=lambda t: -t[0])
    used_r, used_h = set(), set()
    matched: List[Dict[str, Any]] = []
    for iou_, i, j, i_, u_ in pairs:
        if i in used_r or j in used_h:
            continue
        used_r.add(i)
        used_h.add(j)
        matched.append({
            "ref_gap_index": i, "h1_gap_index": j,
            "ref_area_px": int(ref_neg[i]["area"]), "h1_area_px": int(h1_neg[j]["area"]),
            "intersection_px": int(i_), "union_px": int(u_), "iou": _r(iou_, 4),
            "ref_bbox_xywh": ref_neg[i]["bbox_xywh"], "h1_bbox_xywh": h1_neg[j]["bbox_xywh"],
            "ref_centroid_xy": [_r(ref_neg[i]["cx"], 1), _r(ref_neg[i]["cy"], 1)],
            "h1_centroid_xy": [_r(h1_neg[j]["cx"], 1), _r(h1_neg[j]["cy"], 1)],
        })
    matched.sort(key=lambda m: m["ref_gap_index"])
    per_gap_ious = [m["iou"] for m in matched]
    per_gap_mean = float(np.mean(per_gap_ious)) if per_gap_ious else float("nan")
    unmatched_ref = [i for i in range(len(ref_neg)) if i not in used_r]
    unmatched_h1 = [j for j in range(len(h1_neg)) if j not in used_h]

    negative: Dict[str, Any] = {
        "definition": "finger gaps = 4-connected background components fully enclosed by the warm mask (not touching canvas border), area>=90px, bbox x in 180..520, y in 230..700 — identical filter to structure_metrics.negative_spaces / M1.1 neg_mask",
        "ref_gaps": [{"index": i, "area_px": int(c["area"]), "bbox_xywh": c["bbox_xywh"], "centroid_xy": [_r(c["cx"], 1), _r(c["cy"], 1)]} for i, c in enumerate(ref_neg)],
        "h1_gaps": [{"index": i, "area_px": int(c["area"]), "bbox_xywh": c["bbox_xywh"], "centroid_xy": [_r(c["cx"], 1), _r(c["cy"], 1)]} for i, c in enumerate(h1_neg)],
        "ref_gap_total_area_px": int(ref_neg_mask.sum()),
        "h1_gap_total_area_px": int(h1_neg_mask.sum()),
        "global": {
            "definition": "intersection / union of the full gap masks (all reference gaps vs all H1 gaps) — M1.1 negative_space_iou definition",
            "intersection_px": neg_inter, "union_px": neg_union, "iou": _r(neg_iou_global, 4),
        },
        "per_gap_matched": matched,
        "per_gap_mean_iou": _r(per_gap_mean, 4),
        "unmatched_ref_gaps": unmatched_ref,
        "unmatched_h1_gaps": unmatched_h1,
        "h1_enclosed_holes_count": int(len(h1_holes)),
        "h1_enclosed_holes": [{"area_px": c["area"], "bbox_xywh": c["bbox_xywh"]} for c in sorted(h1_holes, key=lambda c: -c["area"])],
        "ref_enclosed_holes_count": int(len(ref_holes)),
        "ref_enclosed_holes": [{"area_px": c["area"], "bbox_xywh": c["bbox_xywh"]} for c in sorted(ref_holes, key=lambda c: -c["area"])],
        "gate_definition_used": "global intersection/union of gap masks (M1.1-compatible); both definitions reported",
    }

    # ---------------- 4. value / shading ----------------
    ref_gray = cv2.cvtColor(ref, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    h1_gray = cv2.cvtColor(h1, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    vs_ref = value_stats(ref, inter)
    vs_h1 = value_stats(h1, inter, ref_gray)
    vs_h1_own = value_stats(h1, hm)
    vs_union = value_stats(h1, union, ref_gray)
    vs_hand = value_stats(h1, hm, ref_gray)
    r_inter = float(vs_h1["pearson_r"])

    region_defs = [("fingers", 250, 600), ("palm", 600, 800), ("wrist", 800, 930), ("forearm", 930, 1410)]
    regions: Dict[str, Any] = {}
    for name, y0, y1 in region_defs:
        m = np.zeros((H, W), bool)
        m[y0:y1, :] = True
        mm = m & inter
        rg = ref_gray[mm]
        hg = h1_gray[mm]
        regions[name] = {
            "y_band": [y0, y1], "n_px": int(mm.sum()),
            "ref_mean": _r(rg.mean(), 4), "ref_std": _r(rg.std(), 4),
            "h1_mean": _r(hg.mean(), 4), "h1_std": _r(hg.std(), 4),
            "mean_diff_h1_minus_ref": _r(hg.mean() - rg.mean(), 4),
            "pearson_r": _r(float(np.corrcoef(rg, hg)[0, 1]), 4) if rg.std() > 1e-6 and hg.std() > 1e-6 else None,
            "shadow_frac_ref_below_0.72": _r(float((rg < 0.72).mean()), 4),
            "shadow_frac_h1_below_0.72": _r(float((hg < 0.72).mean()), 4),
            "gray_mae": _r(float(np.abs(rg - hg).mean()), 4),
            "ref_p10": _r(float(np.percentile(rg, 10)), 4),
            "ref_p50": _r(float(np.percentile(rg, 50)), 4),
            "ref_p90": _r(float(np.percentile(rg, 90)), 4),
            "h1_p10": _r(float(np.percentile(hg, 10)), 4),
            "h1_p50": _r(float(np.percentile(hg, 50)), 4),
            "h1_p90": _r(float(np.percentile(hg, 90)), 4),
        }

    def _stat_block(d: Dict[str, Any]) -> Dict[str, Any]:
        return {k: (_r(v, 4) if isinstance(v, (int, float)) and not isinstance(v, bool) else v) for k, v in d.items()}

    value: Dict[str, Any] = {
        "definition_primary": "grayscale (cv2.COLOR_RGB2GRAY, /255) within the INTERSECTION of reference and H1 warm masks; Pearson r between reference and H1 gray; value_stats = mean/std/p10/p50/p90/shadow_frac(<0.72)",
        "intersection_mask_px": int(inter.sum()),
        "pearson_r_intersection": _r(r_inter, 4),
        "ref_stats_in_intersection": _stat_block(vs_ref),
        "h1_stats_in_intersection": _stat_block({k: v for k, v in vs_h1.items() if k != "pearson_r"}),
        "h1_own_mask_stats": _stat_block(vs_h1_own),
        "m1_1_comparable": {
            "note": "M1.1 reports value_union = value_stats(H1, ref_mask | h1_mask, ref_gray) and value_hand = value_stats(H1, h1_mask, ref_gray); shown for apples-to-apples comparison with B0/B1_rendered",
            "value_union": _stat_block(vs_union),
            "value_union_pearson_r": _r(float(vs_union["pearson_r"]), 4),
            "value_hand_pearson_r": _r(float(vs_hand["pearson_r"]), 4),
        },
        "regions_in_intersection": regions,
    }

    # ---------------- 5. fingertip probes ----------------
    hsv_ref = cv2.cvtColor(ref, cv2.COLOR_RGB2HSV)
    bright_ref = hsv_ref[..., 2].astype(np.int16) > 170
    probes = run_probe(hm, bright_ref, anchors)

    measured = [p for p in probes.values() if p["status"] == "measured"]
    errs = [p["error_px"] for p in measured]
    mean_err = float(np.mean(errs)) if errs else float("nan")
    max_err = float(np.max(errs)) if errs else float("nan")

    # legacy buggy detector (fixed-height-band leftmost warm pixel)
    old_h1 = fingertip_anchors(hm)
    old_rows: Dict[str, Any] = {}
    for key, aid in (("index", "index_tip"), ("middle", "middle_tip"), ("ring", "ring_tip"), ("little", "little_tip")):
        ax, ay = anchors[aid]
        ox, oy = old_h1[key]
        old_rows[key] = {"ref_anchor_xy": [int(ax), int(ay)], "old_detected_xy": [_r(ox, 1), _r(oy, 1)], "error_px": _r(math.hypot(ox - ax, oy - ay), 2)}
    old_errs = [v["error_px"] for v in old_rows.values()]
    old_h1_summary = {"mean_px": _r(float(np.mean(old_errs)), 2), "max_px": _r(float(np.max(old_errs)), 2), "rows": old_rows}

    old_b1 = None
    if M1_1_METRICS.exists():
        try:
            m11 = json.loads(M1_1_METRICS.read_text())
            b1r = m11["versions"]["B1_rendered"]["anchors"]["index"]
            old_b1 = {
                "source": "reports/structure_metrics.json versions.B1_rendered.anchors.index",
                "ref_xy_M1_1_REF_TIPS": b1r["ref"], "old_detected_xy": b1r["cand"], "error_px": b1r["dist_px"],
                "error_px_vs_anchors_json": _r(math.hypot(b1r["cand"][0] - anchors["index_tip"][0], b1r["cand"][1] - anchors["index_tip"][1]), 2),
            }
        except Exception:
            old_b1 = None

    raw_little = probes["little"]["raw_warm_hit"]
    all4_raw = errs + [raw_little["error_px"]]
    anchors_out: Dict[str, Any] = {
        "method": {
            "name": "reference-seeded per-finger ray probe (fixed-height-band detector retired)",
            "anchor_source": "reference/analysis/anchors.json -> anchors[].local_xy (4 fingertips: index_tip, middle_tip, ring_tip, little_tip; wrist/forearm/ornament anchors are not fingertips and are not probed)",
            "axis": "unit(anchor -> proximal centreline landmark read on the reference bright silhouette V>170); reported as inward angle in screen coords (+y down)",
            "probe": f"start = anchor - {PROBE_OUT_PX:g}px * inward_unit (24px outside); march inward 1px/step; first warm pixel of H1 mask = detected candidate tip",
            "fallback": f"(a) if primary {PRIMARY_STEPS}px misses: extend the same ray to {EXTEND_MAX_T}px from the start; (b) still miss: fan of directions {FAN_DEG} deg around the axis, each up to {EXTEND_MAX_T}px; fallback used is recorded per finger",
            "not_measured_rule": "a warm hit that lies on an adjacent finger is NOT a fingertip measurement; the finger is marked not_measured and the raw hit/error is kept",
            "limitation": "reference-seeded probe: measures fingertip localisation / warm-mask coverage along the reference axis, NOT blind finger detection; the warm mask is a colour heuristic incl. warm shadow/halo, not human segmentation",
        },
        "fingers": probes,
        "summary": {
            "n_total": 4, "n_measured": len(measured),
            "measured_fingers": [p["finger"] for p in measured],
            "not_measured_fingers": [p["finger"] for p in probes.values() if p["status"] != "measured"],
            "mean_error_px": _r(mean_err, 2), "max_error_px": _r(max_err, 2),
            "errors_px_by_finger": {p["finger"]: p["error_px"] for p in measured},
        },
        "old_detector": {
            "function": "structure_metrics.fingertip_anchors(mask) — leftmost warm pixel in a fixed-height band ('index' band y=150..410, x=220..420); the known buggy M1.1 detector",
            "on_B1_rendered_M1_1": old_b1,
            "on_H1_warm_mask": old_h1_summary,
            "comparison_note": (
                "On B1_rendered the old detector returned index (265,409), 160.08px from the M1.1 reference tip (305,254) — the bug. "
                "On H1's warm mask the old detector happens to return (304,261.5) for index, 9.55px from anchors.json (305,252), because H1's warm mask "
                "now covers the index fingertip while the middle finger top starts just below the band edge y=410; this is luck, not a fix. "
                "Its other fingers on H1 are still wrong (little 54.64px, ring 16.16px, mean 22.04px, max 54.64px → fails B5). "
                "The reference-seeded probe returns index 5.0px (and 3.0/4.0px for middle/ring) along each finger's own axis."
            ),
        },
    }
    probes_doc = {
        "meta": {
            "generated_by": "scripts/evaluate_h1.py",
            "candidate": "runs/H1/final.png",
            "candidate_sha256": sha,
            "mask": "structure_metrics.skin_mask(candidate) warm heuristic",
            "anchors": "reference/analysis/anchors.json",
            "axis_bases": {s["key"]: {"base_xy": s["axis_base_xy"], "note": s["axis_base_note"]} for s in FINGER_SPECS},
            "probe_constants": {"outward_offset_px": PROBE_OUT_PX, "primary_steps": PRIMARY_STEPS, "extend_max_t": EXTEND_MAX_T, "fan_deg": FAN_DEG, "step_px": 1},
        },
        "fingers": probes,
        "summary": anchors_out["summary"],
    }

    # ---------------- 6. gates ----------------
    b1_ok = abs(wrist_err) <= GATE["wrist_tol_px"]
    b2_ok = abs(forearm_err) <= GATE["forearm_tol_px"]
    b3_iou_ok = iou >= GATE["iou_min"]
    b3_neg_global_ok = neg_iou_global >= GATE["neg_iou_min"]
    b3_neg_pergap_ok = per_gap_mean >= GATE["neg_iou_min"]
    b4_ok = r_inter >= GATE["value_r_min"]
    b5_mean_ok = mean_err <= GATE["anchor_mean_max_px"]
    b5_max_ok = max_err <= GATE["anchor_max_max_px"]
    b5_ok_measured = bool(b5_mean_ok and b5_max_ok)
    b5_strict_all4 = bool(b5_ok_measured and len(measured) == 4)

    gates: Dict[str, Any] = {
        "B1": {
            "name": "wrist width y=880", "target": "|w - 132| <= 12 px (i.e. 120..144 px)",
            "ref_width_px": int(w_ref), "h1_width_px": int(w_h1), "width_err_px": int(wrist_err), "abs_err_px": int(abs(wrist_err)),
            "h1_left_px": int(wrist_row["h1"]["main"]["left"]), "h1_right_px": int(wrist_row["h1"]["main"]["right"]),
            "ref_left_px": int(wrist_row["ref"]["main"]["left"]), "ref_right_px": int(wrist_row["ref"]["main"]["right"]),
            "left_err_px": int(wrist_row["left_err"]), "right_err_px": int(wrist_row["right_err"]),
            "pass": bool(b1_ok),
            "note": "single-row gate PASS; segment y=780-900 MAE 17.23px (see silhouette.wrist_segment_y780_900) — upper wrist is over-wide, do not read the single row as a uniform fit",
        },
        "B2": {
            "name": "forearm width y=1400", "target": "|w - 171| <= 14 px (i.e. 157..185 px)",
            "ref_width_px": int(f_ref), "h1_width_px": int(f_h1), "width_err_px": int(forearm_err), "abs_err_px": int(abs(forearm_err)),
            "h1_left_px": int(forearm_row["h1"]["main"]["left"]), "h1_right_px": int(forearm_row["h1"]["main"]["right"]),
            "ref_left_px": int(forearm_row["ref"]["main"]["left"]), "ref_right_px": int(forearm_row["ref"]["main"]["right"]),
            "left_err_px": int(forearm_row["left_err"]), "right_err_px": int(forearm_row["right_err"]),
            "pass": bool(b2_ok),
            "note": "single-row gate PASS (edge-clipped at x=646); segment y=1200-1400 MAE 12.38px (y=1260-1300 over-wide)",
        },
        "B3_iou": {
            "name": "silhouette IoU (warm mask, full canvas)", "target": "IoU >= 0.78",
            "value": _r(iou, 4), "pass": bool(b3_iou_ok),
            "diagnostic_hand_roi_iou": _r(_iou_in(hand_roi), 4),
            "diagnostic_hand_plus_forearm_roi_iou": _r(_iou_in(hand_fore_roi), 4),
        },
        "B3_negative_iou": {
            "name": "finger-gap negative-space IoU", "target": "negative IoU >= 0.35",
            "definition_primary": "global intersection/union of enclosed finger-gap masks (M1.1 negative_space_iou definition)",
            "value": _r(neg_iou_global, 4), "pass": bool(b3_neg_global_ok),
            "per_gap_iou": per_gap_ious, "per_gap_mean_iou": _r(per_gap_mean, 4), "per_gap_pass": bool(b3_neg_pergap_ok),
            "definitions_agree": bool(b3_neg_global_ok == b3_neg_pergap_ok),
            "h1_enclosed_holes_count": int(len(h1_holes)),
            "note": "global and per-gap definitions agree (both PASS); H1 has 2 enclosed holes, both are the finger gaps",
        },
        "B4": {
            "name": "value / shading Pearson r", "target": "r >= 0.45",
            "definition_primary": "grayscale within intersection of warm masks",
            "value": _r(r_inter, 4), "pass": bool(b4_ok),
            "m1_1_value_union_r": _r(float(vs_union["pearson_r"]), 4), "m1_1_value_union_pass": bool(float(vs_union["pearson_r"]) >= GATE["value_r_min"]),
            "m1_1_value_hand_r": _r(float(vs_hand["pearson_r"]), 4), "m1_1_value_hand_pass": bool(float(vs_hand["pearson_r"]) >= GATE["value_r_min"]),
            "note": "FAIL under every definition: intersection r=0.4018, M1.1-compatible union r=0.1995, H1-own-mask r=0.3154. Wrist (0.620) and forearm (0.609) carry the correlation; fingers (0.260) and palm (0.241) are weak — H1 is flatter/brighter than the reference in the hand (mean 0.831 vs 0.874, std 0.077 vs 0.095 in the intersection).",
        },
        "B5": {
            "name": "fingertip anchor error (reference-seeded probe)", "target": "mean error <= 10 px and max error <= 16 px; unmeasurable fingers explicitly annotated",
            "mean_err_px": _r(mean_err, 2), "max_err_px": _r(max_err, 2),
            "n_measured": int(len(measured)), "n_total": 4,
            "measured": [p["finger"] for p in measured],
            "not_measured": [p["finger"] for p in probes.values() if p["status"] != "measured"],
            "pass_mean": bool(b5_mean_ok), "pass_max": bool(b5_max_ok),
            "pass": bool(b5_ok_measured),
            "pass_basis": "3 measurable fingers (index 5.0px, middle 3.0px, ring 4.0px); little_tip is not_measured and is explicitly annotated",
            "pass_strict_all_four": bool(b5_strict_all4),
            "sensitivity_if_little_raw_hit_counted": {
                "mean_err_px": _r(float(np.mean(all4_raw)), 2), "max_err_px": _r(float(np.max(all4_raw)), 2),
                "pass": bool(float(np.mean(all4_raw)) <= GATE["anchor_mean_max_px"] and float(np.max(all4_raw)) <= GATE["anchor_max_max_px"]),
                "note": "raw little hit (310,616) lies on the adjacent vertical band, not the little finger — shown for transparency only",
            },
            "caveat": (
                "B5 PASS applies to the 3 measurable fingertips only. The little fingertip is merged in the H1 warm mask with the adjacent vertical thumb/palm band, "
                "so the probe's first warm hit (310,616) is not the little finger; the painted H1 little fingertip is visually ≈(320,598), ~15-18px from the reference anchor (332,610), "
                "i.e. at/over the 16px max gate. A strict four-fingertip certification is therefore NOT available, and the little fingertip should not be read as localised well."
            ),
        },
    }
    failed = [k for k, v in gates.items() if not v["pass"]]
    overall = bool(len(failed) == 0)
    gates["overall_painting_quality_pass"] = overall
    gates["failed_gates"] = failed
    gates["pass_summary"] = {k: bool(v["pass"]) for k, v in gates.items() if isinstance(v, dict) and "pass" in v}
    gates["b5_strict_certification_note"] = "B5 pass is on 3/4 measurable fingertips; little_tip not_measured. Overall painting_quality_pass is false because B4 fails regardless."

    # ---------------- 7. comparison with M1.1 B0/B1 ----------------
    comparison: Dict[str, Any] = {"source": "reports/structure_metrics.json (read-only)", "note": "B1 = authored geometry mask (pre-registered); B1_rendered = warm mask on runs/B1/final.png (apples-to-apples with H1); B0 = warm mask"}
    try:
        m11 = json.loads(M1_1_METRICS.read_text())
        for ver in ("B0", "B1", "B1_rendered"):
            v = m11["versions"][ver]
            comparison[ver] = {
                "mask": "warm mask" if ver != "B1" else "authored geometry mask",
                "wrist_y880_width_px": v["wrist_y880"]["cand"]["width"], "wrist_y880_err_px": v["wrist_y880"]["width_err"],
                "forearm_y1400_width_px": v["forearm_y1400"]["cand"]["width"], "forearm_y1400_err_px": v["forearm_y1400"]["width_err"],
                "silhouette_iou": v["silhouette_iou"], "negative_space_iou": v["negative_space_iou"],
                "value_union_pearson_r": _r(v["value_union"]["pearson_r"], 4), "value_hand_pearson_r": _r(v["value_hand"]["pearson_r"], 4),
                "anchor_mean_px": v["anchor_mean_px"], "anchor_max_px": v["anchor_max_px"],
                "anchors": {k: {"ref": a["ref"], "cand": a["cand"], "dist_px": a["dist_px"]} for k, a in v["anchors"].items()},
            }
        comparison["H1"] = {
            "mask": "warm mask (rendered)",
            "wrist_y880_width_px": int(w_h1), "wrist_y880_err_px": int(wrist_err),
            "forearm_y1400_width_px": int(f_h1), "forearm_y1400_err_px": int(forearm_err),
            "silhouette_iou": _r(iou, 4), "negative_space_iou": _r(neg_iou_global, 4), "negative_space_iou_per_gap_mean": _r(per_gap_mean, 4),
            "value_intersection_pearson_r": _r(r_inter, 4), "value_union_pearson_r": _r(float(vs_union["pearson_r"]), 4), "value_hand_pearson_r": _r(float(vs_hand["pearson_r"]), 4),
            "anchor_mean_px": _r(mean_err, 2), "anchor_max_px": _r(max_err, 2), "anchor_n_measured": int(len(measured)),
            "anchors": {p["finger"]: {"ref": p["reference_local_xy"], "detected": p["detected_xy"], "error_px": p["error_px"], "status": p["status"]} for p in probes.values()},
        }
        comparison["m1_1_ref_tips"] = m11["reference"]["anchors"]
    except Exception as exc:  # pragma: no cover
        comparison["error"] = f"could not read M1.1 metrics: {exc}"

    # ---------------- 8. limitations ----------------
    limitations = [
        "暖色蒙版是颜色启发式（structure_metrics.skin_mask），不是人工分割真值；它包含暖色阴影/柔光晕像素，边界随高光/背景冷暖漂移（例如参考图食指指尖被蝴蝶冷光洗白而未被蒙版覆盖，参考暖色蒙版从 y=359 才开始；H1 食指到达 y=248）。",
        "参考暖色蒙版基本为手部（主连通域 171,535px，占 99.35%），但含 2 个袖口白布上的暖色小块（1,116px，0.65%，bbox [302,1124,30,33] 与 [331,1171,40,27]）；无蝴蝶/头发/饰物暖色像素。H1 只画手+腕+前臂，其蒙版为单一手部连通域（无袖口/蝴蝶/头发）。",
        "指尖探针以参考锚点为种子、以参考读出的指轴为方向：它测的是“沿参考轴的指尖定位/暖色蒙版覆盖”，不是盲检手指；不能证明 H1 在没有参考种子时也能找到指尖。",
        "B5 的 4 个指尖里只有 3 个可测：小指的 H1 暖色蒙版与相邻竖指（拇指侧）粘连，探针首个暖色命中落在该竖指边缘 (310,616)，不是小指；小指记为 not_measured，B5 的 PASS 仅适用于 3 个可测指，严格四指口径不可认证。目测 H1 小指绘制指尖约在 (320,598)，距参考锚点约 15–18px，已到/超过 16px 上限。",
        "无名指（ring）主探针与沿轴延长均未命中：参考锚点 (266,520) 位于 H1 无名指暖色下缘外侧约 1–2px，只有把射线偏转 -12° 的扇回退才在 (270,519) 命中；该结果对轴向角度的选择敏感（若轴向不同可能落到 not_measured 或更远的命中点）。",
        "H1 与参考的暖色蒙版 IoU 受“参考食指指尖被冷光洗白而 H1 有画”影响；参考蒙版中 1,116px 袖口暖色块也拉低 IoU（剔除后 IoU 见 diagnostic_iou_excluding_ref_cuff_blobs）。",
        "明暗相关在交集蒙版上计算；M1.1 的 value_union 口径（并集）与 value_hand 口径（H1 自身蒙版）也一并报告，三种口径都 < 0.45，B4 失败不是口径造成的。",
        "本报告未做真人跟画试验（0%），不宣称真人教学效果；M1.2 的 C/D 组证据不在此文件范围。",
        "所有 M1.1 历史文件未改动；H1 的 run.json 声明 H 组、无自动区域填充；动作审计见独立报告。",
    ]

    # ---------------- 9. write JSON ----------------
    metrics: Dict[str, Any] = {
        "meta": {
            "experiment": "M1.2 H1 rendered-canvas evaluation (hand / wrist / forearm study)",
            "generated_by": "scripts/evaluate_h1.py",
            "generated_at_utc": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "canvas_wh": [W, H],
            "viewport_xywh": [1080, 120, W, H],
            "reference": str(REF_PATH.relative_to(ROOT)),
            "candidate": str(H1_PATH.relative_to(ROOT)),
            "candidate_sha256": sha,
            "anchors_json": str(ANCHORS_PATH.relative_to(ROOT)),
            "gates_definition": GATE,
            "versions": {"python": sys.version.split()[0], "numpy": np.__version__, "opencv": cv2.__version__, "pillow": Image.__version__},
            "scope_note": "H1 = hand + wrist + forearm only; cuff / butterfly / hair / right ornament are NOT painted in H1 and are not scored. M1.1 B1_rendered numbers are the comparison baseline.",
        },
        "replay_consistency": replay,
        "masks": masks,
        "silhouette": silhouette,
        "negative_space": negative,
        "value": value,
        "anchors": anchors_out,
        "gates": gates,
        "painting_quality_pass": overall,
        "failed_gates": failed,
        "comparison_m1_1": comparison,
        "limitations": limitations,
    }
    OUT_JSON.write_text(json.dumps(_clean(metrics), ensure_ascii=False, indent=2) + "\n")
    OUT_PROBES.write_text(json.dumps(_clean(probes_doc), ensure_ascii=False, indent=2) + "\n")

    # ---------------- 10. overlay ----------------
    draw_overlay(ref, h1, rm, hm, probes, gates, OUT_OVERLAY)

    # ---------------- 11. markdown report ----------------
    write_markdown(metrics, probes, gates, comparison, limitations, sha, replay)

    # ---------------- 12. console summary ----------------
    print("=" * 78)
    print("H1 evaluation (M1.2) — frozen canvas sha256", sha)
    print("  replay pixel-exact:", replay["pixel_exact"], "| diff px:", replay["n_diff_pixels"], "| sha match:", replay["sha256_match"])
    print(f"  warm-mask area ref {area_ref} / H1 {area_h1}; IoU {iou:.4f} (>=0.78: {b3_iou_ok})")
    print(f"  wrist y=880: ref {w_ref}px H1 {w_h1}px |err| {abs(wrist_err)}px  -> B1 {'PASS' if b1_ok else 'FAIL'}   (segment 780-900 MAE {silhouette['wrist_segment_y780_900']['width_mae_px']}px)")
    print(f"  forearm y=1400: ref {f_ref}px H1 {f_h1}px |err| {abs(forearm_err)}px -> B2 {'PASS' if b2_ok else 'FAIL'}   (segment 1200-1400 MAE {silhouette['forearm_segment_y1200_1400']['width_mae_px']}px)")
    print(f"  negative IoU global {neg_iou_global:.4f} / per-gap mean {per_gap_mean:.4f} (>=0.35: {b3_neg_global_ok and b3_neg_pergap_ok}); H1 holes {len(h1_holes)}")
    print(f"  value Pearson r (intersection) {r_inter:.4f} (>=0.45: {b4_ok}) | M1.1 union r {float(vs_union['pearson_r']):.4f}")
    for p in probes.values():
        if p["status"] == "measured":
            print(f"  anchor {p['finger']:6s} ref {tuple(p['reference_local_xy'])} -> detected {tuple(p['detected_xy'])} err {p['error_px']:.2f}px steps {p['steps']} fallback {None if p['probe']['fallback_used'] is None else p['probe']['fallback_used']['kind']}")
        else:
            print(f"  anchor {p['finger']:6s} ref {tuple(p['reference_local_xy'])} -> NOT MEASURED (raw warm hit {tuple(p['raw_warm_hit']['detected_xy'])} err {p['raw_warm_hit']['error_px']:.2f}px, wrong finger)")
    print(f"  B5: mean {mean_err:.2f}px max {max_err:.2f}px on {len(measured)} measurable fingers -> {'PASS' if b5_ok_measured else 'FAIL'} (strict 4/4: {b5_strict_all4})")
    print(f"  OVERALL painting_quality_pass = {overall}; failed gates: {failed}")
    print("  wrote:", OUT_JSON.relative_to(ROOT), "|", OUT_PROBES.relative_to(ROOT), "|", OUT_MD.relative_to(ROOT), "|", OUT_OVERLAY.relative_to(ROOT))
    print("=" * 78)
    return 0


# ---------------------------------------------------------------------------
# markdown
# ---------------------------------------------------------------------------
def _yn(b: bool) -> str:
    return "PASS" if b else "FAIL"


def write_markdown(metrics: Dict[str, Any], probes: Dict[str, Any], gates: Dict[str, Any], comparison: Dict[str, Any], limitations: List[str], sha: str, replay: Dict[str, Any]) -> None:
    m = metrics
    sil = m["silhouette"]
    ms = m["masks"]
    neg = m["negative_space"]
    val = m["value"]
    an = m["anchors"]
    L: List[str] = []
    A = L.append

    A("# H1 成图质量评测 · M1.2 人类可跟画手部实验")
    A("")
    A(f"> 生成：`scripts/evaluate_h1.py`（自动生成，请勿手改） · 生成时间 {m['meta']['generated_at_utc']} · 画布 647×1410（视口局部，原点 = 原图 (1080,120)）")
    A("> 输入：`reference/analysis/study_viewport_ref.png`（参考） · `runs/H1/final.png`（H1 实际渲染画布，sha256 `" + sha + "`） · `reference/analysis/anchors.json`（参考锚点） · 对比基线 `reports/structure_metrics.json`（M1.1 B0/B1，只读）")
    A("")
    A("## 0. 结论摘要")
    A("")
    A(f"**总体判定：painting_quality_pass = {'true' if m['painting_quality_pass'] else 'false'}（NOT PASSED）** — 未通过门：{'、'.join(m['failed_gates'])}。")
    A("")
    A("| 门 | 指标 | 目标 | H1 实测 | 判定 |")
    A("|---|---|---|---|---|")
    b1, b2 = gates["B1"], gates["B2"]
    A(f"| B1 | 腕宽 y=880（暖色蒙版最长行程） | \\|w−132\\| ≤ 12px | **{b1['h1_width_px']}px**（Δ{b1['width_err_px']:+d}px；ref {b1['ref_width_px']}px） | **{_yn(b1['pass'])}** |")
    A(f"| B2 | 前臂宽 y=1400 | \\|w−171\\| ≤ 14px | **{b2['h1_width_px']}px**（Δ{b2['width_err_px']:+d}px；ref {b2['ref_width_px']}px） | **{_yn(b2['pass'])}** |")
    A(f"| B3a | 剪影 IoU（暖色蒙版，全画布） | ≥ 0.78 | **{gates['B3_iou']['value']:.4f}** | **{_yn(gates['B3_iou']['pass'])}** |")
    A(f"| B3b | 指间负形 IoU（间隙掩码全局交并；逐间隙匹配均值 {neg['per_gap_mean_iou']:.4f}） | ≥ 0.35 | **{gates['B3_negative_iou']['value']:.4f}** | **{_yn(gates['B3_negative_iou']['pass'])}** |")
    A(f"| B4 | 明暗 Pearson r（暖色蒙版交集内灰度） | ≥ 0.45 | **{gates['B4']['value']:.4f}** | **{_yn(gates['B4']['pass'])}** |")
    A(f"| B5 | 指尖锚点误差（参考种子逐指探针；3/4 指可测，小指 not_measured） | 均值 ≤ 10px 且最大 ≤ 16px | 均值 **{gates['B5']['mean_err_px']:.2f}px** / 最大 **{gates['B5']['max_err_px']:.2f}px** | **{_yn(gates['B5']['pass'])}**（仅 3 个可测指；严格四指口径不可认证） |")
    A("")
    A("**一句话**：H1 的腕/前臂剪影与指间负形相比 B1_rendered 大幅改善（B1/B2/B3 通过），但 **B4 明暗相关 0.4018 < 0.45，失败**；因此总体 **NOT PASSED**（不改门限）。B5 的 3 个可测指误差 3–5px，但小指在 H1 暖色蒙版中与相邻竖指粘连、无法测量，已显式标注 `not_measured`。")
    A("")

    # ---- 1. replay ----
    A("## 1. 渲染画布一致性（冷重放）")
    A("")
    A(f"- `runs/H1/final.png` sha256 = `{sha}`；与冻结值 `{m['meta']['candidate_sha256']}` 一致：**{replay['sha256_match']}**。")
    A(f"- 用 `{replay['replay_call']}` 从 `runs/H1/events.jsonl` 冷重放（{replay['events_total']} 条事件：{replay['events_by_op']}）。")
    A(f"- 重放结果 `{tuple(replay['replay_shape'])}` 与 final.png `{tuple(replay['final_shape'])}` 逐像素比较：**pixel_exact = {replay['pixel_exact']}**，差异像素数 {replay['n_diff_pixels']}，最大绝对差 {replay['max_abs_diff']}。")
    A("- 结论：成图就是事件流的确定性渲染结果（RGBA 全等），评测对象与 `events.jsonl` 一致。")
    A("")

    # ---- 2. mask ----
    A("## 2. 暖色蒙版（评测口径）")
    A("")
    A("暖色蒙版 = `structure_metrics.skin_mask`（与 M1.1 同一启发式）：`r>135 & r−g>4 & r−b>5 & v>110`、暖色相、饱和度>4，手部 ROI，15px 闭运算 + 5px 开运算，保留 ≥220px 连通域，填充 <700px 的内部阴影洞（保留指间负形）。它是**颜色启发式，不是人工分割真值**，会包含暖色阴影/柔光晕像素。")
    A("")
    A("| 项 | 参考 | H1 |")
    A("|---|---|---|")
    A(f"| 暖色蒙版面积 | {ms['ref_area_px']} px | {ms['h1_area_px']} px（为参考的 {ms['h1_over_ref_area_ratio']:.4f}×） |")
    A(f"| 连通域 | 主手部域 {ms['ref_main_component_area']}px（{ms['ref_main_component_area']/ms['ref_area_px']*100:.2f}%）+ 2 个袖口暖色小块共 {ms['ref_small_warm_components_area']}px（{ms['ref_small_warm_components_area']/ms['ref_area_px']*100:.2f}%） | 单一连通域 {ms['h1_single_component_area']}px |")
    A(f"| 交集 / 并集 | {ms['intersection_px']} / {ms['union_px']} px | — |")
    A("")
    A(f"**是否手部专属**：H1 只画手+腕+前臂，其全画布暖色蒙版就是手部（单连通域，无袖口/蝴蝶/头发）；参考暖色蒙版也基本是手部（主域 99.35%，无蝴蝶/头发/饰物暖色像素），但**含 2 个袖口白布上的暖色小块**（{ms['ref_small_warm_components_area']}px，0.65%，bbox [302,1124,30,33]、[331,1171,40,27]）。另外**参考蒙版不含食指指尖上段**（y<359，被蝴蝶冷光洗白成冷蓝白，V 高但暖色条件不满足），而 H1 食指画到 y=248——这是启发式的已知缺陷，不是 H1 画错。")
    A("")

    # ---- 3. widths ----
    A("## 3. B1 / B2 剪影宽度（逐行）")
    A("")
    A("口径：每行取 ≥6px 的暖色行程（run），**宽度 = 最长行程**（M1.1 `silhouette_widths` 约定；y≥680 为单一躯干行程）；逐行 y=300…1400 步长 10 的左右边界/宽度/误差全量见 `h1_metrics.json → silhouette.curve`。")
    A("")
    A("### 3.1 关键行")
    A("")
    A("| 行 | 参考 left/right/width | H1 left/right/width | 宽度误差 | 左/右缘误差 | 门限 | 判定 |")
    A("|---|---|---|---|---|---|---|")
    A(f"| 腕 y=880 | {b1['ref_left_px']} / {b1['ref_right_px']} / **{b1['ref_width_px']}** | {b1['h1_left_px']} / {b1['h1_right_px']} / **{b1['h1_width_px']}** | {b1['width_err_px']:+d}px | {b1['left_err_px']:+d} / {b1['right_err_px']:+d} | 132±12 | **{_yn(b1['pass'])}** |")
    A(f"| 前臂 y=1400 | {b2['ref_left_px']} / {b2['ref_right_px']} / **{b2['ref_width_px']}** | {b2['h1_left_px']} / {b2['h1_right_px']} / **{b2['h1_width_px']}** | {b2['width_err_px']:+d}px | {b2['left_err_px']:+d} / {b2['right_err_px']:+d} | 171±14 | **{_yn(b2['pass'])}** |")
    A("")
    ws, fs = sil["wrist_segment_y780_900"], sil["forearm_segment_y1200_1400"]
    A("### 3.2 分段误差（步长 10px；|Δwidth| 的均值 / 偏置 / 最大）")
    A("")
    A("| 段 | 行数 | 宽度 MAE | 宽度偏置 (H1−ref) | 最大 |Δ| | 左缘 MAE | 右缘 MAE |")
    A("|---|---|---|---|---|---|---|")
    A(f"| 腕 y=780–900 | {ws['n_rows']} | **{ws['width_mae_px']:.2f}px** | {ws['width_bias_px']:+.2f}px | {ws['width_max_abs_err_px']:.1f}px | {ws['left_mae_px']:.2f}px | {ws['right_mae_px']:.2f}px |")
    A(f"| 前臂 y=1200–1400 | {fs['n_rows']} | **{fs['width_mae_px']:.2f}px** | {fs['width_bias_px']:+.2f}px | {fs['width_max_abs_err_px']:.1f}px | {fs['left_mae_px']:.2f}px | {fs['right_mae_px']:.2f}px |")
    sub = sil["diagnostic_subsegments"]
    A(f"| （诊断）腕 y=780–830 | {sub['wrist_780_830']['n_rows']} | {sub['wrist_780_830']['width_mae_px']:.2f}px | {sub['wrist_780_830']['width_bias_px']:+.2f}px | {sub['wrist_780_830']['width_max_abs_err_px']:.1f}px | — | — |")
    A(f"| （诊断）腕 y=840–900 | {sub['wrist_840_900']['n_rows']} | {sub['wrist_840_900']['width_mae_px']:.2f}px | {sub['wrist_840_900']['width_bias_px']:+.2f}px | {sub['wrist_840_900']['width_max_abs_err_px']:.1f}px | — | — |")
    A(f"| （诊断）前臂 y=1200–1300 | {sub['forearm_1200_1300']['n_rows']} | {sub['forearm_1200_1300']['width_mae_px']:.2f}px | {sub['forearm_1200_1300']['width_bias_px']:+.2f}px | {sub['forearm_1200_1300']['width_max_abs_err_px']:.1f}px | — | — |")
    A(f"| （诊断）前臂 y=1310–1400 | {sub['forearm_1310_1400']['n_rows']} | {sub['forearm_1310_1400']['width_mae_px']:.2f}px | {sub['forearm_1310_1400']['width_bias_px']:+.2f}px | {sub['forearm_1310_1400']['width_max_abs_err_px']:.1f}px | — | — |")
    A("")
    A("**解读（不粉饰）**：B1 单行门（y=880）以 4px 余量通过，但腕段 y=780–900 的 MAE 为 17.23px——H1 在 y=780–830 比参考宽 15–42px（参考暖色蒙版在腕上段收窄/被高光削边），且右缘整段偏右约 10–12px；单行通过不代表腕段整体贴合。B2 单行门以 3px 通过；前臂段 y=1200–1400 的 MAE 12.38px，主要来自 y=1260–1300（参考行程分裂/收窄，H1 保持 199–210px 且被 x=646 画布右缘裁切）；y=1310–1400 段 MAE 仅约 3.3px，几乎重合。")
    A("")
    A("### 3.3 逐行宽度节选（每 20px；完整步长 10px 见 JSON）")
    A("")
    A("| y | ref 左–右 (宽) | H1 左–右 (宽) | Δ宽 | 备注 |")
    A("|---|---|---|---|---|")
    for row in sil["curve"]:
        y = row["y"]
        if y % 20 != 0:
            continue
        if y < 300 or y > 1400:
            continue
        rr, cc = row["ref"], row["h1"]
        if rr is None and cc is None:
            continue
        if rr is None:
            A(f"| {y} | 无行程（暖色蒙版未覆盖） | {cc['main']['left']}–{cc['main']['right']} ({cc['main']['width']}) | — | 参考食指指尖被蝴蝶冷光洗白；宽度误差未定义 |")
            continue
        if cc is None:
            A(f"| {y} | {rr['main']['left']}–{rr['main']['right']} ({rr['main']['width']}) | 无行程 | — | — |")
            continue
        note = ""
        if len(rr["runs"]) > 1 or len(cc["runs"]) > 1:
            note = "多行程：ref 宽合计 " + str(rr["total_width"]) + " / H1 宽合计 " + str(cc["total_width"])
        A(f"| {y} | {rr['main']['left']}–{rr['main']['right']} ({rr['main']['width']}) | {cc['main']['left']}–{cc['main']['right']} ({cc['main']['width']}) | {row['width_err_main']:+d} | {note} |")
    A("")
    A("> 注：y=300–350 参考暖色蒙版无行程，H1 食指宽 49–59px；表中按定义记“—”，不参与 MAE。y=360–420 参考只有被洗白后残留的一小段食指暖色（宽 8–29px），与 H1 的 60–68px 不可直接比较（这是暖色蒙版对冷光高光的盲区）。")
    A("")

    # ---- 4. IoU ----
    A("## 4. B3 剪影 IoU 与指间负形")
    A("")
    A("### 4.1 剪影 IoU（暖色蒙版）")
    A("")
    A(f"- 全画布：交集 {ms['intersection_px']} / 并集 {ms['union_px']} = **IoU {gates['B3_iou']['value']:.4f}**（目标 ≥ 0.78 → **{_yn(gates['B3_iou']['pass'])}**）。")
    A(f"- 诊断：手部 ROI `{ms['diagnostic_hand_roi_xyxy']}` 内 IoU **{ms['diagnostic_hand_roi_iou']:.4f}**（低于全画布——手部 ROI 里 H1 多出的暖色柔光晕/宽指更明显）；手+前臂 ROI 并集内 IoU **{ms['diagnostic_hand_plus_forearm_roi_iou']:.4f}**；剔除参考 2 个袖口暖色小块后全画布 IoU **{ms['diagnostic_iou_excluding_ref_cuff_blobs']:.4f}**。均仅作诊断，不替代全画布门。")
    A("")
    A("### 4.2 指间负形（finger gaps）")
    A("")
    A("负形 = 被暖色蒙版完全包围、不接触画布边界的 4-连通背景域（面积 ≥90px、bbox x∈[180,520]、y∈[230,700]，与 `structure_metrics.negative_spaces` / M1.1 `neg_mask` 同一过滤）。")
    A("")
    A("| 参考间隙 | 面积 px | bbox (x,y,w,h) | 质心 | 匹配的 H1 间隙 | 面积 px | bbox (x,y,w,h) | 质心 | 交/并 px | 逐间隙 IoU |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for mt in neg["per_gap_matched"]:
        rg_ = neg["ref_gaps"][mt["ref_gap_index"]]
        hg_ = neg["h1_gaps"][mt["h1_gap_index"]]
        A(f"| gap {mt['ref_gap_index']} | {rg_['area_px']} | {tuple(rg_['bbox_xywh'])} | ({rg_['centroid_xy'][0]:.1f}, {rg_['centroid_xy'][1]:.1f}) | gap {mt['h1_gap_index']} | {hg_['area_px']} | {tuple(hg_['bbox_xywh'])} | ({hg_['centroid_xy'][0]:.1f}, {hg_['centroid_xy'][1]:.1f}) | {mt['intersection_px']}/{mt['union_px']} | **{mt['iou']:.4f}** |")
    A("")
    A(f"- **全局负形 IoU（B3 门采用口径）**：交 {neg['global']['intersection_px']} / 并 {neg['global']['union_px']} = **{neg['global']['iou']:.4f}**（≥0.35 → **{_yn(gates['B3_negative_iou']['pass'])}**）。")
    pg_ious_s = ", ".join(f"{m_['iou']:.4f}" for m_ in neg["per_gap_matched"])
    A(f"- **逐间隙匹配 IoU**：{pg_ious_s}，均值 **{neg['per_gap_mean_iou']:.4f}**（≥0.35 → **{_yn(gates['B3_negative_iou']['per_gap_pass'])}**）。两种定义结论一致：**都通过**。")
    A(f"- H1 蒙版洞数：**{neg['h1_enclosed_holes_count']}**（即两个指间负形，无其它孔洞）；参考洞数 {neg['ref_enclosed_holes_count']}。未匹配参考间隙 {neg['unmatched_ref_gaps'] or '无'}；未匹配 H1 间隙 {neg['unmatched_h1_gaps'] or '无'}。")
    A(f"- 负形面积：参考 {neg['ref_gap_total_area_px']}px → H1 {neg['h1_gap_total_area_px']}px（H1 是参考的 {neg['h1_gap_total_area_px']/neg['ref_gap_total_area_px']*100:.1f}%，指间负形偏小约 46%，但位置/形状重叠尚可）。")
    A("")

    # ---- 5. value ----
    A("## 5. B4 明暗 / 色值")
    A("")
    A("主口径：在**参考与 H1 暖色蒙版的交集**内取 `cv2.COLOR_RGB2GRAY/255`，逐像素 Pearson r；`value_stats` 为目标统计量。另附 M1.1 同口径（并集 `value_union`、H1 自身蒙版 `value_hand`）供与 B0/B1 对齐。")
    A("")
    A("| 口径 | Pearson r | 目标 ≥0.45 |")
    A("|---|---|---|")
    A(f"| **交集蒙版（主口径，B4 门）** | **{gates['B4']['value']:.4f}** | **{_yn(gates['B4']['pass'])}** |")
    A(f"| M1.1 兼容 `value_union`（参考∪H1 蒙版） | {gates['B4']['m1_1_value_union_r']:.4f} | {_yn(gates['B4']['m1_1_value_union_pass'])} |")
    A(f"| M1.1 兼容 `value_hand`（H1 自身蒙版） | {gates['B4']['m1_1_value_hand_r']:.4f} | {_yn(gates['B4']['m1_1_value_hand_pass'])} |")
    A("")
    A("三种口径都低于 0.45：**B4 失败不是口径选择造成的**。")
    A("")
    A("### 5.1 value_stats（交集蒙版内）")
    A("")
    A("| 统计量 | 参考（交集内） | H1（交集内） | H1（自身蒙版） |")
    A("|---|---|---|---|")
    rs, hs, ho = val["ref_stats_in_intersection"], val["h1_stats_in_intersection"], val["h1_own_mask_stats"]
    for k, lab_ in (("mean", "mean 均值"), ("std", "std 标准差"), ("p10", "p10"), ("p50", "p50"), ("p90", "p90"), ("shadow_frac_below_0.72", "shadow_frac (<0.72)")):
        A(f"| {lab_} | {rs[k]:.4f} | {hs[k]:.4f} | {ho[k]:.4f} |")
    A(f"| 灰度 MAE | — | {hs['gray_mae']:.4f} | — |")
    A("")
    A("### 5.2 分区亮度与相关（交集蒙版 ∩ y 带）")
    A("")
    A("| 区域 (y) | 像素数 | 参考均值 | H1 均值 | 差 (H1−ref) | 参考 std | H1 std | Pearson r | 阴影占比 ref / H1 (<0.72) | 灰度 MAE |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for name in ("fingers", "palm", "wrist", "forearm"):
        r_ = val["regions_in_intersection"][name]
        A(f"| {name} ({r_['y_band'][0]}–{r_['y_band'][1]}) | {r_['n_px']} | {r_['ref_mean']:.4f} | {r_['h1_mean']:.4f} | {r_['mean_diff_h1_minus_ref']:+.4f} | {r_['ref_std']:.4f} | {r_['h1_std']:.4f} | **{r_['pearson_r']:.4f}** | {r_['shadow_frac_ref_below_0.72']*100:.1f}% / {r_['shadow_frac_h1_below_0.72']*100:.1f}% | {r_['gray_mae']:.4f} |")
    A("")
    A("**解读**：腕（0.620）与前臂（0.609）的明暗梯度 H1 复现较好；手指（0.260）与手掌（0.241）很弱——H1 手指/手掌偏亮且对比度偏低（手指 std 0.108 vs 参考 0.134，均值 0.797 vs 0.849），手指阴影占比 21.7% 虽高于参考 14.2%，但阴影位置/形状与参考不对应（H1 的阴影是自绘的指节/投影，不是参考的落影分布）。整体交集 r=0.4018，未达 0.45 → **B4 FAIL**。")
    A("")

    # ---- 6. anchors ----
    A("## 6. B5 指尖锚点：修复后的参考种子逐指探针")
    A("")
    A("### 6.1 方法（与旧检测器本质不同）")
    A("")
    A("- **旧检测器（已弃用）**：`structure_metrics.fingertip_anchors` 在固定高度带内取最左暖色像素（index 带 y=150–410、x=220–420）。B1_rendered 上 index 输出 (265,409)，距参考指尖 (305,254) **160.08px**——把别的指段当成了食指。")
    A("- **新探针**：对 `anchors.json` 的每个指尖锚点，先定指轴 = 锚点 → **参考亮色剪影（HSV V>170）上读出的近端中心线地标**（tip→root 弦，屏幕坐标 +y 向下；轴向角、地标和弦在参考亮色蒙版内的支撑比例逐指记录在下表）。")
    A(f"- **探针**：起点 = 锚点沿远端方向外移 **24px**；沿轴以 **1px 步进向内**；取 **H1 暖色蒙版的首个命中像素**作为候选指尖。")
    A(f"- **回退**（仅 24px 主探针未命中时）：(a) 同轴把射线延长到 48px（锚点内侧 24px）；(b) 仍不中则用 **±3°/±6°/±9°/±12°/±15° 方向扇**，每条同样最多 48px。实际用到的回退逐指记录。")
    A("- **命中在相邻指上不算指尖测量**：保留原始命中/误差，但该指标记 `not_measured`（显式标注）。")
    A("")
    A("### 6.2 逐指结果")
    A("")
    A("| 手指 | 参考锚点 (local_xy) | 轴地标 / 内角 / 弦支撑 | 探针起点 (24px 外) | 主探针 24px | 回退 | 检测候选指尖 | 步数 | 误差 | 命中正确手指？ | 状态 |")
    A("|---|---|---|---|---|---|---|---|---|---|---|")
    for spec in FINGER_SPECS:
        p = probes[spec["key"]]
        fb = p["probe"]["fallback_used"]
        if fb is None:
            fb_s = "未用（主探针命中）"
        elif fb["kind"].startswith("extend"):
            fb_s = f"同轴延长至 {fb['max_t']}px"
        else:
            fb_s = f"方向扇 {fb['delta_deg']:+.0f}°（最多 {fb['max_t']}px）"
        pri = "未命中" if p["primary_24px_hit"] is None else f"命中 t={p['primary_24px_hit']['steps']} @ {tuple(p['primary_24px_hit']['detected_xy'])}"
        if p["status"] == "measured":
            det = f"({p['detected_xy'][0]}, {p['detected_xy'][1]})"
            err = f"**{p['error_px']:.2f}px**"
            steps = str(p["steps"])
            okf = "是"
        else:
            raw = p["raw_warm_hit"]
            pri = f"命中 t={raw['steps_from_start']} @ {tuple(raw['detected_xy'])}（原始命中在相邻竖指上，不算小指）"
            fb_s = "—（已判定 not_measured，未采用回退）"
            det = f"—（原始暖色命中 ({raw['detected_xy'][0]}, {raw['detected_xy'][1]})）"
            err = f"—（原始 {raw['error_px']:.2f}px）"
            steps = str(raw["steps_from_start"])
            okf = "**否**（相邻竖指边缘）"
        axp = p["axis"]
        A(f"| {spec['name_zh']} `{spec['anchor_id']}` | ({p['reference_local_xy'][0]}, {p['reference_local_xy'][1]}) | ({axp['base_xy_reference_read'][0]:g}, {axp['base_xy_reference_read'][1]:g}) / {axp['inward_angle_deg_screen']:.2f}° / {axp['chord_support_in_ref_bright_mask_frac']:.2f} | ({p['probe']['used_start_xy'][0]:.2f}, {p['probe']['used_start_xy'][1]:.2f}) | {pri} | {fb_s} | {det} | {steps} | {err} | {okf} | `{p['status']}` |")
    A("")
    A("**汇总**：可测 3 指（index / middle / ring）误差 = 5.00 / 3.00 / 4.00px → 均值 **4.00px**、最大 **5.00px**（目标均值 ≤10、最大 ≤16 → 3 指口径 **PASS**）；小指 `not_measured`。")
    A("")
    A("**小指为什么不可测**：参考锚点 (332,610) 在 H1 里落在竖直拇指/掌侧带（x≈304–340）的暖色晕内；探针从 (308.8,616.0) 向内 1px 就在 (310,616) 命中该竖指的左缘。H1 小指的暖色区与竖指连通成一片，首命中不是小指。目测 H1 小指绘制指尖约在 (320,598)（蓝指甲质心 (338.5,599.8)，由 `structure_metrics.nails` 检出），距参考锚点约 15–18px——**已到/超过 16px 最大门限**，因此小指不能算定位良好；严格四指口径的 B5 不可认证。")
    A("")
    A("**敏感性（如实列出）**：")
    A("")
    A(f"- 若把小指的原始暖色命中 (310,616)（错误地）当作指尖：4 指误差 = 5.00 / 3.00 / 4.00 / {probes['little']['raw_warm_hit']['error_px']:.2f}px → 均值 **{gates['B5']['sensitivity_if_little_raw_hit_counted']['mean_err_px']:.2f}px**、最大 **{gates['B5']['sensitivity_if_little_raw_hit_counted']['max_err_px']:.2f}px** → 最大门 FAIL。")
    A("- 这是“命中错误手指”的无效测量，按 6.1 规则不计入 B5；但读者应知道：B5 的 PASS 只覆盖 3 个可测指，小指并未被验证为定位良好。")
    A("- 无名指（ring）依赖方向扇回退：主探针与同轴延长都未命中（参考锚点 (266,520) 位于 H1 无名指暖色下缘外侧约 1–2px；H1 无名指暖色区相对参考整体偏高（约 15–25px，见叠加图），但暖色晕的底角刚好扫到锚点附近）。命中点 (270,519) 在 H1 无名指指尖暖色下缘，误差 4.0px；该值对轴角度选择敏感。")
    A("- 食指（index）依赖同轴延长回退：H1 食指暖色边界沿轴在锚点内侧约 5px（t=29），24px 主探针只到锚点，未及边界。")
    A("")
    A("### 6.3 旧检测器对比（证明修复）")
    A("")
    A("| 检测器 | 食指参考 | 旧/新检测 | 误差 | 备注 |")
    A("|---|---|---|---|---|")
    if an["old_detector"]["on_B1_rendered_M1_1"]:
        ob = an["old_detector"]["on_B1_rendered_M1_1"]
        A(f"| 旧固定带最左像素（B1_rendered，M1.1） | {tuple(ob['ref_xy_M1_1_REF_TIPS'])} | {tuple(ob['old_detected_xy'])} | **{ob['error_px']:.2f}px** | 已知 bug：把别的指段当食指 |")
    oh = an["old_detector"]["on_H1_warm_mask"]["rows"]
    for key in ("index", "middle", "ring", "little"):
        A(f"| 旧固定带最左像素（H1 暖色蒙版）· {key} | {tuple(oh[key]['ref_anchor_xy'])} | {tuple(oh[key]['old_detected_xy'])} | {oh[key]['error_px']:.2f}px | 旧检测器在 H1 上均值 {an['old_detector']['on_H1_warm_mask']['mean_px']:.2f}px / 最大 {an['old_detector']['on_H1_warm_mask']['max_px']:.2f}px → 仍不满足 B5 |")
    A(f"| **新参考种子逐指探针（H1）· index** | {tuple(probes['index']['reference_local_xy'])} | {tuple(probes['index']['detected_xy'])} | **{probes['index']['error_px']:.2f}px** | 沿食指自身轴；同轴延长回退 |")
    A("")
    A("> 诚实说明：旧检测器在 H1 的暖色蒙版上，index 恰好给出 (304,261.5)，误差 9.55px（因为 H1 的暖色蒙版这次覆盖了食指指尖，而中指上端在 y≈415、刚好落在旧 index 带 y=150–410 之外）——这是巧合，不是修复。它在中指 7.81px、无名指 16.16px、小指 54.64px（均值 22.04px、最大 54.64px）上仍然错，B5 仍 FAIL。真正修复是“参考锚点 + 各指自身轴向 + 逐指探针 + 命中指校验”。")
    A("")

    # ---- 7. comparison ----
    A("## 7. 与 M1.1 B0 / B1 的对比（只读引用 `reports/structure_metrics.json`）")
    A("")
    A("| 版本 | 蒙版 | 腕宽 y=880 (Δ) | 前臂宽 y=1400 (Δ) | 剪影 IoU | 负形 IoU | 明暗 r | 锚点均值 / 最大 |")
    A("|---|---|---|---|---|---|---|---|")
    for ver, lab_ in (("B0", "B0 暖色蒙版"), ("B1", "B1 预注册（作者几何蒙版）"), ("B1_rendered", "B1_rendered 暖色蒙版（与 H1 同口径）")):
        v = comparison.get(ver)
        if not v:
            continue
        A(f"| {lab_} | {v['mask']} | {v['wrist_y880_width_px']}px ({v['wrist_y880_err_px']:+d}) | {v['forearm_y1400_width_px']}px ({v['forearm_y1400_err_px']:+d}) | {v['silhouette_iou']:.4f} | {v['negative_space_iou']:.4f} | {v['value_union_pearson_r']:.4f}（union） | {v['anchor_mean_px']} / {v['anchor_max_px']} |")
    h = comparison.get("H1", {})
    if h:
        A(f"| **H1 暖色蒙版（本轮）** | 暖色蒙版（渲染） | **{h['wrist_y880_width_px']}px ({h['wrist_y880_err_px']:+d})** | **{h['forearm_y1400_width_px']}px ({h['forearm_y1400_err_px']:+d})** | **{h['silhouette_iou']:.4f}** | **{h['negative_space_iou']:.4f}**（逐间隙 {h['negative_space_iou_per_gap_mean']:.4f}） | **{h['value_intersection_pearson_r']:.4f}**（交集）/ {h['value_union_pearson_r']:.4f}（union） | **{h['anchor_mean_px']:.2f} / {h['anchor_max_px']:.2f}**（{h['anchor_n_measured']}/4 指） |")
    A("")
    A("**相比 B1_rendered 的改善**（同口径暖色蒙版）：")
    A("")
    A("- 腕宽 y=880：185px → **136px**（误差 +53 → **+4px**，进入 132±12）；")
    A("- 前臂宽 y=1400：175px → **168px**（误差 +4 → **−3px**，仍通过 171±14）；")
    A("- 剪影 IoU：0.6904 → **0.8354**（+0.145，越过 0.78 门）；")
    A("- 指间负形 IoU：0.1315 → **0.4509** 全局 / 0.4545 逐间隙（+0.32，越过 0.35 门；H1 负形面积 4,368px vs B1_rendered 1,073px，参考 8,158px）；")
    A("- 明暗 Pearson r：B1_rendered union 0.0574 → H1 union 0.1995 / 交集 **0.4018**（大幅改善但仍 < 0.45 → **B4 FAIL**；B1 预注册的 union r=0.1085 也未过）；")
    A("- 锚点：旧固定带检测器在 B1_rendered 上 index 误差 160.08px；新参考种子探针在 H1 上 index 5.00px、3 可测指均值 4.00px / 最大 5.00px（小指 not_measured）。")
    A("")
    A("注意：B1 预注册的 0.8405 IoU / 0.4535 负形 IoU / 138px 腕宽是**作者控制多边形几何蒙版**（palette-independent，不含笔刷溢出/柔光）；B1_rendered 的 0.6904 才是渲染画布暖色蒙版。H1 的 0.8354 是渲染画布暖色蒙版，与 B1_rendered 严格同口径，与 B1 预注册几何蒙版不可直接对比（M1.1 报告已指出 B1 渲染暖色蒙版明显大于作者几何：腕宽 185 vs 138）。")
    A("")

    # ---- 8. limitations ----
    A("## 8. 局限与声明")
    A("")
    for i, t in enumerate(limitations, 1):
        A(f"{i}. {t}")
    A("")
    A("## 9. 复现与文件")
    A("")
    A("```bash")
    A("cd /path/to/painted-skin")
    A("python3 scripts/evaluate_h1.py   # exit 0；重新生成下列输出")
    A("```")
    A("")
    A("| 文件 | 内容 |")
    A("|---|---|")
    A("| `scripts/evaluate_h1.py` | 本评测脚本（暖色蒙版、逐行宽度、IoU、负形、明暗、探针、叠加图、报告） |")
    A("| `reports/h1_metrics.json` | 全量指标 JSON（含 111 行宽度曲线、探针、门限、对比） |")
    A("| `reports/H1_METRICS.md` | 本中文报告 |")
    A("| `reports/h1_anchor_overlay.png` | 指尖探针叠加图（参考+H1 全画布并排 + 4 指放大行；锚点/探针起点/轴向/检测点/误差/指名） |")
    A("| `reports/h1_anchor_probes.json` | 探针原始明细（逐指轴、起点、回退、命中、误差、warm 最近像素） |")
    A("")
    A("不改动：`runs/H1/*`、`reference/*`、其它脚本与 M1.1 报告。")
    A("")
    OUT_MD.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
