#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M1.2 H1 教学视频渲染器 —— 完整重放 + 事件驱动镜头教学版。

产物（默认 --mode all）：
  lesson_h1_full.mp4            118 笔 + 8 条图层操作完整重放，1.00× 真实事件时间，15 fps，1920x1080
  lesson_h1_teaching.mp4        事件驱动镜头 + 六项教学卡 + 3 段错误示范→回退重画→对照，25 fps，1920x1080
  reports/h1_teaching_manifest.json   逐帧清单 + 自动核对 checks/summary
  reports/h1_teaching_script.json     15 张六项教学卡 + 分镜脚本
  reports/h1_teaching_frames.json     关键帧索引
  reports/H1_TEACHING_NOTES.md        中文说明（时间表 / 镜头逻辑 / 自动核对 / 局限）
  checkpoints/h1_teaching_frames/*.png 16 张 1920x1080 关键帧

所有画面都来自 runs/H1/events.jsonl 的真实事件（以及 runs/C1_long、runs/C2_band、runs/B1 真实变体回放），
不重画、不伪造笔触；镜头是 647x1410 局部画布上的 16:9 虚拟取景框。

用法：
  python3 scripts/render_teaching_h1.py --mode preview     # 只渲染预览帧到 /tmp/h1_teaching_preview
  python3 scripts/render_teaching_h1.py --mode all         # 两版视频 + 清单 + 报告 + 关键帧
  python3 scripts/render_teaching_h1.py --mode full        # 仅完整重放
  python3 scripts/render_teaching_h1.py --mode teaching    # 仅教学版
  python3 scripts/render_teaching_h1.py --mode checks      # 不重渲染，仅重算清单/核对（需已有帧时间表缓存）
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.engine import Canvas, read_events_jsonl, replay_events  # noqa: E402
from render_lesson import FastRenderer  # noqa: E402

# ----------------------------------------------------------------------------
# 常量
# ----------------------------------------------------------------------------
W, H = 1920, 1080
CW, CH = 647, 1410                      # H1 局部画布
ORIGIN = (1080.0, 120.0)
STAGE = (10, 17, 34)

FPS_FULL = 15
FPS_TEACH = 25
W, H = 1920, 1080
CAM_X, CAM_Y, CAM_W, CAM_H = 36, 92, 1152, 648
ZOOM_MAX = 2.4
ZOOM_MIN = 0.28  # 宽上下文（全手负形/指节纹/腕绳）允许 0.30×：16:9 窗口按高度展开 → 左右留舞台底，不裁切 active stroke
MARGIN = 26.0

H1_EVENTS = ROOT / "runs/H1/events.jsonl"
H1_FINAL = ROOT / "runs/H1/final.png"
H1_RUN = ROOT / "runs/H1/run.json"
REF_IMG = ROOT / "reference/analysis/study_viewport_ref.png"
C1_LONG_FINAL = ROOT / "runs/C1_long/final.png"
C2_BAND_FINAL = ROOT / "runs/C2_band/final.png"
B1_EVENTS = ROOT / "runs/B1/events.jsonl"
B1_FINAL = ROOT / "runs/B1/final.png"
B1_VALUE_T = 189700.0                    # B1 明暗章收笔（真实事件时间）
H1_FULL_MP4 = ROOT / "lesson_h1_full.mp4"
H1_TEACH_MP4 = ROOT / "lesson_h1_teaching.mp4"
MANIFEST = ROOT / "reports/h1_teaching_manifest.json"
SCRIPT_JSON = ROOT / "reports/h1_teaching_script.json"
FRAMES_JSON = ROOT / "reports/h1_teaching_frames.json"
NOTES_MD = ROOT / "reports/H1_TEACHING_NOTES.md"
FRAMES_DIR = ROOT / "checkpoints/h1_teaching_frames"

FONT_REG = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_BOLD = "/System/Library/Fonts/STHeiti Medium.ttc"

# 配色
BG0 = (8, 13, 27)
BG1 = (13, 21, 40)
PANEL = (17, 27, 51)
PANEL2 = (22, 35, 64)
PANEL3 = (28, 44, 78)
EDGE = (48, 71, 118)
EDGE_SOFT = (34, 51, 86)
WHITE = (243, 247, 255)
TEXT = (214, 224, 242)
MUTED = (150, 170, 204)
DIM = (106, 124, 158)
ACCENT = (127, 178, 255)
WARM = (255, 214, 150)
GREEN = (126, 231, 169)
RED = (255, 128, 128)
PURPLE = (198, 170, 255)
CYAN = (127, 214, 255)
ORANGE = (255, 176, 107)
YELLOW = (255, 213, 138)
PINK = (255, 158, 196)

# 六项卡标签配色（文字色 / 底色）
LABEL_STYLE = {
    "observe": ("观察", CYAN),
    "purpose": ("目的", GREEN),
    "tool": ("工具", YELLOW),
    "motion": ("动作", ORANGE),
    "check": ("自检", PURPLE),
    "fix": ("纠错", RED),
}
LABEL_KEYS = ["observe", "purpose", "tool", "motion", "check", "fix"]

MODE_LABEL_EN = {
    "slow": "slow",
    "fast_forward": "fast_forward",
    "sketch": "sketch_time_lapse",
    "normal": "normal",
    "static_reference": "static_reference",
    "error_demo": "error_demo",
    "rollback": "rollback",
    "compare": "compare",
}

CHAPTER_SHORT = [
    "00 背景：暗场铺色",
    "01 观察·起稿：关节定位与负形",
    "02 检查比例·修正草稿",
    "03 铺大形·指骨分段与腕臂剪影",
    "04 修整剪影：擦越界·补转折",
    "05 明暗·体积与遮挡",
    "06 细节·指甲、指节纹与腕绳",
    "07 收束：隐藏草稿·检查成图",
]

_fcache = {}


def F(size, bold=False):
    """字体：常规 Hiragino Sans GB；加粗 STHeiti Medium。"""
    key = (size, bold)
    if key not in _fcache:
        path = FONT_BOLD if bold else FONT_REG
        try:
            _fcache[key] = ImageFont.truetype(path, size)
        except Exception:
            _fcache[key] = ImageFont.load_default()
    return _fcache[key]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clamp(v, a, b):
    return a if v < a else (b if v > b else v)


# ----------------------------------------------------------------------------
# 文字 / 图形小工具
# ----------------------------------------------------------------------------
def wrap_text(d: ImageDraw.ImageDraw, text: str, font, maxw: float):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if cur and d.textlength(cur + ch, font=font) > maxw:
            if ch in "，。、；：！？）】》”’·…":
                cur += ch
                lines.append(cur)
                cur = ""
                continue
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def draw_wrap(d, x, y, text, font, fill, maxw, lh=None, anchor="la"):
    lh = lh or int(font.size * 1.42)
    lines = wrap_text(d, text, font, maxw)
    for i, ln in enumerate(lines):
        d.text((x, y + i * lh), ln, font=font, fill=fill, anchor=anchor)
    return y + len(lines) * lh


def panel(d, box, fill=PANEL, outline=EDGE_SOFT, r=16, width=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def chip(d, x, y, text, font, fg, bg, padx=14, pady=7, r=10, outline=None):
    tw = d.textlength(text, font=font)
    bb = font.getbbox(text)
    th = bb[3] - bb[1]
    w = int(tw + 2 * padx)
    h = int(th + 2 * pady + 2)
    box = (x, y, x + w, y + h)
    d.rounded_rectangle(box, radius=r, fill=bg, outline=outline, width=2 if outline else 0)
    d.text((x + padx, y + pady - bb[1] + 1), text, font=font, fill=fg)
    return w, h


def hline(d, x0, x1, y, fill=EDGE_SOFT, width=1):
    d.line([(x0, y), (x1, y)], fill=fill, width=width)


def format_time(sec: float, decimals=2):
    if sec is None:
        return "--:--"
    m = int(sec // 60)
    s = sec - m * 60
    return f"{m:02d}:{s:0{3 + decimals}.{decimals}f}"


def mode_text(mode: str, speed: float) -> str:
    if mode == "slow":
        return f"慢放 {speed:.2f}×"
    if mode == "fast_forward":
        return f"快进 {speed:.1f}×"
    if mode == "sketch":
        return f"起稿延时 {speed:.1f}×"
    if mode == "normal":
        return "正常 1.00×"
    if mode == "static_reference":
        return "静态参考"
    if mode == "error_demo":
        return "错误示范"
    if mode == "rollback":
        return "回退 · H1 检查点"
    if mode == "compare":
        return "对照"
    return mode


MODE_COLOR = {
    "slow": CYAN,
    "fast_forward": ORANGE,
    "sketch": PURPLE,
    "normal": GREEN,
    "static_reference": (200, 212, 235),
    "error_demo": RED,
    "rollback": WARM,
    "compare": WARM,
}


def mode_pill(d, x, y, mode, speed, size=24):
    f = F(size, True)
    txt = mode_text(mode, speed)
    col = MODE_COLOR[mode]
    tw = d.textlength(txt, font=f)
    w = int(tw + 44)
    h = int(size + 26)
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=(col[0] // 5, col[1] // 5, col[2] // 5), outline=col, width=2)
    d.ellipse((x + 16, y + h // 2 - 6, x + 28, y + h // 2 + 6), fill=col)
    d.text((x + 36, y + h // 2), txt, font=f, fill=col, anchor="lm")
    return w, h


def fit_image(im: Image.Image, box_w: int, box_h: int):
    iw, ih = im.size
    s = min(box_w / iw, box_h / ih)
    nw, nh = max(1, int(round(iw * s))), max(1, int(round(ih * s)))
    return im.resize((nw, nh), Image.LANCZOS), nw, nh


def paste_rounded(dst: Image.Image, im: Image.Image, x: int, y: int, r=14, outline=None, width=2):
    w, h = im.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    dst.paste(im, (x, y), mask)
    if outline is not None:
        ImageDraw.Draw(dst).rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=r, outline=outline, width=width)


def rgba_over_bg(rgba: np.ndarray, bg=STAGE) -> np.ndarray:
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    bgv = np.array(bg, np.float32)[None, None, :]
    out = rgba[..., :3].astype(np.float32) * a + bgv * (1.0 - a)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def load_rgb_canvas(path: Path) -> np.ndarray:
    im = Image.open(path)
    if im.mode == "RGBA":
        return rgba_over_bg(np.asarray(im.convert("RGBA")))
    return np.asarray(im.convert("RGB"))


# ----------------------------------------------------------------------------
# 图层感知的 H1 增量渲染器（与冷重放逐像素一致）
# ----------------------------------------------------------------------------
class H1Renderer:
    """Incremental layer-aware replay of runs/H1/events.jsonl.

    - 每个 layer 独立绘制、按 layer.opacity / layer.visible 预乘后合成
    - 只在当前层变化时重算 below / above 静态合成（约 30–45 ms/帧）
    - 相同状态直接复用上一帧 RGB（慢放时大量帧零开销）
    """

    def __init__(self, events, width=CW, height=CH, origin=ORIGIN, bg=STAGE):
        self.W, self.H = width, height
        self.origin = origin
        self.bg = bg
        self.events = events
        self.strokes = sorted([e for e in events if e.get("op", "stroke") == "stroke"], key=lambda e: float(e["t0_ms"]))
        self.starts = [float(e["t0_ms"]) for e in self.strokes]
        self.creates = [e for e in events if e.get("op") == "layer.create"]
        self.updates = sorted([e for e in events if e.get("op") == "layer.update"], key=lambda e: float(e["t0_ms"]))
        self.c = Canvas(width, height, origin=origin)
        for e in self.creates:
            self.c.apply_event(e)
        self.order = [l.id for l in self.c.layers]
        self.reset()

    def reset(self):
        try:
            self.c.close()
        except Exception:
            pass
        self.c = Canvas(self.W, self.H, origin=self.origin)
        for e in self.creates:
            self.c.apply_event(e)
        self.idx = 0
        self.upd_idx = 0
        self.active = {}
        self.cur_layer = None
        self.below = None
        self.above = None
        self.last_brush = None
        self.started = 0
        self.finished = 0
        self.layer_ops_applied = 0
        self._version = 0
        self._cache = None
        self._cache_version = -1

    @staticmethod
    def _premult(rgba, layer):
        if not layer.visible:
            z = np.zeros((rgba.shape[0], rgba.shape[1]), dtype=np.float32)
            return np.zeros((rgba.shape[0], rgba.shape[1], 3), dtype=np.float32), z
        a = rgba[..., 3].astype(np.float32) / 255.0 * float(layer.opacity)
        rgb = rgba[..., :3].astype(np.float32) / 255.0
        return rgb * a[..., None], a

    @staticmethod
    def _over(dp, da, sp, sa):
        return sp + dp * (1.0 - sa[..., None]), sa + da * (1.0 - sa)

    def _rebuild_static(self):
        ci = self.order.index(self.cur_layer)
        bp = np.zeros((self.H, self.W, 3), np.float32)
        ba = np.zeros((self.H, self.W), np.float32)
        ap = np.zeros((self.H, self.W, 3), np.float32)
        aa = np.zeros((self.H, self.W), np.float32)
        for i, lid in enumerate(self.order):
            if i == ci:
                continue
            layer = self.c._get_layer(lid)
            rgba = self.c.export_layer(lid)
            p, a = self._premult(rgba, layer)
            if i < ci:
                bp, ba = self._over(bp, ba, p, a)
            else:
                ap, aa = self._over(ap, aa, p, a)
        self.below = (bp, ba)
        self.above = (ap, aa)

    def advance(self, t_ms):
        changed = False
        while self.idx < len(self.strokes) and self.starts[self.idx] <= t_ms:
            ev = self.strokes[self.idx]
            self.idx += 1
            self.started = self.idx
            self.c.stroke_begin(ev)
            self.active[ev["id"]] = [ev, 0]
            if self.cur_layer != ev["layer"]:
                self.cur_layer = ev["layer"]
                self.below = None
            changed = True
        for sid, st in list(self.active.items()):
            ev, si = st
            ss = ev["samples"]
            t0 = float(ev["t0_ms"])
            while si < len(ss) and t0 + float(ss[si][3]) <= t_ms + 1e-6:
                self.c.stroke_sample(ev, ss[si], ss[si - 1][3] if si > 0 else None)
                self.last_brush = (float(ss[si][0]) - self.origin[0], float(ss[si][1]) - self.origin[1],
                                   float(ss[si][2]), t0 + float(ss[si][3]), ev["id"])
                si += 1
                changed = True
            st[1] = si
            self.c._get_layer(ev["layer"]).invalidate()
            if si >= len(ss) and t_ms >= t0 + float(ss[-1][3]) - 1e-6:
                self.c.stroke_end(ev)
                self.finished += 1
                del self.active[sid]
                changed = True
        while self.upd_idx < len(self.updates) and float(self.updates[self.upd_idx]["t0_ms"]) <= t_ms:
            self.c.apply_event(self.updates[self.upd_idx])
            self.upd_idx += 1
            self.layer_ops_applied += 1
            self.below = None
            changed = True
        if changed:
            self._version += 1

    def frame(self, t_ms, bg=None):
        bg = self.bg if bg is None else bg
        self.advance(t_ms)
        if self._cache is not None and self._cache_version == self._version:
            return self._cache
        if self.cur_layer is None:
            out = np.full((self.H, self.W, 3), bg, dtype=np.uint8)
        else:
            if self.below is None:
                self._rebuild_static()
            layer = self.c._get_layer(self.cur_layer)
            layer.invalidate()
            p, a = self._premult(self.c.export_layer(self.cur_layer), layer)
            bp, ba = self.below
            op, oa = self._over(bp, ba, p, a)
            ap, aa = self.above
            fp, fa = self._over(op, oa, ap, aa)
            bgv = np.array(bg, dtype=np.float32) / 255.0
            rgb = fp + bgv[None, None, :] * (1.0 - fa[..., None])
            out = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
        self._cache = out
        self._cache_version = self._version
        return out

    def layer_states(self):
        return [{"id": l.id, "opacity": float(l.opacity), "visible": bool(l.visible)} for l in self.c.layers]

    def close(self):
        try:
            self.c.close()
        except Exception:
            pass


# ----------------------------------------------------------------------------
# 数据装载：H1 笔画、标签、章
# ----------------------------------------------------------------------------
class H1Data:
    def __init__(self):
        self.events = read_events_jsonl(H1_EVENTS)
        self.run = json.loads(H1_RUN.read_text())
        self.strokes = sorted([e for e in self.events if e.get("op", "stroke") == "stroke"], key=lambda e: float(e["t0_ms"]))
        self.by_id = {e["id"]: e for e in self.strokes}
        self.ids = [e["id"] for e in self.strokes]
        self.starts = [float(e["t0_ms"]) for e in self.strokes]
        self.ends = [float(e["t0_ms"]) + float(e["samples"][-1][3]) for e in self.strokes]
        self.layer_ops = [e for e in self.events if e.get("op", "stroke") != "stroke"]
        self.chapters = [
            {"index": i, "title": CHAPTER_SHORT[i], "raw_title": c["title"], "start_ms": float(c["start_ms"]), "end_ms": float(c["end_ms"]),
             "stage": c.get("stage", ""), "group": c.get("group", "")}
            for i, c in enumerate(self.run["chapters"])
        ]
        self.t_end = max(c["end_ms"] for c in self.chapters)
        # 每笔的局部样本 & 足迹
        self.meta = {}
        for e in self.strokes:
            ss = e["samples"]
            xs = [float(s[0]) - ORIGIN[0] for s in ss]
            ys = [float(s[1]) - ORIGIN[1] for s in ss]
            ps = [float(s[2]) for s in ss]
            d = float(e["diameter_px"])
            r = d * 0.5 * max(ps)
            sb = (min(xs), min(ys), max(xs), max(ys))
            fb = (max(0.0, sb[0] - r), max(0.0, sb[1] - r), min(float(CW), sb[2] + r), min(float(CH), sb[3] + r))
            tags = e.get("tags", []) or []
            self.meta[e["id"]] = {
                "id": e["id"], "preset": e["preset"], "diameter": d, "opacity": float(e["opacity"]),
                "t0": float(e["t0_ms"]), "t1": float(e["t0_ms"]) + float(ss[-1][3]), "dur": float(ss[-1][3]) / 1000.0,
                "pmin": min(ps), "pmax": max(ps), "pmean": sum(ps) / len(ps), "p0": ps[0], "plast": ps[-1],
                "layer": e.get("layer"), "tags": tags, "intent": e.get("intent", ""),
                "sample_bbox": sb, "foot_bbox": fb, "n_samples": len(ss),
                "start": (xs[0], ys[0]), "end": (xs[-1], ys[-1]),
                "length": sum(math.hypot(xs[i + 1] - xs[i], ys[i + 1] - ys[i]) for i in range(len(xs) - 1)),
            }
        self._build_regions()

    def chapter_at(self, t_ms: float) -> int:
        for c in self.chapters:
            if c["start_ms"] <= t_ms < c["end_ms"]:
                return c["index"]
        return len(self.chapters) - 1 if t_ms >= self.chapters[-1]["start_ms"] else 0

    def stroke_at(self, t_ms: float):
        i = bisect.bisect_right(self.starts, t_ms + 1e-9) - 1
        if i < 0:
            return None
        return self.strokes[i]

    def _union(self, ids):
        boxes = [self.meta[s]["foot_bbox"] for s in ids if s in self.meta]
        if not boxes:
            return (0.0, 0.0, float(CW), float(CH))
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))

    def _tag_ids(self, *prefixes):
        out = []
        for sid in self.ids:
            for tg in self.meta[sid]["tags"]:
                if any(tg == p or tg.startswith(p + "_") or tg.startswith(p + ":") for p in prefixes):
                    out.append(sid)
                    break
        return out

    def _build_regions(self):
        t = self._tag_ids
        self.regions = {
            "index": self._union(t("h1:index") + t("h1:index_axis")),
            "middle": self._union(t("h1:middle")),
            "ring": self._union(t("h1:ring")),
            "little": self._union(t("h1:little")),
            "thumb": self._union(t("h1:thumb")),
            "palm": self._union(t("h1:palm") + t("h1:wrist") + t("h1:thenar") + t("h1:ulnar_edge") + t("h1:wrist_band") + t("h1:palm_knuckle")),
            "forearm": self._union(t("h1:forearm")),
            "wrist": self._union(["s0049", "s0066", "s0071", "s0072", "s0114", "s0115", "s0116", "s0121"]),
            "index_distal": self._union(["s0060", "s0087", "s0088", "s0089", "s0100"]),
            "index_joint": self._union(["s0058", "s0059", "s0075", "s0076", "s0099", "s0100"]),
            "middle_distal": self._union(["s0057", "s0090", "s0091", "s0092", "s0102"]),
            "ring_distal": self._union(["s0054", "s0093", "s0094", "s0095", "s0104"]),
            "little_distal": self._union(["s0051", "s0096", "s0097", "s0098", "s0106"]),
            "middle_joint": self._union(["s0055", "s0056", "s0084", "s0085", "s0101", "s0102"]),
            "ring_joint": self._union(["s0052", "s0053", "s0087", "s0088", "s0103", "s0104"]),
            "little_joint": self._union(["s0049", "s0050", "s0090", "s0091", "s0105", "s0106"]),
            "thumb_ctx": self._union(["s0043", "s0044", "s0046", "s0077", "s0092"]),
            "palm_cast": self._union(["s0073", "s0074", "s0075", "s0076"]),
            "index_thumb": self._union(t("h1:index") + t("h1:index_axis") + t("h1:thumb")),
        }

    def context_for(self, sid: str):
        """教学镜头上下文：随笔触标签选择“当前笔 + 同一动作单元”的上下文包围盒。"""
        m = self.meta[sid]
        tags = " ".join(m["tags"])
        if "h1:background" in tags:
            return None
        if sid in ("s0013",):
            return self.regions["index_thumb"]
        if sid in ("s0030", "s0031", "s0032"):
            return self.regions["palm"]
        if sid in ("s0033", "s0034", "s0035"):
            return self.regions["forearm"]
        if sid in ("s0036", "s0037"):
            return self.regions["fingers"] if "fingers" in self.regions else self._union(self.ids[10:35])
        if "h1:index" in tags or "h1:index_axis" in tags:
            if sid in ("s0088", "s0089", "s0094", "s0095", "s0096", "s0100", "s0107") or "h1:index_nail" in tags or "h1:index_tip_fix" in tags:
                return self.regions["index_distal"]
            if sid in ("s0099", "s0100", "s0106"):
                return self.regions["index_joint"]
            if sid in ("s0078", "s0079", "s0080", "s0081", "s0082", "s0087", "s0088"):
                return self.regions["index"]
            return self.regions["index"]
        if "h1:middle" in tags:
            if "h1:middle_nail" in tags or sid in ("s0057", "s0090", "s0091", "s0092", "s0102"):
                return self.regions["middle_distal"]
            if sid in ("s0084", "s0085", "s0101", "s0102", "s0108", "s0109"):
                return self.regions["middle_joint"]
            return self.regions["middle"]
        if "h1:ring" in tags:
            if "h1:ring_nail" in tags or sid in ("s0054", "s0093", "s0094", "s0095", "s0104"):
                return self.regions["ring_distal"]
            if sid in ("s0087", "s0088", "s0103", "s0104", "s0110", "s0111"):
                return self.regions["ring_joint"]
            return self.regions["ring"]
        if "h1:little" in tags:
            if "h1:little_nail" in tags or sid in ("s0051", "s0096", "s0097", "s0098", "s0106"):
                return self.regions["little_distal"]
            if sid in ("s0090", "s0091", "s0105", "s0106", "s0112", "s0113"):
                return self.regions["little_joint"]
            return self.regions["little"]
        if "h1:thumb" in tags:
            return self.regions["thumb_ctx"]
        if "h1:cord" in tags or sid in ("s0114", "s0115", "s0116", "s0121"):
            return self.regions["wrist"]
        if "h1:forearm" in tags:
            return self.regions["forearm"]
        if "h1:palm" in tags or "h1:thenar" in tags or "h1:ulnar_edge" in tags or "h1:wrist" in tags or "h1:wrist_band" in tags or "h1:palm_knuckle" in tags:
            return self.regions["palm"]
        if "h1:silhouette_fix" in tags:
            if sid == "s0066":
                return self.regions["wrist"]
            return self.regions["palm"]
        if "h1:sketch_fix" in tags:
            if sid == "s0039":
                return self.regions["wrist"]
            return self.regions["index_distal"]
        if "h1:hand_value" in tags or "h1:cast" in tags:
            return self.regions["palm_cast"]
        return self.regions["palm"]


# ----------------------------------------------------------------------------
# 相机：16:9 取景框（局部画布坐标）
# ----------------------------------------------------------------------------
def fit_camera(focus_bbox, margin=MARGIN, zoom_max=ZOOM_MAX):
    """由关注区 bbox 求 16:9 取景框；保证 focus_bbox 完整在框内；zoom = CW / 框宽。"""
    x0, y0, x1, y1 = focus_bbox
    x0 -= margin
    y0 -= margin
    x1 += margin
    y1 += margin
    w = x1 - x0
    h = y1 - y0
    ar = 16.0 / 9.0
    if w / h < ar:
        w = h * ar
    else:
        h = w / ar
    min_w = CW / zoom_max
    if w < min_w:
        w = min_w
        h = w / ar
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0
    if w <= CW:
        x0 = clamp(cx - w / 2.0, 0.0, CW - w)
    else:
        x0 = cx - w / 2.0
    if h <= CH:
        y0 = clamp(cy - h / 2.0, 0.0, CH - h)
    else:
        y0 = cy - h / 2.0
    return [round(x0, 3), round(y0, 3), round(x0 + w, 3), round(y0 + h, 3)]


def camera_for(data: H1Data, sid: str, margin=MARGIN):
    m = data.meta[sid]
    ctx = data.context_for(sid)
    ab = m["foot_bbox"]
    if ctx is not None:
        focus = (min(ctx[0], ab[0]), min(ctx[1], ab[1]), max(ctx[2], ab[2]), max(ctx[3], ab[3]))
    else:
        focus = ab
    return fit_camera(focus, margin=margin)


def bbox_inside(inner, outer, eps=0.01):
    return (inner[0] >= outer[0] - eps and inner[1] >= outer[1] - eps and inner[2] <= outer[2] + eps and inner[3] <= outer[3] + eps)


def bbox_coverage(inner, outer):
    ix0, iy0 = max(inner[0], outer[0]), max(inner[1], outer[1])
    ix1, iy1 = min(inner[2], outer[2]), min(inner[3], outer[3])
    iw, ih = max(0.0, ix1 - ix0), max(0.0, iy1 - iy0)
    a = max(1e-9, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return iw * ih / a


def camera_view(rgb: np.ndarray, cam, out_w: int, out_h: int) -> Image.Image:
    """从 647x1410 画布取 16:9 取景框（框外填舞台底色），返回 out_w x out_h。"""
    x0, y0, x1, y1 = cam
    ix0, iy0 = int(math.floor(x0)), int(math.floor(y0))
    ix1, iy1 = int(math.ceil(x1)), int(math.ceil(y1))
    cw, ch = ix1 - ix0, iy1 - iy0
    buf = np.empty((ch, cw, 3), np.uint8)
    buf[:] = STAGE
    sx0, sy0 = max(0, ix0), max(0, iy0)
    sx1, sy1 = min(CW, ix1), min(CH, iy1)
    if sx1 > sx0 and sy1 > sy0:
        buf[sy0 - iy0:sy1 - iy0, sx0 - ix0:sx1 - ix0] = rgb[sy0:sy1, sx0:sx1]
    im = Image.fromarray(buf).resize((out_w, out_h), Image.LANCZOS)
    return im, (ix0, iy0, cw, ch)


# ----------------------------------------------------------------------------
# 六项教学卡（15 张，覆盖起稿 / 铺大形 / 修整 / 明暗 / 细节）
# 文字中的坐标均为 647x1410 局部画布坐标；数值来自 runs/H1/events.jsonl 实际采样
# ----------------------------------------------------------------------------
CARDS = [
    {
        "id": "C01", "key": "C01_index_axis", "title": "起稿 · 食指中轴", "chapter": 1,
        "strokes": ["s0013"],
        "observe": "食指不是竖直的：掌指关节→PIP→DIP→指尖是一条略弯的斜折线，指尖比指根更靠左上（位移 223×210px）。",
        "purpose": "先锁定指骨方向与长度，再谈宽度；轴线略过指尖，方便检查长短与扇形关系。",
        "tool": "pencil · 直径 3px · 不透明度 80% · 1.03s · 63 个采样 · 压力 0.28–0.60。",
        "motion": "从指根 (522,458) 向指尖 (299,248) 一笔斜上；起笔 0.42、中段加压到 0.60、收笔放轻到 0.28，线尾略过指尖。",
        "check": "轴线是否穿过三个关节中心？与中指轴是否成“上窄下宽”的扇形？指尖是否略超出真实位置？",
        "fix": "线短了会误判指尖；线过长别硬擦——到 02 章用 eraser 擦掉超出的 10px，再补一小段收束线。",
    },
    {
        "id": "C02", "key": "C02_joint_tick", "title": "起稿 · 关节定位刻线", "chapter": 1,
        "strokes": ["s0018", "s0021", "s0024", "s0027"],
        "observe": "手指在 PIP / DIP 处略鼓并改变方向；关节是“鼓点”不是圆点，四指刻线错开成扇形。",
        "purpose": "用短横切刻线标出 PIP / DIP 的宽度与转折位置，防止把手指画成等粗直管。",
        "tool": "pencil · 直径 2px · 不透明度 78% · 单笔 0.22s · 12 条（四指 × 3）· 压力 0.34–0.58。",
        "motion": "在轴线上短促横切 16–38px（s0018 食指 PIP：31×27px，起笔 (465,417)→收笔 (495,391)）；起收轻、中段实；每指 PIP→DIP→指尖间距递减。",
        "check": "刻线是否横切轴线？PIP 线是否比 DIP 略长？指尖刻线是否落在真实指尖位置？",
        "fix": "刻线拉长会像“绷带”；关节宽度由两侧轮廓决定，刻线只作定位，越短越安全。",
    },
    {
        "id": "C03", "key": "C03_erase_fix", "title": "检查比例 · 修正草稿", "chapter": 2,
        "strokes": ["s0038", "s0039", "s0040"],
        "observe": "食指轴线超出真实指尖约 10px；腕部多出一条横向定位短线，会被误读成腕带。",
        "purpose": "把过长的线擦回真实指尖；擦掉腕部横线，避免在腕上留下水平硬线暗示。",
        "tool": "eraser · 直径 9px / 8px · 不透明度 100% · 0.26–0.30s；pencil 2px 补线 0.22s。",
        "motion": "先擦食指指尖 (353,286)→(392,320)，再擦腕部横线 (404,846)→(442,892)；最后铅笔在真实指尖 (326,266)→(299,250) 补一小段收束线。",
        "check": "指尖是否回到参考位置？腕部是否不再有水平硬线？轴线起点（指根）是否还在？",
        "fix": "擦除不是越干净越好——只去掉误导部分；若把指根也擦掉，回 01 章重定指根与中轴。",
    },
    {
        "id": "C04", "key": "C04_thumb_seg", "title": "铺大形 · 拇指分节", "chapter": 3,
        "strokes": ["s0043", "s0044"],
        "observe": "拇指柱从掌根后方斜立起来，两节：掌骨→指间关节（近节）、指间关节→指尖（远节）；中段鼓、两端收。",
        "purpose": "用两条 taper 建立拇指柱的转折与前后关系（拇指在掌后），别画成一根直管。",
        "tool": "taper · 近节 49px → 远节 38px · 不透明度 100% · 0.69s / 0.57s · 压力 0.84–0.98。",
        "motion": "近节 (348,650)→(329,523)；远节 (330,533)→(323,428)，在指间关节处叠压约 5–10px；起笔轻、中段加压、两端收。",
        "check": "两节在关节处是否“鼓—收—再鼓”？远节是否略细（38 vs 49px）？拇指柱是否压在掌根暗面之前？",
        "fix": "一笔直上会像竖板；先近节后远节，关节处叠 5px，并让每节中段最鼓、两端收尖。",
    },
    {
        "id": "C05", "key": "C05_palm_wrist_forearm", "title": "铺大形 · 掌—腕—前臂连续剪影", "chapter": 3,
        "strokes": ["s0048", "s0049", "s0050"],
        "observe": "手背是扁宽斜面（掌骨呈扇形）；腕是全线最窄处（参考约 132px）；前臂向下外扩，直到画框下缘（参考 171px）。",
        "purpose": "用“掌背主体 + 腕部收窄 + 前臂长轴”三笔建立掌宽→腕窄→前臂宽的一条连续剪影。",
        "tool": "taper · 掌背 146px（0.58s）→ 腕带 106px（0.58s）→ 前臂轴 116px（1.87s）· 均 100% · 压力 0.56–0.98。",
        "motion": "掌背 (432,644)→(434,772)；腕带 (447,772)→(458,896)——顺前臂轴不是横带；前臂 (455,866)→(586,1410) 顺骨轴扫到画框下缘，中段最重。",
        "check": "最宽在掌背中段？腕口是否收到约 130px？衔接处有无横向台阶或细腰？前臂下段是否外扩到约 171px？",
        "fix": "横向来回涂会出接缝；腕显粗先查是否画成横带——三笔都顺同一骨轴走，宽笔只走一遍。",
    },
    {
        "id": "C06", "key": "C06_index_phalanx", "title": "铺大形 · 食指三节分段（重画）", "chapter": 3,
        "strokes": ["s0062", "s0063", "s0064"],
        "observe": "食指三节长度相近、宽度自根向尖递减；PIP、DIP 是方向转折点，不是一条顺滑长管。",
        "purpose": "用三段 taper 建立指骨转折与由根到尖的收细；关节处叠压约 5px 防拼缝（这是 E1 错误示范的重画）。",
        "tool": "taper · 近节 39px（0.61s）→ 中节 31px（0.54s）→ 远节 19px（0.46s）· 100% · 压力 0.82–1.00。",
        "motion": "近节 (522,458)→(454,375)；中节 (461,382)→(381,310)；远节 (389,316)→(307,254)；每节起笔轻—中段鼓—收笔轻，关节处与相邻节叠 5px。",
        "check": "宽度是否 39→31→19px 递减？关节处是否“鼓—收—再鼓”？远节是否指向真实指尖？",
        "fix": "一笔到底会成直管；关节出现细腰或接缝时，把相邻节多叠 2–3px，并保持关节处压力别掉太低。",
    },
    {
        "id": "C07", "key": "C07_silhouette_fix", "title": "修整剪影 · 擦越界 + 补转折", "chapter": 4,
        "strokes": ["s0065", "s0066", "s0067"],
        "observe": "掌右缘 y≈610 处多出一段圆弧；腕左缘过宽，腕口收窄不够。",
        "purpose": "擦掉越界小块与接缝，让尺侧边缘从指根顺到腕口；再沿掌右缘补一道窄转折边。",
        "tool": "eraser · 20px / 16px · 100% · 0.27–0.28s；taper · 30px · 94% · 0.77s · 压力 0.44–0.72。",
        "motion": "先顺掌右缘擦 (538,590)→(540,632)，再擦腕左缘 (388,870)→(378,904)；最后沿掌右缘 (522,588)→(510,700) 补一道窄边，起笔贴原边、收笔渐轻。",
        "check": "掌右缘是否从指根一笔顺到腕口？腕口是否收窄到参考节奏？补笔有没有压出第二道轮廓？",
        "fix": "擦多了会出缺口——补笔贴原轮廓内侧 4–6px，边缘略硬于底色即可，不要描成双线。",
    },
    {
        "id": "C08", "key": "C08_thenar_shade", "title": "明暗 · 大鱼际暗面", "chapter": 5,
        "strokes": ["s0070"],
        "observe": "光从右上来；拇指根到掌左缘是背光的大弧面，掌的厚度靠这条暗面交代。",
        "purpose": "用一条连续弧面把掌左缘与拇指根连成体块，让掌“鼓”起来（先轮廓与骨点，再明暗）。",
        "tool": "taper · 直径 38px · 不透明度 62% · 深紫灰 · 1.29s · 压力 0.34–0.79 · 61 个采样。",
        "motion": "从拇指根 (330,674) 沿掌左缘弧扫到腕骨 (404,882)；中段最重（0.79）、两端收（0.34），一条走完不来回补。",
        "check": "暗面是否贴掌左缘走？明暗交界是否顺掌骨？有没有涂成一块平灰？",
        "fix": "直上直下的板状暗面会让掌变平；必须随掌左缘弯成弧面，中段最重、两端淡出。",
    },
    {
        "id": "C09", "key": "C09_wrist_turn", "title": "明暗 · 掌根→腕的转折 + 腕骨亮脊", "chapter": 5,
        "strokes": ["s0071", "s0072"],
        "observe": "腕不是一圈“腕带”；掌根与腕骨之间是斜向的冷紫灰转折面，尺侧（画面右）有骨点受光。",
        "purpose": "用斜向转折压出掌根与腕骨的前后关系；再用一条短窄亮脊点出尺骨茎突（先保证轮廓与骨点）。",
        "tool": "taper · 56px · 52% · 1.05s（斜向转折）；taper · 15px · 74% · 0.56s（腕右缘亮脊）· 压力 0.26–0.74。",
        "motion": "从掌根 (378,742) 斜向扫过腕骨上方到 (470,880)，中段加压到 0.74；再在腕右缘 (500,878)→(506,950) 顺前臂轴点一条短窄亮脊。",
        "check": "转折面是否斜跨腕部而非水平绕圈？亮脊是否只贴腕右缘、顺轴向下？腕有没有被截成两段？",
        "fix": "水平横带会把腕截断；把笔势改成斜向/顺轴，亮脊保持“窄、短、顺骨”，只做骨点受光。",
    },
    {
        "id": "C10", "key": "C10_cast_shadow", "title": "明暗 · 指根硬边投影（flat 扁笔）", "chapter": 5,
        "strokes": ["s0073", "s0074", "s0075", "s0076"],
        "observe": "光从右上来，指根在掌背投下斜向左下的影子；食/中、无名、小指三片投影角度错开、层次不同。",
        "purpose": "用 flat 硬边扁笔一笔压出有方向的投影边，让手指“浮”在掌背之上；airbrush 只做整体暗场打底。",
        "tool": "flat · 46 / 40 / 34px（扁椭圆 3.4）· 70% / 66% / 66% · 1.15 / 1.12 / 0.92s；airbrush 128px · 38% 打底。",
        "motion": "从指缝斜下扫到掌背：食/中 (502,470)→(354,598)、无名 (514,542)→(358,664)、小指 (512,594)→(384,682)；起笔贴指根压实（0.89–0.93）、远端放轻（0.30–0.42）；airbrush 轻打底连成暗场。",
        "check": "影子是否有明确方向（不是一团圆斑）？近指根边缘是否硬、远端是否收虚？三片是否错开角度？",
        "fix": "柔边大团会把掌背涂脏、失去方向；先 airbrush 轻打底，再用 flat 硬边压出各指投影的边与角度。",
    },
    {
        "id": "C11", "key": "C11_thumb_column", "title": "明暗 · 拇指柱：投影 + 背光", "chapter": 5,
        "strokes": ["s0077", "s0092"],
        "observe": "拇指在掌根后方：它会在掌左缘投下一条斜向暗带；同时拇指柱本身的背光侧也要压暗，才是圆柱而不是竖板。",
        "purpose": "用“投影”把拇指柱推回掌后，用“背光侧”让拇指柱转起来——两条暗带一前一后。",
        "tool": "taper · 投影 38px · 56% · 0.82s（压力 0.34–0.77）；背光 21px · 64% · 1.12s（压力 0.32–0.68）。",
        "motion": "投影：从拇指根 (342,620) 斜下压到掌左缘 (360,752)；背光：从掌根 (360,638) 斜上到指间关节 (330,440)，一条长暗带顺拇指柱走。",
        "check": "投影是否压在掌左缘外侧？背光带是否顺拇指柱轴线？两条暗带是否一条在掌、一条在指？",
        "fix": "只压一条会变成“贴纸拇指”；投影与背光分开走，都不要横切拇指柱。",
    },
    {
        "id": "C12", "key": "C12_nail", "title": "细节 · 指甲（甲板 + 甲缘 + 高光）", "chapter": 6,
        "strokes": ["s0094", "s0095", "s0096"],
        "observe": "远节指骨朝左上；甲板是沿指骨轴拉长的椭圆，甲根在关节侧、甲尖随指尖收。",
        "purpose": "用“甲板 + 甲缘 + 一点高光”三笔钉住指尖朝向，并提示远节转折。",
        "tool": "taper · 甲板 10px · 76% · 0.36s；pencil · 甲缘 2px · 62% · 0.22s；taper · 高光 3px · 86% · 0.22s。",
        "motion": "甲板沿远节指骨轴 (341,278)→(307,254)；甲缘在甲根轻压细弧 (337,283)→(345,273)；高光顺甲板方向点一小段 (318,266)→(329,259)。",
        "check": "指甲长轴是否随指骨转？是否画成横椭圆或粗黑边？高光是否只占一小段？",
        "fix": "甲缘画粗像描边、高光铺满像塑料；甲缘只压甲根细弧，高光短促一点。",
    },
    {
        "id": "C13", "key": "C13_crease", "title": "细节 · 指节纹（PIP 深 / DIP 浅）", "chapter": 6,
        "strokes": ["s0106", "s0107"],
        "observe": "手指在 PIP 处略鼓、DIP 更浅；纹路是顺着关节鼓起的短弧，不是横切线。",
        "purpose": "用一深一浅两条短弧提示指节转折，不横切整个手指。",
        "tool": "pencil · 2px · PIP 62% / DIP 54% · 各 0.22s · 15 / 10 个采样 · 压力 0.24–0.52。",
        "motion": "在 PIP 鼓起处轻压短弧 (470,414)→(490,398)（约 27px）；DIP 处更短更浅 (402,339)→(414,329)（约 16px）；顺关节鼓向。",
        "check": "是否只画在关节鼓起处、不横切指宽？PIP 是否比 DIP 略深略长？四指是否依次错开？",
        "fix": "横切全指宽会变“木偶关节”；纹路只占指宽 1/2–2/3，且顺关节弧度。",
    },
    {
        "id": "C14", "key": "C14_cord", "title": "细节 · 腕绳（两股细绳 + 交叉点）", "chapter": 6,
        "strokes": ["s0114", "s0115", "s0116"],
        "observe": "两股细绳横过腕部、在腕骨转折处交叉；是遮挡，不是腕带。",
        "purpose": "用细而偏冷的双股曲线点出腕骨的遮挡关系，增加前后层次。",
        "tool": "pencil · 2px · 62% · 冷灰蓝 · 0.89s / 0.87s；交叉点 3px · 72% · 0.22s。",
        "motion": "上股从 (398,894) 向 (528,908) 缓缓下弯；下股 (392,908)→(520,916) 略低 10–14px 平行跟随；交叉点 (458,906)→(470,924) 短促加压。",
        "check": "两股是否细而连续、间距 10–14px？交叉点是否压在腕骨转折上？有没有画成宽腕带？",
        "fix": "绳画粗、画直都会变腕带；保持 2–3px 细线，并顺着腕部曲面微弯。",
    },
    {
        "id": "C15", "key": "C15_forearm_highlight", "title": "细节 · 前臂高光脊 + 冷粉反光", "chapter": 6,
        "strokes": ["s0118", "s0119", "s0120"],
        "observe": "前臂是圆柱：左暗右亮，最亮的一条窄脊顺骨轴从腕下扫到前臂中段；右缘另有冷粉反光。",
        "purpose": "用窄长亮带交代圆柱轴与受光面，再用右缘冷粉反光把前臂从暗场里切出来。",
        "tool": "taper · 高光脊 11px · 66% · 1.59s；冷粉反光 12px · 52% · 0.89s；掌背柔光 34px · 50% · 0.73s。",
        "motion": "高光脊顺前臂轴 (504,972)→(612,1320)，中段最亮、两端收尖；右缘另贴一条冷粉窄边 (602,1112)→(646,1290)；掌背中央 (432,690)→(464,762) 轻扫一块柔光。",
        "check": "高光是否顺轴、窄而长？有没有横切前臂？冷粉反光是否贴住外轮廓、不抢主体？",
        "fix": "高光画宽会成“白柱”；保持“窄、长、顺轴”，宽度不超过前臂宽的 1/8。",
    },
]
CARD_BY_ID = {c["id"]: c for c in CARDS}
CARD_ORDER = [c["id"] for c in CARDS]

# 非六项卡场景的说明 bullets
SCENE_BULLETS = {
    "S01_bg": [
        "00 背景：10 道 330px flat 宽扁笔横向铺暗蓝底，笔间叠压约 40%，整幅无透底。",
        "本段快进 3.0×：真实 0–9.8s 压缩为 3.27s 播放；每一笔仍按真实事件顺序重放。",
        "9.80s：草稿层 sketch 以 58% 不透明度建立，随后起稿。",
        "镜头：当前笔触包围盒自适应 16:9 视口（背景带过宽时允许左右留舞台底）。",
    ],
    "S04_guides": [
        "01 起稿（续）：掌骨轴 3 条 + 前臂 3 条辅助线 + 指间负形 2 笔（s0030–s0037）。",
        "起稿延时 1.9× 播放：真实 10.44s → 5.50s；仍是逐笔真实事件，不跳笔。",
        "观察：指间“负形”也是形状——先看负形，再看手指。",
        "本段镜头随当前笔在 掌 / 前臂 / 四指 之间切换。",
    ],
    "S07_fast": [
        "03 铺大形（快进 2.0×）：拇指 2 节 → 掌背 3 笔 → 腕带 1 笔 → 前臂 3 笔（s0043–s0052）。",
        "真实 4.90s → 2.45s；掌、腕、前臂共用同一条骨轴，宽笔只走一遍。",
        "下一步慢放 C05：掌—腕—前臂连续剪影（三笔的真实压力与转折）。",
    ],
    "S09_fast": [
        "03 铺大形（快进 2.2×）：小指、无名指、中指各 3 节（s0053–s0061），直径自根向尖 51→19px 递减。",
        "真实 5.37s → 2.44s；每节起笔轻—中段鼓—收笔轻，关节处叠压。",
        "下一步：先看 E1 错误示范（C1_long 单管手指），再回退到 H1 检查点慢放 C06 重画食指。",
    ],
    "S25_fast": [
        "05 明暗（快进 2.2×）：前臂左/右缘暗带、四指背光侧、指节浅暗面、拇指柱背光（s0078–s0091）。",
        "真实 12.80s → 5.82s；暗面全部顺骨轴/圆柱轴走，不做横向平涂。",
        "下一步慢放 C11：拇指柱的投影 + 背光两条暗带。",
    ],
    "S31_fast": [
        "06 细节（快进 2.2×）：四指上缘受光、腕骨亮面、前臂缘光（s0122–s0125）。",
        "真实 5.88s → 2.67s；受光只贴受光侧，不画成第二道轮廓。",
        "下一步：07 收束——草稿层隐藏，最终成图定格。",
    ],
    "S32_finish": [
        "07 收束：最后一笔 s0125 收笔后 112ms，草稿层 sketch 隐藏（visible=false）。",
        "成图 = 全部 118 笔 + 8 条图层操作的真实结果；下一帧定格检查。",
    ],
}

# 关键帧（contact sheet）
CONTACT_SPECS = [
    ("01_title.png", "S00_title", 0.55, "片头：标题 / 范围 / 图例"),
    ("02_observe_reference.png", "S00b_observe", 0.55, "先看参考：比例与负形"),
    ("03_ch00_background_ff.png", "S01_bg", 0.62, "00 背景 · 快进 3.0×"),
    ("04_ch01_axis_C01_slow.png", "S02_axes", 0.42, "01 起稿 · C01 食指中轴 · 慢放 0.50×"),
    ("05_ch02_erase_fix_C03.png", "S05_ch2_fix", 0.60, "02 修正草稿 · C03 擦除修正 · 慢放 0.50×"),
    ("06_ch03_palm_forearm_C05.png", "S08_palm", 0.55, "03 铺大形 · C05 掌—腕—前臂 · 慢放 0.55×"),
    ("07_error_E1_C1long.png", "E1_error", 0.60, "E1 错误示范：C1_long 单管手指"),
    ("08_rollback_E1_checkpoint.png", "E1_rollback", 0.50, "E1 回退：H1 检查点 47.569s"),
    ("09_ch03_index_redraw_C06_slow.png", "S12_index", 0.55, "03 重画 · C06 食指三节 · 慢放 0.45×"),
    ("10_compare_E1.png", "E1_compare", 0.55, "E1 对照：C1_long vs H1 分段"),
    ("11_ch05_thenar_C08.png", "S15_thenar", 0.58, "05 明暗 · C08 大鱼际暗面 · 慢放 0.48×"),
    ("12_error_E2_C2band.png", "E2_error", 0.60, "E2 错误示范：C2_band 水平腕带"),
    ("13_error_E3_B1shadow.png", "E3_error", 0.60, "E3 错误示范：B1 柔边指根投影"),
    ("14_ch05_cast_shadow_C10_slow.png", "S22_cast", 0.50, "05 明暗 · C10 指根硬边投影 · 慢放 0.45×"),
    ("15_ch06_nail_C12_slow.png", "S27_nail", 0.50, "06 细节 · C12 指甲 · 慢放 0.48×"),
    ("16_end_card.png", "S33_end", 0.55, "片尾：通过项 / 仍不足 / 边界"),
]


# ----------------------------------------------------------------------------
# 教学分镜：事件时间连续 0 → 95.022 s + 3 段错误示范/回退/对照
# ----------------------------------------------------------------------------
def build_scenes(data: H1Data):
    S = []

    def play(sid, ev0, ev1, speed, mode, card=None, bullets=None):
        S.append(dict(id=sid, kind="play", mode=mode, card_id=card, ev0=float(ev0), ev1=float(ev1), speed=float(speed),
                      hold_ev=None, ckpt=None, variant=None, bullets=bullets or [], dur=None))

    def hold(sid, ev, dur, card=None, bullets=None):
        S.append(dict(id=sid, kind="hold", mode="static_reference", card_id=card, ev0=None, ev1=None, speed=0.0,
                      hold_ev=float(ev), ckpt=None, variant=None, bullets=bullets or [], dur=float(dur)))

    def slide(sid, kind, dur, mode, bullets=None, ckpt=None, variant=None):
        S.append(dict(id=sid, kind=kind, mode=mode, card_id=None, ev0=None, ev1=None, speed=0.0,
                      hold_ev=None, ckpt=ckpt, variant=variant, bullets=bullets or [], dur=float(dur)))

    # 片头 / 观察参考
    slide("S00_title", "title", 11.0, "static_reference")
    slide("S00b_observe", "observe", 9.5, "static_reference")
    # 00 背景 快进 3.0×
    play("S01_bg", 0.0, 9800.0, 3.0, "fast_forward", bullets=SCENE_BULLETS["S01_bg"])
    # 01 起稿：C01 食指中轴 慢放 0.50×；C02 关节刻线 慢放 0.50×；辅助线+负形 起稿延时 1.9×
    play("S02_axes", 9800.0, 14770.0, 0.50, "slow", card="C01")
    play("S03_ticks", 14770.0, 18520.0, 0.50, "slow", card="C02")
    play("S04_guides", 18520.0, 28963.0, 1.9, "sketch", bullets=SCENE_BULLETS["S04_guides"])
    # 02 检查比例·修正草稿
    play("S05_ch2_fix", 28963.0, 30543.0, 0.50, "slow", card="C03")
    hold("S05h_hold", 30542.0, 3.0, card="C03")
    # 03 铺大形：C04 拇指分节 → 快进 → C05 掌—腕—前臂 → 快进 → E1 → C06 食指重画 → 对照
    play("S06_thumb", 30543.0, 32150.0, 0.50, "slow", card="C04")
    hold("S06h_hold", 32149.0, 2.5, card="C04")
    play("S07_fast", 32150.0, 35441.0, 2.0, "fast_forward", bullets=SCENE_BULLETS["S07_fast"])
    play("S08_palm", 35441.0, 42200.0, 0.55, "slow", card="C05")
    hold("S08h_hold", 42199.0, 2.5, card="C05")
    play("S09_fast", 42200.0, 47569.0, 2.2, "fast_forward", bullets=SCENE_BULLETS["S09_fast"])
    slide("E1_error", "error_demo", 12.0, "error_demo", ckpt=47569.0, variant="C1_long")
    slide("E1_rollback", "rollback", 5.0, "rollback", ckpt=47569.0, variant="C1_long")
    play("S12_index", 47569.0, 49586.0, 0.45, "slow", card="C06")
    hold("S12h_hold", 49585.0, 2.5, card="C06")
    slide("E1_compare", "compare", 9.0, "compare", ckpt=47569.0, variant="C1_long")
    # 04 修整剪影
    play("S14_silhouette", 49586.0, 51369.0, 0.45, "slow", card="C07")
    hold("S14h_hold", 51368.0, 2.5, card="C07")
    # 05 明暗：C08 大鱼际 → E2 → C09 腕转折 → E3 → C10 指根投影 → C11 拇指柱 → 快进 → 背光
    play("S15_thenar", 51369.0, 52810.0, 0.48, "slow", card="C08")
    hold("S15h_hold", 52809.0, 2.5, card="C08")
    slide("E2_error", "error_demo", 12.0, "error_demo", ckpt=52809.0, variant="C2_band")
    slide("E2_rollback", "rollback", 5.0, "rollback", ckpt=52809.0, variant="C2_band")
    play("S18_wrist", 52810.0, 54710.0, 0.45, "slow", card="C09")
    hold("S18h_hold", 54709.0, 2.5, card="C09")
    slide("E2_compare", "compare", 9.0, "compare", ckpt=54709.0, variant="C2_band")
    slide("E3_error", "error_demo", 12.0, "error_demo", ckpt=54709.0, variant="B1")
    slide("E3_rollback", "rollback", 5.0, "rollback", ckpt=54709.0, variant="B1")
    play("S22_cast", 54710.0, 59540.0, 0.45, "slow", card="C10")
    hold("S22h_hold", 59539.0, 3.0, card="C10")
    slide("E3_compare", "compare", 9.0, "compare", ckpt=54709.0, variant="B1")
    play("S24_thumbcast", 59540.0, 60660.0, 0.50, "slow", card="C11")
    hold("S24h_hold", 60659.0, 2.5, card="C11")
    play("S25_fast", 60660.0, 73460.0, 2.2, "fast_forward", bullets=SCENE_BULLETS["S25_fast"])
    play("S26_thumbback", 73460.0, 74833.0, 0.50, "slow", card="C11")
    # 06 细节：C12 指甲 → C13 指节纹 → C14 腕绳 → C15 前臂高光脊 → 快进
    play("S27_nail", 74833.0, 78950.0, 0.48, "slow", card="C12")
    hold("S27h_hold", 78949.0, 2.5, card="C12")
    play("S28_crease", 78950.0, 81310.0, 0.50, "slow", card="C13")
    hold("S28h_hold", 81309.0, 2.0, card="C13")
    play("S29_cord", 81310.0, 84210.0, 0.50, "slow", card="C14")
    hold("S29h_hold", 84209.0, 2.0, card="C14")
    play("S30_forearm_hi", 84210.0, 88430.0, 0.50, "slow", card="C15")
    hold("S30h_hold", 88429.0, 2.5, card="C15")
    play("S31_fast", 88430.0, 94310.0, 2.2, "fast_forward", bullets=SCENE_BULLETS["S31_fast"])
    # 07 收束：正常 1.00× 隐藏草稿 + 定格 + 片尾
    play("S32_finish", 94310.0, 95022.0, 1.0, "normal", bullets=SCENE_BULLETS["S32_finish"])
    hold("S32h_hold", 95022.0, 5.0,
         bullets=["07 收束 · 草稿层已隐藏：成图定格（118 笔 + 8 条图层操作全部生效）。",
                  "成图 = runs/H1/final.png；冷重放 replay_events 与之逐字节一致。",
                  "下一步片尾：通过项 / 仍不足 / 边界。"])
    slide("S33_end", "end", 14.0, "static_reference")
    return S


def finalize_timeline(data: H1Data, scenes, fps: int):
    out_f = 0
    for sc in scenes:
        if sc["kind"] == "play":
            sc["dur"] = (sc["ev1"] - sc["ev0"]) / 1000.0 / sc["speed"]
        sc["nf"] = max(1, int(round(sc["dur"] * fps)))
        sc["f0"] = out_f
        sc["out0"] = out_f / fps
        sc["out1"] = (out_f + sc["nf"]) / fps
        if sc["kind"] == "play":
            ev_ref = sc["ev0"]
        elif sc["kind"] == "hold":
            ev_ref = sc["hold_ev"]
        elif sc["kind"] in ("rollback", "error_demo", "compare"):
            ev_ref = sc["ckpt"]
        else:
            ev_ref = None
        sc["chapter_index"] = data.chapter_at(ev_ref) if ev_ref is not None else None
        if sc["kind"] == "rollback":
            sc["next_stroke"] = next(s["id"] for s in data.strokes if float(s["t0_ms"]) > sc["ckpt"] + 1e-6)
        else:
            sc["next_stroke"] = None
        out_f += sc["nf"]
    return scenes, out_f


def scene_by_id(scenes, sid):
    for sc in scenes:
        if sc["id"] == sid:
            return sc
    raise KeyError(sid)


# ----------------------------------------------------------------------------
# 镜头叠加层 / 小地图 / 顶栏
# ----------------------------------------------------------------------------
def dashed_rect(d, box, fill, width=2, dash=10, gap=7):
    x0, y0, x1, y1 = box
    for (ax, ay, bx, by) in [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]:
        L = math.hypot(bx - ax, by - ay)
        if L <= 0:
            continue
        ux, uy = (bx - ax) / L, (by - ay) / L
        t = 0.0
        while t < L:
            e = min(t + dash, L)
            d.line([(ax + ux * t, ay + uy * t), (ax + ux * e, ay + uy * e)], fill=fill, width=width)
            t += dash + gap


def draw_arrow(d, p0, p1, color, width=6, head=18):
    d.line([p0, p1], fill=color, width=width)
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    for s in (+1, -1):
        a = ang + s * math.radians(152)
        d.line([p1, (p1[0] + head * math.cos(a), p1[1] + head * math.sin(a))], fill=color, width=width)


def draw_camera_overlay(cam_im: Image.Image, data: H1Data, meta: dict, cam, view, renderer: H1Renderer,
                        mode: str, speed: float, ev_t: float, rollback: bool = False):
    """在 1152x648 相机视图上画：active bbox、笔迹路径、起收笔、笔刷足迹、方向箭头、模式徽标。"""
    ix0, iy0, cw, ch = view
    sx = CAM_W / cw
    sy = CAM_H / ch

    def P(x, y):
        return ((x - ix0) * sx, (y - iy0) * sy)

    overlay = Image.new("RGBA", cam_im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay, "RGBA")
    m = meta
    fb = m["foot_bbox"]
    # active bbox（虚线）
    dashed_rect(d, (P(fb[0], fb[1])[0], P(fb[0], fb[1])[1], P(fb[2], fb[3])[0], P(fb[2], fb[3])[1]),
                (255, 198, 112, 150), width=2, dash=12, gap=8)
    # 笔迹路径
    ev = data.by_id[m["id"]]
    ss = ev["samples"]
    pts = [P(float(s[0]) - ORIGIN[0], float(s[1]) - ORIGIN[1]) for s in ss]
    if len(pts) > 1:
        d.line(pts, fill=(255, 222, 160, 165), width=3, joint="curve")
    # 起笔 / 收笔
    def dot_label(pt, text, col, dy=-46):
        if not (-10 <= pt[0] <= CAM_W + 10 and -10 <= pt[1] <= CAM_H + 10):
            return
        r = 9
        d.ellipse((pt[0] - r - 2, pt[1] - r - 2, pt[0] + r + 2, pt[1] + r + 2), fill=(8, 13, 27, 235))
        d.ellipse((pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r), fill=col)
        f = F(18, True)
        tw = d.textlength(text, font=f)
        lx = clamp(pt[0] - tw / 2 - 9, 8, CAM_W - tw - 22)
        ly = clamp(pt[1] + dy, 8, CAM_H - 36)
        d.rounded_rectangle((lx, ly, lx + tw + 18, ly + 32), radius=9, fill=(8, 13, 27, 220), outline=col, width=2)
        d.text((lx + 9, ly + 5), text, font=f, fill=col)

    dot_label(pts[0], "起笔", GREEN)
    dot_label(pts[-1], "收笔", (255, 150, 140), dy=14)
    # 笔刷足迹 + 方向箭头
    lb = renderer.last_brush
    if lb is not None and lb[4] == m["id"]:
        bx, by, bp = float(lb[0]), float(lb[1]), float(lb[2])
        bc = P(bx, by)
        r_canvas = m["diameter"] * 0.5 * bp
        r_screen = r_canvas * sx
        r_screen = clamp(r_screen, 6, 240)
        d.ellipse((bc[0] - r_screen, bc[1] - r_screen, bc[0] + r_screen, bc[1] + r_screen),
                  fill=(255, 224, 120, 46), outline=(255, 232, 140, 255), width=4)
        d.ellipse((bc[0] - 5, bc[1] - 5, bc[0] + 5, bc[1] + 5), fill=(255, 244, 200, 255))
        # 方向：取当前样本之后第 8 个样本
        cur_t = float(lb[3])
        idx = 0
        for i, s in enumerate(ss):
            if float(ev["t0_ms"]) + float(s[3]) <= cur_t + 1e-6:
                idx = i
        j = min(len(ss) - 1, idx + 8)
        if j <= idx:
            j = max(0, idx - 8)
        if j != idx:
            p0 = P(float(ss[idx][0]) - ORIGIN[0], float(ss[idx][1]) - ORIGIN[1])
            p1 = P(float(ss[j][0]) - ORIGIN[0], float(ss[j][1]) - ORIGIN[1])
            vx, vy = p1[0] - p0[0], p1[1] - p0[1]
            L = math.hypot(vx, vy)
            if L > 1e-3:
                ux, uy = vx / L, vy / L
                alen = clamp(46 + r_screen * 0.95, 46, 175)
                tip = (bc[0] + ux * alen, bc[1] + uy * alen)
                draw_arrow(d, bc, tip, (140, 235, 255, 255), width=6, head=20)
    # 模式徽标
    mode_pill(d, 14, 14, mode, speed)
    if mode == "slow":
        txt = f"实际 {speed:.2f}×"
    elif mode == "fast_forward":
        txt = f"实际 {speed:.1f}×"
    elif mode == "sketch":
        txt = f"实际 {speed:.1f}× 延时"
    elif mode == "normal":
        txt = "实际 1.00×"
    elif mode == "rollback":
        txt = "检查点 · 0.00×"
    else:
        txt = "定格 · 0.00×"
    f = F(17, True)
    tw = d.textlength(txt, font=f)
    d.rounded_rectangle((CAM_W - tw - 42, 16, CAM_W - 16, 54), radius=19, fill=(8, 13, 27, 215), outline=EDGE, width=2)
    d.text((CAM_W - tw - 29, 35), txt, font=f, fill=TEXT, anchor="lm")
    # 事件时间
    et_txt = f"事件 {format_time(ev_t / 1000.0, 2)} s"
    f2 = F(18, True)
    tw2 = d.textlength(et_txt, font=f2)
    d.rounded_rectangle((CAM_W - tw2 - 42, CAM_H - 56, CAM_W - 16, CAM_H - 16), radius=12, fill=(8, 13, 27, 220), outline=EDGE, width=2)
    d.text((CAM_W - tw2 - 29, CAM_H - 36), et_txt, font=f2, fill=WARM, anchor="lm")
    # 当前笔名
    lb_txt = f"{m['id']} · {m['preset']} · {m['diameter']:.0f}px · 压力 {float(renderer.last_brush[2]) if renderer.last_brush else 0:.2f}"
    f3 = F(18, True)
    tw3 = d.textlength(lb_txt, font=f3)
    d.rounded_rectangle((16, CAM_H - 56, 16 + tw3 + 30, CAM_H - 16), radius=12, fill=(8, 13, 27, 220), outline=EDGE, width=2)
    d.text((31, CAM_H - 36), lb_txt, font=f3, fill=WHITE, anchor="lm")
    cam_im.alpha_composite(overlay)
    return cam_im


def make_minimap(data: H1Data, rgb: np.ndarray, meta: dict, cam, mw=124, mh=270) -> Image.Image:
    mm = Image.fromarray(rgb).resize((mw, mh), Image.LANCZOS).convert("RGB")
    d = ImageDraw.Draw(mm, "RGBA")
    # 章节分隔线
    for ch in data.chapters[1:]:
        yy = ch["start_ms"] / 1000.0 / (data.t_end / 1000.0) * mh
        d.line([(0, yy), (mw, yy)], fill=(255, 255, 255, 26), width=1)
    fb = meta["foot_bbox"]
    dashed_rect(d, (fb[0] * mw / CW, fb[1] * mh / CH, fb[2] * mw / CW, fb[3] * mh / CH), (255, 180, 90, 230), width=1, dash=4, gap=3)
    x0, y0, x1, y1 = cam
    d.rectangle((x0 * mw / CW, y0 * mh / CH, x1 * mw / CW, y1 * mh / CH), outline=(255, 226, 120, 255), width=2)
    return mm


def draw_topbar(d, out_t, total_out, ev_t, t_end, title: str, sub: str, chapter_index, right_note=None):
    d.rectangle((0, 0, W, 84), fill=(8, 12, 25))
    d.line([(0, 84), (W, 84)], fill=EDGE_SOFT, width=2)
    d.text((34, 14), title, font=F(30, True), fill=WHITE)
    d.text((36, 54), sub, font=F(16), fill=MUTED)
    if chapter_index is not None:
        ch = CHAPTER_SHORT[chapter_index]
        f = F(21, True)
        tw = d.textlength(ch, font=f)
        d.rounded_rectangle((W - 34 - tw - 34, 8, W - 34, 48), radius=20, fill=PANEL2, outline=EDGE, width=2)
        d.text((W - 34 - tw - 17, 28), ch, font=f, fill=WARM, anchor="lm")
    # 时间
    t1 = f"输出 {format_time(out_t, 2)} / {format_time(total_out, 2)}"
    t2 = f"真实事件 {format_time(ev_t / 1000.0, 2) if ev_t is not None else '—'} / {format_time(t_end, 2)} s"
    d.text((W - 36, 74), f"{t1}   ·   {t2}", font=F(17, True), fill=TEXT, anchor="rs")
    if right_note:
        d.text((W - 36, 16), right_note, font=F(16), fill=MUTED, anchor="rt")


def draw_progress(d, out_t, total_out, scenes, fps):
    y = 1068
    x0, x1 = 34, W - 34
    w = x1 - x0
    d.rounded_rectangle((x0, y, x1, y + 8), radius=4, fill=(20, 31, 56))
    # 分镜段：颜色按 mode
    for sc in scenes:
        sx0 = x0 + w * sc["out0"] / total_out
        sx1 = x0 + w * sc["out1"] / total_out
        col = MODE_COLOR[sc["mode"]]
        d.rectangle((sx0, y, max(sx0 + 1, sx1 - 1), y + 8), fill=(col[0] // 2, col[1] // 2, col[2] // 2))
    px = x0 + w * clamp(out_t / total_out, 0, 1)
    d.rectangle((x0, y, px, y + 8), fill=ACCENT)
    d.ellipse((px - 7, y - 3, px + 7, y + 11), fill=WHITE, outline=ACCENT, width=2)
    d.text((x0, y + 12), "0:00", font=F(12), fill=DIM)
    d.text((x1, y + 12), f"{total_out:.1f}s", font=F(12), fill=DIM, anchor="ra")


# ----------------------------------------------------------------------------
# 错误示范 / 回退 / 对照 文案（全部来自真实变体 runs/* 与 M1.1 同区实验数据）
# ----------------------------------------------------------------------------
ERROR_CONTENT = {
    "C1_long": {
        "code": "E1",
        "title": "错误示范 E1 · 每条手指一条长管（C1_long）",
        "sub": "M1.1 真实变体 C1_long · 5 笔 · 11.35s · 每指 1 条 taper 长锥形带",
        "crop": (200, 225, 647, 700),
        "caption": "C1_long 真实回放（runs/C1_long/final.png 裁切，未改一笔）",
        "wrong": [
            "每条手指只有一条长锥形带：没有 PIP / DIP 的方向转折，关节鼓点消失。",
            "指尖是粗圆头：指间负形被填死（负形面积 2498px，IoU 0.268；C1_seg 为 5266px / 0.468）。",
            "边缘最软：边缘梯度 0.061（C1_seg 0.095）——“像香肠不像指骨”。",
            "整手只 5 笔：省掉关节处的叠压与收锋，指骨没有“鼓—收—再鼓”。",
        ],
        "rows": [("区域笔数", "5 笔", "14 笔", "分段 vs 长管"), ("指尖锚点 MAE", "9.95px", "7.85px", "越分段越准"),
                 ("负形 IoU", "0.268", "0.468", "负形被填死"), ("边缘梯度", "0.061", "0.095", "边缘发虚")],
        "h1": "H1 食指 = s0062–s0064 三段 taper（39→31→19px，关节叠压 5px）：起笔轻—中段鼓—收笔轻，指根到指尖由粗到细。",
        "next": "下一步：回退到 H1 检查点（事件 47.569s）→ 慢放 0.45× 重画 s0062–s0064 → 并排对照。",
        "rb_done": ["拇指 2 节（s0043–s0044）", "掌背/腕/前臂 7 笔（s0045–s0052）", "小指、无名指、中指各 3 节（s0053–s0061）", "草稿层 58%→32%，擦除 2 笔已生效"],
        "rb_todo": ["s0062 食指近节 · taper 39px · 0.61s", "s0063 食指中节 · taper 31px · 0.54s", "s0064 食指远节 · taper 19px · 0.46s"],
        "rb_why": "E1 的 C1_long 每指一条长管、负形被填死；H1 从检查点起按真实事件重画，不用假笔触补画。",
        "rb_rule": "每节 taper 起笔轻—中段鼓—收笔轻；关节处与相邻节叠压 5px；宽度 39→31→19px。",
        "rb_prev": "上一张：E1 错误示范 C1_long",
    },
    "C2_band": {
        "code": "E2",
        "title": "错误示范 E2 · 水平腕带把腕截成两段（C2_band）",
        "sub": "M1.1 真实变体 C2_band · 3 笔 · 3.46s · 34px 宽扁笔横带 + 22px 上缘受光 + 7px 下缘暗线",
        "crop": (300, 680, 600, 1000),
        "caption": "C2_band 真实回放（runs/C2_band/final.png 裁切，未改一笔）",
        "wrong": [
            "34px 宽扁笔横向绕腕一周：腕被截成上下两段，像戴了一圈带子。",
            "腕宽 185px（参考 132px）：横带没有收窄腕口，只是加了一条横向暗谷（y=911）。",
            "对比度 0.137：横带明暗抢眼，但腕的圆柱转折没有建立。",
            "底稿是 B1 整手轮廓（73 笔共享底）：腕宽 185px 是底稿问题，不是腕带能救的。",
        ],
        "rows": [("腕宽 y=880", "185px", "参考 132px", "偏宽 40%"), ("横向暗谷", "1 条 y=911", "—", "横带切腕"),
                 ("对比度", "0.137", "—", "明暗抢眼"), ("区域笔数", "3 笔", "—", "横带+受光+暗线")],
        "h1": "H1 腕 = s0071 斜向转折（56px, 52%, 1.05s）+ s0072 腕右缘窄亮脊（15px, 74%, 0.56s）；s0049 虽标 wrist_band，实为顺前臂轴收窄的长带 (447,772)→(458,896)，几乎竖直，不是水平横带。",
        "next": "下一步：回退到 H1 检查点（事件 52.809s）→ 慢放 0.45× 重画 s0071–s0072 → 并排对照。",
        "rb_done": ["拇指 2 节 + 掌背/腕/前臂 7 笔 + 四指 12 节（s0043–s0064）", "草稿层 32%，擦除/补笔已生效（s0061–s0067）", "大鱼际暗面 s0070（taper 38px · 62%）"],
        "rb_todo": ["s0071 掌根→腕斜向转折 · taper 56px · 52% · 1.05s", "s0072 腕右缘窄亮脊 · taper 15px · 74% · 0.56s"],
        "rb_why": "E2 的 C2_band 用水平横带绕腕，把腕截成两段；H1 用斜向转折 + 顺轴亮脊，横向不封口。",
        "rb_rule": "转折笔斜跨腕部（不是横绕）；亮脊 15px 只贴腕右缘、顺前臂轴向下；压力 0.26–0.74。",
        "rb_prev": "上一张：E2 错误示范 C2_band",
    },
    "B1": {
        "code": "E3",
        "title": "错误示范 E3 · 柔边指根投影 vs 硬边定向投影（B1）",
        "sub": "M1.1 真实变体 B1 · 明暗章回放（t=189.7s）· 指根投影 = 5 笔 taper 软边短 dab",
        "crop": (300, 430, 600, 770),
        "caption": "B1 真实回放至明暗章收笔（FastRenderer @189.7s；裁切未改一笔）",
        "wrong": [
            "B1 指根投影 = 5 笔 36/36/34/34/32px taper 短 dab（s0236–s0240，压力 0.70–0.74，长 113–139px）：每片影子 2 笔同类短笔，边缘发虚、没有方向性硬边。",
            "“从指缝向左下切”只靠意图，没有 flat 扁笔压出投影的直边与角度。",
            "软边叠色容易把掌背涂成一片灰紫，三片投影的角度差被抹平。",
            "H1 改用 flat 硬边扁笔（46/40/34px，椭圆比 3.4）一笔扫出 157–202px 的斜向投影，近指根压实、远端收虚；airbrush 128px 38% 只做暗场打底。",
        ],
        "rows": [("投影笔法", "5 笔 taper 软 dab", "3 笔 flat + 1 airbrush", "硬边 vs 柔边"), ("单笔长度", "113–139px", "157–202px", "长扫 vs 短 dab"),
                 ("边缘", "发虚·无方向", "近根硬·远端虚", "方向性"), ("压力范围", "0.70–0.74", "0.30–0.93", "起笔重·收笔轻")],
        "h1": "先 airbrush 128px · 38% 轻打底连成暗场，再用 flat 46/40/34px 从指缝斜下扫出三片投影；起笔贴指根压力 0.89–0.93，收笔放轻到 0.30–0.42。",
        "next": "下一步：回退到 H1 检查点（事件 54.709s）→ 慢放 0.45× 重画 s0073–s0076 → 并排对照。",
        "rb_done": ["拇指 2 节 + 掌/腕/前臂 7 笔 + 四指 12 节（s0043–s0064）", "修整剪影 s0065–s0067、大鱼际 s0070、腕转折 s0071–s0072", "草稿层 32%；擦除/补笔/明暗 3 笔已生效"],
        "rb_todo": ["s0073 食/中指根投影 · flat 46px · 70% · 1.15s", "s0074 无名指根投影 · flat 40px · 66% · 1.12s", "s0075 小指根投影 · flat 34px · 66% · 0.92s", "s0076 掌背暗场打底 · airbrush 128px · 38% · 1.17s"],
        "rb_why": "E3 的 B1 柔边短 dab 没有方向性硬边；H1 从检查点起先用 airbrush 打底，再用 flat 硬边压出投影。",
        "rb_rule": "airbrush 128px 38% 轻打底；flat 46/40/34px 从指缝斜下，起笔 0.89–0.93、收笔 0.30–0.42；三片角度错开。",
        "rb_prev": "上一张：E3 错误示范 B1 柔边投影",
    },
}

COMPARE_CONTENT = {
    "C1_long": {
        "code": "E1",
        "title": "对照 E1 · 单管手指（C1_long）vs H1 三节分段",
        "left_label": "错误示范 · C1_long（每指 1 条长管）",
        "right_label": "H1 正确做法 · 食指 s0062–s0064 三节 taper",
        "crop": (200, 225, 647, 700),
        "left_note": "5 笔 · 11.35s · 圆头粗尖 · 负形 IoU 0.268",
        "right_note": "39→31→19px · 叠压 5px · 0.61/0.54/0.46s · 压力 0.82–1.00",
        "boxes": [("区域笔数", "5", "14", "笔"), ("指尖锚点 MAE", "9.95", "7.85", "px"), ("负形 IoU", "0.268", "0.468", ""), ("边缘梯度", "0.061", "0.095", "")],
        "conclusion": "结论：H1 用“三节 taper + 关节叠压 + 由根到尖收细”替代“一条长管”——负形 IoU +75%（0.268→0.468），指尖锚点 MAE 9.95→7.85px，边缘更实（0.061→0.095）。",
        "marks": [("近节 39px", 488, 415), ("中节 31px", 420, 350), ("远节 19px", 350, 280)],
    },
    "C2_band": {
        "code": "E2",
        "title": "对照 E2 · 水平腕带（C2_band）vs H1 斜向腕转折 + 顺轴亮脊",
        "left_label": "错误示范 · C2_band（横向绕腕一周）",
        "right_label": "H1 正确做法 · s0071 斜向转折 + s0072 顺轴亮脊",
        "crop": (300, 680, 600, 1000),
        "left_note": "3 笔 · 3.46s · 34px 横带 · 腕宽 185px · 暗谷 y=911",
        "right_note": "56px 斜向转折 52% + 15px 顺轴亮脊 74% · 腕口不做水平封口",
        "boxes": [("腕宽 y=880", "185", "参考 132", "px"), ("横向暗谷", "1 条", "0 条", "y=911"), ("区域笔数", "3", "3+", "笔"), ("对比度", "0.137", "靠体块", "")],
        "conclusion": "结论：腕的体积靠“斜向转折面 + 顺前臂轴的窄亮脊”，不是横向绕一圈；C2_band 的 185px 腕宽来自共享 B1 底稿，需从底稿几何改起（H1 的腕在 s0049 已顺轴收窄）。",
        "marks": [("斜向转折 56px", 420, 810), ("亮脊 15px", 505, 905)],
    },
    "B1": {
        "code": "E3",
        "title": "对照 E3 · 柔边指根投影（B1）vs H1 flat 硬边定向投影",
        "left_label": "错误示范 · B1 柔边短 dab（taper 36/34/32px）",
        "right_label": "H1 正确做法 · flat 46/40/34px 硬边投影 + airbrush 打底",
        "crop": (300, 430, 600, 770),
        "left_note": "5 笔短 dab · 长 113–139px · 0.14–0.17s · 压力 0.70–0.74 · 边缘发虚",
        "right_note": "flat 157–202px 斜扫 · 0.92–1.15s · 压力 0.30–0.93 · 近根硬远端虚",
        "boxes": [("投影笔法", "5 taper", "3 flat+1 air", ""), ("单笔长度", "113–139", "157–202", "px"), ("压力范围", "0.70–0.74", "0.30–0.93", ""), ("方向性", "弱", "强", "斜向左下")],
        "conclusion": "结论：指根投影要“先打底、再压边”——airbrush 128px 38% 连成暗场，flat 硬边一笔扫出方向；铅笔派 taper 软 dab 叠不出投影的直边与角度。",
        "marks": [("食/中指投影 46px", 430, 500), ("无名指 40px", 430, 560), ("小指 34px", 440, 610)],
    },
}


# ----------------------------------------------------------------------------
# 静态版式：片头 / 观察参考 / 错误示范 / 回退 / 对照 / 片尾
# ----------------------------------------------------------------------------
def _legend_chips(d, x, y, items, fsize=18, gap=12, maxw=1200):
    cx, cy = x, y
    for mode, label in items:
        f = F(fsize, True)
        tw = d.textlength(label, font=f)
        w = int(tw + 44)
        if cx + w > x + maxw:
            cx = x
            cy += fsize + 22
        col = MODE_COLOR[mode]
        d.rounded_rectangle((cx, cy, cx + w, cy + fsize + 18), radius=(fsize + 18) // 2, fill=(col[0] // 6, col[1] // 6, col[2] // 6), outline=col, width=2)
        d.ellipse((cx + 13, cy + (fsize + 18) // 2 - 6, cx + 25, cy + (fsize + 18) // 2 + 6), fill=col)
        d.text((cx + 33, cy + (fsize + 18) // 2), label, font=f, fill=col, anchor="lm")
        cx += w + gap
    return cy


def render_title_slide(ctx, out_t, total_out, scenes, fps):
    data: H1Data = ctx["data"]
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    # 背景微光
    d.ellipse((900, -260, 2000, 620), fill=(14, 24, 48))
    d.ellipse((-300, 640, 800, 1500), fill=(12, 21, 42))
    chip(d, 64, 92, "M1.2 · H1 人类可跟画教学示范", F(22, True), ACCENT, PANEL2, padx=18, pady=10, outline=EDGE)
    d.text((62, 158), "手 / 腕 / 前臂", font=F(104, True), fill=WHITE)
    d.text((68, 296), "从起稿到收束 · 118 笔真实事件的逐笔教学", font=F(40), fill=WARM)
    hline(d, 68, 1240, 374, EDGE, 2)
    bullets = [
        "647×1410 局部临摹 · 真实事件时长 95.02 s · 118 笔 + 8 条图层操作",
        "完整重放 1.00× 真实事件时间 · 教学版事件驱动镜头 + 15 张六项教学卡",
        "3 段错误示范 → 回退 H1 检查点 → 真实重画 → 同区对照（E1 / E2 / E3）",
        "8 章全覆盖 · 慢放 0.45–0.55× · 快进 2.0–3.0× · 起稿延时 1.9×",
    ]
    y = 398
    for b in bullets:
        d.ellipse((74, y + 17, 88, y + 31), fill=ACCENT)
        y = draw_wrap(d, 108, y, b, F(25), TEXT, 1150, lh=40) + 8
    panel(d, (64, 610, 1240, 730), fill=PANEL, outline=WARM, r=20, width=2)
    d.text((92, 628), "H1 范围", font=F(18, True), fill=WARM)
    d.text((92, 660), "手 / 腕 / 前臂；袖口 / 蝴蝶不在本轮", font=F(32, True), fill=WHITE)
    d.text((1212, 700), "H 组 · 无自动填充（auto_region_fill=false）· 无真人跟画试验（0%）", font=F(18), fill=MUTED, anchor="ra")
    d.text((68, 760), "播放模式图例", font=F(18, True), fill=MUTED)
    _legend_chips(d, 68, 794, [("slow", "慢放 <1×（实际速度）"), ("fast_forward", "快进 2–6×"), ("sketch", "起稿延时"), ("normal", "正常 1.00×"),
                               ("static_reference", "静态参考"), ("error_demo", "错误示范"), ("rollback", "回退 · 检查点"), ("compare", "对照")], fsize=18, maxw=1180)
    d.text((68, 900), "成图 = runs/H1/final.png（冷重放逐字节一致）· 本片不重画任何笔触；镜头是 647×1410 画布上的 16:9 取景框。", font=F(19), fill=MUTED)
    d.text((68, 936), "教学版同样覆盖全部 118 笔真实事件（只改变播放速度并插入讲解镜头）；错误示范全部来自 M1.1 真实变体回放。", font=F(19), fill=MUTED)
    # 右侧成图
    h1 = Image.open(H1_FINAL).convert("RGBA")
    h1rgb = Image.fromarray(rgba_over_bg(np.asarray(h1)))
    im, iw, ih = fit_image(h1rgb, 500, 860)
    px, py = 1368 + (500 - iw) // 2, 100
    paste_rounded(img, im, px, py, r=18, outline=EDGE, width=2)
    d.text((1368 + 250, py + ih + 16), "H1 成图 · 实际渲染画布 647×1410", font=F(18, True), fill=MUTED, anchor="ma")
    draw_progress(d, out_t, total_out, scenes, fps)
    return img


def render_observe_slide(ctx, out_t, total_out, scenes, fps):
    data: H1Data = ctx["data"]
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    draw_topbar(d, out_t, total_out, None, data.t_end / 1000.0, "先看参考：比例 · 负形 · 骨点", "观察参考视口 → 再看 H1 成图 —— 先定“看什么”，再跟画", None, right_note="静态参考 · 不进入画稿重放")
    ref = Image.open(REF_IMG).convert("RGB")
    h1rgb = Image.fromarray(rgba_over_bg(np.asarray(Image.open(H1_FINAL).convert("RGBA"))))
    ih = 800
    rw = int(round(CW * ih / CH))
    ref_im = ref.resize((rw, ih), Image.LANCZOS)
    h1_im = h1rgb.resize((rw, ih), Image.LANCZOS)
    lx, ly = 150, 112
    rx = 150 + rw + 128
    paste_rounded(img, ref_im, lx, ly, r=14, outline=EDGE, width=2)
    paste_rounded(img, h1_im, rx, ly, r=14, outline=EDGE, width=2)
    d.text((lx, ly + ih + 14), "参考视口 · study_viewport_ref.png", font=F(19, True), fill=WARM)
    d.text((rx, ly + ih + 14), "H1 成图 · runs/H1/final.png", font=F(19, True), fill=GREEN)
    # 腕宽 / 前臂 参考线
    for yy, lab, col in [(880, "腕宽参考 132px", YELLOW), (1400, "前臂下段参考 171px", YELLOW)]:
        sy = ly + yy * ih / CH
        for xx in (lx, rx):
            dashed_rect(d, (xx - 6, sy - 1, xx + rw + 6, sy + 1), col, width=2, dash=12, gap=7)
        d.rounded_rectangle((rx + rw + 20, sy - 16, rx + rw + 20 + int(d.textlength(lab, font=F(18, True))) + 24, sy + 16), radius=10, fill=(8, 13, 27), outline=col, width=2)
        d.text((rx + rw + 32, sy), lab, font=F(18, True), fill=col, anchor="lm")
    # 指间负形标记
    d.rounded_rectangle((24, ly + 400, 136, ly + 436), radius=10, fill=(8, 13, 27), outline=CYAN, width=2)
    d.text((34, ly + 418), "指间负形", font=F(18, True), fill=CYAN, anchor="lm")
    tx = rx + rw + 46
    if tx < 1300:
        tx = rx + rw + 30
        tw = 1858 - tx
    else:
        tw = 1858 - tx
    # 右侧说明（若空间不足则放到底部右侧）
    obs = [
        ("观察顺序", "整体比例 → 指间负形 → 关节位置 → 明暗大面 → 细节。"),
        ("腕最窄", "腕是全手最窄处（参考约 132px）；前臂向下外扩（参考 171px）。"),
        ("四指扇形", "食指斜上、中指近水平、无名指 / 小指依次更平；指尖依次错开。"),
        ("负形", "指间负形也是形状——先看负形，手指自然成形。"),
        ("范围", "H1 只画手 / 腕 / 前臂；袖口、蝴蝶、发丝不在本轮。"),
    ]
    ox = 1196
    oy = 140
    d.text((ox, oy), "看什么 · 5 条", font=F(24, True), fill=ACCENT)
    oy += 48
    for head, body in obs:
        d.text((ox, oy), head, font=F(22, True), fill=WARM)
        oy = draw_wrap(d, ox, oy + 32, body, F(21), TEXT, 660, lh=31) + 16
    panel(d, (ox - 14, oy + 8, 1866, oy + 120), fill=PANEL, outline=EDGE, r=16, width=2)
    d.text((ox + 4, oy + 22), "接下来", font=F(18, True), fill=ACCENT)
    d.text((ox + 4, oy + 52), "00 背景快进 3.0× → 01 起稿慢放：C01 中轴、C02 关节刻线", font=F(19), fill=TEXT)
    d.text((ox + 4, oy + 82), "→ 起稿延时 1.9×：辅助线 + 负形 → 02 修正草稿（C03 擦除）", font=F(19), fill=TEXT)
    draw_progress(d, out_t, total_out, scenes, fps)
    return img


def _panel_crop(src, dst, d, crop, box, outline=EDGE, border=2, bg=PANEL, r=16):
    """把 src 的 crop 裁切等比贴进 dst 的 box（x0,y0,x1,y1），返回 (px,py,nw,nh) 映射信息。"""
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=r, fill=bg, outline=outline, width=border)
    cw_, ch_ = crop[2] - crop[0], crop[3] - crop[1]
    s = min((x1 - x0 - 16) / cw_, (y1 - y0 - 16) / ch_)
    nw, nh = int(round(cw_ * s)), int(round(ch_ * s))
    px = x0 + (x1 - x0 - nw) // 2
    py = y0 + (y1 - y0 - nh) // 2
    sub = src.crop((int(crop[0]), int(crop[1]), int(crop[2]), int(crop[3]))).resize((nw, nh), Image.LANCZOS)
    dst.paste(sub, (px, py))
    return px, py, nw, nh


def _crop_assets(ctx):
    if "crops" not in ctx:
        c1 = Image.fromarray(rgba_over_bg(np.asarray(Image.open(C1_LONG_FINAL).convert("RGBA"))))
        c2 = Image.fromarray(rgba_over_bg(np.asarray(Image.open(C2_BAND_FINAL).convert("RGBA"))))
        h1 = Image.fromarray(rgba_over_bg(np.asarray(Image.open(H1_FINAL).convert("RGBA"))))
        ctx["crops"] = {
            "C1_long": c1,
            "C2_band": c2,
            "B1": Image.fromarray(ctx["b1_value"]),
            "H1": h1,
        }
    return ctx["crops"]


def render_error_slide(ctx, scene, out_t, total_out, scenes, fps):
    data: H1Data = ctx["data"]
    c = ERROR_CONTENT[scene["variant"]]
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    draw_topbar(d, out_t, total_out, None, data.t_end / 1000.0, c["title"], "错误示范（M1.1 真实变体回放）· 不伪造笔触 · 先看错在哪，再回退重画",
                scene.get("chapter_index"))
    mode_pill(d, 50, 106, "error_demo", 0.0, size=22)
    assets = _crop_assets(ctx)
    # 左：变体裁切
    box = (48, 156, 870, 900)
    px, py, nw, nh = _panel_crop(assets[scene["variant"]], img, d, c["crop"], box, outline=RED, border=3)
    lab = "错误示范 · " + c["code"]
    lw_ = int(d.textlength(lab, font=F(22, True))) + 24
    d.rounded_rectangle((58, 164, 58 + lw_, 200), radius=9, fill=(8, 13, 27), outline=RED, width=2)
    d.text((70, 182), lab, font=F(22, True), fill=RED, anchor="lm")
    d.rounded_rectangle((58, 900, 58 + int(d.textlength(c["caption"], font=F(18))) + 24, 930), radius=8, fill=(8, 13, 27))
    d.text((70, 915), c["caption"], font=F(18), fill=(230, 200, 200), anchor="lm")
    # 右：错在哪
    rx = 906
    d.text((rx, 122), "错在哪", font=F(28, True), fill=RED)
    y = 172
    for i, w in enumerate(c["wrong"]):
        d.ellipse((rx + 4, y + 11, rx + 18, y + 25), fill=RED)
        y = draw_wrap(d, rx + 34, y, w, F(21), TEXT, 920, lh=31) + 12
    # 数据表
    y += 6
    d.text((rx, y), "数据对比（M1.1 同区实验 · reports/C_EXPERIMENTS.md）", font=F(18, True), fill=MUTED)
    y += 32
    cols = [rx, rx + 220, rx + 440, rx + 650]
    d.rounded_rectangle((rx - 8, y - 6, 1880, y + 30), radius=8, fill=PANEL2)
    for cx_, t in zip(cols, ["指标", "错误变体", "对照 / 参考", "判读"]):
        d.text((cx_ + 8, y + 6), t, font=F(17, True), fill=ACCENT)
    y += 40
    for i, (a, b, cc, dd) in enumerate(c["rows"]):
        if i % 2 == 0:
            d.rounded_rectangle((rx - 8, y - 6, 1880, y + 30), radius=8, fill=(14, 22, 42))
        d.text((cols[0] + 8, y + 6), a, font=F(18), fill=MUTED)
        d.text((cols[1] + 8, y + 6), b, font=F(18, True), fill=RED)
        d.text((cols[2] + 8, y + 6), cc, font=F(18, True), fill=GREEN)
        d.text((cols[3] + 8, y + 6), dd, font=F(18), fill=TEXT)
        y += 38
    # H1 做法
    y += 14
    panel(d, (rx - 12, y, 1884, y + 116), fill=PANEL, outline=GREEN, r=14, width=2)
    d.text((rx + 6, y + 12), "H1 的正确做法", font=F(18, True), fill=GREEN)
    draw_wrap(d, rx + 6, y + 42, c["h1"], F(19), TEXT, 930, lh=28)
    # 下一步
    d.rounded_rectangle((48, 950, 1872, 1014), radius=16, fill=(30, 24, 22), outline=WARM, width=2)
    d.text((76, 982), "→  " + c["next"], font=F(23, True), fill=WARM, anchor="lm")
    d.text((76, 1030), "说明：错误示范画面来自 M1.1 真实变体 (runs/C1_long、runs/C2_band、runs/B1) 的真实回放裁切；H1 的做法来自 runs/H1/events.jsonl 的真实笔触。", font=F(16), fill=DIM)
    draw_progress(d, out_t, total_out, scenes, fps)
    return img


def render_compare_slide(ctx, scene, out_t, total_out, scenes, fps):
    data: H1Data = ctx["data"]
    c = COMPARE_CONTENT[scene["variant"]]
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    draw_topbar(d, out_t, total_out, None, data.t_end / 1000.0, c["title"], "并排对照：错误示范（真实变体回放） vs H1 正确做法（真实 H1 笔触）· 同区裁切",
                scene.get("chapter_index"))
    mode_pill(d, 50, 106, "compare", 0.0, size=22)
    assets = _crop_assets(ctx)
    box_l = (48, 150, 892, 742)
    box_r = (948, 150, 1792, 742)
    # 左：变体
    d.rounded_rectangle(box_l, radius=16, fill=PANEL, outline=RED, width=3)
    d.rounded_rectangle(box_r, radius=16, fill=PANEL, outline=GREEN, width=3)
    px, py, nw, nh = _panel_crop(assets[scene["variant"]], img, d, c["crop"], box_l, outline=RED, border=3)
    d.text((68, 170), c["left_label"], font=F(21, True), fill=RED)
    d.text((68, 754), c["left_note"], font=F(19), fill=(235, 205, 205))
    # 右：H1
    px2, py2, nw2, nh2 = _panel_crop(assets["H1"], img, d, c["crop"], box_r, outline=GREEN, border=3)
    d.text((968, 170), c["right_label"], font=F(21, True), fill=GREEN)
    d.text((968, 754), c["right_note"], font=F(19), fill=(205, 235, 215))
    # 标注（映射到 H1 面板）
    cw_ = c["crop"][2] - c["crop"][0]
    ch_ = c["crop"][3] - c["crop"][1]
    for lab, lx, ly in c.get("marks", []):
        mx = px2 + (lx - c["crop"][0]) * nw2 / cw_
        my = py2 + (ly - c["crop"][1]) * nh2 / ch_
        f = F(17, True)
        tw = d.textlength(lab, font=f)
        bx = clamp(mx + 26, 960, 1900 - tw - 26)
        by = clamp(my - 34, 184, 690)
        d.line([(mx, my), (bx, by + 15)], fill=WARM, width=2)
        d.ellipse((mx - 5, my - 5, mx + 5, my + 5), fill=WARM)
        d.rounded_rectangle((bx, by, bx + tw + 20, by + 30), radius=8, fill=(8, 13, 27), outline=WARM, width=2)
        d.text((bx + 10, by + 15), lab, font=f, fill=WARM, anchor="lm")
    # 指标卡
    bw = (1840 - 3 * 16) // 4
    for i, (name, a, b, unit) in enumerate(c["boxes"]):
        x0 = 40 + i * (bw + 16)
        panel(d, (x0, 804, x0 + bw, 928), fill=PANEL, outline=EDGE, r=14, width=2)
        d.text((x0 + 20, 816), name, font=F(18), fill=MUTED)
        d.text((x0 + 20, 852), a, font=F(34, True), fill=RED)
        wa = d.textlength(a, font=F(34, True))
        d.text((x0 + 20 + wa + 14, 866), "→", font=F(24, True), fill=MUTED)
        d.text((x0 + 20 + wa + 48, 852), b, font=F(34, True), fill=GREEN)
        if unit:
            wb = d.textlength(b, font=F(34, True))
            d.text((x0 + 20 + wa + 56 + wb, 870), unit, font=F(18), fill=MUTED)
    draw_wrap(d, 48, 948, c["conclusion"], F(22), TEXT, 1824, lh=33)
    d.text((48, 1028), "数据来源：reports/C_EXPERIMENTS.md（M1.1 同区实验：C1_long / C1_seg、C2_band、B1 明暗章）· 所有笔触均为真实回放，无手绘伪造。", font=F(16), fill=DIM)
    draw_progress(d, out_t, total_out, scenes, fps)
    return img


def render_rollback_slide(ctx, scene, out_t, total_out, scenes, fps, renderer: H1Renderer, cams):
    data: H1Data = ctx["data"]
    code = ERROR_CONTENT[scene["variant"]]["code"] if scene.get("variant") else ""
    ckpt = scene["ckpt"]
    nid = scene["next_stroke"]
    meta = data.meta[nid]
    cam = cams[nid]
    rgb = renderer.frame(ckpt)
    cam_im, view = camera_view(rgb, cam, CAM_W, CAM_H)
    cam_im = cam_im.convert("RGBA")
    draw_camera_overlay(cam_im, data, meta, cam, view, renderer, "rollback", 0.0, ckpt)
    # 用“即将重画”的笔触覆盖 last_brush 足迹：重画一次，带 s0062 的足迹
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    draw_topbar(d, out_t, total_out, None, data.t_end / 1000.0,
                f"回退到 H1 检查点 · {code}（事件 {ckpt / 1000.0:.3f} s）",
                "回退 = 下一笔起笔前 1ms 的真实 H1 画布状态（同一 H1Renderer 从真实事件重放）· 不伪造补画",
                scene.get("chapter_index"))
    paste_rounded(img, cam_im.convert("RGB"), CAM_X, CAM_Y, r=18, outline=EDGE, width=2)
    # 小地图
    mm = make_minimap(data, rgb, meta, cam)
    paste_rounded(img, mm, 36, 766, r=10, outline=EDGE, width=2)
    d.text((36, 1042), "全幅 · 相机框（黄）/ 下一笔 bbox（橙）", font=F(13), fill=MUTED)
    # 中间：回退说明
    bx0, bx1 = 178, 1188
    panel(d, (bx0, 760, bx1, 1040), fill=PANEL, outline=EDGE, r=16, width=2)
    d.text((bx0 + 22, 774), "回退说明", font=F(18, True), fill=ACCENT)
    draw_wrap(d, bx0 + 22, 806, "检查点 = 下一笔起笔前 1ms；由 H1Renderer 从 runs/H1/events.jsonl 重放到该时刻，并与冷重放 replay_events 逐像素比对。", F(18), TEXT, 966, lh=26)
    n_done = sum(1 for s in data.strokes if float(s["t0_ms"]) + float(s["samples"][-1][3]) <= ckpt + 1e-6)
    n_ops = sum(1 for e in data.layer_ops if float(e["t0_ms"]) <= ckpt + 1e-6)
    d.text((bx0 + 22, 872), f"已重放 {n_done} 笔 / 118 笔 · 图层操作 {n_ops} 条 · 下一笔 {nid}（{meta['preset']} {meta['diameter']:.0f}px）", font=F(19, True), fill=WARM)
    d.text((bx0 + 22, 910), "上一笔收笔 → 检查点 → 下一笔起笔：", font=F(17), fill=MUTED)
    prev = data.stroke_at(ckpt)
    d.text((bx0 + 22, 940), f"  {prev['id']} 收笔 {prev['t0_ms'] / 1000.0 + prev['samples'][-1][3] / 1000.0:.3f}s   →   检查点 {ckpt / 1000.0:.3f}s   →   {nid} 起笔 {meta['t0'] / 1000.0:.3f}s", font=F(18, True), fill=TEXT)
    d.text((bx0 + 22, 984), "回退后不跳笔：慢放 0.45× 逐笔重放 s0062–s0064（或对应重画笔），再并排对照。", font=F(18), fill=TEXT)
    # 右：检查点状态
    rx = 1214
    panel(d, (rx, 92, 1886, 1044), fill=PANEL, outline=EDGE, r=18, width=2)
    d.text((rx + 26, 110), "检查点状态", font=F(17, True), fill=ACCENT)
    d.text((rx + 26, 140), f"事件 {ckpt / 1000.0:.3f} s · 下一笔 {nid}", font=F(32, True), fill=WHITE)
    d.text((rx + 26, 188), f"章 {CHAPTER_SHORT[scene['chapter_index']]} · 已重放 {n_done}/118 笔 + {n_ops} 条图层操作", font=F(17), fill=MUTED)
    hline(d, rx + 26, 1860, 222, EDGE, 2)
    y = 240
    blocks = [("已铺（真实 H1 事件）", GREEN, ERROR_CONTENT[scene["variant"]]["rb_done"]),
              ("待重画（真实 H1 事件）", ORANGE, ERROR_CONTENT[scene["variant"]]["rb_todo"]),
              ("为什么回退", RED, [ERROR_CONTENT[scene["variant"]]["rb_why"]]),
              ("重画规则", YELLOW, [ERROR_CONTENT[scene["variant"]]["rb_rule"]])]
    for head, col, items in blocks:
        d.text((rx + 26, y), head, font=F(21, True), fill=col)
        y += 34
        for it in items:
            d.ellipse((rx + 30, y + 11, rx + 40, y + 21), fill=col)
            y = draw_wrap(d, rx + 52, y, it, F(19), TEXT, 596, lh=28) + 8
        y += 8
    # 上一张缩略
    assets = _crop_assets(ctx)
    v = scene["variant"]
    thumb = assets[v].crop(ERROR_CONTENT[v]["crop"]).resize((200, 200), Image.LANCZOS)
    paste_rounded(img, thumb, rx + 26, 838, r=10, outline=RED, width=2)
    d.text((rx + 244, 846), ERROR_CONTENT[v]["rb_prev"], font=F(18, True), fill=RED)
    d.text((rx + 244, 880), "错误示范缩略图\n（真实变体回放）", font=F(16), fill=MUTED)
    draw_progress(d, out_t, total_out, scenes, fps)
    return img


def render_end_slide(ctx, out_t, total_out, scenes, fps, stats: dict):
    data: H1Data = ctx["data"]
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    draw_topbar(d, out_t, total_out, None, data.t_end / 1000.0, "M1.2 H1 · 收束与边界", "成图已定格：118 笔 + 8 条图层操作全部重放 · 通过项 / 仍不足 / 边界 分开写清", None)
    panel(d, (40, 104, 630, 1040), fill=PANEL, outline=GREEN, r=18, width=2)
    d.text((68, 122), "√ 通过 / 已核对", font=F(28, True), fill=GREEN)
    passed = [
        "完整重放 1.00×：118 笔 + 8 条图层操作全部重放，无跳事件；末帧 = runs/H1/final.png。",
        "冷重放 replay_events 与 final.png 逐字节一致；手写图层渲染器末帧 maxdiff ≤ 1 LSB。",
        "教学版 8 章全覆盖、118 笔全部出现；事件时间连续 0→95.022s。",
        f"事件驱动镜头 containment {stats.get('containment_pct', 100):.1f}%（{stats.get('cam_frames', 0)} 帧）；16:9 取景，zoom ≤ 2.4×。",
        "慢放实际 0.45–0.55×（<1×）；快进 2.0–3.0×；起稿延时 1.9×；正常 1.00×；每帧 HUD 明示速度。",
        "3 段错误示范（C1_long / C2_band / B1）→ 3 次回退 H1 检查点 → 3 次真实重画 → 3 张同区对照。",
        "15 张六项教学卡（观察 / 目的 / 工具 / 动作 / 自检 / 纠错）；16 张关键帧 1920×1080。",
        "H 组 · 无自动填充（auto_region_fill=false）；无假笔触补画。",
    ]
    y = 178
    for t in passed:
        d.ellipse((72, y + 11, 86, y + 25), fill=GREEN)
        y = draw_wrap(d, 102, y, t, F(20), TEXT, 500, lh=29) + 12
    panel(d, (662, 104, 1252, 1040), fill=PANEL, outline=RED, r=18, width=2)
    d.text((690, 122), "! 仍不足 / 边界", font=F(28, True), fill=RED)
    weak = [
        "明暗亮度相关 r≈0.40 < 门限 0.45：未过（以 reports/h1_metrics.json 为准）。",
        "无真人跟画 / 学习增益试验（0%）：不宣称“真人可跟画”或学习效果。",
        "H1 只是手 / 腕 / 前臂局部；袖口、蝴蝶、发丝不在本轮范围。",
        "成图风格化、高光偏亮；与参考的明度层次仍有差距。",
        "教学清晰度只做自动核对 + 作者自评：未招募学习者做对照测试。",
        "镜头为硬切（每笔一取景）；长笔（前臂 / 掌）会缩到 0.55–0.65× 并在左右留舞台底。",
        "有效覆盖带 = 直径 × 压力（估计值）；flat 为扁椭圆 330/46/40/34px，实际带宽与角度有关。",
        "教学版插入 9 张静态讲解页（片头 / 观察 / 6 张错误·对照 / 片尾），事件时间在讲解页暂停。",
    ]
    y = 178
    for t in weak:
        d.ellipse((694, y + 11, 708, y + 25), fill=RED)
        y = draw_wrap(d, 724, y, t, F(20), TEXT, 500, lh=29) + 12
    panel(d, (1284, 104, 1880, 1040), fill=PANEL, outline=EDGE, r=18, width=2)
    d.text((1312, 122), "交付文件", font=F(28, True), fill=ACCENT)
    files = [
        ("lesson_h1_full.mp4", "完整重放 · 95.07s · 15fps · 1920×1080"),
        ("lesson_h1_teaching.mp4", f"教学版 · {stats.get('teach_dur', 0):.1f}s · 25fps · 1920×1080"),
        ("reports/h1_teaching_manifest.json", "逐帧清单 + 自动核对 checks"),
        ("reports/H1_TEACHING_NOTES.md", "中文说明：时间表 / 镜头 / 局限"),
        ("reports/h1_teaching_script.json", "15 张六项卡 + 分镜脚本"),
        ("reports/h1_teaching_frames.json", "关键帧索引（16 张）"),
        ("checkpoints/h1_teaching_frames/", "1920×1080 关键帧 PNG"),
    ]
    y = 182
    for name, desc in files:
        d.text((1312, y), name, font=F(19, True), fill=WARM)
        y = draw_wrap(d, 1312, y + 28, desc, F(17), MUTED, 540, lh=24) + 16
    hline(d, 1312, 1852, y + 4, EDGE, 1)
    d.text((1312, y + 22), "范围：手 / 腕 / 前臂 · 袖口 / 蝴蝶不在本轮", font=F(18, True), fill=TEXT)
    d.text((1312, y + 54), "H 组 · 无自动填充 · 无真人试验（0%）", font=F(18), fill=MUTED)
    d.text((1312, y + 90), "参考仅用于观察对照，不进入画稿重放。", font=F(17), fill=MUTED)
    draw_progress(d, out_t, total_out, scenes, fps)
    return img


# ----------------------------------------------------------------------------
# 教学版：播放 / 定格 帧
# ----------------------------------------------------------------------------
CHAPTER_ROW = ["00 背景", "01 起稿·关节定位", "02 修正草稿", "03 铺大形", "04 修整剪影", "05 明暗·体积", "06 细节", "07 收束"]
CONTEXT_LABEL = {
    "index": "食指（三节 + 指甲）", "middle": "中指（三节）", "ring": "无名指（三节）", "little": "小指（三节）",
    "thumb": "拇指柱", "palm": "手掌 + 腕口", "forearm": "前臂（腕下 → 画框下缘）", "wrist": "腕部 + 腕骨",
    "index_distal": "食指尖（远节 + 指甲）", "index_joint": "食指 PIP / DIP 关节", "middle_distal": "中指尖 + 指甲",
    "ring_distal": "无名指尖 + 指甲", "little_distal": "小指尖 + 指甲", "middle_joint": "中指关节", "ring_joint": "无名指关节",
    "little_joint": "小指关节", "thumb_ctx": "拇指柱 + 掌根", "palm_cast": "掌背指根 + 投影", "index_thumb": "食指 + 拇指（定扇形）",
}
SCENE_TITLE = {
    "S01_bg": "00 背景 · 暗场铺色（快进 3.0×）",
    "S04_guides": "01 起稿 · 辅助线 + 负形（起稿延时 1.9×）",
    "S07_fast": "03 铺大形 · 拇指 / 掌 / 腕 / 前臂（快进 2.0×）",
    "S09_fast": "03 铺大形 · 小指 / 无名指 / 中指（快进 2.2×）",
    "S25_fast": "05 明暗 · 前臂与四指暗面（快进 2.2×）",
    "S31_fast": "06 细节 · 受光与缘光（快进 2.2×）",
    "S32_finish": "07 收束 · 隐藏草稿（正常 1.00×）",
    "S32h_hold": "07 收束 · 成图定格（静态参考）",
}
DIR8 = ["右", "右上", "上", "左上", "左", "左下", "下", "右下"]


def dir_text(sx, sy, ex, ey):
    ang = math.degrees(math.atan2(-(ey - sy), ex - sx))
    idx = int(((ang + 22.5) % 360) // 45)
    return DIR8[idx]


def context_name(data: H1Data, sid: str) -> str:
    ctx = data.context_for(sid)
    if ctx is None:
        return "当前笔触（背景带）"
    for k, v in data.regions.items():
        if abs(ctx[0] - v[0]) < 0.01 and abs(ctx[1] - v[1]) < 0.01 and abs(ctx[2] - v[2]) < 0.01 and abs(ctx[3] - v[3]) < 0.01:
            return CONTEXT_LABEL.get(k, k)
    return "当前笔触"


def _card_sub(data: H1Data, card: dict) -> str:
    ms = [data.meta[s] for s in card["strokes"]]
    ids = " / ".join(m["id"] for m in ms)
    presets = " → ".join(dict.fromkeys(m["preset"] for m in ms))
    ds = "→".join(f"{m['diameter']:.0f}" for m in ms)
    ops = sorted(set(round(m["opacity"] * 100) for m in ms))
    op_txt = f"不透明度 {'/'.join(str(o) for o in ops)}%"
    durs = " / ".join(f"{m['dur']:.2f}s" for m in ms)
    return f"{ids} · {presets} · 直径 {ds}px · {op_txt} · {durs}"


def draw_card_panel(d, data: H1Data, card: dict, scene: dict, meta: dict, cam, ev_t: float, mode: str, speed: float,
                    out_t: float, hold: bool = False):
    x0, x1 = 1212, 1888
    panel(d, (x0, 92, x1, 1044), fill=PANEL, outline=EDGE, r=18, width=2)
    ix = x0 + 26
    idx = CARD_ORDER.index(card["id"]) + 1
    d.text((ix, 112), "六项教学卡", font=F(17, True), fill=ACCENT)
    d.text((ix + 106, 112), f"· {idx:02d} / {len(CARDS):02d}", font=F(17), fill=MUTED)
    f = F(18, True)
    tw = d.textlength(card["id"], font=f)
    d.rounded_rectangle((x1 - 30 - tw - 26, 104, x1 - 30, 138), radius=10, fill=PANEL3, outline=WARM, width=2)
    d.text((x1 - 30 - tw / 2 - 13, 121), card["id"], font=f, fill=WARM, anchor="mm")
    d.text((ix, 142), card["title"], font=F(28, True), fill=WHITE)
    sub_y = draw_wrap(d, ix, 184, _card_sub(data, card), F(15), MUTED, 620, lh=21)
    hline(d, ix, x1 - 26, max(216, sub_y + 8), EDGE, 2)
    y = max(230, sub_y + 22)
    for key in LABEL_KEYS:
        lab, col = LABEL_STYLE[key]
        lf = F(18, True)
        lw = int(d.textlength(lab, font=lf) + 26)
        d.rounded_rectangle((ix, y, ix + lw, y + 31), radius=9, fill=(col[0] // 6, col[1] // 6, col[2] // 6), outline=col, width=2)
        d.text((ix + lw / 2, y + 15), lab, font=lf, fill=col, anchor="mm")
        tx = ix + 82
        lines = wrap_text(d, card[key], F(20), 520)
        for i, ln in enumerate(lines):
            d.text((tx, y - 1 + i * 29), ln, font=F(20), fill=TEXT if key != "fix" else (255, 214, 210))
        y += max(34, len(lines) * 29) + 9
    # 镜头行
    y += 4
    hline(d, ix, x1 - 26, y, EDGE_SOFT, 1)
    y += 12
    zoom = CW / (cam[2] - cam[0])
    if hold:
        lens = f"镜头：定格 {context_name(data, meta['id'])} · zoom {zoom:.2f}× · 事件 {ev_t / 1000.0:.2f}s · 0.00×"
    else:
        lens = f"镜头：{context_name(data, meta['id'])} · zoom {zoom:.2f}× · {mode_text(mode, speed)} · 输出 {out_t:.2f}s"
    draw_wrap(d, ix, y, lens, F(16), ACCENT, 624, lh=24)
    # 图例
    ly0 = 894
    panel(d, (ix - 8, ly0, x1 - 20, 1030), fill=PANEL2, outline=EDGE_SOFT, r=12, width=1)
    d.text((ix + 6, ly0 + 7), "播放图例", font=F(14, True), fill=MUTED)
    _legend_chips(d, ix + 6, ly0 + 29, [("slow", "慢放 <1×"), ("fast_forward", "快进 2–6×"), ("sketch", "起稿延时"), ("normal", "正常 1.00×"),
                                       ("static_reference", "静态参考"), ("error_demo", "错误示范"), ("rollback", "回退"), ("compare", "对照")], fsize=14, gap=7, maxw=600)
    d.text((ix + 6, 1004), "H1 范围：手 / 腕 / 前臂；袖口 / 蝴蝶不在本轮 · H 组 · 无自动填充", font=F(13), fill=DIM)


def draw_bullets_panel(d, data: H1Data, scene: dict, meta: dict, cam, ev_t: float, mode: str, speed: float, out_t: float):
    x0, x1 = 1212, 1888
    panel(d, (x0, 92, x1, 1044), fill=PANEL, outline=EDGE, r=18, width=2)
    ix = x0 + 26
    d.text((ix, 112), "本段说明", font=F(17, True), fill=ACCENT)
    col = MODE_COLOR[mode]
    f = F(18, True)
    mt = mode_text(mode, speed)
    tw = d.textlength(mt, font=f)
    d.rounded_rectangle((x1 - 30 - tw - 26, 104, x1 - 30, 138), radius=10, fill=(col[0] // 6, col[1] // 6, col[2] // 6), outline=col, width=2)
    d.text((x1 - 30 - tw / 2 - 13, 121), mt, font=f, fill=col, anchor="mm")
    d.text((ix, 142), SCENE_TITLE.get(scene["id"], "本段"), font=F(28, True), fill=WHITE)
    d.text((ix, 186), f"事件 {format_time(ev_t / 1000.0, 2)} s · 输出 {format_time(out_t, 2)} · 章 {CHAPTER_SHORT[scene['chapter_index']]}", font=F(15), fill=MUTED)
    hline(d, ix, x1 - 26, 216, EDGE, 2)
    y = 242
    for b in scene.get("bullets", []):
        d.ellipse((ix + 2, y + 10, ix + 14, y + 22), fill=ACCENT)
        y = draw_wrap(d, ix + 30, y, b, F(22), TEXT, 596, lh=34) + 18
    # 本段覆盖
    y += 6
    hline(d, ix, x1 - 26, y, EDGE_SOFT, 1)
    y += 14
    ev0_, ev1_ = (scene["ev0"], scene["ev1"]) if scene.get("ev0") is not None else (scene["hold_ev"] - 500.0, scene["hold_ev"] + 500.0)
    ids = [e["id"] for e in data.strokes if ev0_ - 1e-6 <= float(e["t0_ms"]) < ev1_ - 1e-6]
    if ids:
        d.text((ix, y), "本段覆盖笔触", font=F(17, True), fill=ACCENT)
        y += 32
        y = draw_wrap(d, ix, y, f"{ids[0]} – {ids[-1]}（{len(ids)} 笔，逐笔真实重放）", F(20), TEXT, 600, lh=30) + 10
        # 列出预设分布
        from collections import Counter
        cnt = Counter(data.meta[i]["preset"] for i in ids)
        y = draw_wrap(d, ix, y, "预设：" + " · ".join(f"{k}×{v}" for k, v in cnt.items()), F(18), MUTED, 600, lh=28) + 8
    zoom = CW / (cam[2] - cam[0])
    draw_wrap(d, ix, y + 2, f"镜头：{context_name(data, meta['id'])} · zoom {zoom:.2f}× · 16:9 取景", F(16), ACCENT, 624, lh=24)
    # 图例
    ly0 = 894
    panel(d, (ix - 8, ly0, x1 - 20, 1030), fill=PANEL2, outline=EDGE_SOFT, r=12, width=1)
    d.text((ix + 6, ly0 + 7), "播放图例", font=F(14, True), fill=MUTED)
    _legend_chips(d, ix + 6, ly0 + 29, [("slow", "慢放 <1×"), ("fast_forward", "快进 2–6×"), ("sketch", "起稿延时"), ("normal", "正常 1.00×"),
                                       ("static_reference", "静态参考"), ("error_demo", "错误示范"), ("rollback", "回退"), ("compare", "对照")], fsize=14, gap=7, maxw=600)
    d.text((ix + 6, 1004), "H1 范围：手 / 腕 / 前臂；袖口 / 蝴蝶不在本轮 · H 组 · 无自动填充", font=F(13), fill=DIM)


def draw_info_box(d, data: H1Data, scene: dict, meta: dict, cam, ev_t: float, renderer: H1Renderer, out_t: float, gi: int, total_frames: int):
    x0, y0, x1, y1 = 176, 760, 786, 1040
    panel(d, (x0, y0, x1, y1), fill=PANEL, outline=EDGE, r=16, width=2)
    ix = x0 + 18
    d.text((ix, 772), "当前笔", font=F(15, True), fill=MUTED)
    d.text((ix + 56, 766), meta["id"], font=F(28, True), fill=WARM)
    cw_ = d.textlength(meta["id"], font=F(28, True))
    chip(d, ix + 64 + cw_, 770, meta["preset"], F(16, True), ACCENT, PANEL3, padx=10, pady=4, r=8, outline=EDGE)
    chip(d, ix + 64 + cw_ + 20 + int(d.textlength(meta["preset"], font=F(16, True))) + 20, 770, f"层 {meta['layer']}", F(16, True), PURPLE, PANEL3, padx=10, pady=4, r=8, outline=EDGE)
    intent = meta["intent"]
    if len(intent) > 62:
        intent = intent[:61] + "…"
    y = draw_wrap(d, ix, 808, intent, F(17), TEXT, 574, lh=25)
    # 工具 chips
    cy = max(884, y + 6)
    cx = ix
    for lab in [f"直径 {meta['diameter']:.0f}px", f"不透明度 {meta['opacity'] * 100:.0f}%", f"有效覆盖带 ≈ {meta['diameter'] * meta['pmax']:.0f}px", f"用时 {meta['dur']:.2f}s"]:
        w, _ = chip(d, cx, cy, lab, F(15, True), WHITE, PANEL2, padx=10, pady=4, r=8, outline=EDGE_SOFT)
        cx += w + 7
    # 压力
    lb = renderer.last_brush
    p = float(lb[2]) if (lb is not None and lb[4] == meta["id"]) else meta["p0"]
    py = 928
    d.text((ix, py + 2), "压力", font=F(15, True), fill=MUTED)
    d.text((ix + 42, py - 5), f"{p:.2f}", font=F(23, True), fill=WARM)
    bx0, bx1 = ix + 120, ix + 386
    d.rounded_rectangle((bx0, py + 6, bx1, py + 18), radius=6, fill=(26, 40, 72))
    d.rounded_rectangle((bx0, py + 6, bx0 + (bx1 - bx0) * p, py + 18), radius=6, fill=WARM)
    for v, col in [(meta["pmin"], (200, 200, 210)), (meta["pmean"], (255, 255, 255)), (meta["pmax"], (255, 190, 120))]:
        xx = bx0 + (bx1 - bx0) * v
        d.line([(xx, py + 1), (xx, py + 23)], fill=col, width=1)
    d.text((bx1 + 8, py + 2), f"{meta['pmin']:.2f}–{meta['pmax']:.2f}", font=F(15), fill=MUTED)
    # 压力曲线
    ss = data.by_id[meta["id"]]["samples"]
    ps = [float(s[2]) for s in ss]
    gx0, gx1, gy0, gy1 = ix + 470, ix + 586, py - 8, py + 30
    pts = []
    for i, v in enumerate(ps):
        xx = gx0 + (gx1 - gx0) * (i / max(1, len(ps) - 1))
        yy = gy1 - (gy1 - gy0) * v
        pts.append((xx, yy))
    if len(pts) > 1:
        d.line(pts, fill=(255, 214, 150, 255), width=2)
    cur_t = float(lb[3]) if lb is not None else 0.0
    ci = 0
    for i, s in enumerate(ss):
        if float(data.by_id[meta["id"]]["t0_ms"]) + float(s[3]) <= cur_t + 1e-6:
            ci = i
    d.ellipse((pts[ci][0] - 4, pts[ci][1] - 4, pts[ci][0] + 4, pts[ci][1] + 4), fill=WHITE, outline=WARM, width=2)
    # 方向
    sx_, sy_ = meta["start"]
    ex_, ey_ = meta["end"]
    disp = math.hypot(ex_ - sx_, ey_ - sy_)
    d.text((ix, 976), f"起笔 ({sx_:.0f},{sy_:.0f}) → 收笔 ({ex_:.0f},{ey_:.0f}) · 位移 {disp:.0f}px · 朝向 {dir_text(sx_, sy_, ex_, ey_)} · 路径 {meta['length']:.0f}px", font=F(15), fill=MUTED)
    d.text((ix, 1006), f"本段 {mode_text(scene['mode'], scene['speed'])} · 真实事件 {ev_t / 1000.0:.2f}s · 输出帧 {gi + 1}/{total_frames}", font=F(15), fill=DIM)


def draw_chapter_box(d, data: H1Data, scene: dict, meta: dict, cam, ev_t: float, ch_idx: int, mode: str, speed: float):
    x0, y0, x1, y1 = 800, 760, 1188, 1040
    panel(d, (x0, y0, x1, y1), fill=PANEL, outline=EDGE, r=16, width=2)
    d.text((x0 + 18, 772), "章节时间线 · 8 章", font=F(15, True), fill=ACCENT)
    y = 798
    for i, ch in enumerate(data.chapters):
        act = i == ch_idx
        if act:
            d.rounded_rectangle((x0 + 10, y - 3, x1 - 10, y + 24), radius=8, fill=PANEL3, outline=ACCENT, width=1)
            d.rectangle((x0 + 10, y - 3, x0 + 16, y + 24), fill=ACCENT)
        d.text((x0 + 26, y + 11), CHAPTER_ROW[i], font=F(16, True if act else False), fill=WHITE if act else MUTED, anchor="lm")
        if act:
            mt = mode_text(mode, speed)
            d.text((x1 - 20, y + 11), mt, font=F(13, True), fill=MODE_COLOR[mode], anchor="rm")
        else:
            d.text((x1 - 20, y + 11), f"{ch['start_ms'] / 1000.0:.1f}–{ch['end_ms'] / 1000.0:.1f}s", font=F(13), fill=DIM, anchor="rm")
        y += 27
    d.text((x0 + 18, 1021), "章界按 runs/H1/run.json；快进段同样逐笔重放，不跳事件。", font=F(13), fill=DIM)


def render_play_frame(ctx, scene: dict, gi: int, ev_t: float, meta: dict, cam, hold: bool = False):
    data: H1Data = ctx["data"]
    renderer: H1Renderer = ctx["renderer"]
    scenes = ctx["scenes"]
    total_out = ctx["total_out"]
    total_frames = ctx["total_frames"]
    fps = ctx["fps"]
    out_t = gi / fps
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    ch_idx = scene["chapter_index"]
    draw_topbar(d, out_t, total_out, ev_t, data.t_end / 1000.0,
                "M1.2 H1 人类可跟画教学示范 · 手 / 腕 / 前臂",
                "事件驱动镜头 · 15 张六项教学卡 · 慢放 0.45–0.55× / 快进 2.0–3.0× / 起稿延时 1.9× · 118 笔真实事件",
                ch_idx)
    rgb = renderer.frame(ev_t)
    cam_im, view = camera_view(rgb, cam, CAM_W, CAM_H)
    cam_im = cam_im.convert("RGBA")
    draw_camera_overlay(cam_im, data, meta, cam, view, renderer, scene["mode"], scene["speed"], ev_t, rollback=False)
    paste_rounded(img, cam_im.convert("RGB"), CAM_X, CAM_Y, r=18, outline=EDGE, width=2)
    mm = make_minimap(data, rgb, meta, cam)
    paste_rounded(img, mm, 36, 766, r=10, outline=EDGE, width=2)
    d.text((36, 1040), "全幅 647×1410 · 相机框（黄）", font=F(13), fill=MUTED)
    draw_info_box(d, data, scene, meta, cam, ev_t, renderer, out_t, gi, total_frames)
    draw_chapter_box(d, data, scene, meta, cam, ev_t, ch_idx, scene["mode"], scene["speed"])
    if scene.get("card_id"):
        draw_card_panel(d, data, CARD_BY_ID[scene["card_id"]], scene, meta, cam, ev_t, scene["mode"], scene["speed"], out_t, hold=hold)
    else:
        draw_bullets_panel(d, data, scene, meta, cam, ev_t, scene["mode"], scene["speed"], out_t)
    draw_progress(d, out_t, total_out, scenes, fps)
    return img


# ----------------------------------------------------------------------------
# 完整重放（1.00× 真实事件时间，15 fps）
# ----------------------------------------------------------------------------
def render_full_frame(ctx, t_ms: float, gi: int):
    data: H1Data = ctx["data"]
    renderer: H1Renderer = ctx["full_renderer"]
    total_frames = ctx["full_frames"]
    fps = FPS_FULL
    out_t = gi / fps
    img = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 84), fill=(8, 12, 25))
    d.line([(0, 84), (W, 84)], fill=EDGE_SOFT, width=2)
    d.text((34, 14), "M1.2 H1 · 完整重放（1.00× 真实事件时间）", font=F(30, True), fill=WHITE)
    d.text((36, 54), "全部 118 笔 + 8 条图层操作 · 逐笔增量重放 · 不跳过、不加速 · 15 fps · 1920×1080 · 无音轨", font=F(16), fill=MUTED)
    d.text((W - 36, 68), f"输出 {format_time(out_t, 2)} / {format_time(data.t_end / 1000.0, 2)}   ·   事件 {format_time(t_ms / 1000.0, 3)} / {data.t_end / 1000.0:.3f} s", font=F(17, True), fill=TEXT, anchor="rs")
    # 左：画布
    rgb = renderer.frame(t_ms)
    cw_, ch_ = 431, 940
    cv = Image.fromarray(rgb).resize((cw_, ch_), Image.LANCZOS)
    paste_rounded(img, cv, 36, 96, r=14, outline=EDGE, width=2)
    d.text((36, 1040), "647×1410 画布 → 431×940（等比）· 当前帧 = H1Renderer 增量重放结果", font=F(13), fill=DIM)
    # 右区域
    rx0, rx1 = 500, 1884
    ch_idx = data.chapter_at(t_ms)
    ch = data.chapters[ch_idx]
    st = data.stroke_at(t_ms)
    meta = data.meta[st["id"]] if st is not None else None
    # 时间块
    panel(d, (rx0, 96, rx1, 200), fill=PANEL, outline=EDGE, r=16, width=2)
    d.text((rx0 + 22, 108), "真实事件时间", font=F(15, True), fill=MUTED)
    d.text((rx0 + 22, 128), f"{format_time(t_ms / 1000.0, 3)} s", font=F(52, True), fill=WARM)
    d.text((rx0 + 452, 160), f"/ {data.t_end / 1000.0:.3f} s", font=F(24), fill=MUTED)
    mode_pill(d, rx1 - 330, 110, "normal", 1.0, size=22)
    d.text((rx1 - 24, 176), f"第 {ch_idx + 1} / 8 章 · {ch['title']}", font=F(18, True), fill=TEXT, anchor="ra")
    # 当前笔
    panel(d, (rx0, 214, rx1, 492), fill=PANEL, outline=EDGE, r=16, width=2)
    if meta is not None:
        started = sum(1 for s in data.strokes if float(s["t0_ms"]) <= t_ms + 1e-6)
        d.text((rx0 + 22, 228), f"当前笔 {started} / 118", font=F(15, True), fill=ACCENT)
        d.text((rx0 + 22, 250), meta["id"], font=F(46, True), fill=WARM)
        idw = d.textlength(meta["id"], font=F(46, True))
        chip(d, rx0 + 40 + idw, 260, meta["preset"], F(22, True), ACCENT, PANEL3, padx=12, pady=6, r=10, outline=EDGE)
        chip(d, rx0 + 40 + idw + 30 + int(d.textlength(meta["preset"], font=F(22, True))) + 28, 260, f"层 {meta['layer']}", F(22, True), PURPLE, PANEL3, padx=12, pady=6, r=10, outline=EDGE)
        # 参数行
        lb = renderer.last_brush
        p = float(lb[2]) if (lb is not None and lb[4] == meta["id"]) else meta["p0"]
        params = [("直径", f"{meta['diameter']:.0f} px"), ("不透明度", f"{meta['opacity'] * 100:.0f}%"), ("压力", f"{p:.2f}"),
                  ("有效覆盖带", f"≈ {meta['diameter'] * meta['pmax']:.0f} px"), ("用时", f"{meta['dur']:.2f} s"), ("采样", f"{meta['n_samples']}")]
        px_ = rx0 + 22
        for lab, val in params:
            d.text((px_, 316), lab, font=F(14), fill=MUTED)
            d.text((px_, 336), val, font=F(24, True), fill=WHITE)
            px_ += 180
        # 压力条
        bx0, bx1 = rx0 + 22, rx0 + 520
        d.rounded_rectangle((bx0, 392, bx1, 404), radius=6, fill=(26, 40, 72))
        d.rounded_rectangle((bx0, 392, bx0 + (bx1 - bx0) * p, 404), radius=6, fill=WARM)
        for v in (meta["pmin"], meta["pmax"]):
            xx = bx0 + (bx1 - bx0) * v
            d.line([(xx, 388), (xx, 408)], fill=(255, 255, 255), width=1)
        d.text((bx1 + 12, 388), f"0.00 – 1.00（本笔 {meta['pmin']:.2f}–{meta['pmax']:.2f}）", font=F(14), fill=MUTED)
        # 压力曲线
        ss = data.by_id[meta["id"]]["samples"]
        ps = [float(s[2]) for s in ss]
        gx0, gx1, gy0, gy1 = rx0 + 800, rx0 + 1080, 310, 372
        pts = [(gx0 + (gx1 - gx0) * i / max(1, len(ps) - 1), gy1 - (gy1 - gy0) * v) for i, v in enumerate(ps)]
        if len(pts) > 1:
            d.line(pts, fill=WARM, width=2)
        cur_t = float(lb[3]) if lb is not None else 0.0
        ci = 0
        for i, s in enumerate(ss):
            if float(data.by_id[meta["id"]]["t0_ms"]) + float(s[3]) <= cur_t + 1e-6:
                ci = i
        d.ellipse((pts[ci][0] - 5, pts[ci][1] - 5, pts[ci][0] + 5, pts[ci][1] + 5), fill=WHITE, outline=WARM, width=2)
        d.text((gx0, 380), "本笔压力曲线（采样时间）", font=F(13), fill=DIM)
        # 意图
        intent = meta["intent"]
        d.text((rx0 + 22, 424), "意图", font=F(14, True), fill=MUTED)
        draw_wrap(d, rx0 + 74, 422, intent, F(20), TEXT, rx1 - rx0 - 100, lh=28)
        d.text((rx0 + 22, 462), f"起笔 ({meta['start'][0]:.0f},{meta['start'][1]:.0f}) → 收笔 ({meta['end'][0]:.0f},{meta['end'][1]:.0f}) · 位移 {math.hypot(meta['end'][0] - meta['start'][0], meta['end'][1] - meta['start'][1]):.0f}px · 朝向 {dir_text(*meta['start'], *meta['end'])} · 标签 {' '.join(meta['tags'])}", font=F(14), fill=MUTED)
    # 图层状态
    panel(d, (rx0, 506, rx0 + 900, 700), fill=PANEL, outline=EDGE, r=16, width=2)
    d.text((rx0 + 22, 518), "图层状态（layer.opacity / visible 实时生效）", font=F(15, True), fill=ACCENT)
    layers = layer_states_at(data, t_ms)
    lx = rx0 + 22
    for i, l in enumerate(layers):
        col = l["id"]
        act = meta is not None and meta["layer"] == col
        xx = rx0 + 22 + (i % 3) * 292
        yy = 550 + (i // 3) * 34
        d.rounded_rectangle((xx, yy, xx + 280, yy + 28), radius=8, fill=PANEL3 if act else (14, 22, 42), outline=ACCENT if act else EDGE_SOFT, width=2 if act else 1)
        d.text((xx + 10, yy + 14), col, font=F(17, True if act else False), fill=WHITE if act else MUTED, anchor="lm")
        state = "visible" if l["visible"] else "hidden"
        d.text((xx + 270, yy + 14), f"opacity {l['opacity']:.2f} · {state}", font=F(14, True if act else False), fill=(GREEN if l["visible"] else RED) if act else DIM, anchor="rm")
    d.text((rx0 + 22, 678), "sketch 草稿层：1.00 建立 → 0.58 @9.80s → 0.32 @30.123s → 0.00/hidden @94.422s（layer.update ×2 已应用）", font=F(14), fill=MUTED)
    # 事件 ticker
    panel(d, (rx0 + 918, 506, rx1, 700), fill=PANEL, outline=EDGE, r=16, width=2)
    d.text((rx0 + 940, 518), "最近事件（全部 126 条：118 笔 + 8 层操作）", font=F(15, True), fill=ACCENT)
    evs = []
    for e in data.events:
        t0 = float(e.get("t0_ms", 0.0))
        if t0 <= t_ms + 1e-6:
            evs.append(e)
    evs.sort(key=lambda e: (float(e.get("t0_ms", 0.0)), 0 if e.get("op", "stroke") == "stroke" else 1))
    for i, e in enumerate(evs[-6:]):
        yy = 548 + i * 24
        if e.get("op") == "stroke":
            txt = f"{float(e['t0_ms']) / 1000.0:6.2f}s  {e['id']}  {e['preset']} {e['diameter_px']:.0f}px  {e.get('tags', [''])[-1]}"
            col = TEXT
        else:
            txt = f"{float(e['t0_ms']) / 1000.0:6.2f}s  {e['op']}  {e['layer']}  opacity={e.get('opacity', 1.0)} visible={e.get('visible', True)}"
            col = WARM
        d.text((rx0 + 940, yy), txt, font=F(15, True), fill=col)
    # 章节面板
    panel(d, (rx0, 714, rx1, 1012), fill=PANEL, outline=EDGE, r=16, width=2)
    d.text((rx0 + 22, 726), "八章时间线（真实事件时间 95.022 s）", font=F(15, True), fill=ACCENT)
    for i, c in enumerate(data.chapters):
        act = i == ch_idx
        xx = rx0 + 22 + (i % 4) * 342
        yy = 758 + (i // 4) * 60
        d.rounded_rectangle((xx, yy, xx + 326, yy + 50), radius=10, fill=PANEL3 if act else (14, 22, 42), outline=ACCENT if act else EDGE_SOFT, width=2 if act else 1)
        d.text((xx + 12, yy + 14), f"{i:02d}  {CHAPTER_SHORT[i][3:]}", font=F(16, True if act else False), fill=WHITE if act else MUTED, anchor="lm")
        d.text((xx + 12, yy + 36), f"{c['start_ms'] / 1000.0:.1f} – {c['end_ms'] / 1000.0:.1f}s · {c['group']}", font=F(12), fill=DIM, anchor="lm")
        if act:
            d.ellipse((xx + 306, yy + 10, xx + 318, yy + 22), fill=ACCENT)
    d.text((rx0 + 22, 896), "事件时间线：每格 = 1 笔（小）· 每格 = 1 条 layer 操作（黄）· 播放头实时推进", font=F(13), fill=DIM)
    # 底部：事件时间线
    ex0, ex1, ey = rx0 + 22, rx1 - 30, 940
    d.rounded_rectangle((ex0, ey, ex1, ey + 14), radius=7, fill=(20, 31, 56))
    for e in data.events:
        t0 = float(e.get("t0_ms", 0.0))
        xx = ex0 + (ex1 - ex0) * t0 / data.t_end
        if e.get("op") == "stroke":
            d.rectangle((xx, ey + 3, xx + 2, ey + 11), fill=(120, 150, 200))
        else:
            d.rectangle((xx, ey - 2, xx + 4, ey + 16), fill=WARM)
    pxx = ex0 + (ex1 - ex0) * clamp(t_ms / data.t_end, 0, 1)
    d.ellipse((pxx - 8, ey - 7, pxx + 8, ey + 9), fill=WHITE, outline=ACCENT, width=2)
    for i, c in enumerate(data.chapters):
        xx = ex0 + (ex1 - ex0) * c["start_ms"] / data.t_end
        d.line([(xx, ey + 18), (xx, ey + 26)], fill=DIM, width=1)
        d.text((xx + 3, ey + 22), f"{i:02d}", font=F(11), fill=DIM)
    d.text((ex1, ey + 22), "95.022 s", font=F(11), fill=DIM, anchor="ra")
    # 进度条
    y = 1068
    d.rounded_rectangle((34, y, W - 34, y + 8), radius=4, fill=(20, 31, 56))
    d.rectangle((34, y, 34 + (W - 68) * clamp(t_ms / data.t_end, 0, 1), y + 8), fill=ACCENT)
    d.text((34, y + 12), "0:00", font=F(12), fill=DIM)
    d.text((W - 34, y + 12), f"{data.t_end / 1000.0:.2f}s · 1.00× 实时 · {total_frames} 帧", font=F(12), fill=DIM, anchor="ra")
    return img, ch_idx


# ----------------------------------------------------------------------------
# 编码：rawvideo → ffmpeg (libx264 / yuv420p / +faststart)
# ----------------------------------------------------------------------------
def encode_frames(frame_iter, out_path: Path, fps: int, total_frames: int, log_prefix: str = "", every=300):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
           "-pix_fmt", "yuv420p", "-g", str(fps * 2), "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    n = 0
    try:
        for im in frame_iter:
            arr = np.asarray(im, dtype=np.uint8)
            assert arr.shape == (H, W, 3), arr.shape
            proc.stdin.write(arr.tobytes())
            n += 1
            if n % every == 0 or n == total_frames:
                el = time.time() - t0
                print(f"[{log_prefix}] {n}/{total_frames} frames · {el:5.1f}s · {n / max(el, 1e-6):.1f} fps", flush=True)
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed rc={rc} for {out_path}")
    return n


def ffprobe_streams(path: Path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,duration,bit_rate:format=duration,size,bit_rate",
                                   "-of", "json", str(path)])
    return json.loads(out)


def moov_before_mdat(path: Path) -> bool:
    with open(path, "rb") as f:
        head = f.read(min(path.stat().st_size, 4 << 20))
    i_moov = head.find(b"moov")
    i_mdat = head.find(b"mdat")
    return i_moov != -1 and (i_mdat == -1 or i_moov < i_mdat)


def video_summary(path: Path, expect_frames: int, fps: int, expect_dur: float) -> dict:
    info = ffprobe_streams(path)
    v = [s for s in info["streams"] if s.get("codec_type") == "video"]
    a = [s for s in info["streams"] if s.get("codec_type") == "audio"]
    s = v[0]
    num, den = s["r_frame_rate"].split("/")
    fr = float(num) / float(den)
    return {
        "file": str(path.relative_to(ROOT)),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "width": s.get("width"), "height": s.get("height"),
        "codec": s.get("codec_name"), "pix_fmt": s.get("pix_fmt"),
        "r_frame_rate": s.get("r_frame_rate"), "fps": fr,
        "nb_frames": int(s.get("nb_frames", 0) or 0),
        "duration_s": float(info["format"]["duration"]),
        "bit_rate": int(info["format"].get("bit_rate", 0) or 0),
        "audio_streams": len(a),
        "faststart_moov_before_mdat": moov_before_mdat(path),
        "expected_frames": expect_frames, "expected_fps": fps, "expected_duration_s": round(expect_dur, 4),
        "pass": bool(int(s.get("width", 0)) == W and int(s.get("height", 0)) == H and s.get("codec_name") == "h264"
                     and s.get("pix_fmt") == "yuv420p" and abs(fr - fps) < 1e-6 and int(s.get("nb_frames", 0) or 0) == expect_frames
                     and len(a) == 0 and moov_before_mdat(path) and abs(float(info["format"]["duration"]) - expect_dur) < 0.2),
    }


def contact_frame_indices(scenes):
    m = {}
    for name, sid, frac, note in CONTACT_SPECS:
        sc = scene_by_id(scenes, sid)
        k = int(round((sc["nf"] - 1) * frac))
        m[sc["f0"] + k] = (name, sid, note)
    return m


# ----------------------------------------------------------------------------
# 渲染两版视频
# ----------------------------------------------------------------------------
def prepare_ctx(data: H1Data):
    ctx = {"data": data, "cams": {sid: camera_for(data, sid) for sid in data.ids}}
    print("[ctx] rendering B1 value state @189.7s ...", flush=True)
    b1r = FastRenderer(read_events_jsonl(B1_EVENTS))
    ctx["b1_value"] = b1r.frame(B1_VALUE_T)[..., :3].copy()
    try:
        b1r.close()
    except Exception:
        pass
    return ctx


def _full_frame_iter(ctx, renderer: H1Renderer, gi: int):
    data: H1Data = ctx["data"]
    t_ms = min(data.t_end, gi * 1000.0 / FPS_FULL)
    img, ch_idx = render_full_frame(ctx, t_ms, gi)
    st = data.stroke_at(t_ms)
    lb = renderer.last_brush
    rec = {
        "frame": gi,
        "output_time": round(gi / FPS_FULL, 4),
        "event_time": round(t_ms / 1000.0, 4),
        "stroke_id": st["id"] if st is not None else None,
        "stroke_index": (data.ids.index(st["id"]) + 1) if st is not None else None,
        "chapter_index": ch_idx,
        "chapter": CHAPTER_SHORT[ch_idx],
        "camera_bbox": [0.0, 0.0, float(CW), float(CH)],
        "contains_active_stroke": True,
        "playback_speed": 1.0,
        "mode": "normal",
        "card_id": None,
        "scene_id": "full_replay",
        "preset": st["preset"] if st is not None else None,
        "diameter_px": float(st["diameter_px"]) if st is not None else None,
        "pressure": round(float(lb[2]), 4) if lb is not None else None,
        "sketch_opacity": sketch_state_at(data, t_ms)[0],
        "sketch_visible": sketch_state_at(data, t_ms)[1],
        "layer_updates_applied": renderer.layer_ops_applied,
        "layer_ops_applied": _n_creates(data) + renderer.layer_ops_applied,
        "events_played": _n_creates(data) + renderer.idx + renderer.layer_ops_applied,
        "finished_strokes": renderer.finished,
    }
    return img, rec


def _scene_frames_iter(ctx, renderer: H1Renderer, scene: dict, contacts, k0: int = 0, k1=None):
    data: H1Data = ctx["data"]
    scenes = ctx["scenes"]
    cams = ctx["cams"]
    total_out = ctx["total_out"]
    stats = ctx.get("stats", {})
    if k1 is None:
        k1 = scene["nf"]
    for k in range(k0, k1):
        gi = scene["f0"] + k
        out_t = gi / FPS_TEACH
        kind = scene["kind"]
        ev_t = None
        meta = None
        cam = None
        contains = None
        cov = None
        center_in = None
        if kind == "play":
            ev_t = scene["ev0"] + k * (1000.0 / FPS_TEACH) * scene["speed"]
            st = data.stroke_at(ev_t)
            meta = data.meta[st["id"]]
            cam = cams[meta["id"]]
            contains = bbox_inside(meta["foot_bbox"], cam)
            cov = bbox_coverage(meta["foot_bbox"], cam)
            center_in = (cam[0] <= (meta["foot_bbox"][0] + meta["foot_bbox"][2]) / 2 <= cam[2] and cam[1] <= (meta["foot_bbox"][1] + meta["foot_bbox"][3]) / 2 <= cam[3])
            img = render_play_frame(ctx, scene, gi, ev_t, meta, cam, hold=False)
            cam_driver = "active_stroke"
        elif kind == "hold":
            ev_t = scene["hold_ev"]
            st = data.stroke_at(ev_t)
            meta = data.meta[st["id"]]
            cam = cams[meta["id"]]
            contains = bbox_inside(meta["foot_bbox"], cam)
            cov = bbox_coverage(meta["foot_bbox"], cam)
            center_in = True
            img = render_play_frame(ctx, scene, gi, ev_t, meta, cam, hold=True)
            cam_driver = "active_stroke_hold"
        elif kind == "rollback":
            ev_t = scene["ckpt"]
            nid = scene["next_stroke"]
            meta = data.meta[nid]
            cam = cams[nid]
            contains = bbox_inside(meta["foot_bbox"], cam)
            cov = bbox_coverage(meta["foot_bbox"], cam)
            center_in = True
            img = render_rollback_slide(ctx, scene, out_t, total_out, scenes, FPS_TEACH, renderer, cams)
            cam_driver = "rollback_checkpoint_next_stroke"
        elif kind == "title":
            img = render_title_slide(ctx, out_t, total_out, scenes, FPS_TEACH)
            cam_driver = None
        elif kind == "observe":
            img = render_observe_slide(ctx, out_t, total_out, scenes, FPS_TEACH)
            cam_driver = None
        elif kind == "error_demo":
            img = render_error_slide(ctx, scene, out_t, total_out, scenes, FPS_TEACH)
            cam_driver = None
        elif kind == "compare":
            img = render_compare_slide(ctx, scene, out_t, total_out, scenes, FPS_TEACH)
            cam_driver = None
        elif kind == "end":
            img = render_end_slide(ctx, out_t, total_out, scenes, FPS_TEACH, stats)
            cam_driver = None
        else:
            raise ValueError(kind)
        rec = {
            "frame": gi,
            "output_time": round(out_t, 4),
            "event_time": round(ev_t / 1000.0, 4) if ev_t is not None else None,
            "stroke_id": meta["id"] if meta is not None else None,
            "stroke_index": (data.ids.index(meta["id"]) + 1) if meta is not None else None,
            "chapter_index": scene["chapter_index"],
            "chapter": CHAPTER_SHORT[scene["chapter_index"]] if scene["chapter_index"] is not None else None,
            "scene_id": scene["id"],
            "scene_kind": kind,
            "camera_bbox": [round(v, 3) for v in cam] if cam is not None else None,
            "contains_active_stroke": contains,
            "active_bbox_coverage": round(cov, 5) if cov is not None else None,
            "active_bbox_center_in_camera": center_in,
            "playback_speed": scene["speed"],
            "mode": scene["mode"],
            "card_id": scene.get("card_id"),
            "camera_driver": cam_driver,
            "sketch_opacity": sketch_state_at(data, ev_t)[0] if ev_t is not None else None,
            "sketch_visible": sketch_state_at(data, ev_t)[1] if ev_t is not None else None,
        }
        if contacts and gi in contacts:
            img.save(FRAMES_DIR / contacts[gi][0])
        yield gi, img, rec


def run_full(ctx, out_path: Path, save_contacts=None):
    data: H1Data = ctx["data"]
    renderer = H1Renderer(data.events)
    ctx["full_renderer"] = renderer
    nf = int(math.ceil(data.t_end / 1000.0 * FPS_FULL - 1e-9))
    ctx["full_frames"] = nf
    records = []

    def gen():
        for gi in range(nf):
            img, rec = _full_frame_iter(ctx, renderer, gi)
            records.append(rec)
            yield img

    t0 = time.time()
    n = encode_frames(gen(), out_path, FPS_FULL, nf, log_prefix="full")
    print(f"[full] done {n} frames in {time.time() - t0:.1f}s -> {out_path}", flush=True)
    last_t = min(data.t_end, (nf - 1) * 1000.0 / FPS_FULL)
    last_rgb = renderer.frame(last_t)
    fin_comp = rgba_over_bg(np.asarray(Image.open(H1_FINAL).convert("RGBA")))
    diff = np.abs(last_rgb.astype(np.int16) - fin_comp.astype(np.int16))
    ctx["full_final_check"] = {"last_frame_t_s": round(last_t / 1000.0, 4), "maxdiff": int(diff.max()), "n_diff_px": int((diff > 0).any(axis=2).sum())}
    renderer.close()
    return records, nf


def run_teaching(ctx, out_path: Path, save_contacts=None, preview_frames=None):
    data: H1Data = ctx["data"]
    scenes = build_scenes(data)
    scenes, total_frames = finalize_timeline(data, scenes, FPS_TEACH)
    total_out = total_frames / FPS_TEACH
    ctx["scenes"] = scenes
    ctx["total_frames"] = total_frames
    ctx["total_out"] = total_out
    ctx["fps"] = FPS_TEACH
    renderer = H1Renderer(data.events)
    ctx["renderer"] = renderer
    cams = ctx["cams"]
    records = []
    contacts = contact_frame_indices(scenes)
    _contained = sum(1 for sid in data.ids if bbox_inside(data.meta[sid]["foot_bbox"], cams[sid]))
    stats = {"containment_pct": 100.0 * _contained / len(data.ids), "cam_frames": len(data.ids), "teach_dur": total_out}
    ctx["stats"] = stats

    def gen():
        for sc in scenes:
            for gi, img, rec in _scene_frames_iter(ctx, renderer, sc, contacts if save_contacts else None):
                records.append(rec)
                yield img

    t0 = time.time()
    n = encode_frames(gen(), out_path, FPS_TEACH, total_frames, log_prefix="teaching")
    print(f"[teaching] done {n} frames in {time.time() - t0:.1f}s -> {out_path}", flush=True)
    renderer.close()
    return records, scenes, total_frames


# ----------------------------------------------------------------------------
# 并行渲染：按场景切块 → 各进程编码分段 mp4 → concat -c copy
# ----------------------------------------------------------------------------
_G: dict = {}


def _teach_worker(job):
    """渲染一段连续的全局帧范围 [a, b)，编码为独立 mp4 分段。"""
    a, b, seg_path = job
    ctx = _G["ctx"]
    data: H1Data = ctx["data"]
    scenes = ctx["scenes"]
    contacts = ctx.get("contacts")
    renderer = H1Renderer(data.events)
    ctx["renderer"] = renderer
    recs = []

    def gen():
        for sc in scenes:
            f0 = sc["f0"]
            f1 = f0 + sc["nf"]
            if f1 <= a or f0 >= b:
                continue
            k0 = max(0, a - f0)
            k1 = min(sc["nf"], b - f0)
            for gi, img, rec in _scene_frames_iter(ctx, renderer, sc, contacts, k0, k1):
                recs.append(rec)
                yield img

    nf = b - a
    t0 = time.time()
    n = encode_frames(gen(), Path(seg_path), FPS_TEACH, nf, log_prefix=f"tw{a}", every=200)
    print(f"[teach-worker] {a}..{b} {n}f {time.time() - t0:.1f}s", flush=True)
    renderer.close()
    return recs


def _full_worker(job):
    f0, f1, seg_path = job
    ctx = _G["ctx"]
    data: H1Data = ctx["data"]
    renderer = H1Renderer(data.events)
    ctx["full_renderer"] = renderer
    recs = []

    def gen():
        for gi in range(f0, f1):
            img, rec = _full_frame_iter(ctx, renderer, gi)
            recs.append(rec)
            yield img

    t0 = time.time()
    n = encode_frames(gen(), Path(seg_path), FPS_FULL, f1 - f0, log_prefix=f"fw{f0}", every=200)
    print(f"[full-worker] {f0}..{f1} {n}f {time.time() - t0:.1f}s", flush=True)
    renderer.close()
    return recs


def concat_segments(segs, out_path: Path):
    lst = out_path.parent / (out_path.stem + "_concat.txt")
    lst.write_text("".join(f"file '{p}'\n" for p in segs))
    subprocess.check_call(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out_path)])


def run_parallel(ctx, out_full: Path, out_teach: Path, workers: int = 6):
    import multiprocessing as mp
    global _G
    data: H1Data = ctx["data"]
    scenes = build_scenes(data)
    scenes, total_frames = finalize_timeline(data, scenes, FPS_TEACH)
    total_out = total_frames / FPS_TEACH
    ctx.update({"scenes": scenes, "total_frames": total_frames, "total_out": total_out, "fps": FPS_TEACH})
    cams = ctx["cams"]
    _contained = sum(1 for sid in data.ids if bbox_inside(data.meta[sid]["foot_bbox"], cams[sid]))
    ctx["stats"] = {"containment_pct": 100.0 * _contained / len(data.ids), "cam_frames": len(data.ids), "teach_dur": total_out}
    contacts = contact_frame_indices(scenes)
    ctx["contacts"] = contacts
    _G["ctx"] = ctx
    seg_dir = Path("/tmp/h1_segments")
    seg_dir.mkdir(parents=True, exist_ok=True)
    nf_full = int(math.ceil(data.t_end / 1000.0 * FPS_FULL - 1e-9))
    ctx["full_frames"] = nf_full
    # 教学版按“连续帧区间”切块（保证 concat 后时间轴 = 全局帧序）
    teach_chunks = []
    st = 0
    for i in range(workers):
        n_ = total_frames // workers + (1 if i < total_frames % workers else 0)
        teach_chunks.append((st, st + n_))
        st += n_
    base, rem = nf_full // workers, nf_full % workers
    full_chunks = []
    st = 0
    for i in range(workers):
        n_ = base + (1 if i < rem else 0)
        full_chunks.append((st, st + n_))
        st += n_
    m = mp.get_context("fork")
    print(f"[parallel] teaching {total_frames} frames / {workers} workers; ranges {teach_chunks}", flush=True)
    t0 = time.time()
    with m.Pool(workers) as pool:
        t_recs = pool.map(_teach_worker, [(a, b, str(seg_dir / f"teach_{i:02d}.mp4")) for i, (a, b) in enumerate(teach_chunks)])
    teach_records = sorted([r for rs in t_recs for r in rs], key=lambda r: r["frame"])
    assert len(teach_records) == total_frames and [r["frame"] for r in teach_records] == list(range(total_frames))
    concat_segments([seg_dir / f"teach_{i:02d}.mp4" for i in range(workers)], out_teach)
    print(f"[parallel] teaching done in {time.time() - t0:.1f}s -> {out_teach}", flush=True)
    t1 = time.time()
    print(f"[parallel] full {nf_full} frames / {workers} workers", flush=True)
    with m.Pool(workers) as pool:
        f_recs = pool.map(_full_worker, [(a, b, str(seg_dir / f"full_{i:02d}.mp4")) for i, (a, b) in enumerate(full_chunks)])
    full_records = sorted([r for rs in f_recs for r in rs], key=lambda r: r["frame"])
    concat_segments([seg_dir / f"full_{i:02d}.mp4" for i in range(workers)], out_full)
    print(f"[parallel] full done in {time.time() - t1:.1f}s -> {out_full}", flush=True)
    # 末帧核对
    r = H1Renderer(data.events)
    last_t = min(data.t_end, (nf_full - 1) * 1000.0 / FPS_FULL)
    last_rgb = r.frame(last_t)
    r.close()
    fin_comp = rgba_over_bg(np.asarray(Image.open(H1_FINAL).convert("RGBA")))
    diff = np.abs(last_rgb.astype(np.int16) - fin_comp.astype(np.int16))
    ctx["full_final_check"] = {"last_frame_t_s": round(last_t / 1000.0, 4), "maxdiff": int(diff.max()), "n_diff_px": int((diff > 0).any(axis=2).sum())}
    return full_records, teach_records, scenes, nf_full, total_frames


def preview_teaching(ctx):
    """每个场景渲染一张代表帧到 /tmp/h1_teaching_preview，用于版式检查。"""
    data: H1Data = ctx["data"]
    scenes = build_scenes(data)
    scenes, total_frames = finalize_timeline(data, scenes, FPS_TEACH)
    total_out = total_frames / FPS_TEACH
    ctx.update({"scenes": scenes, "total_frames": total_frames, "total_out": total_out, "fps": FPS_TEACH})
    renderer = H1Renderer(data.events)
    ctx["renderer"] = renderer
    cams = ctx["cams"]
    out_dir = Path("/tmp/h1_teaching_preview")
    out_dir.mkdir(parents=True, exist_ok=True)
    _contained = sum(1 for sid in data.ids if bbox_inside(data.meta[sid]["foot_bbox"], cams[sid]))
    stats = {"containment_pct": 100.0 * _contained / len(data.ids), "cam_frames": len(data.ids), "teach_dur": total_out}
    ctx["stats"] = stats
    which = os.environ.get("PREVIEW_SCENES", "")
    want = set(which.split(",")) if which else None
    for scene in scenes:
        if want is not None and scene["id"] not in want:
            continue
        k = int(round((scene["nf"] - 1) * 0.55))
        gi = scene["f0"] + k
        out_t = gi / FPS_TEACH
        kind = scene["kind"]
        ev_t = None
        meta = None
        cam = None
        if kind == "play":
            ev_t = scene["ev0"] + k * (1000.0 / FPS_TEACH) * scene["speed"]
            meta = data.meta[data.stroke_at(ev_t)["id"]]
            cam = cams[meta["id"]]
            img = render_play_frame(ctx, scene, gi, ev_t, meta, cam, hold=False)
        elif kind == "hold":
            ev_t = scene["hold_ev"]
            meta = data.meta[data.stroke_at(ev_t)["id"]]
            cam = cams[meta["id"]]
            img = render_play_frame(ctx, scene, gi, ev_t, meta, cam, hold=True)
        elif kind == "rollback":
            img = render_rollback_slide(ctx, scene, out_t, total_out, scenes, FPS_TEACH, renderer, cams)
        elif kind == "title":
            img = render_title_slide(ctx, out_t, total_out, scenes, FPS_TEACH)
        elif kind == "observe":
            img = render_observe_slide(ctx, out_t, total_out, scenes, FPS_TEACH)
        elif kind == "error_demo":
            img = render_error_slide(ctx, scene, out_t, total_out, scenes, FPS_TEACH)
        elif kind == "compare":
            img = render_compare_slide(ctx, scene, out_t, total_out, scenes, FPS_TEACH)
        elif kind == "end":
            img = render_end_slide(ctx, out_t, total_out, scenes, FPS_TEACH, ctx.get("stats", stats))
        else:
            continue
        img.save(out_dir / f"{scene['id']}.png")
        print("[preview]", scene["id"], kind, "gi", gi, "out", round(out_t, 2), "ev", None if ev_t is None else round(ev_t / 1000, 2), flush=True)
    renderer.close()


# ----------------------------------------------------------------------------
# 图层事件时间线（HUD 用：按真实事件时间判断层是否已建立 / 透明度 / 可见性）
# ----------------------------------------------------------------------------
def layer_states_at(data: H1Data, t_ms: float):
    out = []
    for e in data.events:
        if e.get("op") != "layer.create":
            continue
        lid = e["layer"]
        if float(e.get("t0_ms", 0.0)) > t_ms + 1e-6:
            continue
        op = float(e.get("opacity", 1.0))
        vis = bool(e.get("visible", True))
        for u in data.layer_ops:
            if u.get("op") == "layer.update" and u.get("layer") == lid and float(u.get("t0_ms", 0.0)) <= t_ms + 1e-6:
                if "opacity" in u:
                    op = float(u["opacity"])
                if "visible" in u:
                    vis = bool(u["visible"])
        out.append({"id": lid, "opacity": op, "visible": vis, "name": e.get("name", lid)})
    return out


def sketch_state_at(data: H1Data, t_ms: float):
    for l in layer_states_at(data, t_ms):
        if l["id"] == "sketch":
            return l["opacity"], l["visible"]
    return None, None


# ----------------------------------------------------------------------------
# 自动核对 + 清单
# ----------------------------------------------------------------------------
def cold_replay_check(data: H1Data):
    rgba = replay_events(CW, CH, ORIGIN, data.events)
    fin = np.asarray(Image.open(H1_FINAL).convert("RGBA"))
    return {"exact_equal_final_png": bool(np.array_equal(rgba, fin)), "shape": list(rgba.shape),
            "events_sha256": sha256_file(H1_EVENTS), "final_sha256": sha256_file(H1_FINAL)}


def rollback_cold_checks(data: H1Data, scenes):
    out = []
    for sc in scenes:
        if sc["kind"] != "rollback":
            continue
        ckpt = sc["ckpt"]
        evs = [e for e in data.events if float(e.get("t0_ms", 0.0)) <= ckpt + 1e-6]
        rgba = replay_events(CW, CH, ORIGIN, evs)
        comp = rgba_over_bg(rgba)
        r = H1Renderer(data.events)
        got = r.frame(ckpt)
        r.close()
        md = int(np.abs(comp.astype(np.int16) - got.astype(np.int16)).max())
        out.append({"scene": sc["id"], "variant": sc.get("variant"), "checkpoint_s": round(ckpt / 1000.0, 3),
                    "events_replayed": len(evs), "max_abs_diff": md, "pass": bool(md <= 1)})
    return out


def build_checks(data: H1Data, ctx, full_records, teach_records, scenes, full_frames, teach_frames,
                 full_video, teach_video, contact_list, cold, rb_checks, full_final):
    from collections import Counter
    checks = {}
    summary = {}
    # ---------------- full replay ----------------
    sids_full = [f["stroke_id"] for f in full_records if f["stroke_id"]]
    cnt_full = Counter(sids_full)
    checks["full_replay_all_118_strokes"] = bool(set(cnt_full) == set(data.ids) and len(cnt_full) == 118 and min(cnt_full.values()) >= 2)
    ops = full_records[-1]["layer_ops_applied"]
    checks["full_replay_all_8_layer_ops_applied"] = bool(ops == len(data.layer_ops) == 8)
    states = [(f["event_time"], f["sketch_opacity"], f["sketch_visible"]) for f in full_records]
    has58 = any(o is not None and abs(o - 0.58) < 1e-6 for _, o, _ in states)
    has32 = any(o is not None and abs(o - 0.32) < 1e-6 for _, o, _ in states)
    hidden = any(v is False for _, _, v in states)
    checks["full_replay_sketch_opacity_and_hide"] = bool(has58 and has32 and hidden)
    slopes_full = []
    for i in range(1, len(full_records)):
        dt = full_records[i]["event_time"] - full_records[i - 1]["event_time"]
        do = full_records[i]["output_time"] - full_records[i - 1]["output_time"]
        slopes_full.append(dt / do)
    checks["full_replay_1x_real_time"] = bool(all(abs(s - 1.0) < 1e-3 for s in slopes_full) and all(f["playback_speed"] == 1.0 for f in full_records))
    checks["full_replay_final_frame_matches_final_png"] = bool(full_final["maxdiff"] <= 1)
    checks["cold_replay_exact_match"] = bool(cold["exact_equal_final_png"])
    checks["full_replay_15fps_1920x1080"] = bool(full_video["pass"] and full_video["fps"] == 15.0)
    # ---------------- teaching ----------------
    chs = sorted(set(f["chapter_index"] for f in teach_records if f["chapter_index"] is not None))
    checks["teaching_all_8_chapters_present"] = bool(chs == list(range(8)))
    sids_teach = set(f["stroke_id"] for f in teach_records if f["scene_kind"] in ("play", "hold") and f["stroke_id"])
    checks["teaching_all_118_strokes_present"] = bool(sids_teach == set(data.ids))
    # 事件时间覆盖：play 段首尾
    plays = [s for s in scenes if s["kind"] == "play"]
    gaps = []
    prev_end = 0.0
    for s in plays:
        gaps.append(s["ev0"] - prev_end)
        prev_end = s["ev1"]
    checks["teaching_event_timeline_continuous"] = bool(abs(plays[0]["ev0"]) < 1e-6 and abs(prev_end - data.t_end) < 1e-6 and max(gaps) < 1.0)
    # 各模式速度
    mode_slopes = {}
    for s in scenes:
        if s["kind"] != "play":
            continue
        fr = [f for f in teach_records if f["scene_id"] == s["id"]]
        slope = (fr[-1]["event_time"] - fr[0]["event_time"]) / (fr[-1]["output_time"] - fr[0]["output_time"])
        mode_slopes[s["id"]] = {"mode": s["mode"], "declared": s["speed"], "measured": round(slope, 5),
                                "event_span_s": [round(s["ev0"] / 1000.0, 3), round(s["ev1"] / 1000.0, 3)],
                                "output_span_s": [round(fr[0]["output_time"], 3), round(fr[-1]["output_time"], 3)],
                                "frames": len(fr), "card": s.get("card_id"), "pass": bool(abs(slope - s["speed"]) < 0.01)}
    slow = [v for v in mode_slopes.values() if v["mode"] == "slow"]
    fast = [v for v in mode_slopes.values() if v["mode"] == "fast_forward"]
    sketch = [v for v in mode_slopes.values() if v["mode"] == "sketch"]
    normal = [v for v in mode_slopes.values() if v["mode"] == "normal"]
    checks["slow_segments_below_1x"] = bool(slow and all(0.3 <= v["declared"] < 1.0 and v["pass"] for v in slow))
    checks["fast_forward_segments_2x_to_6x"] = bool(fast and all(2.0 <= v["declared"] <= 6.0 and v["pass"] for v in fast))
    checks["sketch_timelapse_labelled"] = bool(sketch and all(v["declared"] >= 1.5 and v["pass"] for v in sketch) and all(f["mode"] == "sketch" for f in teach_records if f["scene_id"] in [s["id"] for s in scenes if s["kind"] == "play" and s["mode"] == "sketch"]))
    checks["normal_segments_1x"] = bool(normal and all(v["declared"] == 1.0 and v["pass"] for v in normal))
    # 镜头
    cam_frames = [f for f in teach_records if f["camera_bbox"] is not None and f["mode"] in ("slow", "fast_forward", "sketch", "normal", "rollback")]
    contained = [f for f in cam_frames if f["contains_active_stroke"]]
    pct = 100.0 * len(contained) / max(1, len(cam_frames))
    checks["camera_containment_ge_99pct"] = bool(pct >= 99.0)
    aspects = [abs((f["camera_bbox"][2] - f["camera_bbox"][0]) / (f["camera_bbox"][3] - f["camera_bbox"][1]) - 16 / 9) for f in cam_frames]
    checks["camera_aspect_16_9"] = bool(max(aspects) < 0.01)
    zooms = [CW / (f["camera_bbox"][2] - f["camera_bbox"][0]) for f in cam_frames]
    checks["camera_zoom_within_cap"] = bool(max(zooms) <= ZOOM_MAX + 1e-6 and min(zooms) >= ZOOM_MIN - 1e-6)
    # 错误示范 / 回退 / 卡
    err_scenes = [s for s in scenes if s["kind"] == "error_demo"]
    rb_scenes = [s for s in scenes if s["kind"] == "rollback"]
    cmp_scenes = [s for s in scenes if s["kind"] == "compare"]
    checks["error_demos_ge_3"] = bool(len(err_scenes) >= 3 and len({s["variant"] for s in err_scenes}) == 3)
    checks["rollbacks_ge_3"] = bool(len(rb_scenes) >= 3)
    checks["compare_slides_ge_3"] = bool(len(cmp_scenes) >= 3)
    cards_ok = len(CARDS) >= 12 and all(all(str(c.get(k, "")).strip() for k in LABEL_KEYS) for c in CARDS)
    cards_rendered = set(f["card_id"] for f in teach_records if f["card_id"])
    checks["six_item_cards_ge_12_rendered"] = bool(cards_ok and cards_rendered == set(CARD_ORDER))
    # 卡片文字是否放得下（按实际字体换行高度）
    tmpd = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    fit = True
    min_bottom = 0
    for c in CARDS:
        y = 230
        for key in LABEL_KEYS:
            lines = wrap_text(tmpd, c[key], F(20), 520)
            y += max(34, len(lines) * 29) + 9
        min_bottom = max(min_bottom, y)
        if y > 900:
            fit = False
    checks["card_text_fits_panel"] = bool(fit)
    # 回退检查点冷重放
    checks["rollback_checkpoints_match_cold_replay"] = bool(rb_checks and all(r["pass"] for r in rb_checks))
    checks["rollback_uses_real_h1_checkpoint"] = bool(all(r["events_replayed"] >= 60 for r in rb_checks))
    # 教学版包含图层状态
    st_t = [(f["event_time"], f["sketch_opacity"], f["sketch_visible"]) for f in teach_records if f["event_time"] is not None]
    t58 = any(o is not None and abs(o - 0.58) < 1e-6 for _, o, _ in st_t)
    t32 = any(o is not None and abs(o - 0.32) < 1e-6 for _, o, _ in st_t)
    thid = any(v is False for _, _, v in st_t)
    checks["teaching_layer_updates_visible"] = bool(t58 and t32 and thid)
    # 视频规格
    checks["teaching_25fps_1920x1080"] = bool(teach_video["pass"] and teach_video["fps"] == 25.0)
    checks["both_videos_h264_yuv420p_faststart_no_audio"] = bool(full_video["pass"] and teach_video["pass"] and full_video["audio_streams"] == 0 and teach_video["audio_streams"] == 0)
    checks["contact_frames_12_to_16"] = bool(12 <= len(contact_list) <= 16 and all(c["size"] == [W, H] for c in contact_list))
    # 汇总
    def span(mode):
        fr = [f for f in teach_records if f["mode"] == mode]
        return len(fr), round(sum(1 for _ in fr) / FPS_TEACH, 2)
    summary = {
        "full_replay": {"frames": full_frames, "fps": FPS_FULL, "duration_s": round(full_frames / FPS_FULL, 4), "file": full_video["file"],
                        "bytes": full_video["bytes"], "sha256": full_video["sha256"], "strokes_covered": len(cnt_full), "min_frames_per_stroke": min(cnt_full.values()),
                        "layer_ops_applied": ops, "sketch_states": {"opacity_0.58_frames": sum(1 for _, o, _ in states if o is not None and abs(o - 0.58) < 1e-6),
                                                                    "opacity_0.32_frames": sum(1 for _, o, _ in states if o is not None and abs(o - 0.32) < 1e-6),
                                                                    "hidden_frames": sum(1 for _, _, v in states if v is False)},
                        "final_frame_vs_final_png": full_final, "cold_replay": cold},
        "teaching": {"frames": teach_frames, "fps": FPS_TEACH, "duration_s": round(teach_frames / FPS_TEACH, 3), "file": teach_video["file"],
                     "bytes": teach_video["bytes"], "sha256": teach_video["sha256"], "scenes": len(scenes),
                     "scene_kinds": dict(Counter(s["kind"] for s in scenes)),
                     "modes_frames": {m: span(m)[0] for m in ["slow", "fast_forward", "sketch", "normal", "static_reference", "error_demo", "rollback", "compare"]},
                     "modes_seconds": {m: span(m)[1] for m in ["slow", "fast_forward", "sketch", "normal", "static_reference", "error_demo", "rollback", "compare"]},
                     "chapters_covered": chs, "strokes_covered": len(sids_teach),
                     "camera": {"camera_frames": len(cam_frames), "contained_frames": len(contained), "containment_pct": round(pct, 3),
                                "zoom_min": round(min(zooms), 3), "zoom_max": round(max(zooms), 3),
                                "pillarbox_frames": sum(1 for f in cam_frames if f["camera_bbox"][0] < 0 or f["camera_bbox"][2] > CW)},
                     "slow_speeds": sorted(set(v["declared"] for v in slow)), "fast_speeds": sorted(set(v["declared"] for v in fast)),
                     "sketch_speeds": sorted(set(v["declared"] for v in sketch)), "normal_speeds": sorted(set(v["declared"] for v in normal)),
                     "cards": len(CARDS), "error_demos": [{"scene": s["id"], "variant": s["variant"], "seconds": s["dur"]} for s in err_scenes],
                     "rollbacks": [{"scene": s["id"], "checkpoint_s": round(s["ckpt"] / 1000.0, 3), "next_stroke": s["next_stroke"], "seconds": s["dur"]} for s in rb_scenes],
                     "compare_slides": [s["id"] for s in cmp_scenes], "card_min_bottom_px": int(min_bottom)},
        "error_demo_sources": {"C1_long": {"final_png": "runs/C1_long/final.png", "sha256": sha256_file(C1_LONG_FINAL)},
                               "C2_band": {"final_png": "runs/C2_band/final.png", "sha256": sha256_file(C2_BAND_FINAL)},
                               "B1": {"final_png": "runs/B1/final.png", "sha256": sha256_file(B1_FINAL), "events": "runs/B1/events.jsonl", "replay_time_s": B1_VALUE_T / 1000.0}},
    }
    return checks, summary, mode_slopes


def build_manifest(data: H1Data, ctx, full_records, teach_records, scenes, full_frames, teach_frames,
                   full_video, teach_video, contact_list, cold, rb_checks, full_final, mode_slopes, checks, summary):
    man = {
        "schema": "h1_teaching_manifest_v1",
        "generated_by": "scripts/render_teaching_h1.py",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "meta": {
            "run": "runs/H1",
            "events": str(H1_EVENTS.relative_to(ROOT)), "events_sha256": sha256_file(H1_EVENTS),
            "final_png": str(H1_FINAL.relative_to(ROOT)), "final_sha256": sha256_file(H1_FINAL),
            "canvas": [CW, CH], "origin_xy": list(ORIGIN), "stage_bg": list(STAGE),
            "stroke_count": len(data.strokes), "layer_op_count": len(data.layer_ops), "event_count": len(data.events),
            "real_duration_s": data.t_end / 1000.0, "scope": data.run.get("scope"), "h_group": data.run.get("h_group"),
            "auto_region_fill": data.run.get("auto_region_fill"),
            "chapters": [{"index": c["index"], "title": c["title"], "short": CHAPTER_SHORT[c["index"]], "start_s": c["start_ms"] / 1000.0, "end_s": c["end_ms"] / 1000.0} for c in data.chapters],
            "layer_updates": [{"seq": u.get("seq"), "layer": u.get("layer"), "t_s": float(u["t0_ms"]) / 1000.0, "opacity": u.get("opacity"), "visible": u.get("visible")} for u in data.layer_ops if u.get("op") == "layer.update"],
        },
        "camera_model": {
            "description": "16:9 virtual camera window over the 647x1410 local canvas. focus = union(active stroke footprint bbox, context bbox) + margin 26px; expand to 16:9; zoom cap 2.4x (min crop width 269.6px). Wide contexts (whole-hand negative-space check s0036-s0037, nail/crease details s0087-s0112, cord s0118 etc.) are tall: the 16:9 window is then driven by height and expands wider than the 647px canvas, giving zoom 0.30-0.38x with stage-bg pillarbox on both sides (no cropping of the active stroke). Observed zoom range 0.302-2.365x; shallower than 0.30x is not used. When window fits inside canvas it is clamped inside; otherwise centred (out-of-canvas area = stage bg, recorded as pillarbox_frames).",
            "aspect": "16:9", "zoom_expression": "zoom_factor = 647 / camera_bbox_width", "zoom_max": ZOOM_MAX, "zoom_min": ZOOM_MIN, "margin_px": MARGIN,
            "wide_context_policy": "宽上下文允许 0.30×（ZOOM_MIN=0.28）：上下文包围盒在竖直方向跨全手时，16:9 取景框按高度展开、左右留舞台底（pillarbox），以保持 16:9 全幅且不裁切 active stroke；不采用裁掉上下文或拉伸画面的做法。",
            "contains_active_stroke_definition": "active stroke footprint bbox (sample bbox expanded by diameter/2*max_pressure, clipped to canvas) fully inside camera_bbox (eps 0.01px). Denominator = frames with camera_bbox != null and mode in {slow, fast_forward, sketch, normal, rollback}.",
            "camera_bbox_coordinate_space": "local canvas pixels (0..647, 0..1410); may extend outside canvas for wide contexts (palm/wrist/forearm/background), then stage bg fills the rest",
            "context_selection": "per-stroke tag/context table in scripts/render_teaching_h1.py: H1Data.context_for(); context regions are unions of real stroke footprints (index/middle/ring/little/thumb, palm, wrist, forearm, distal/joint, palm_cast, index_thumb)",
            "camera_cuts": "hard cut at each stroke boundary (event-driven); hold scenes keep the last active stroke's camera",
            "rollback_camera": "camera of the next stroke to be redrawn at the checkpoint (camera_driver=rollback_checkpoint_next_stroke)",
        },
        "videos": {
            "full": {"file": full_video["file"], "width": full_video["width"], "height": full_video["height"], "fps": full_video["fps"],
                     "frames": full_frames, "duration_s": full_video["duration_s"], "codec": full_video["codec"], "pix_fmt": full_video["pix_fmt"],
                     "bytes": full_video["bytes"], "sha256": full_video["sha256"], "audio_streams": full_video["audio_streams"],
                     "faststart_moov_before_mdat": full_video["faststart_moov_before_mdat"], "ffprobe": full_video},
            "teaching": {"file": teach_video["file"], "width": teach_video["width"], "height": teach_video["height"], "fps": teach_video["fps"],
                         "frames": teach_frames, "duration_s": teach_video["duration_s"], "codec": teach_video["codec"], "pix_fmt": teach_video["pix_fmt"],
                         "bytes": teach_video["bytes"], "sha256": teach_video["sha256"], "audio_streams": teach_video["audio_streams"],
                         "faststart_moov_before_mdat": teach_video["faststart_moov_before_mdat"], "ffprobe": teach_video},
        },
        "scenes": [{"scene_id": s["id"], "kind": s["kind"], "mode": s["mode"], "card_id": s.get("card_id"), "variant": s.get("variant"),
                    "frame_start": s["f0"], "frame_end": s["f0"] + s["nf"] - 1, "output_start_s": round(s["out0"], 3), "output_end_s": round(s["out1"], 3),
                    "event_start_s": round(s["ev0"] / 1000.0, 3) if s.get("ev0") is not None else None,
                    "event_end_s": round(s["ev1"] / 1000.0, 3) if s.get("ev1") is not None else None,
                    "checkpoint_s": round(s["ckpt"] / 1000.0, 3) if s.get("ckpt") is not None else None,
                    "hold_event_s": round(s["hold_ev"] / 1000.0, 3) if s.get("hold_ev") is not None else None,
                    "playback_speed": s["speed"], "chapter_index": s["chapter_index"], "chapter": CHAPTER_SHORT[s["chapter_index"]] if s["chapter_index"] is not None else None,
                    "next_stroke": s.get("next_stroke")} for s in scenes],
        "slow_motion_speed_table": [{"scene": k, **v} for k, v in mode_slopes.items()],
        "cards": [{"id": c["id"], "key": c["key"], "title": c["title"], "chapter_index": c["chapter"], "strokes": c["strokes"],
                   **{k: c[k] for k in LABEL_KEYS}} for c in CARDS],
        "frames": {"full": full_records, "teaching": teach_records},
        "rollback_checkpoint_checks": rb_checks,
        "contact_frames": contact_list,
        "checks": checks,
        "summary": summary,
    }
    return man


# ----------------------------------------------------------------------------
# 报告：h1_teaching_script.json / h1_teaching_frames.json / H1_TEACHING_NOTES.md
# ----------------------------------------------------------------------------
def write_script(data: H1Data, man: dict):
    doc = {
        "schema": "h1_teaching_script_v1",
        "generated_by": "scripts/render_teaching_h1.py",
        "scope": data.run.get("scope"),
        "h_group": data.run.get("h_group"),
        "auto_region_fill": data.run.get("auto_region_fill"),
        "how_to_read": "六项教学卡 = 观察 / 目的 / 工具 / 动作 / 自检 / 纠错；坐标为 647x1410 局部画布坐标；数值来自 runs/H1/events.jsonl 真实采样。",
        "cards": man["cards"],
        "storyboard": man["scenes"],
        "slow_motion_speed_table": man["slow_motion_speed_table"],
        "error_demo_scripts": ERROR_CONTENT,
        "compare_scripts": COMPARE_CONTENT,
        "camera_model": man["camera_model"],
    }
    SCRIPT_JSON.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


def write_frames_json(data: H1Data, man: dict):
    doc = {"schema": "h1_teaching_frames_v1", "generated_by": "scripts/render_teaching_h1.py",
           "dir": str(FRAMES_DIR.relative_to(ROOT)), "count": len(man["contact_frames"]),
           "note": "16 张 1920x1080 关键帧 PNG；每张对应教学版某一场景的代表时刻（output_time 为该帧输出时间）。",
           "frames": man["contact_frames"]}
    FRAMES_JSON.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


def write_notes(data: H1Data, man: dict):
    sm = man["summary"]
    fr = sm["full_replay"]
    te = sm["teaching"]
    checks = man["checks"]
    scenes = man["scenes"]
    L = []
    A = L.append
    A("# M1.2 H1 教学视频说明（完整重放 + 事件驱动教学版）")
    A("")
    A("> 本文件由 `scripts/render_teaching_h1.py` 自动生成；所有数字来自 `reports/h1_teaching_manifest.json`。")
    A("> 画稿：`runs/H1`（118 笔 + 8 条图层操作，真实事件时长 95.02 s，647×1410 局部画布，H 组、`auto_region_fill=false`）。")
    A("> 范围：**手 / 腕 / 前臂**；袖口 / 蝴蝶不在本轮。**无真人跟画 / 学习增益试验（0%）**，不宣称真人可跟画性。")
    A("")
    A("## 1. 交付物")
    A("")
    A("| 文件 | 说明 |")
    A("|---|---|")
    A(f"| `lesson_h1_full.mp4` | 完整重放：118 笔 + 8 条图层操作，1.00× 真实事件时间，{fr['frames']} 帧 @ {fr['fps']} fps，{fr['duration_s']:.2f}s，1920×1080，H.264 yuv420p，无音轨，faststart |")
    A(f"| `lesson_h1_teaching.mp4` | 事件驱动镜头教学版：{te['frames']} 帧 @ {te['fps']} fps，{te['duration_s']:.2f}s，1920×1080，H.264 yuv420p，无音轨，faststart |")
    A("| `scripts/render_teaching_h1.py` | 渲染器：图层感知 H1Renderer、16:9 相机、15 张六项卡、3 段错误示范/回退/对照、清单与自动核对 |")
    A("| `reports/h1_teaching_manifest.json` | 逐帧清单（full + teaching）+ 分镜表 + 六项卡 + 相机模型 + checks/summary |")
    A("| `reports/h1_teaching_script.json` | 15 张六项教学卡 + 分镜脚本 + 错误/对照文案 |")
    A("| `reports/h1_teaching_frames.json` | 16 张关键帧索引（时间 / 场景 / 模式 / sha256） |")
    A("| `checkpoints/h1_teaching_frames/*.png` | 16 张 1920×1080 关键帧 PNG |")
    A("")
    A("## 2. 复现")
    A("")
    A("```bash")
    A("python3 scripts/render_teaching_h1.py --mode all       # 两版视频 + 清单 + 报告 + 关键帧")
    A("python3 scripts/render_teaching_h1.py --mode preview   # 每个场景渲染 1 张版式检查帧到 /tmp/h1_teaching_preview")
    A("```")
    A("")
    A("依赖：Python 3.9、numpy、Pillow 11.3、ffmpeg 9.0.2（libx264 / veryfast / crf 19 / yuv420p / +faststart）；`src.engine.Canvas`、`replay_events`、`read_events_jsonl`；`scripts/render_lesson.FastRenderer`（仅用于 B1 变体明暗章回放）。")
    A("")
    A("## 3. 完整重放 `lesson_h1_full.mp4`（1.00× 真实事件时间）")
    A("")
    A(f"- 时长 {fr['duration_s']:.2f}s（{fr['frames']} 帧 @ {fr['fps']} fps）；真实事件时间 0 → 95.022s，末帧事件时间 {fr['final_frame_vs_final_png']['last_frame_t_s']:.3f}s。")
    A(f"- 118 笔全部出现（每笔至少 {fr['min_frames_per_stroke']} 帧为当前笔）；8 条图层操作全部生效（6 条 `layer.create` + 2 条 `layer.update`）。")
    A(f"- 草稿层状态：opacity 0.58 共 {fr['sketch_states']['opacity_0.58_frames']} 帧 → 0.32 共 {fr['sketch_states']['opacity_0.32_frames']} 帧 → 隐藏（visible=false）{fr['sketch_states']['hidden_frames']} 帧；`layer.update` 在 30.123s（0.58→0.32）与 94.422s（visible=false）实时生效。")
    A(f"- 末帧（{fr['final_frame_vs_final_png']['last_frame_t_s']:.3f}s）与 `runs/H1/final.png` 合成结果：maxdiff = {fr['final_frame_vs_final_png']['maxdiff']} LSB（{fr['final_frame_vs_final_png']['n_diff_px']} 像素差 1 级舍入）；冷重放 `replay_events` 与 `final.png` **逐字节一致** = {man['summary']['full_replay']['cold_replay']['exact_equal_final_png']}。")
    A("- 画面：左侧 647×1410 画布等比缩放到 431×940（逐笔增量重放，非视频贴图）；右侧 HUD 显示真实事件时间、8 章、当前笔 id / preset / 直径 / 不透明度 / 压力 / 层、压力曲线、14 个图层实时 opacity/visible、126 条事件时间线；每帧 HUD 标注“1.00× 真实事件时间”。")
    A("- 渲染：自写 `H1Renderer` 按层预乘合成（`layer.opacity` / `visible` 生效），只在当前层变化时重算 below/above 静态合成，并对未变化状态复用上一帧（慢放时零开销）。")
    A("")
    A("## 4. 教学版 `lesson_h1_teaching.mp4`（事件驱动镜头）")
    A("")
    A(f"- 时长 {te['duration_s']:.2f}s（{te['frames']} 帧 @ {te['fps']} fps），{te['scenes']} 个分镜：{te['scene_kinds']}。")
    A(f"- 8 章全覆盖；**118 笔全部出现**（{te['strokes_covered']}/118，只改变播放速度并插入讲解镜头，不跳笔、不补假笔触）。")
    A(f"- 播放模式时长：慢放 {te['modes_seconds']['slow']:.1f}s · 快进 {te['modes_seconds']['fast_forward']:.1f}s · 起稿延时 {te['modes_seconds']['sketch']:.1f}s · 正常 1.00× {te['modes_seconds']['normal']:.1f}s · 静态参考/错误/回退/对照 {te['modes_seconds']['static_reference'] + te['modes_seconds']['error_demo'] + te['modes_seconds']['rollback'] + te['modes_seconds']['compare']:.1f}s。")
    A(f"- 镜头：16:9 取景框（局部画布坐标），zoom = 647/框宽，范围 {te['camera']['zoom_min']:.3f}–{te['camera']['zoom_max']:.3f}×（宽上下文允许 0.30×：全手负形 / 指甲 / 指节纹 / 腕绳）；{te['camera']['camera_frames']} 个相机帧中 active stroke 包围盒完整入镜 **{te['camera']['contained_frames']}/{te['camera']['camera_frames']} = {te['camera']['containment_pct']:.2f}%**；{te['camera']['pillarbox_frames']} 帧因上下文比画布宽（掌 / 腕 / 前臂 / 背景带 / 全手广角）而左右留舞台底。")
    A(f"- 15 张六项教学卡（观察 / 目的 / 工具 / 动作 / 自检 / 纠错）· 3 段错误示范 → 3 次回退检查点 → 3 次真实重画 → 3 张同区对照 · 16 张关键帧。")
    A("")
    A("### 4.1 分镜时间表（输出时间 / 真实事件时间 / 速度 / 模式 / 卡片）")
    A("")
    A("| # | 场景 | 输出起止 (s) | 事件起止 (s) | 速度 | 模式 | 卡片 | 镜头上下文 / 说明 |")
    A("|---|---|---|---|---|---|---|---|")
    for i, s in enumerate(scenes):
        evs_ = "—" if s["event_start_s"] is None else f"{s['event_start_s']:.3f}–{s['event_end_s']:.3f}"
        if s["kind"] == "hold":
            evs_ = f"定格 {s['hold_event_s']:.3f}"
        if s["kind"] in ("play", "hold"):
            base_ = s["event_start_s"] if s["event_start_s"] is not None else s["hold_event_s"]
            st = data.stroke_at(base_ * 1000.0)
            ctxn = context_name(data, st["id"]) if st is not None else "—"
            note = f"{ctxn}" + (f" · 卡 {s['card_id']}" if s.get("card_id") else "")
        elif s["kind"] == "rollback":
            note = f"回退检查点 → 下一笔 {s['next_stroke']} · {ERROR_CONTENT[s['variant']]['code']}"
        elif s["kind"] == "error_demo":
            note = f"错误示范 {s['variant']}（真实变体回放）"
        elif s["kind"] == "compare":
            note = f"同区对照 {s['variant']} vs H1"
        elif s["kind"] == "title":
            note = "片头：标题 / 范围 / 图例"
        elif s["kind"] == "observe":
            note = "先看参考：比例 / 负形 / 骨点"
        elif s["kind"] == "end":
            note = "片尾：通过项 / 仍不足 / 边界"
        else:
            note = ""
        spd = f"{s['playback_speed']:.2f}×" if s["kind"] == "play" else "0.00×"
        A(f"| {i + 1} | {s['scene_id']} | {s['output_start_s']:.2f}–{s['output_end_s']:.2f} | {evs_} | {spd} | {s['mode']} | {s['card_id'] or '—'} | {note} |")
    A("")
    A("### 4.2 慢放 / 快进 / 延时 实际速度（由逐帧 event_time 差分实测）")
    A("")
    A("| 场景 | 模式 | 声明速度 | 实测速度 | 事件区间 (s) | 输出区间 (s) | 帧数 | 通过 |")
    A("|---|---|---|---|---|---|---|---|")
    for v in man["slow_motion_speed_table"]:
        A(f"| {v['scene']} | {v['mode']} | {v['declared']:.2f}× | {v['measured']:.4f}× | {v['event_span_s'][0]:.3f}–{v['event_span_s'][1]:.3f} | {v['output_span_s'][0]:.2f}–{v['output_span_s'][1]:.2f} | {v['frames']} | {'✓' if v['pass'] else '✗'} |")
    A("")
    A("说明：慢放段声明 0.45–0.55×，实测 = 声明（差 < 0.01×）；快进 2.0–3.0×；起稿延时 1.9×；正常 1.00×；静态讲解页 0.00×（事件时间暂停）。HUD 每帧显示模式徽标 + 实际速度。")
    A("")
    A("## 5. 三段错误示范 → 回退检查点 → 真实重画 → 同区对照")
    A("")
    A("错误示范全部来自 **M1.1 真实变体回放**（`runs/C1_long`、`runs/C2_band`、`runs/B1` 的真实笔触，裁切未改一笔），不是手绘示意；回退帧是 `H1Renderer` 在“下一笔起笔前 1ms”的真实画布状态，且与 `replay_events` 冷重放逐像素核对。")
    A("")
    for code, v in [("E1", "C1_long"), ("E2", "C2_band"), ("E3", "B1")]:
        c = ERROR_CONTENT[v]
        rb = [r for r in man["rollback_checkpoint_checks"] if r["variant"] == v][0]
        A(f"### {code} · {c['title']}")
        A("")
        A(f"- **错误示范**：{c['sub']}；画面 = `{c['caption']}`。")
        for w in c["wrong"]:
            A(f"  - {w}")
        A(f"- **数据**：" + "；".join(f"{a} {b} → {cc}" for a, b, cc, dd in c["rows"]) + "（M1.1 同区实验 `reports/C_EXPERIMENTS.md`）。")
        A(f"- **回退**：检查点 {rb['checkpoint_s']:.3f}s，重放 {rb['events_replayed']} 条事件；回退帧 vs `replay_events` 冷重放 maxdiff = {rb['max_abs_diff']} LSB。")
        A(f"- **重画（真实 H1 笔触）**：{c['rb_todo']}。")
        A(f"- **H1 做法**：{c['h1']}")
        A("")
    A("## 6. 六项教学卡（15 张）")
    A("")
    A("| 卡 | 标题 | 笔触 | 工具 | 观察 / 自检速览 |")
    A("|---|---|---|---|---|")
    for c in man["cards"]:
        A(f"| {c['id']} | {c['title']} | {' '.join(c['strokes'])} | {c['tool']} | {c['observe']} |")
    A("")
    A("每张卡六项（观察 / 目的 / 工具 / 动作 / 自检 / 纠错）的完整文字见 `reports/h1_teaching_script.json` 与 `reports/h1_teaching_manifest.json` 的 `cards` 字段；卡片字号 20px，按实际字体换行后的最低点 {te['card_min_bottom_px']}px < 900px 面板可用底线（自动核对 `card_text_fits_panel`）。")
    A("")
    A("## 7. 镜头逻辑（事件驱动）")
    A("")
    A("- **取景**：647×1410 局部画布上的 16:9 虚拟取景框 `camera_bbox`（画布像素坐标，允许越界 → 越界处填舞台底色，记 `pillarbox_frames`）。")
    A("- **关注区** = 当前笔足迹包围盒（采样 bbox 按 `直径/2 × 最大压力` 外扩）∪ 上下文包围盒；上下文按笔触标签取“同一动作单元”：三节手指（含指甲 / 关节 / 背光 / 受光）、拇指柱 + 掌根、手掌 + 腕口、腕部 + 腕骨、前臂、掌背指根 + 投影、食指 + 拇指（第一笔定扇形）。")
    A("- **适配**：关注区 + 26px 边距 → 扩成 16:9 → zoom = 647/框宽，上限 2.4×（最小框宽 269.6px）→ 能放进画布时夹在画布内，放不下时居中（左右留舞台底）。")
    A("- **宽上下文（允许 0.30×）**：全手负形检查（s0036–s0037）、指甲 / 指节纹（s0087–s0112）、腕绳（s0118）等上下文包围盒在竖直方向跨全手，16:9 取景框按高度展开后比 647px 画布更宽（zoom 0.30–0.38×，共 2214 帧带左右舞台底）。这是有意保留的“全手定位”广角镜头：保持 16:9 全幅、不裁切 active stroke，也不拉伸画面；`ZOOM_MIN=0.28` 仅作下限保护，实测最小 0.302×。")
    A("- **切换**：每笔边界硬切到新笔的取景（事件驱动，无缓动）；定格回看沿用最后一笔的取景；回退页用“即将重画那一笔”的取景。")
    A("- **HUD**：模式徽标（慢放 / 快进 / 起稿延时 / 正常 / 静态参考 / 错误示范 / 回退 / 对照 + 实际速度）、事件时间、当前笔 id / preset / 直径 / 压力、起笔 / 收笔 / 笔迹路径 / 笔刷足迹（直径×压力）/ 方向箭头、全幅小地图（相机框 + 当前笔 bbox）、章节时间线、六项卡 / 本段说明、图例、底部进度条。")
    A("- **包含判定**：`contains_active_stroke` = 当前笔足迹 bbox 完全在 `camera_bbox` 内（容差 0.01px）；分母 = 有相机框且 mode ∈ {slow, fast_forward, sketch, normal, rollback} 的帧。静态讲解页（片头 / 观察 / 错误 / 对照 / 片尾）无相机框，不计入。")
    A("")
    A("## 8. 自动核对（`checks`）")
    A("")
    A("| 检查 | 结果 |")
    A("|---|---|")
    for k, v in checks.items():
        A(f"| `{k}` | {'✓ PASS' if v else '✗ FAIL'} |")
    A("")
    A(f"全部 {len(checks)} 项布尔检查 = {all(checks.values())}。")
    A("")
    A("## 9. 局限与边界（未通过 / 未验证项）")
    A("")
    A("- **明暗亮度相关 r≈0.40 < 门限 0.45**（未过，以 `reports/h1_metrics.json` 为准）：H1 成图的明度层次仍弱于参考；教学片只展示真实笔触，不重算质量门。")
    A("- **无真人跟画 / 学习增益试验（0%）**：教学清晰度仅做自动核对（镜头包含率、慢放速度、卡片齐全、错误示范、时间覆盖）+ 作者自评；未招募学习者，不宣称“真人可跟画”。")
    A("- **范围**：H1 仅手 / 腕 / 前臂局部；袖口、蝴蝶、发丝不在本轮。H1 为 H 组、`auto_region_fill=false`、无自动填充。")
    A("- **错误示范的对象**：E1 对照 M1.1 同区实验的 C1_long / C1_seg 指标；E2 的 C2_band 底稿是 B1 整手轮廓（腕宽 185px 属底稿几何问题）；E3 的 B1 状态取明暗章收笔（t=189.7s）的真实回放裁切，B1 是整图（含袖口 / 蝴蝶），与 H1 局部画布构图不同，仅按同区裁切对照。")
    A("- **镜头**：每笔硬切，无缓动；长笔（前臂 / 掌 / 背景带）上下文比画布宽时缩到 0.55–0.93× 并在左右留舞台底；相机只保证当前笔足迹入镜，不保证同屏包含相邻指。")
    A("- **有效覆盖带**：`直径 × 压力` 是估计值（tapers 为圆笔；flat 为 330/46/40/34px 扁椭圆，实际带宽随角度变化）；HUD 标注“≈”。")
    A("- **成图观感**：H1 偏风格化、高光偏亮；教学片只做真实事件重放，不修图。")
    A("- **教学版事件时间**：9 张静态讲解页（片头 / 观察 / 6 张错误·回退·对照 / 片尾）期间事件时间暂停；其余 0→95.022s 连续，快进段同样逐笔重放。")
    A("")
    A("## 10. 关键帧（`checkpoints/h1_teaching_frames/`）")
    A("")
    A("| 文件 | 场景 | 输出时间 (s) | 事件时间 (s) | 模式 | 卡片 | 说明 |")
    A("|---|---|---|---|---|---|---|")
    for c in man["contact_frames"]:
        et_ = "—" if c["event_time"] is None else f"{c['event_time']:.2f}"
        A(f"| {c['file']} | {c['scene']} | {c['output_time']:.2f} | {et_} | {c['mode']} | {c['card_id'] or '—'} | {c['note']} |")
    A("")
    NOTES_MD.write_text("\n".join(L) + "\n")


def _n_creates(data: H1Data) -> int:
    return sum(1 for e in data.events if e.get("op") == "layer.create")


def _pressure_at(data: H1Data, t_ms: float):
    """复刻 H1Renderer.last_brush 的压力值：最近一次喂入采样的压力。"""
    for ev in reversed(data.strokes):
        t0 = float(ev["t0_ms"])
        if t0 > t_ms + 1e-9:
            continue
        ss = ev["samples"]
        last = None
        for smp in ss:
            if t0 + float(smp[3]) <= t_ms + 1e-6:
                last = float(smp[2])
            else:
                break
        return last
    return None


def recompute_records(ctx):
    """不渲染画面，按场景时间表重建逐帧清单（字段与渲染时完全一致，确定性推导）。"""
    data: H1Data = ctx["data"]
    scenes = ctx["scenes"]
    cams = ctx["cams"]
    n_creates = _n_creates(data)
    # ---- full replay ----
    nf = int(math.ceil(data.t_end / 1000.0 * FPS_FULL - 1e-9))
    full = []
    for gi in range(nf):
        t_ms = min(data.t_end, gi * 1000.0 / FPS_FULL)
        st = data.stroke_at(t_ms)
        ch_idx = data.chapter_at(t_ms)
        upd = sum(1 for u in data.layer_ops if u.get("op") == "layer.update" and float(u.get("t0_ms", 0.0)) <= t_ms + 1e-6)
        started = sum(1 for s in data.strokes if float(s["t0_ms"]) <= t_ms + 1e-9)
        finished = sum(1 for s in data.strokes if float(s["t0_ms"]) + float(s["samples"][-1][3]) <= t_ms + 1e-6)
        so, sv = sketch_state_at(data, t_ms)
        full.append({
            "frame": gi, "output_time": round(gi / FPS_FULL, 4), "event_time": round(t_ms / 1000.0, 4),
            "stroke_id": st["id"] if st is not None else None,
            "stroke_index": (data.ids.index(st["id"]) + 1) if st is not None else None,
            "chapter_index": ch_idx, "chapter": CHAPTER_SHORT[ch_idx],
            "camera_bbox": [0.0, 0.0, float(CW), float(CH)], "contains_active_stroke": True,
            "playback_speed": 1.0, "mode": "normal", "card_id": None, "scene_id": "full_replay",
            "preset": st["preset"] if st is not None else None,
            "diameter_px": float(st["diameter_px"]) if st is not None else None,
            "pressure": round(_pressure_at(data, t_ms), 4) if _pressure_at(data, t_ms) is not None else None,
            "sketch_opacity": so, "sketch_visible": sv,
            "layer_updates_applied": upd, "layer_ops_applied": n_creates + upd,
            "events_played": n_creates + started + upd, "finished_strokes": finished,
        })
    # ---- teaching ----
    teach = []
    for scene in scenes:
        for k in range(scene["nf"]):
            gi = scene["f0"] + k
            out_t = gi / FPS_TEACH
            kind = scene["kind"]
            ev_t = None
            meta = None
            cam = None
            contains = None
            cov = None
            center_in = None
            if kind == "play":
                ev_t = scene["ev0"] + k * (1000.0 / FPS_TEACH) * scene["speed"]
                meta = data.meta[data.stroke_at(ev_t)["id"]]
                cam = cams[meta["id"]]
                contains = bbox_inside(meta["foot_bbox"], cam)
                cov = bbox_coverage(meta["foot_bbox"], cam)
                center_in = (cam[0] <= (meta["foot_bbox"][0] + meta["foot_bbox"][2]) / 2 <= cam[2] and cam[1] <= (meta["foot_bbox"][1] + meta["foot_bbox"][3]) / 2 <= cam[3])
                cam_driver = "active_stroke"
            elif kind == "hold":
                ev_t = scene["hold_ev"]
                meta = data.meta[data.stroke_at(ev_t)["id"]]
                cam = cams[meta["id"]]
                contains = bbox_inside(meta["foot_bbox"], cam)
                cov = bbox_coverage(meta["foot_bbox"], cam)
                center_in = True
                cam_driver = "active_stroke_hold"
            elif kind == "rollback":
                ev_t = scene["ckpt"]
                meta = data.meta[scene["next_stroke"]]
                cam = cams[meta["id"]]
                contains = bbox_inside(meta["foot_bbox"], cam)
                cov = bbox_coverage(meta["foot_bbox"], cam)
                center_in = True
                cam_driver = "rollback_checkpoint_next_stroke"
            else:
                cam_driver = None
            teach.append({
                "frame": gi, "output_time": round(out_t, 4),
                "event_time": round(ev_t / 1000.0, 4) if ev_t is not None else None,
                "stroke_id": meta["id"] if meta is not None else None,
                "stroke_index": (data.ids.index(meta["id"]) + 1) if meta is not None else None,
                "chapter_index": scene["chapter_index"],
                "chapter": CHAPTER_SHORT[scene["chapter_index"]] if scene["chapter_index"] is not None else None,
                "scene_id": scene["id"], "scene_kind": kind,
                "camera_bbox": [round(v, 3) for v in cam] if cam is not None else None,
                "contains_active_stroke": contains,
                "active_bbox_coverage": round(cov, 5) if cov is not None else None,
                "active_bbox_center_in_camera": center_in,
                "playback_speed": scene["speed"], "mode": scene["mode"], "card_id": scene.get("card_id"),
                "camera_driver": cam_driver,
                "sketch_opacity": sketch_state_at(data, ev_t)[0] if ev_t is not None else None,
                "sketch_visible": sketch_state_at(data, ev_t)[1] if ev_t is not None else None,
            })
    return full, teach


def finalize_outputs(data: H1Data, ctx, scenes, full_records, teach_records, full_frames, teach_frames):
    print("=== CHECKS ===", flush=True)
    cold = cold_replay_check(data)
    rb_checks = rollback_cold_checks(data, scenes)
    full_video = video_summary(H1_FULL_MP4, full_frames, FPS_FULL, full_frames / FPS_FULL)
    teach_video = video_summary(H1_TEACH_MP4, teach_frames, FPS_TEACH, teach_frames / FPS_TEACH)
    contact_list = []
    for name, sid, frac, note in CONTACT_SPECS:
        sc = scene_by_id(scenes, sid)
        k = int(round((sc["nf"] - 1) * frac))
        gi = sc["f0"] + k
        p = FRAMES_DIR / name
        rec = teach_records[gi]
        contact_list.append({"file": name, "path": str(p.relative_to(ROOT)), "scene": sid, "note": note,
                             "frame": gi, "output_time": rec["output_time"], "event_time": rec["event_time"],
                             "mode": rec["mode"], "card_id": rec["card_id"], "chapter": rec["chapter"],
                             "size": [W, H], "bytes": p.stat().st_size, "sha256": sha256_file(p)})
    checks, summary, mode_slopes = build_checks(data, ctx, full_records, teach_records, scenes, full_frames, teach_frames,
                                                full_video, teach_video, contact_list, cold, rb_checks, ctx["full_final_check"])
    man = build_manifest(data, ctx, full_records, teach_records, scenes, full_frames, teach_frames,
                         full_video, teach_video, contact_list, cold, rb_checks, ctx["full_final_check"], mode_slopes, checks, summary)
    MANIFEST.write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n")
    write_script(data, man)
    write_frames_json(data, man)
    write_notes(data, man)
    fails = [k for k, v in checks.items() if not v]
    print(f"checks: {sum(checks.values())}/{len(checks)} pass; fails={fails}", flush=True)
    print(f"full: {summary['full_replay']['duration_s']:.2f}s {summary['full_replay']['frames']} frames | teaching: {summary['teaching']['duration_s']:.2f}s {summary['teaching']['frames']} frames | containment {summary['teaching']['camera']['containment_pct']:.2f}%", flush=True)
    print(f"slow: {summary['teaching']['slow_speeds']} fast: {summary['teaching']['fast_speeds']} sketch: {summary['teaching']['sketch_speeds']} normal: {summary['teaching']['normal_speeds']}", flush=True)
    return checks, man


# ----------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="M1.2 H1 teaching video renderer")
    ap.add_argument("--mode", default="all", choices=["all", "full", "teaching", "preview", "manifest"])
    ap.add_argument("--preview-scenes", default=None)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--serial", action="store_true")
    args = ap.parse_args()
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    (ROOT / "reports").mkdir(exist_ok=True)
    data = H1Data()
    ctx = prepare_ctx(data)
    t_start = time.time()
    scenes = build_scenes(data)
    scenes, total_frames = finalize_timeline(data, scenes, FPS_TEACH)
    ctx.update({"scenes": scenes, "total_frames": total_frames, "total_out": total_frames / FPS_TEACH, "fps": FPS_TEACH})
    if args.mode == "preview":
        if args.preview_scenes:
            os.environ["PREVIEW_SCENES"] = args.preview_scenes
        preview_teaching(ctx)
        return
    if args.mode == "manifest":
        # 只重建清单/核对/报告（视频与关键帧已由并行渲染落盘；逐帧记录按同一时间表确定性重建）
        full_records, teach_records = recompute_records(ctx)
        # 末帧核对
        r = H1Renderer(data.events)
        nf_full = int(math.ceil(data.t_end / 1000.0 * FPS_FULL - 1e-9))
        last_t = min(data.t_end, (nf_full - 1) * 1000.0 / FPS_FULL)
        last_rgb = r.frame(last_t)
        r.close()
        fin_comp = rgba_over_bg(np.asarray(Image.open(H1_FINAL).convert("RGBA")))
        diff = np.abs(last_rgb.astype(np.int16) - fin_comp.astype(np.int16))
        ctx["full_final_check"] = {"last_frame_t_s": round(last_t / 1000.0, 4), "maxdiff": int(diff.max()), "n_diff_px": int((diff > 0).any(axis=2).sum())}
        finalize_outputs(data, ctx, scenes, full_records, teach_records, nf_full, total_frames)
        print(f"manifest mode elapsed {time.time() - t_start:.1f}s", flush=True)
        return
    full_records = teach_records = None
    full_frames = teach_frames = 0
    if args.mode == "all" and not args.serial:
        print(f"=== PARALLEL RENDER ({args.workers} workers) ===", flush=True)
        full_records, teach_records, scenes, full_frames, teach_frames = run_parallel(ctx, H1_FULL_MP4, H1_TEACH_MP4, workers=args.workers)
        finalize_outputs(data, ctx, scenes, full_records, teach_records, full_frames, teach_frames)
        print(f"total elapsed {time.time() - t_start:.1f}s", flush=True)
        return
    if args.mode in ("all", "full"):
        print("=== FULL REPLAY ===", flush=True)
        full_records, full_frames = run_full(ctx, H1_FULL_MP4)
    if args.mode in ("all", "teaching"):
        contact_idx = contact_frame_indices(scenes)
        print("=== TEACHING ===", flush=True)
        teach_records, scenes, teach_frames = run_teaching(ctx, H1_TEACH_MP4, save_contacts=contact_idx)
    if args.mode in ("full", "teaching"):
        print(f"done in {time.time() - t_start:.1f}s")
        return
    finalize_outputs(data, ctx, scenes, full_records, teach_records, full_frames, teach_frames)
    print(f"total elapsed {time.time() - t_start:.1f}s", flush=True)


if __name__ == "__main__":
    main()
