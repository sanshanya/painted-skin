#!/usr/bin/env python3
"""M1 optimisation experiment: B0 baseline -> A (delete/merge), B (trajectory refit), AB.

Everything is derived deterministically from runs/B0/events.jsonl.  The script
renders each variant from blank surfaces, checks the protection gates relative
to B0, writes runs/{A,B,AB}/, metrics.csv, frontier.csv, diff images, anchor
measurements and checkpoints.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.engine import Canvas, read_events_jsonl, replay_events, write_events_jsonl  # noqa: E402
from src.sampling import (count_switches, estimate_duration_ms, freeze_samples,  # noqa: E402
                          path_length, pressure_jumps, sharp_turns)

W, H = 647, 1410
ORIGIN = (1080.0, 120.0)
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_B = "/System/Library/Fonts/STHeiti Medium.ttc"
RUNS = ROOT / "runs"
CMP = RUNS / "compare"
CMP.mkdir(parents=True, exist_ok=True)

# Protection zones in local viewport coordinates (x0, y0, x1, y1)
ROIS = {
    "roi_hand": (230, 240, 590, 910),
    "roi_forearm": (390, 900, 647, 1410),
    "roi_cuff": (0, 820, 470, 1410),
    "roi_upper_hair_butterfly": (0, 0, 647, 820),
    "roi_right_ornament": (530, 500, 647, 800),
    "roi_background": (0, 0, 100, 820),
}

# Reference-view anchor targets (local coords = original - (1080, 120))
ANCHORS = [
    ("index_tip", "食指指尖", (1385, 372), 0.92, "可见；指尖贴近画面上方蝴蝶"),
    ("middle_tip", "中指指尖", (1323, 552), 0.90, "可见；向左伸出"),
    ("ring_tip", "无名指指尖", (1346, 640), 0.90, "可见；位于中指下"),
    ("little_tip", "小指指尖", (1412, 730), 0.85, "可见；最短的一指"),
    ("wrist_left", "腕左缘", (1470, 1010), 0.80, "腕部与袖口交界，轮廓柔"),
    ("wrist_right", "腕右缘", (1615, 1010), 0.82, "腕部右缘，贴冷蓝背景"),
    ("forearm_axis", "前臂中轴", (1605, 1220), 0.86, "前臂中心"),
    ("cuff_top", "袖口上缘", (1180, 965), 0.78, "白褶最高点，受光强"),
    ("butterfly_left_tip", "蝴蝶左翼尖", (1255, 355), 0.72, "青蓝发光翼尖，边界柔"),
    ("butterfly_right_tip", "蝴蝶右翼尖", (1710, 355), 0.68, "部分出画/被强光晕染"),
    ("ornament_center", "右侧白蝶饰中心", (1695, 770), 0.75, "手背后的冷白蝶饰"),
]

# B refit parameters (chosen on the frontier; see frontier.csv)
B_EPS = 0.75          # base tolerance in px at diameter 20px
B_POWER = 0.5         # thinner strokes may be simplified more
B_PRESSURE_WEIGHT = 12.0
B_STEP_FACTOR = 1.03
B_TIME_SCALE = 0.88

A_DROP_BG = ["s0015", "s0017", "s0019", "s0021"]   # every second overpainted full-height pass
A_KEEP_BG = ["s0014", "s0016", "s0018", "s0020", "s0022"]
A_BG_DIAMETER = 400.0
A_DROP_FX = ["s0280", "s0282", "s0284", "s0285"]   # decorative dust dots


def font(size, bold=False):
    try:
        return ImageFont.truetype(FONT_B if bold else FONT, size)
    except Exception:
        return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Geometry / variant builders
# ---------------------------------------------------------------------------
def rdp_indices(points, eps, wp=B_PRESSURE_WEIGHT):
    """RDP in (x, y, pressure*wp) space; time is refit afterwards."""
    P = [(p[0], p[1], p[2] * wp) for p in points]
    n = len(P)
    if n <= 2 or eps <= 0:
        return list(range(n))
    keep = {0, n - 1}
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        A, B = P[a], P[b]
        d = [B[i] - A[i] for i in range(3)]
        den = sum(x * x for x in d) ** 0.5
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            v = [P[i][k] - A[k] for k in range(3)]
            if den < 1e-9:
                dist = sum(x * x for x in v) ** 0.5
            else:
                proj = max(0.0, min(1.0, sum(v[k] * d[k] for k in range(3)) / (den * den)))
                dist = sum((v[k] - proj * d[k]) ** 2 for k in range(3)) ** 0.5
            if dist > best:
                best, bi = dist, i
        if best > eps:
            keep.add(bi)
            stack += [(a, bi), (bi, b)]
    return sorted(keep)


def make_A(events, drop_dust=True):
    """A: 9 full-height bg passes -> 5 wider passes; drop 4 decorative dust dots."""
    out = []
    ops = []
    for e in events:
        if e.get("op") != "stroke":
            out.append(copy.deepcopy(e))
            continue
        e2 = copy.deepcopy(e)
        if e["id"] in A_DROP_BG:
            ops.append({"op": "delete", "id": e["id"], "layer": e["layer"], "reason": "full-height under-paint fully covered by neighbours"})
            continue
        if e["id"] in A_DROP_FX and drop_dust:
            ops.append({"op": "delete", "id": e["id"], "layer": e["layer"], "reason": "decorative dust dot; low teaching value"})
            continue
        if e["id"] in A_KEEP_BG:
            e2["diameter_px"] = A_BG_DIAMETER
            e2["intent"] = e.get("intent", "") + "（A：9 笔并作 5 笔，余笔加宽至 400px）"
            ops.append({"op": "merge_wide", "id": e["id"], "from": A_DROP_BG + A_KEEP_BG, "diameter_px": A_BG_DIAMETER})
        out.append(e2)
    return out, ops


def make_B(events, eps=B_EPS, power=B_POWER, wp=B_PRESSURE_WEIGHT,
           step_factor=B_STEP_FACTOR, time_scale=B_TIME_SCALE):
    """B: shape-preserving control-point simplification + pressure/time refit."""
    out = []
    changes = []
    for e in events:
        if e.get("op") != "stroke":
            out.append(copy.deepcopy(e))
            continue
        e2 = copy.deepcopy(e)
        cps = e["control_points"]
        dia = max(float(e.get("diameter_px", 20.0)), 1.0)
        eff_eps = min(30.0, eps * (20.0 / dia) ** power)
        idx = rdp_indices(cps, eff_eps, wp)
        newcps = [[cps[i][0], cps[i][1], cps[i][2], cps[i][3] * time_scale] for i in idx]
        fr = freeze_samples(newcps, e["preset"], sample_step_px=max(1.0, e["sample_step_px"] * step_factor))
        e2.update(fr)
        e2["fit_rule"] = ("RDP(x,y,pressure*12) adaptive eps=0.75*(20/d)^0.5 + "
                          "arc-length resample step×1.03 + control-point time×0.88; " + e.get("fit_rule", ""))
        if len(newcps) != len(cps):
            changes.append({"id": e["id"], "before_cp": len(cps), "after_cp": len(newcps), "eff_eps_px": round(eff_eps, 3)})
        out.append(e2)
    return out, changes


def retime(events, gap_ms=120.0):
    """Sequential timeline for variants: t0 = cursor, cursor += duration + gap."""
    out = []
    cursor = 0.0
    for e in events:
        e2 = copy.deepcopy(e)
        if e2.get("op") == "stroke":
            e2["t0_ms"] = round(cursor, 3)
            cursor += float(e2["samples"][-1][3]) + gap_ms
        out.append(e2)
    return out, cursor


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def crop_rois(rgb):
    return {k: rgb[y0:y1, x0:x1] for k, (x0, y0, x1, y1) in ROIS.items()}


def load_rgba(p):
    return np.asarray(Image.open(p).convert("RGBA")).astype(np.uint8)


def detect_anchors(rgba):
    """Image-based localisation of anchors on a rendered frame (no reference pixels read)."""
    R, G, B, A = [rgba[..., i].astype(int) for i in range(4)]
    skin = (R > 165) & (R > G + 6) & (R > B + 2) & (G > 120) & (A > 200)
    out = {}

    def minx(roi, name):
        x0, y0, x1, y1 = roi
        ys, xs = np.where(skin[y0:y1, x0:x1])
        if len(xs):
            xm = xs.min()
            sel = xs <= xm + 2
            out[name] = (float(x0 + xs[sel].mean()), float(y0 + ys[sel].mean()))

    def maxx(roi, name):
        x0, y0, x1, y1 = roi
        ys, xs = np.where(skin[y0:y1, x0:x1])
        if len(xs):
            xm = xs.max()
            sel = xs >= xm - 2
            out[name] = (float(x0 + xs[sel].mean()), float(y0 + ys[sel].mean()))

    minx((280, 230, 380, 340), "index_tip")
    minx((220, 390, 310, 480), "middle_tip")
    minx((240, 480, 335, 570), "ring_tip")
    minx((300, 580, 395, 670), "little_tip")
    band = skin[880:896, :]
    ys, xs = np.where(band)
    lx, rx = xs[(xs > 330) & (xs < 480)], xs[(xs > 470) & (xs < 600)]
    if len(lx):
        out["wrist_left"] = (float(lx.min()), 885.0)
    if len(rx):
        out["wrist_right"] = (float(rx.max()), 885.0)
    ys, xs = np.where(skin[1090:1110, :])
    xs = xs[(xs > 390) & (xs < 647)]
    if len(xs):
        out["forearm_axis"] = (float(xs.mean()), 1100.0)
    bright = (R > 215) & (G > 210) & (B > 215) & (A > 200)
    ys, xs = np.where(bright[800:900, 60:170])
    if len(xs):
        ym = ys.min()
        sel = ys <= ym + 2
        out["cuff_top"] = (float(60 + xs[sel].mean()), float(800 + ys[sel].mean()))
    cyan = (G > 150) & (B > 160) & (G > R + 25) & (A > 150)
    ys, xs = np.where(cyan[80:330, 150:647])
    if len(xs):
        xm = xs.min()
        sel = xs <= xm + 2
        out["butterfly_left_tip"] = (float(150 + xs[sel].mean()), float(80 + ys[sel].mean()))
        xm = xs.max()
        sel = xs >= xm - 2
        out["butterfly_right_tip"] = (float(150 + xs[sel].mean()), float(80 + ys[sel].mean()))
    ys, xs = np.where(bright[500:800, 540:647])
    if len(xs):
        out["ornament_center"] = (float(540 + xs.mean()), float(500 + ys.mean()))
    return out


def cost_metrics(events):
    strokes = [e for e in events if e.get("op") == "stroke"]
    K = sum(len(e["control_points"]) for e in strokes)
    L = sum(path_length(e["samples"]) for e in strokes)
    D = 0.0
    for a, b in zip(strokes, strokes[1:]):
        ae, bs = a["samples"][-1], b["samples"][0]
        D += math.hypot(bs[0] - ae[0], bs[1] - ae[1])
    T = estimate_duration_ms(strokes)
    st = sum(sharp_turns(e["samples"]) for e in strokes)
    pj = max((pressure_jumps(e["samples"])["max_delta"] for e in strokes), default=0.0)
    # extra action-difficulty proxies (review F13): turn angle, pressure rate, dt, speed
    max_turn = 0.0
    pr_rates, dts, speeds = [], [], []
    for e in strokes:
        ss = e["samples"]
        for i in range(1, len(ss)):
            dt = float(ss[i][3] - ss[i - 1][3])
            if dt > 0:
                dts.append(dt)
                dist = math.hypot(ss[i][0] - ss[i - 1][0], ss[i][1] - ss[i - 1][1])
                speeds.append(dist / dt * 1000.0)
                pr_rates.append(abs(ss[i][2] - ss[i - 1][2]) / dt * 100.0)
        for i in range(1, len(ss) - 1):
            v1 = (ss[i][0] - ss[i - 1][0], ss[i][1] - ss[i - 1][1])
            v2 = (ss[i + 1][0] - ss[i][0], ss[i + 1][1] - ss[i][1])
            n1, n2 = math.hypot(*v1), math.hypot(*v2)
            if n1 > 1e-9 and n2 > 1e-9:
                a = math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))))
                max_turn = max(max_turn, a)
    return {"N": len(strokes), "A_aux": len(events) - len(strokes), "K": K,
            "L_px": round(L, 1), "D_px": round(D, 1), "S_switches": count_switches(strokes),
            "T_ms": round(T, 1), "T_min": round(T / 60000.0, 3), "sharp_turns": st,
            "pressure_max_delta": round(pj, 4),
            "max_turn_deg": round(max_turn, 2),
            "pressure_rate_max_per_100ms": round(max(pr_rates), 3) if pr_rates else 0.0,
            "pressure_rate_p95_per_100ms": round(float(np.percentile(pr_rates, 95)), 3) if pr_rates else 0.0,
            "min_dt_ms": round(min(dts), 1) if dts else 0.0,
            "mean_speed_px_s": round(float(np.mean(speeds)), 1) if speeds else 0.0,
            "p95_speed_px_s": round(float(np.percentile(speeds, 95)), 1) if speeds else 0.0}


def quality_metrics(base_rgba, img_rgba, base_anchor, img_anchor, ref_gray, img_gray_thumb):
    br = base_rgba[..., :3].astype(np.float32) / 255.0
    ir = img_rgba[..., :3].astype(np.float32) / 255.0
    out = {"rgb_mae": round(float(np.abs(ir - br).mean()), 6)}
    b_rois, i_rois = crop_rois(br), crop_rois(ir)
    for k in ROIS:
        out[k + "_mae"] = round(float(np.abs(i_rois[k] - b_rois[k]).mean()), 6)
    g0 = np.asarray(Image.fromarray(base_rgba).convert("L").resize((256, 558), Image.LANCZOS), dtype=np.float32) / 255.0
    g1 = np.asarray(Image.fromarray(img_rgba).convert("L").resize((256, 558), Image.LANCZOS), dtype=np.float32) / 255.0
    out["thumb_gray_mae"] = round(float(np.abs(g1 - g0).mean()), 6)
    # diagnostic only: absolute similarity to reference crop
    out["ref_thumb_gray_mae"] = round(float(np.abs(g1 - ref_gray).mean()), 6)
    deltas = {}
    for aid, _, _, _, _ in ANCHORS:
        if aid in base_anchor and aid in img_anchor:
            deltas[aid] = round(math.hypot(img_anchor[aid][0] - base_anchor[aid][0],
                                           img_anchor[aid][1] - base_anchor[aid][1]), 3)
    out["anchor_delta_max_px"] = round(max(deltas.values()), 3) if deltas else None
    out["anchor_delta_mean_px"] = round(float(np.mean(list(deltas.values()))), 3) if deltas else None
    out["_anchor_deltas"] = deltas
    return out


# ---------------------------------------------------------------------------
def main():
    ev0 = read_events_jsonl(RUNS / "B0" / "events.jsonl")
    base_rgba = load_rgba(RUNS / "B0" / "final.png")
    ref = Image.open(ROOT / "reference" / "source.jpg").convert("RGB").crop((1080, 120, 1727, 1530)).resize((W, H), Image.LANCZOS)
    ref_rgb = np.asarray(ref).astype(np.float32) / 255.0
    ref_gray = np.asarray(ref.convert("L").resize((256, 558), Image.LANCZOS), dtype=np.float32) / 255.0
    base_anchor = detect_anchors(base_rgba)

    variants = {}
    a_events, a_ops = make_A(ev0)
    a_events, _ = retime(a_events)
    variants["A"] = {"events": a_events, "ops": a_ops, "parent": "B0",
                     "desc": "删并笔：9 条满铺并作 5 条加宽笔；删 4 个装饰光尘点（N−8, K−16, L−9.8%）"}
    b_events, b_changes = make_B(ev0)
    b_events, _ = retime(b_events)
    variants["B"] = {"events": b_events, "ops": b_changes, "parent": "B0",
                     "desc": "轨迹重拟合：RDP(x,y,p) 保形简化 + 重采样 step×1.03 + 控制点时间×0.88（K−2.0%, T−7.0%）"}
    ab_events, ab_changes = make_B(a_events)
    ab_events, _ = retime(ab_events)
    variants["AB"] = {"events": ab_events, "ops": a_ops + ab_changes, "parent": "A",
                      "desc": "组合：A 的删并结果再走 B 重拟合（N−8, K−3.4%, T−9.6%）"}

    metrics = {}
    base_cost = cost_metrics(ev0)
    metrics["B0"] = {**base_cost, "rgb_mae": 0.0, "thumb_gray_mae": 0.0,
                     "anchor_delta_max_px": 0.0, "anchor_delta_mean_px": 0.0}
    for k in ROIS:
        metrics["B0"][k + "_mae"] = 0.0
    metrics["B0"]["ref_thumb_gray_mae"] = round(float(np.abs(
        np.asarray(Image.fromarray(base_rgba).convert("L").resize((256, 558), Image.LANCZOS), dtype=np.float32) / 255.0 - ref_gray).mean()), 6)

    for name, v in variants.items():
        outdir = RUNS / name
        outdir.mkdir(exist_ok=True)
        write_events_jsonl(outdir / "events.jsonl", v["events"])
        # cold replay from the written file
        ev_read = read_events_jsonl(outdir / "events.jsonl")
        rgba = replay_events(W, H, ORIGIN, ev_read)
        Image.fromarray(rgba).save(outdir / "final.png")
        # round-trip verification
        rt = load_rgba(outdir / "final.png")
        assert np.array_equal(rt, rgba), name
        anchor = detect_anchors(rgba)
        q = quality_metrics(base_rgba, rgba, base_anchor, anchor, ref_gray, None)
        metrics[name] = {**cost_metrics(ev_read), **q}
        run_meta = {
            "version": name, "parent_version": v["parent"], "candidate_id": name,
            "stage": "M1 局部教学实验 · 优化对照", "preset_group": "hand_painted",
            "canvas": {"width": W, "height": H}, "viewport_xywh": [1080, 120, W, H],
            "seed": 20261216, "stroke_count": metrics[name]["N"], "aux_count": metrics[name]["A_aux"],
            "description": v["desc"], "operations": v["ops"],
            "events_sha256": hashlib.sha256((outdir / "events.jsonl").read_bytes()).hexdigest(),
            "final_png_sha256": hashlib.sha256((outdir / "final.png").read_bytes()).hexdigest(),
            "timeline_end_ms": round(max(e.get("t0_ms", 0) + (e["samples"][-1][3] if e.get("samples") else 0) for e in ev_read), 1),
            "anchors_detected": {k: [round(x, 2), round(y, 2)] for k, (x, y) in anchor.items()},
            "anchor_deltas_px": q["_anchor_deltas"],
            "notes": "Derived deterministically from B0; no reference pixels are read by the engine. Timing is an estimate, not measured human time.",
        }
        (outdir / "run.json").write_text(json.dumps(run_meta, ensure_ascii=False, indent=2) + "\n")

    # ---- write anchor analysis ----
    anchor_doc = {
        "generated_by": "scripts/make_variants.py (image-anchor detection) + manual reading of reference/source.jpg",
        "source_image": {"path": "reference/source.jpg", "original_px": [1727, 2428], "sha256_original": "b7a2c6a98cbfbd9a3e95fac1e6b69a3f9e1f5e5a6389c28bc6a38bb8e447bb39",
                         "note": "实际附件 124539880_p0.jpg；提案默认 149628477_p0.jpg 为摩天轮场景，不采用，详见 REBUILD_NOTES.md"},
        "viewport_xywh": [1080, 120, 647, 1410],
        "coordinate_rule": "local_xy = original_xy - (1080, 120); origin at top-left of viewport",
        "anchors": [],
        "protection_zones_xyxy": {k: list(v) for k, v in ROIS.items()},
        "anchor_error_gate_px": 1.55,
        "anchor_detection_note": "Image-based detection: skin mask extrema for fingertips/wrist/forearm; bright cool-white extrema for cuff top; cyan extrema for butterfly wing tips; bright centroid for right ornament. Absolute errors vs reference are diagnostic only (stylised study); the gate is the increment vs B0.",
    }
    for aid, label, ref_xy, conf, occl in ANCHORS:
        local = (ref_xy[0] - 1080, ref_xy[1] - 120)
        det = base_anchor.get(aid)
        anchor_doc["anchors"].append({
            "id": aid, "label_zh": label, "original_xy": list(ref_xy), "local_xy": list(local),
            "confidence": conf, "occlusion_note": occl,
            "B0_detected_local_xy": None if det is None else [round(det[0], 2), round(det[1], 2)],
            "B0_abs_error_px": None if det is None else round(math.hypot(det[0] - local[0], det[1] - local[1]), 2),
            "variant_delta_vs_B0_px": {k: metrics[k].get("_anchor_deltas", {}).get(aid) for k in ("A", "B", "AB")},
        })
    (ROOT / "reference" / "analysis").mkdir(parents=True, exist_ok=True)
    (ROOT / "reference" / "analysis" / "anchors.json").write_text(json.dumps(anchor_doc, ensure_ascii=False, indent=2) + "\n")

    # ---- metrics.csv ----
    cols = ["version", "N", "A_aux", "K", "L_px", "D_px", "S_switches", "T_ms", "T_min", "sharp_turns", "pressure_max_delta",
            "max_turn_deg", "pressure_rate_max_per_100ms", "pressure_rate_p95_per_100ms", "min_dt_ms", "mean_speed_px_s", "p95_speed_px_s",
            "rgb_mae", "thumb_gray_mae", *[k + "_mae" for k in ROIS], "anchor_delta_max_px", "anchor_delta_mean_px", "ref_thumb_gray_mae"]
    with open(ROOT / "metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for name in ("B0", "A", "B", "AB"):
            row = {c: metrics[name].get(c, "") for c in cols}
            row["version"] = name
            w.writerow(row)

    # ---- frontier.csv: tested candidates (chosen + rejected) ----
    frontier = []

    def add_frontier(cid, family, params, evx):
        img = replay_events(W, H, ORIGIN, evx)
        q = quality_metrics(base_rgba, img, base_anchor, detect_anchors(img), ref_gray, None)
        c = cost_metrics(evx)
        max_roi = max(q[k + "_mae"] for k in ROIS)
        gate = (q["rgb_mae"] <= 0.002 and q["thumb_gray_mae"] <= 0.002 and max_roi <= 0.002
                and q["anchor_delta_max_px"] is not None and q["anchor_delta_max_px"] <= 1.55)
        frontier.append({"candidate": cid, "family": family, "params": params, "N": c["N"], "K": c["K"],
                         "L_px": c["L_px"], "T_ms": c["T_ms"], "rgb_mae": round(q["rgb_mae"], 6),
                         "thumb_gray_mae": round(q["thumb_gray_mae"], 6), "max_roi_mae": round(max_roi, 6),
                         "anchor_delta_max_px": q["anchor_delta_max_px"], "gate_pass": gate,
                         "reason": "PASS: all protection gates" if gate else "REJECT: protection gate exceeded"})
    add_frontier("B0", "baseline", "B0", ev0)
    add_frontier("A_bg_only", "A", "drop 4 bg passes, widen 5→400px", retime(make_A(ev0, drop_dust=False)[0])[0])
    add_frontier("A_dust_only", "A", "drop 4 decorative dust dots only", retime([e for e in ev0 if e.get("id") not in ("s0280", "s0282", "s0284", "s0285")])[0])
    add_frontier("A", "A", "delete bg passes + dust dots", a_events)
    for eps, sf in [(0.5, 1.0), (0.6, 1.0), (0.75, 1.03), (0.8, 1.0), (1.2, 1.0), (1.5, 1.0)]:
        evb = make_B(ev0, eps=eps, step_factor=sf, time_scale=1.0)[0]
        add_frontier(f"B_eps{eps}_sf{sf}", "B", f"eps={eps}, power=0.5, wp=12, step×{sf}", retime(evb)[0])
    add_frontier("B", "B", "chosen eps=0.75, power=0.5, wp=12, step×1.03, time×0.88", b_events)
    add_frontier("AB", "AB", "A then B (chosen params)", ab_events)
    fcols = ["candidate", "family", "params", "N", "K", "L_px", "T_ms", "rgb_mae", "thumb_gray_mae", "max_roi_mae", "anchor_delta_max_px", "gate_pass", "reason"]
    with open(ROOT / "frontier.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fcols)
        w.writeheader()
        for row in frontier:
            w.writerow(row)

    # ---- compare images ----
    # amplified diff maps
    for name in ("A", "B", "AB"):
        img = load_rgba(RUNS / name / "final.png")
        diff = np.abs(img[..., :3].astype(np.int16) - base_rgba[..., :3].astype(np.int16)).astype(np.float32)
        amp = np.clip(diff * 12.0, 0, 255).astype(np.uint8)
        im = Image.fromarray(amp).convert("RGB")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 278, 34], fill="#0b1226")
        d.text((10, 6), f"{name} − B0 | abs diff ×12", font=font(18, True), fill="#f2f0f7")
        im.save(CMP / f"diff_{name}.png")
        # overlay: B0 in red, variant in cyan (edges/differences)
        Image.fromarray(amp).save(CMP / f"diff_{name}_raw.png")

    # side by side B0 vs AB
    def labeled(images, labels, title, path, scale=1.0, bg="#0b1328"):
        ims = [Image.open(p).convert("RGB").resize((int(W * scale), int(H * scale)), Image.LANCZOS) for p in images]
        gap = 20
        tw = sum(i.width for i in ims) + gap * (len(ims) + 1)
        th = ims[0].height + 86
        canvas = Image.new("RGB", (tw, th), bg)
        d = ImageDraw.Draw(canvas)
        d.text((gap + 4, 18), title, font=font(26, True), fill="#f2f0f7")
        x = gap
        for im, lab in zip(ims, labels):
            canvas.paste(im, (x, 70))
            d.text((x + 6, 70 + im.height + 6), lab, font=font(18), fill="#b7c7e8")
            x += im.width + gap
        canvas.save(path)
        return canvas

    labeled([ROOT / "reference" / "analysis" / "study_viewport_ref.png", RUNS / "B0" / "final.png", RUNS / "AB" / "final.png"],
            ["参考图视口（原作裁切）", "B0 · 初版（280 笔）", "AB · 组合优化（272 笔）"],
            "参考图 · B0 初版 · AB 组合优化", CMP / "side_by_side_ref_B0_AB.png", scale=0.72)
    labeled([RUNS / "B0" / "final.png", RUNS / "A" / "final.png", RUNS / "B" / "final.png", RUNS / "AB" / "final.png"],
            ["B0", "A 删并笔", "B 轨迹重拟合", "AB 组合"],
            "B0 / A / B / AB 并排对照", CMP / "side_by_side_B0_A_B_AB.png", scale=0.5)

    # ---- keyframes at 10/30/60/90% for B0 ----
    ck = ROOT / "checkpoints"
    ck.mkdir(exist_ok=True)
    t_end = max(e.get("t0_ms", 0) + (e["samples"][-1][3] if e.get("samples") else 0) for e in ev0)
    def render_at(events, t_ms):
        c = Canvas(W, H, origin=ORIGIN)
        try:
            for e in events:
                if e.get("op") == "stroke":
                    t0 = float(e.get("t0_ms", 0))
                    if t0 > t_ms:
                        break
                    cutoff = t_ms - t0
                    samples = [s for s in e["samples"] if s[3] <= cutoff]
                    if samples:
                        e2 = dict(e)
                        e2["samples"] = samples
                        c.draw_stroke(e2)
                else:
                    c.apply_event(e)
            return c.composite()
        finally:
            c.close()
    for frac in (0.10, 0.30, 0.60, 0.90):
        t = t_end * frac
        rgba = render_at(ev0, t)
        im = Image.fromarray(rgba).convert("RGB")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 300, 30], fill="#0b1226")
        d.text((8, 5), f"B0 · {int(frac*100)}% · t={t/1000:.1f}s", font=font(16, True), fill="#f2f0f7")
        im.save(ck / f"B0_key_{int(frac*100):02d}.png")
    Image.open(RUNS / "B0" / "final.png").convert("RGB").save(ck / "B0_final.png")
    (ck / "B0_events.sha256").write_text(hashlib.sha256((RUNS / "B0" / "events.jsonl").read_bytes()).hexdigest() + "  runs/B0/events.jsonl\n")

    # ---- console summary ----
    print("== metrics ==")
    for name in ("B0", "A", "B", "AB"):
        m = metrics[name]
        print(f"{name:3s} N={m['N']} K={m['K']} L={m['L_px']:.0f} T={m['T_ms']:.0f}ms rgb_mae={m['rgb_mae']:.6f} thumb={m['thumb_gray_mae']:.6f} maxroi={max(m[k+'_mae'] for k in ROIS):.6f} anchorΔmax={m['anchor_delta_max_px']}")
    print("== frontier ==")
    for row in frontier:
        print(row["candidate"], "N", row["N"], "K", row["K"], "L", row["L_px"], "T", row["T_ms"], "rgb", row["rgb_mae"], "roi", row["max_roi_mae"], "anchor", row["anchor_delta_max_px"], row["gate_pass"])
    print("wrote runs/A, runs/B, runs/AB, metrics.csv, frontier.csv, runs/compare/, checkpoints/, reference/analysis/anchors.json")


if __name__ == "__main__":
    main()
