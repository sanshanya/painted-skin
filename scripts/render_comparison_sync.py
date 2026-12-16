#!/usr/bin/env python3
"""State-aligned comparison video: B0 | variant | |variant-B0| x22.

Synchronisation rule (replaces "same % of total duration"):
  each pause is anchored to the completion time of one named B0 stroke
  (same s-id / same painting intent).  The variant frame is taken at the
  completion time of the SAME stroke id in the variant's own event stream.
  Removed strokes (A/AB background & dust) are not used as anchors; all
  anchors below are retained in A, B and AB, so the mapping is 1:1.
  B resamples/retimes each stroke; its completion time differs from B0's.
  Residual pixel difference at an anchor is therefore resampling error, not
  temporal desynchronisation.

Outputs: comparison.mp4 (AB), comparison_A.mp4, comparison_B.mp4,
         checkpoints/comparison_{variant}_pause.png,
         reports/comparison_sync.json
"""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_lesson import FPS, BG, FastRenderer, font, fmt_time, read_events_jsonl  # noqa: E402

PW, PH = 413, 866
OUT_W, OUT_H = 1920, 1080
ROIS = {"full": (0, 0, 647, 1410), "hand": (230, 230, 647, 1410), "palm": (380, 650, 560, 900), "forearm": (390, 900, 647, 1410)}

