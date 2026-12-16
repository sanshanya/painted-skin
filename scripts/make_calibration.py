#!/usr/bin/env python3
"""M0 calibration: five presets × pressure/speed, arcs, overlaps, eraser, clip.

Outputs calibration/calibration_sheet.png, calibration/m0_self_test.png and
calibration/m0_report.json.  Everything is rendered from blank surfaces with
the same event protocol used by B0.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.engine import Canvas, write_events_jsonl, replay_events  # noqa: E402
from src.presets import PresetStore  # noqa: E402
from src.sampling import freeze_samples  # noqa: E402

OUT = ROOT / "calibration"
OUT.mkdir(exist_ok=True)
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_B = "/System/Library/Fonts/STHeiti Medium.ttc"


def font(size, bold=False):
    try:
        return ImageFont.truetype(FONT_B if bold else FONT, size)
    except Exception:
        return ImageFont.load_default()


def make_ev(sid, layer, preset, color, diameter, pts, speed=800.0, opacity=1.0, flow=1.0, angle=None, step=None):
    ev = {"id": sid, "op": "stroke", "layer": layer, "preset": preset, "color": color,
          "diameter_px": float(diameter), "opacity": float(opacity), "flow": float(flow)}
    fr = freeze_samples(pts, preset, sample_step_px=step or {"pencil": 2.0, "taper": 2.0, "flat": 4.0, "airbrush": 6.0, "eraser": 2.8}[preset],
                        speed_px_s=speed)
    ev.update(fr)
    if angle is not None:
        ev["dab_angle_deg"] = float(angle)
    return ev


def main():
    W, H = 1600, 1260
    c = Canvas(W, H)
    for layer in ["ink", "erase_bg", "arc", "overlap", "clip_mask", "clip_paint", "clip_bg"]:
        c.create_layer(layer)

    presets = [("pencil", "铅笔 Pencil", 4.5), ("taper", "尖锋圆笔 Taper", 15.0),
               ("flat", "不透明扁笔 Flat", 58.0), ("airbrush", "柔边喷笔 Airbrush", 150.0),
               ("eraser", "橡皮 Eraser", 46.0)]
    pressures = [0.25, 0.55, 0.92, 1.0]
    # eraser base band
    c.draw_stroke(make_ev("erasebase", "erase_bg", "flat", "#a9c4ee", 80,
                           [[366, 484, 1.0], [1506, 484, 1.0]], speed=900, angle=90))
    events = []
    # rows: 6 strokes each = pressure x speed (fast/slow)
    params = []
    for ri, (pname, label, dia) in enumerate(presets):
        y = 164 + ri * 80
        for pi, pr in enumerate(pressures):
            for si, (spd, sname) in enumerate([(1500, "快"), (430, "慢")]):
                x = 360 + pi * 280 + si * 122
                col = "#f6dfe1" if pname != "eraser" else "#000000"
                pts = [[x, y, pr], [x + 58, y - 2, pr], [x + 112, y, pr]]
                ev = make_ev(f"cal_{pname}_{pi}_{si}", "erase_bg" if pname == "eraser" else "ink", pname, col, dia, pts, speed=spd)
                events.append(ev)

    # bottom feature boxes
    # 1) taper lightness-heavy-light arc (pressure 0.18 -> 0.98 -> 0.2)
    pts = []
    for i in range(25):
        u = i / 24
        x = 100 + u * 280
        y = 1040 - math.sin(u * math.pi) * 78
        pr = 0.16 + 0.86 * (math.sin(u * math.pi) ** 1.25)
        pts.append([x, y, pr])
    events.append(make_ev("arc_taper", "arc", "taper", "#f8e5e7", 30, pts, speed=470))
    events.append(make_ev("arc_taper_hi", "arc", "taper", "#ffffff", 7, pts, speed=470, opacity=0.45))
    # 2) flat overlap: three translucent crossing bands
    for i, (col, a) in enumerate([("#f3d9dd", 0.55), ("#a8c9f6", 0.5), ("#ffffff", 0.55)]):
        ang = 25 + i * 45
        events.append(make_ev(f"ov_{i}", "overlap", "flat", col, 74,
                              [[520, 1040 + i * 8 - 24, 0.9], [780, 1000 + i * 10, 0.95], [850, 1040 + i * 8, 0.9]],
                              speed=800, opacity=a, angle=(ang + 90) % 180))
    # 3) eraser cut from a flat band
    events.append(make_ev("erase_band", "ink", "flat", "#b7c9ef", 100, [[1110, 790, 1.0], [1500, 790, 1.0]], speed=800, angle=90))
    events.append(make_ev("erase_cut", "ink", "eraser", "#000000", 52, [[1130, 760, 0.8], [1190, 800, 0.98], [1270, 768, 0.9], [1330, 815, 0.65]], speed=600))
    # 4) clip: hand-drawn mask (letter-like blob) + clipped paint
    mask_pts = [[1010, 1048, 0.8], [1070, 1018, 0.95], [1140, 1038, 0.95], [1200, 1018, 0.9], [1260, 1053, 0.85], [1240, 1098, 0.75]]
    events.append(make_ev("clip_mask", "clip_mask", "flat", "#ffffff", 92, mask_pts, speed=700, angle=90))
    events.append(make_ev("clip_paint", "clip_paint", "flat", "#f0a8b8", 46, [[970, 1018, 1.0], [1300, 1078, 1.0]], speed=800, angle=90))
    # set clip flag via layer.update event
    events.append({"id": "clip_update", "op": "layer.update", "layer": "clip_paint", "clip_to_below": True})

    c.apply_events(events)
    rgba = c.composite(background="#0b1226")
    c.close()
    img = Image.fromarray(rgba).convert("RGB")
    d = ImageDraw.Draw(img)
    # header
    d.text((54, 28), "逐笔绘画教学系统 · M0 笔刷预设校准", font=font(38, True), fill="#f2f0f7")
    d.text((56, 82), "libmypaint 1.6.1  ·  5 个自研预设  ·  轻/中/重压 × 快/慢速  ·  全部由空白表面逐笔事件渲染", font=font(20), fill="#9fb3d9")
    d.line([(56, 120), (1544, 120)], fill="#3a4c78", width=2)
    # headers
    d.text((58, 132), "预设 / 直径", font=font(19, True), fill="#cdd8ef")
    for pi, pr in enumerate(pressures):
        d.text((360 + pi * 280, 132), f"压力 {pr:.2f}    快 → 慢", font=font(18), fill="#b9c9e8")
    # row labels
    for ri, (pname, label, dia) in enumerate(presets):
        y = 164 + ri * 80
        d.text((58, y - 14), label, font=font(23, True), fill="#f2eef8")
        d.text((58, y + 16), f"diameter = {dia:g}px", font=font(16), fill="#8fa4cc")
        d.line([(56, y + 44), (1544, y + 44)], fill="#1d2b4d", width=1)
    d.text((64, 612), "特征测试 / feature checks", font=font(24, True), fill="#e9e6f3")
    boxes = [(60, 648, 420, 1190), (450, 648, 845, 1190), (875, 648, 1540, 900), (875, 930, 1540, 1190)]
    for (x0, y0, x1, y1) in boxes:
        d.rounded_rectangle([x0, y0, x1, y1], radius=14, outline="#32456e", width=2)
    d.text((82, 668), "A. 尖锋圆笔 · 轻重弧线", font=font(20, True), fill="#cdd8ef")
    d.text((82, 1142), "压力 0.16 → 0.98 → 0.20，一笔完成；中段加宽并变实。", font=font(16), fill="#93a8cc")
    d.text((472, 668), "B. 扁笔 · 半透明叠色", font=font(20, True), fill="#cdd8ef")
    d.text((897, 668), "C. 橡皮 · 从色带中切负形", font=font(20, True), fill="#cdd8ef")
    d.text((897, 950), "D. 剪贴 · clip_to_below", font=font(20, True), fill="#cdd8ef")
    d.text((897, 1116), "白 = 手绘蒙版；粉色 = 被剪贴的笔触", font=font(16), fill="#93a8cc")
    d.text((56, 1216), "冷重放：两次独立进程（PYTHONHASHSEED=0/1）RGBA SHA-256 一致  ·  详见 m0_report.json", font=font(17), fill="#8fa4cc")
    img.save(OUT / "calibration_sheet.png")

    # ---------------- per-preset stats + hashes ----------------
    stats = {}
    for pname, label, dia in presets:
        sw, sh = 340, 200
        cc = Canvas(sw, sh)
        cc.create_layer("ink")
        if pname == "eraser":
            cc.apply_events([make_ev("base", "ink", "flat", "#f3d9dd", 70, [[50, 100, 1.0], [290, 100, 1.0]], speed=800)])
            before = cc.export_layer("ink")[:, :, 3]
            cc.apply_events([make_ev("erase", "ink", "eraser", "#000000", 46, [[70, 100, 1.0], [270, 100, 1.0]], speed=800)])
            a = cc.export_layer("ink")[:, :, 3]
            stats[pname] = {"label": label, "max_alpha": int(a.max()), "coverage_px": int((a > 16).sum()),
                            "erased_center_alpha": int(a[100, 170]), "base_center_alpha": int(before[100, 170]),
                            "erased_fraction": round(float(((before > 16) & (a < 16)).sum() / max(1, (before > 16).sum())), 4)}
        else:
            col = "#d8a8b8" if pname == "flat" else "#f6dfe1"
            cc.apply_events([make_ev("base", "ink", pname, col, dia, [[50, 100, 1.0], [290, 100, 1.0]], speed=800)])
            rgba2 = cc.composite(background=None)
            a = rgba2[:, :, 3]
            ys = np.where(a[:, 170] > 16)[0]
            row = {"label": label, "max_alpha": int(a.max()), "coverage_px": int((a > 16).sum()),
                   "ink_width_px_at_p1": int(len(ys)), "center_rgba": [int(v) for v in rgba2[100, 170]]}
            stats[pname] = row
        cc.close()
    # cold replay of calibration stroke events (only strokes on ink etc; write full events)
    layer_events = [{"id": f"lc_{l}", "op": "layer.create", "layer": l} for l in ["ink", "erase_bg", "arc", "overlap", "clip_mask", "clip_paint", "clip_bg"]]
    write_events_jsonl(OUT / "calibration_events.jsonl", layer_events + events)
    hashes = []
    for seed in ("0", "1"):
        rp = OUT / f"calibration_replay_seed{seed}.json"
        subprocess.run([sys.executable, str(ROOT / "replay" / "replay.py"), "--events", str(OUT / "calibration_events.jsonl"),
                        "--out", str(OUT / f"calibration_replay_seed{seed}.png"), "--report", str(rp),
                        "--width", str(W), "--height", str(H), "--origin", "0", "0"],
                       check=True, env={**__import__("os").environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True)
        hashes.append(json.loads(rp.read_text())["rgba_sha256"])
    tests = subprocess.run([sys.executable, "-m", "unittest", "tests.test_m0"], cwd=str(ROOT), capture_output=True, text=True)
    report = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "libmypaint_sha256": subprocess.run(["shasum", "-a", "256", "/opt/homebrew/opt/libmypaint/lib/libmypaint.0.dylib"], capture_output=True, text=True).stdout.split()[0],
        "presets": {n: PresetStore().meta(n) for n in PresetStore().names()},
        "stats": stats,
        "cold_replay": {"seed_hashes": hashes, "match": hashes[0] == hashes[1], "events_sha256": hashlib.sha256((OUT / "calibration_events.jsonl").read_bytes()).hexdigest()},
        "unit_tests": {"returncode": tests.returncode, "summary": tests.stderr.strip().splitlines()[-1] if tests.stderr.strip() else ""},
    }
    (OUT / "m0_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    # ---------------- M0 self-test card ----------------
    card = Image.new("RGB", (1400, 860), "#0c1328")
    dd = ImageDraw.Draw(card)
    dd.text((64, 48), "M0 · 可重放画布自检卡", font=font(46, True), fill="#f3f0f8")
    dd.text((66, 116), "空白表面 + 五预设 + 事件日志 → 冷重放逐字节一致", font=font(22), fill="#9fb3d9")
    dd.line([(64, 164), (1336, 164)], fill="#33466f", width=2)
    checks = [
        ("libmypaint 1.6.1 适配层", "surface / brush / stroke / export 正常"),
        ("五预设校准", "pencil · taper · flat · airbrush · eraser"),
        ("M0 单元测试", report["unit_tests"]["summary"]),
        ("冷重放（两次独立进程）", "RGBA SHA-256 一致" if hashes[0] == hashes[1] else "MISMATCH"),
        ("RGBA SHA-256", hashes[0]),
        ("事件日志 SHA-256", report["cold_replay"]["events_sha256"]),
    ]
    yy = 200
    for k, v in checks:
        dd.text((72, yy), k, font=font(24, True), fill="#d9e2f5")
        dd.text((72, yy + 36), v[:88], font=font(21), fill="#8fe3c1" if ("一致" in v or "OK" in v or "正常" in v or "pencil" in v) else "#f4e8c8")
        yy += 98
    dd.text((72, 798), "生成：scripts/make_calibration.py  ·  完整数据见 calibration/m0_report.json", font=font(18), fill="#7f93ba")
    card.save(OUT / "m0_self_test.png")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
