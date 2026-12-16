#!/usr/bin/env python3
"""Streaming lesson video renderer.

Renders runs/B0/events.jsonl incrementally: layer surfaces start blank and every
sample is fed into libmypaint at its event time.  The canvas is composited from
the live layer surfaces each frame (never from a finished image), then scaled
and composed with an independent HUD overlay.  Also renders the side-by-side
B0 / AB comparison video with a pause at the wrist turn.

Usage:
  python3 scripts/render_lesson.py --mode lesson            # full lesson.mp4
  python3 scripts/render_lesson.py --mode comparison        # comparison.mp4
  python3 scripts/render_lesson.py --mode lesson --preview  # 12 frames -> /tmp
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
import textwrap
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.engine import Canvas, read_events_jsonl  # noqa: E402

FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_B = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_MONO = "/System/Library/Fonts/SFNSMono.ttf"

VW, VH = 1080, 1920
CANVAS_Y = 70
CANVAS_H = 1800
CANVAS_W = 826
CANVAS_X = (VW - CANVAS_W) // 2
FPS = 30
BG = "#080d1c"


def font(size, bold=False, mono=False):
    path = FONT_MONO if mono else (FONT_B if bold else FONT)
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        try:
            return ImageFont.truetype(FONT_B if bold else FONT, size)
        except Exception:
            return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Incremental Canvas renderer with fast compositing
# ---------------------------------------------------------------------------
class FastRenderer:
    def __init__(self, events, width=647, height=1410, origin=(1080.0, 120.0)):
        self.events = events
        self.W, self.H = width, height
        self.origin = origin
        self.strokes = [e for e in events if e.get("op", "stroke") == "stroke"]
        self.layers_ev = [e for e in events if e.get("op") == "layer.create"]
        self.t_end = max(float(e.get("t0_ms", 0)) + float(e["samples"][-1][3]) for e in self.strokes)
        self.reset()

    def reset(self):
        self.c = Canvas(self.W, self.H, origin=self.origin)
        for e in self.layers_ev:
            self.c.apply_event(e)
        self.order = [l.id for l in self.c.layers]
        self.idx = 0
        self.active = {}          # stroke id -> [event, next_sample_idx]
        self.cur_layer = None
        self.below = None
        self.above = None
        self.last_sample = None   # (x, y, pressure, t, speed, stroke)
        self.last_t = -1e9
        self.started = 0
        self.finished = 0

    def _premult(self, rgba):
        a = rgba[..., 3:4].astype(np.float32) / 255.0
        return rgba[..., :3].astype(np.float32) / 255.0 * a, a[..., 0]

    @staticmethod
    def _over(dp, da, sp, sa):
        return sp + dp * (1.0 - sa[..., None]), sa + da * (1.0 - sa)

    def _rebuild_static(self):
        """Pre-composite all layers below / above the current active layer."""
        ci = self.order.index(self.cur_layer)
        bp = np.zeros((self.H, self.W, 3), dtype=np.float32)
        ba = np.zeros((self.H, self.W), dtype=np.float32)
        ap = np.zeros((self.H, self.W, 3), dtype=np.float32)
        aa = np.zeros((self.H, self.W), dtype=np.float32)
        for i, lid in enumerate(self.order):
            if i == ci:
                continue
            rgba = self.c.export_layer(lid)
            p, a = self._premult(rgba)
            if i < ci:
                bp, ba = self._over(bp, ba, p, a)
            else:
                ap, aa = self._over(ap, aa, p, a)
        self.below = (bp, ba)
        self.above = (ap, aa)

    def advance(self, t_ms):
        # start strokes whose t0 <= t
        while self.idx < len(self.strokes) and float(self.strokes[self.idx].get("t0_ms", 0)) <= t_ms:
            ev = self.strokes[self.idx]
            self.idx += 1
            self.started = self.idx
            self.c.stroke_begin(ev)
            self.active[ev["id"]] = [ev, 0]
            if self.cur_layer != ev["layer"]:
                self.cur_layer = ev["layer"]
                self.below = None
            self.last_sample = (ev["samples"][0][0], ev["samples"][0][1], ev["samples"][0][2], t_ms, 0.0, ev)
        # feed samples for active strokes
        for sid, st in list(self.active.items()):
            ev, si = st
            ss = ev["samples"]
            t0 = float(ev.get("t0_ms", 0))
            while si < len(ss) and t0 + float(ss[si][3]) <= t_ms + 1e-6:
                prev = ss[si - 1][3] if si > 0 else None
                self.c.stroke_sample(ev, ss[si], prev)
                sp = 0.0
                if si > 0:
                    dt = max(ss[si][3] - ss[si - 1][3], 1.0) / 1000.0
                    sp = math.hypot(ss[si][0] - ss[si - 1][0], ss[si][1] - ss[si - 1][1]) / dt
                self.last_sample = (ss[si][0], ss[si][1], ss[si][2], t_ms, sp, ev)
                self.last_t = t_ms
                si += 1
            st[1] = si
            if si >= len(ss) and t_ms >= t0 + float(ss[-1][3]) - 1e-6:
                self.c.stroke_end(ev)
                self.finished += 1
                del self.active[sid]
        # invalidate whatever layer is currently changing
        if self.cur_layer is not None:
            layer = self.c._get_layer(self.cur_layer)
            if layer._export_cache is not None:
                layer.invalidate()

    def frame(self, t_ms):
        self.advance(t_ms)
        if self.cur_layer is None:
            rgba = self.c.composite()
            return rgba
        if self.below is None:
            self._rebuild_static()
        layer = self.c._get_layer(self.cur_layer)
        layer.invalidate()
        active_rgba = self.c.export_layer(self.cur_layer)
        p, a = self._premult(active_rgba)
        bp, ba = self.below
        op, oa = self._over(bp, ba, p, a)
        ap, aa = self.above
        fp, fa = self._over(op, oa, ap, aa)
        fa = np.maximum(fa, 1e-6)
        rgb = np.clip(fp / fa[..., None], 0.0, 1.0)
        out = np.empty((self.H, self.W, 4), dtype=np.uint8)
        out[..., :3] = (rgb * 255.0 + 0.5).astype(np.uint8)
        out[..., 3] = np.clip(fa * 255.0 + 0.5, 0, 255).astype(np.uint8)
        return out

    def close(self):
        if getattr(self, "c", None) is not None:
            self.c.close()
            self.c = None


# ---------------------------------------------------------------------------
# HUD
# ---------------------------------------------------------------------------
def load_chapters():
    meta = json.loads((ROOT / "runs" / "B0" / "run.json").read_text())
    ch = meta.get("chapters", [])
    return ch, meta


def fmt_time(sec):
    sec = int(sec)
    return f"{sec // 60:02d}:{sec % 60:02d}"


def make_static_bg():
    im = Image.new("RGB", (VW, VH), BG)
    d = ImageDraw.Draw(im)
    # subtle side gradients / frame
    for x in range(VW):
        t = x / VW
        c = int(10 + 6 * math.sin(t * math.pi))
        d.line([(x, 0), (x, VH)], fill=(c, c + 5, c + 16))
    # canvas border glow
    d.rectangle([CANVAS_X - 4, CANVAS_Y - 4, CANVAS_X + CANVAS_W + 3, CANVAS_Y + CANVAS_H + 3], outline="#24345c", width=2)
    d.rectangle([CANVAS_X - 10, CANVAS_Y - 10, CANVAS_X + CANVAS_W + 9, CANVAS_Y + CANVAS_H + 9], outline="#111b35", width=2)
    # title
    d.text((28, 20), "逐笔绘画教学系统 · 第一阶段 M1 局部示范", font=font(28, True), fill="#f2f0f7")
    d.text((VW - 405, 26), "B0 基线 · 1080×1920 · 30fps · 可暂停", font=font(17), fill="#8fa4cc")
    # top-right accent
    d.rectangle([VW - 30, 26, VW - 24, 50], fill="#6f9cf0")
    # left strip chapter list
    d.text((16, 120), "章节", font=font(17, True), fill="#aebfe2")
    d.line([(16, 148), (108, 148)], fill="#2b3d66", width=2)
    # right strip labels
    d.text((VW - 116, 120), "当前笔", font=font(17, True), fill="#aebfe2")
    d.line([(VW - 116, 148), (VW - 22, 148)], fill="#2b3d66", width=2)
    # footer
    d.text((28, VH - 28), "事件流增量重放 · 每笔/每样本实时入画 · 非成图淡入", font=font(15), fill="#6f84ad")
    return im


def draw_hud(im, t_sec, t_end, renderer, chapters, title="B0", paused_label=None, extra=""):
    d = ImageDraw.Draw(im, "RGBA")
    # --- current chapter ---
    ch = chapters[-1]
    for c in chapters:
        if c["start_ms"] <= t_sec * 1000 < c["end_ms"]:
            ch = c
            break
    # left chapter list
    y = 166
    for i, c in enumerate(chapters):
        cur = c is ch
        name = c["name"] if "name" in c else c.get("title", "")
        short = {1: "01 观察与暗场", 2: "02 发缘与光弧", 3: "03 青蓝蝴蝶", 4: "04 白蝶饰", 5: "05 白褶袖口",
                 6: "06 发丝压袖", 7: "07 手部大形", 8: "08 前臂大形", 9: "09 手/腕明暗", 10: "10 前臂明暗",
                 11: "11 手指高光", 12: "12 前臂高光", 13: "13 轮廓指甲", 14: "14 冷光收束"}.get(c.get("index", 0), name[:9])
        if cur:
            d.rounded_rectangle([12, y - 5, 116, y + 24], radius=6, fill=(46, 70, 122, 220))
        d.text((18, y), short, font=font(14, True) if cur else font(14), fill="#ffffff" if cur else "#778bb3")
        y += 31 if i < 7 else 31
    # --- recent strokes progress / chapter ---
    n = len(renderer.strokes)
    started = min(renderer.started, n)
    cur_ev = renderer.last_sample[5] if renderer.last_sample else None
    # chapter title bottom bar
    d.rectangle([0, VH - 74, VW, VH], fill=(7, 12, 27, 240))
    d.text((28, VH - 66), ch.get("name", ch.get("title", "")), font=font(25, True), fill="#f4f1f8")
    d.text((VW - 230, VH - 58), f"{fmt_time(t_sec)} / {fmt_time(t_end / 1000)}", font=font(22, True), fill="#cdd8ef")
    # progress bar
    bx0, bx1, by = 28, VW - 28, VH - 16
    d.rounded_rectangle([bx0, by, bx1, by + 6], radius=3, fill="#1b2947")
    pf = min(1.0, max(0.0, t_sec * 1000 / t_end))
    d.rounded_rectangle([bx0, by, bx0 + int((bx1 - bx0) * pf), by + 6], radius=3, fill="#7fa9ee")
    # chapter ticks
    for c in chapters:
        x = bx0 + int((bx1 - bx0) * min(1.0, c["start_ms"] / t_end))
        d.line([(x, by - 3), (x, by + 8)], fill="#0b1226", width=2)
    # --- right HUD: current stroke ---
    rx = VW - 118
    if cur_ev is not None:
        sidx = cur_ev.get("seq", 0)
        # stroke ordinal from event order
        try:
            ordinal = renderer.strokes.index(cur_ev) + 1
        except ValueError:
            ordinal = started
        col = cur_ev.get("color", "#ffffff")
        try:
            rgb = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
        except Exception:
            rgb = (255, 255, 255)
        layer_zh = {"bg": "暗场", "bg_fx": "光弧", "hair": "发缘", "butterfly": "蝴蝶", "ornament": "白蝶饰",
                    "cuff": "袖口", "hair_front": "前发丝", "forearm_base": "前臂底", "skin_base": "手大形",
                    "skin_shade": "手阴影", "skin_light": "手高光", "details": "细节", "fx": "光尘"}.get(cur_ev.get("layer", ""), cur_ev.get("layer", ""))
        yy = 164
        d.text((rx, yy), f"{ordinal:03d}", font=font(40, True), fill="#ffffff"); yy += 42
        d.text((rx, yy), f"/ {n} 笔", font=font(16), fill="#9fb3d9"); yy += 30
        d.rounded_rectangle([rx, yy, rx + 34, yy + 22], radius=6, fill=rgb + (255,))
        d.text((rx + 40, yy + 2), layer_zh, font=font(15), fill="#dce5f5"); yy += 34
        d.text((rx, yy), "预设", font=font(13), fill="#7f93ba"); yy += 19
        d.text((rx, yy), cur_ev.get("preset", ""), font=font(18, True), fill="#eef2fb"); yy += 34
        x, y, pr, tt, spd, ev = renderer.last_sample
        # pressure bar
        d.text((rx, yy), f"压力 {pr:.2f}", font=font(14), fill="#b7c7e8"); yy += 23
        d.rounded_rectangle([rx, yy, rx + 84, yy + 11], radius=4, fill="#1b2947")
        d.rounded_rectangle([rx, yy, rx + max(4, int(84 * pr)), yy + 11], radius=4, fill="#f3a8c0"); yy += 34
        # speed
        d.text((rx, yy), "速度", font=font(13), fill="#7f93ba"); yy += 19
        d.text((rx, yy), f"{int(spd)} px/s", font=font(16, True), fill="#eef2fb"); yy += 34
        # direction arrow
        d.text((rx, yy), "方向", font=font(13), fill="#7f93ba"); yy += 18
        # use recent sample direction if available
        ang = 0.0
        try:
            ss = ev["samples"]
            k = None
            for j, s in enumerate(ss):
                if abs((ev.get("t0_ms", 0) + s[3]) - t_sec * 1000) < 120:
                    k = j
            k = len(ss) - 1 if k is None else k
            k0 = max(0, k - 3)
            ang = math.atan2(ss[k][1] - ss[k0][1], ss[k][0] - ss[k0][0])
        except Exception:
            pass
        cx, cy = rx + 42, yy + 36
        d.ellipse([cx - 32, cy - 32, cx + 32, cy + 32], outline="#33466f", width=2)
        ax, ay = cx + 24 * math.cos(ang), cy + 24 * math.sin(ang)
        d.line([(cx - 19 * math.cos(ang), cy - 19 * math.sin(ang)), (ax, ay)], fill="#7fa9ee", width=4)
        # arrow head
        for sgn in (-1, 1):
            hx = ax - 11 * math.cos(ang + sgn * 0.55); hy = ay - 11 * math.sin(ang + sgn * 0.55)
            d.line([(ax, ay), (hx, hy)], fill="#7fa9ee", width=4)
        # bottom overlay: intent
        if ev.get("intent"):
            txt = ev["intent"]
            lines = textwrap.wrap(txt, width=34)[:2]
            tx, ty = CANVAS_X + 16, CANVAS_Y + CANVAS_H - 94
            d.rounded_rectangle([tx - 8, ty - 8, VW - CANVAS_X - 8, ty + 26 * len(lines) + 12], radius=10, fill=(7, 12, 27, 196))
            for li, ln in enumerate(lines):
                d.text((tx, ty + li * 26), ln, font=font(19), fill="#f3f0f8")
    # --- cursor (independent overlay, not part of canvas) ---
    if renderer.last_sample is not None and (t_sec * 1000 - renderer.last_t) < 450 and (renderer.active or (t_sec * 1000 - renderer.last_t) < 90):
        x, y, pr, tt, spd, ev = renderer.last_sample
        sx = CANVAS_X + int((x - 1080.0) * CANVAS_W / 647.0)
        sy = CANVAS_Y + int((y - 120.0) * CANVAS_H / 1410.0)
        if CANVAS_X <= sx <= CANVAS_X + CANVAS_W and CANVAS_Y <= sy <= CANVAS_Y + CANVAS_H:
            # subtle outer glow + ring + crosshair
            d.ellipse([sx - 17, sy - 17, sx + 17, sy + 17], outline=(127, 169, 238, 120), width=3)
            d.ellipse([sx - 9, sy - 9, sx + 9, sy + 9], outline=(255, 255, 255, 235), width=2)
            d.line([(sx - 22, sy), (sx - 12, sy)], fill=(255, 255, 255, 230), width=2)
            d.line([(sx + 12, sy), (sx + 22, sy)], fill=(255, 255, 255, 230), width=2)
            d.line([(sx, sy - 22), (sx, sy - 12)], fill=(255, 255, 255, 230), width=2)
            d.line([(sx, sy + 12), (sx, sy + 22)], fill=(255, 255, 255, 230), width=2)
    if paused_label:
        tw = 500
        d.rounded_rectangle([(VW - tw) // 2, 90, (VW + tw) // 2, 154], radius=14, fill=(11, 24, 52, 225), outline="#7fa9ee", width=2)
        d.text(((VW - tw) // 2 + 26, 106), paused_label, font=font(27, True), fill="#ffffff")
    if extra:
        d.text((28, VH - 96), extra, font=font(15), fill="#9fb3d9")


# ---------------------------------------------------------------------------
def render_lesson(preview=False, preview_frames=12):
    events = read_events_jsonl(ROOT / "runs" / "B0" / "events.jsonl")
    renderer = FastRenderer(events)
    chapters, meta = load_chapters()
    t_end = renderer.t_end
    nframes = int(math.ceil(t_end * FPS / 1000.0)) + 1
    bg = make_static_bg()
    out_mp4 = ROOT / "lesson.mp4"
    tmp_frames = ROOT / "checkpoints" / "lesson_frames"
    tmp_frames.mkdir(parents=True, exist_ok=True)
    ff = None
    if preview:
        nframes = preview_frames
    else:
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{VW}x{VH}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "20", "-pix_fmt", "yuv420p", "-g", str(FPS), "-keyint_min", str(FPS),
               "-sc_threshold", "0", "-movflags", "+faststart", "-an", str(out_mp4)]
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    last_rgba = None
    last_frame = None
    saved = {}
    # interesting frames to save as PNG
    save_at = {0: "start", int(nframes * 0.10): "10", int(nframes * 0.30): "30", int(nframes * 0.55): "55",
               int(nframes * 0.78): "78_wrist_turn", nframes - 1: "last"}
    for fi in range(nframes):
        t = fi * 1000.0 / FPS
        rgba = renderer.frame(t)
        last_rgba = rgba
        rgb = cv2.resize(rgba[..., :3], (CANVAS_W, CANVAS_H), interpolation=cv2.INTER_AREA)
        im = bg.copy()
        im.paste(Image.fromarray(rgb), (CANVAS_X, CANVAS_Y))
        draw_hud(im, t / 1000.0, t_end, renderer, chapters, title="B0")
        if fi in save_at:
            im.save(tmp_frames / f"lesson_{save_at[fi]}.png")
            saved[save_at[fi]] = fi
        if preview:
            if fi in (0, preview_frames // 2, preview_frames - 1):
                im.save(f"/tmp/lesson_preview_{fi:04d}.jpg", quality=88)
        else:
            ff.stdin.write(np.asarray(im, dtype=np.uint8).tobytes())
        if fi % 300 == 0:
            el = time.time() - t0
            print(f"frame {fi}/{nframes} t={t/1000:.1f}s elapsed={el:.1f}s rate={fi/max(el,1e-6):.1f}fps started={renderer.started} active={len(renderer.active)}", flush=True)
    if ff is not None:
        ff.stdin.close()
        rc = ff.wait()
        print("ffmpeg exit", rc, "elapsed", round(time.time() - t0, 1), flush=True)
    # save final raw frame for verification
    Image.fromarray(last_rgba).save(ROOT / "checkpoints" / "lesson_last_canvas.png")
    renderer.close()
    meta_out = {"frames": nframes, "fps": FPS, "duration_s": round(t_end / 1000.0, 3), "t_end_ms": t_end,
                "size": [VW, VH], "canvas": [CANVAS_W, CANVAS_H], "canvas_xy": [CANVAS_X, CANVAS_Y],
                "saved_frames": saved, "events": "runs/B0/events.jsonl",
                "events_sha256": hashlib.sha256((ROOT / "runs" / "B0" / "events.jsonl").read_bytes()).hexdigest(),
                "renderer": "scripts/render_lesson.py::FastRenderer (incremental samples -> libmypaint surfaces)"}
    (ROOT / "checkpoints" / "lesson_render.json").write_text(json.dumps(meta_out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(meta_out, ensure_ascii=False, indent=2))
    return meta_out


# ---------------------------------------------------------------------------
def render_comparison(preview=False, variant="AB", out_name=None):
    ev_b0 = read_events_jsonl(ROOT / "runs" / "B0" / "events.jsonl")
    ev_ab = read_events_jsonl(ROOT / "runs" / variant / "events.jsonl")
    rb0, rab = FastRenderer(ev_b0), FastRenderer(ev_ab)
    ch_b0, _ = load_chapters()
    ch_ab = json.loads((ROOT / "runs" / variant / "run.json").read_text()).get("chapters", ch_b0)
    if out_name is None:
        out_name = "comparison.mp4" if variant == "AB" else f"comparison_{variant}.mp4"
    variant_label = "AB · 组合优化" if variant == "AB" else f"{variant} · 删并笔（教学推荐）"
    pause_text = ("腕部转折 · 暂停观察：指节负形 / 腕部收窄 / 冷反光" if variant == "AB"
                  else "腕部转折 · 暂停观察：A 与 B0 同进度（差异见右栏）")
    pause_png = ROOT / "checkpoints" / ("comparison_pause.png" if variant == "AB" else f"comparison_{variant}_pause.png")
    PW, PH = 413, 900
    total_s = 12.4
    pause_a, pause_b = 8.2, 10.0
    nframes = int(total_s * FPS) + 1
    if preview:
        nframes = 40

    def progress(t):
        if t < pause_a:
            return 0.78 * t / pause_a
        if t < pause_b:
            return 0.78
        return 0.78 + 0.22 * min(1.0, (t - pause_b) / (total_s - pause_b))

    out_mp4 = ROOT / out_name
    ff = None
    if preview:
        out_mp4 = Path(f"/tmp/comparison_{variant}_preview.mp4")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", "1920x1080", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
           "-pix_fmt", "yuv420p", "-g", str(FPS), "-keyint_min", str(FPS), "-sc_threshold", "0",
           "-movflags", "+faststart", "-an", str(out_mp4)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    for fi in range(nframes):
        t = fi / FPS
        p = progress(t)
        tb0, tab = p * rb0.t_end, p * rab.t_end
        f0 = rb0.frame(tb0)
        fa = rab.frame(tab)
        im0 = cv2.resize(f0[..., :3], (PW, PH), interpolation=cv2.INTER_AREA)
        ima = cv2.resize(fa[..., :3], (PW, PH), interpolation=cv2.INTER_AREA)
        diff = np.abs(fa[..., :3].astype(np.int16) - f0[..., :3].astype(np.int16)).astype(np.float32) * 22.0
        imd = cv2.resize(np.clip(diff, 0, 255).astype(np.uint8), (PW, PH), interpolation=cv2.INTER_AREA)
        im = Image.new("RGB", (1920, 1080), BG)
        d = ImageDraw.Draw(im)
        d.text((40, 24), f"B0 初版  vs  {variant_label}  ·  同进度并排对照", font=font(34, True), fill="#f2f0f7")
        d.text((1920 - 560, 34), "逐笔增量渲染 · 腕部转折处暂停 1.8s", font=font(20), fill="#9fb3d9")
        x0 = (1920 - (PW * 3 + 40)) // 2
        y0 = 96
        for j, (arr, lab, col) in enumerate([(im0, "B0 · 初版 · 280 笔", "#f2f0f7"), (ima, f"{variant_label} · 272 笔", "#bfe0ff"),
                                              (imd, f"|{variant} − B0| 绝对差 ×22", "#ffd5a8")]):
            xx = x0 + j * (PW + 20)
            im.paste(Image.fromarray(arr), (xx, y0))
            d.rectangle([xx - 2, y0 - 2, xx + PW + 1, y0 + PH + 1], outline="#2b3d66", width=2)
            d.text((xx + 6, y0 + PH + 8), lab, font=font(20, True), fill=col)
        # chapter / time
        ch = next((c for c in ch_b0 if c["start_ms"] <= tb0 < c["end_ms"]), ch_b0[-1])
        d.text((x0, 1036), f"{ch.get('name', ch.get('title', ''))}   ·   B0 {fmt_time(tb0/1000)} / {fmt_time(rb0.t_end/1000)}   ·   {variant} {fmt_time(tab/1000)} / {fmt_time(rab.t_end/1000)}", font=font(18), fill="#b7c7e8")
        # progress bar
        d.rounded_rectangle([x0, 1066, 1920 - x0, 1072], radius=3, fill="#1b2947")
        d.rounded_rectangle([x0, 1066, x0 + int((1920 - 2 * x0) * (tb0 / rb0.t_end)), 1072], radius=3, fill="#7fa9ee")
        if pause_a <= t < pause_b:
            tw = 640
            d.rounded_rectangle([(1920 - tw) // 2, 100, (1920 + tw) // 2, 152], radius=12, fill=(11, 24, 52, 236), outline="#ffd5a8", width=2)
            d.text(((1920 - tw) // 2 + 26, 112), pause_text, font=font(22, True), fill="#ffffff")
        ff.stdin.write(np.asarray(im, dtype=np.uint8).tobytes())
        if fi % 60 == 0:
            print(f"cmp frame {fi}/{nframes} t={t:.2f}s p={p:.2f} elapsed={time.time()-t0:.1f}s", flush=True)
        if fi == int(pause_a * FPS) + 15:
            im.save(pause_png)
    ff.stdin.close()
    rc = ff.wait()
    rb0.close(); rab.close()
    print("comparison ffmpeg exit", rc, "elapsed", round(time.time() - t0, 1))
    return {"frames": nframes, "fps": FPS, "duration_s": round(nframes / FPS, 3), "size": [1920, 1080]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["lesson", "comparison", "both"], default="lesson")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()
    if args.mode in ("lesson", "both"):
        render_lesson(preview=args.preview, preview_frames=12)
    if args.mode in ("comparison", "both"):
        render_comparison(preview=args.preview, variant="AB", out_name="comparison.mp4")
        render_comparison(preview=args.preview, variant="A", out_name="comparison_A.mp4")


if __name__ == "__main__":
    main()