# action anchors: (stroke id, short state label, longer teaching note)
ANCHORS = [
    ("s0168", "袖口提笔", "主垂褶亮面与褶脊提白完成：提笔收锋、亮面压住暗面右缘（第 5 章）"),
    ("s0216", "指根连接", "掌指关节与拇指侧窄影完成：四指根、掌背与拇指柱的遮挡关系就位"),
    ("s0217", "腕部转折", "前臂左侧转折暗带完成：腕收窄—前臂外扩的圆柱转折，全片主暂停点"),
    ("s0220", "腕骨 / 腕横纹", "腕横纹下的柔影与腕部短折纹完成：腕骨微鼓、掌根过渡到前臂"),
    ("s0293", "收束", "最后一道星芒落笔完成：全画面收束"),
]
# chronologically ordered storyboard (no rewind); (kind, duration_s, target anchor index, label)
STORY = [
    ("title", 1.0, None, "state-aligned comparison"),
    ("ramp", 1.8, 0, "快进 → 袖口提笔（s0168 完成）"),
    ("hold", 1.6, 0, "袖口提笔 · s0168 完成"),
    ("ramp", 1.4, 1, "快进 → 指根连接（s0216 完成）"),
    ("hold", 1.5, 1, "指根连接 · s0216 完成"),
    ("ramp", 0.9, 2, "快进 → 腕部转折（s0217 完成）"),
    ("hold", 2.3, 2, "腕部转折 · s0217 完成 · 同动作完成状态对齐"),
    ("ramp", 1.0, 3, "快进 → 腕骨 / 腕横纹（s0220 完成）"),
    ("hold", 1.4, 3, "腕骨 / 腕横纹 · s0220 完成"),
    ("ramp", 1.6, 4, "快进 → 收束（s0293 完成）"),
    ("hold", 2.0, 4, "收束 · s0293 完成 · 最终画面"),
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def end_time(events, sid: str) -> float | None:
    for e in events:
        if e.get("op") == "stroke" and e.get("id") == sid:
            return float(e["t0_ms"] + e["samples"][-1][3])
    return None


def mae_roi(a: np.ndarray, b: np.ndarray, roi) -> float:
    x0, y0, x1, y1 = roi
    return float(np.abs(a[y0:y1, x0:x1].astype(np.float32) - b[y0:y1, x0:x1].astype(np.float32)).mean() / 255.0)


def measure_states(ev_b0, ev_var, rb0=None, rvar=None):
    # legacy first, on fresh renderers (FastRenderer advances forward only)
    lr0, lrv = FastRenderer(ev_b0), FastRenderer(ev_var)
    f0 = lr0.frame(0.78 * lr0.t_end)[..., :3].astype(np.float32)
    fv = lrv.frame(0.78 * lrv.t_end)[..., :3].astype(np.float32)
    legacy = {"b0_time_ms": round(0.78 * lr0.t_end, 1), "variant_time_ms": round(0.78 * lrv.t_end, 1),
              "mae": {k: mae_roi(fv, f0, r) for k, r in ROIS.items()}}
    lr0.close(); lrv.close()
    rows = []
    rb0, rvar = FastRenderer(ev_b0), FastRenderer(ev_var)
    for sid, label, note in ANCHORS:
        t0, tv = end_time(ev_b0, sid), end_time(ev_var, sid)
        if t0 is None or tv is None:
            rows.append({"stroke": sid, "label": label, "missing": True})
            continue
        f0 = rb0.frame(t0)[..., :3].astype(np.float32)
        fv = rvar.frame(tv)[..., :3].astype(np.float32)
        rows.append({"stroke": sid, "label": label, "note": note, "b0_end_ms": round(t0, 1), "variant_end_ms": round(tv, 1),
                     "mae": {k: mae_roi(fv, f0, r) for k, r in ROIS.items()}})
    rb0.close(); rvar.close()
    return rows, legacy


def make_timeline():
    """Return list of (n_frames, kind, target, t_b0_start, t_b0_end, ...) segments."""
    segs = []
    cur_b0 = 0.0
    prev_anchor = None
    for kind, dur, target, label in STORY:
        nf = max(1, int(round(dur * FPS)))
        if kind == "title":
            segs.append({"kind": kind, "nf": nf, "label": label, "cur": cur_b0})
        elif kind == "hold":
            segs.append({"kind": kind, "nf": nf, "target": target, "label": label, "cur": cur_b0})
        elif kind == "cut":
            segs.append({"kind": kind, "nf": nf, "target": target, "label": label, "cur": cur_b0})
        elif kind == "ramp":
            segs.append({"kind": kind, "nf": nf, "target": target, "label": label, "from": cur_b0})
    return segs


def render(preview=False, variant="AB", out_name=None, save_metrics=True):
    ev_b0 = read_events_jsonl(ROOT / "runs" / "B0" / "events.jsonl")
    ev_var = read_events_jsonl(ROOT / "runs" / variant / "events.jsonl")
    rb0, rvar = FastRenderer(ev_b0), FastRenderer(ev_var)
    t_b0 = {sid: end_time(ev_b0, sid) for sid, _, _ in ANCHORS}
    t_var = {sid: end_time(ev_var, sid) for sid, _, _ in ANCHORS}
    ch_b0 = json.loads((ROOT / "runs" / "B0" / "run.json").read_text()).get("chapters", [])
    variant_label = {"AB": "AB · 组合优化", "A": "A · 删并笔（教学推荐）", "B": "B · 重采样/重定时", "B1": "B1 · 结构修订稿"}[variant]
    if out_name is None:
        out_name = {"AB": "comparison.mp4", "A": "comparison_A.mp4", "B": "comparison_B.mp4", "B1": "comparison_B1.mp4"}[variant]
    out_mp4 = (Path("/tmp") if preview else ROOT) / out_name
    pause_png = ROOT / "checkpoints" / ("comparison_pause.png" if variant == "AB" else f"comparison_{variant}_pause.png")
    pause_png.parent.mkdir(parents=True, exist_ok=True)

    # Build frame plan: (kind, target, u, label, n_in_seg, seg_idx)
    plan = []
    cur = 0.0
    for kind, dur, target, label in STORY:
        nf = max(1, int(round(dur * FPS)))
        for i in range(nf):
            u = i / max(1, nf - 1)
            plan.append((kind, target, u, label))
        if kind in ("hold", "cut") and target is not None:
            cur = t_b0[ANCHORS[target][0]]
        elif kind == "ramp":
            cur = t_b0[ANCHORS[target][0]]
    if preview:
        plan = plan[:40]
    nframes = len(plan)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
           "-pix_fmt", "yuv420p", "-g", str(FPS), "-keyint_min", str(FPS), "-sc_threshold", "0",
           "-movflags", "+faststart", "-an", str(out_mp4)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    prev_b0 = prev_var = 0.0
    pause_frame_idx = None
    last_hold_target = None
    # determine the index of the middle of the main wrist hold (target 1)
    cnt = 0
    for kind, target, u, label in plan:
        if kind == "hold" and target == 2:
            pause_frame_idx = cnt + 25
            break
        cnt += 1
    frames_meta = []
    for fi, (kind, target, u, label) in enumerate(plan):
        if kind == "title":
            fb = fv = 0.0
        elif kind == "hold":
            sid = ANCHORS[target][0]
            fb, fv = t_b0[sid], t_var[sid]
        elif kind == "cut":
            sid = ANCHORS[target][0]
            fb, fv = t_b0[sid], t_var[sid]
        else:  # ramp
            sid = ANCHORS[target][0]
            # ramp from the previously reached anchor time (or 0) to target
            tb_end, tv_end = t_b0[sid], t_var[sid]
            fb = prev_b0 + (tb_end - prev_b0) * u
            fv = prev_var + (tv_end - prev_var) * u
        if fb < prev_b0 - 1e-6 or fv < prev_var - 1e-6:
            rb0.reset(); rvar.reset()
        if kind in ("hold", "cut", "ramp"):
            prev_b0, prev_var = fb, fv
        f0 = rb0.frame(fb)[..., :3]
        fa = rvar.frame(fv)[..., :3]
        im0 = cv2.resize(f0, (PW, PH), interpolation=cv2.INTER_AREA)
        ima = cv2.resize(fa, (PW, PH), interpolation=cv2.INTER_AREA)
        diff = np.abs(fa.astype(np.int16) - f0.astype(np.int16)).astype(np.float32) * 22.0
        imd = cv2.resize(np.clip(diff, 0, 255).astype(np.uint8), (PW, PH), interpolation=cv2.INTER_AREA)
        im = Image.new("RGB", (OUT_W, OUT_H), BG)
        d = ImageDraw.Draw(im)
        d.text((40, 20), f"B0 初版  vs  {variant_label}  ·  同动作完成状态对齐（非总时长百分比）", font=font(32, True), fill="#f2f0f7")
        d.text((OUT_W - 600, 28), "逐笔重放 · 关键动作暂停 · 绝对差 ×22", font=font(20), fill="#9fb3d9")
        x0 = (OUT_W - (PW * 3 + 40)) // 2
        y0 = 94
        hand_mae = mae_roi(fa, f0, ROIS["hand"])
        for j, (arr, lab, col) in enumerate([
                (im0, "B0 · 初版 · 280 笔", "#f2f0f7"),
                (ima, f"{variant_label} · {sum(1 for e in ev_var if e.get('op') == 'stroke')} 笔", "#bfe0ff"),
                (imd, f"|{variant} − B0| 绝对差 ×22 · 手部 MAE {hand_mae:.2e}", "#ffd5a8")]):
            xx = x0 + j * (PW + 20)
            im.paste(Image.fromarray(arr), (xx, y0))
            d.rectangle([xx - 2, y0 - 2, xx + PW + 1, y0 + PH + 1], outline="#2b3d66", width=2)
            d.text((xx + 6, y0 + PH + 8), lab, font=font(20, True), fill=col)
        # chapter line
        ch = next((c for c in ch_b0 if c.get("start_ms", 0) <= fb < c.get("end_ms", 10 ** 9)), ch_b0[-1] if ch_b0 else {})
        d.text((x0, 1002), f"{ch.get('name', ch.get('title', ''))}   ·   B0 {fmt_time(fb/1000)} / {fmt_time(rb0.t_end/1000)}   ·   {variant} {fmt_time(fv/1000)} / {fmt_time(rvar.t_end/1000)}", font=font(18), fill="#b7c7e8")
        # state badge / note
        badge = label
        tw = min(1560, 24 + 22 * len(badge))
        d.rounded_rectangle([(OUT_W - tw) // 2, 48, (OUT_W + tw) // 2, 84], radius=10, fill=(11, 24, 52), outline="#ffd5a8" if kind == "hold" else "#3a4f7a", width=2)
        d.text(((OUT_W - tw) // 2 + 16, 55), badge, font=font(20, True), fill="#ffffff")
        # progress bar by B0 time
        d.rounded_rectangle([x0, 1064, OUT_W - x0, 1070], radius=3, fill="#1b2947")
        d.rounded_rectangle([x0, 1064, x0 + int((OUT_W - 2 * x0) * (fb / rb0.t_end)), 1070], radius=3, fill="#7fa9ee")
        if kind == "hold" and target is not None:
            sid, short, note = ANCHORS[target]
            d.text((x0, 1028), f"{short}  ·  {sid}  ·  {note}", font=font(16), fill="#e8eefc")
        frames_meta.append({"frame": fi, "kind": kind, "target": target, "b0_ms": round(fb, 1), "variant_ms": round(fv, 1), "hand_mae": hand_mae})
        ff.stdin.write(np.asarray(im, dtype=np.uint8).tobytes())
        if pause_frame_idx is not None and fi == pause_frame_idx:
            im.save(pause_png)
        if fi % 90 == 0:
            print(f"[{variant}] frame {fi}/{nframes} elapsed {time.time()-t0:.1f}s", flush=True)
    ff.stdin.close()
    rc = ff.wait()
    rb0.close(); rvar.close()
    # metrics
    rows, legacy = measure_states(ev_b0, ev_var) if save_metrics else ([], {})
    # close temp renderers
    info = {"variant": variant, "video": str(out_mp4.relative_to(ROOT)) if not preview else str(out_mp4),
            "frames": nframes, "fps": FPS, "duration_s": round(nframes / FPS, 3), "size": [OUT_W, OUT_H],
            "ffmpeg_exit": rc, "sha256": sha256(out_mp4) if out_mp4.exists() else None,
            "sync_rule": "pause at completion of the same B0 stroke id in both streams; B0 and variant times come from each event's t0 + last sample dt",
            "anchors": rows, "legacy_78pct_pause": legacy,
            "rois": ROIS, "pause_png": str(pause_png.relative_to(ROOT)) if pause_png.exists() else None}
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--variants", default="AB,A,B")
    args = ap.parse_args()
    allinfo = {"schema": "m1.1-action-sync-v1", "variants": {}}
    for v in [x.strip() for x in args.variants.split(",") if x.strip()]:
        info = render(preview=args.preview, variant=v)
        allinfo["variants"][v] = info
        print(v, info["ffmpeg_exit"], info["duration_s"], info["sha256"])
    if not args.preview:
        allinfo["generated_by"] = "scripts/render_comparison_sync.py"
        (ROOT / "reports" / "comparison_sync.json").write_text(json.dumps(allinfo, ensure_ascii=False, indent=2) + "\n")
        print("wrote reports/comparison_sync.json")


if __name__ == "__main__":
    main()
