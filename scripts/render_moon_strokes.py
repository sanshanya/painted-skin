#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Moon 逐笔绘画视频：75% 画布 + 25% 原图参考 / 步骤讲解（无声版）。

两种模式：
  full       R62 成稿从空白画布逐笔重放（3,745 笔，12x 快放，短笔至少 2 帧）
  revisions  R58 → R60 → R61 → R62 改笔逐笔回放（22 改笔、21 新增、2 撤下）

左 75% 为画布：画布全览 + 自动跟笔特写；右 25% 自上而下是原图参考、
步骤、注重点、正在画什么、本笔参数。视频无音轨、无配音。

用法：
  python3 scripts/render_moon_strokes.py preview --mode full --times 1.2,4.5,20,45
  python3 scripts/render_moon_strokes.py render  --mode full --out moon_R62_full_strokes_1080p.mp4
  python3 scripts/render_moon_strokes.py render  --mode revisions --out moon_R58_R62_revisions_1080p.mp4
  python3 scripts/render_moon_strokes.py checks
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.engine import Canvas  # noqa: E402


# ---------------------------------------------------------------------------
# 画幅与版式
# ---------------------------------------------------------------------------
W, H = 1920, 1080
FPS = 30
LEFT_W = 1440
SIDEBAR_X = 1440

FULL_X, FULL_Y, FULL_W, FULL_H = 24, 86, 692, 972
DETAIL_X, DETAIL_Y, DETAIL_W, DETAIL_H = 738, 86, 676, 972
REF_X, REF_Y, REF_W, REF_H = 1476, 50, 408, 574

SRC_W, SRC_H = 1727, 2428
FULL_ASPECT = SRC_W / SRC_H

FONT_REG = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_BOLD = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_MONO = "/System/Library/Fonts/SFNSMono.ttf"

BG = (6, 10, 21)
BG2 = (10, 17, 34)
PANEL = (13, 23, 44)
PANEL2 = (18, 31, 58)
PANEL3 = (24, 41, 76)
EDGE = (44, 68, 116)
EDGE_SOFT = (30, 48, 84)
WHITE = (243, 247, 255)
TEXT = (214, 225, 244)
MUTED = (145, 164, 198)
DIM = (97, 116, 153)
ACCENT = (125, 177, 255)
CYAN = (126, 225, 255)
WARM = (255, 212, 139)
GREEN = (126, 231, 169)
PURPLE = (196, 170, 255)
PINK = (255, 158, 196)
RED = (255, 124, 135)

ROOT_R58 = ROOT / "runs" / "Moon_R58"
ROOT_R60 = ROOT / "runs" / "Moon_R60"
ROOT_R61 = ROOT / "runs" / "Moon_R61"
ROOT_R62 = ROOT / "runs" / "Moon_R62"
REF_JPG = ROOT / "reports" / "moon_analyzer" / "reference.jpg"
OUT_DIR = ROOT / "reports" / "moon_lesson"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def discover_versions() -> list[str]:
    """All Moon_R* runs from R58 onward, numeric order (R59 was observation only)."""
    found = []
    for p in (ROOT / "runs").glob("Moon_R*"):
        m = re.fullmatch(r"Moon_R(\d+)", p.name)
        if m and int(m.group(1)) >= 58 and (p / "events.jsonl").exists() and (p / "run.json").exists():
            found.append((int(m.group(1)), f"R{m.group(1)}"))
    return [name for _, name in sorted(found)]


VERSIONS = discover_versions()
LATEST = os.environ.get("MOON_LATEST") or (VERSIONS[-1] if VERSIONS else "R62")
ROOT_LATEST = ROOT / "runs" / ("Moon_" + LATEST)

SPEED = 12.0
PRE_ROLL = 2.6
POST_ROLL = 4.0
MIN_STROKE_FRAMES = 2
MIN_GAP_FRAMES = 1


# ---------------------------------------------------------------------------
# 文案
# ---------------------------------------------------------------------------
CHAPTER_NOTES = [
    "先用大色面定调，再用长线定出盔帽、双臂和头肩的构图轴线。",
    "先把下颌、眼线、肩带与指骨的转折定准；透视和遮挡优先于描边。",
    "只看明度：把帽形、脸和两臂先归成几块黑白灰，别急着上色。",
    "铺开冷暖大色面：暗部压靛蓝，受光面留冷白，先统一整体色调。",
    "把最清晰的边缘留给眼睛、睫毛和发帘，让背景与衣料退后。",
    "衣褶跟着受力走；先定袖口、臂钏和手背的大面，再补小褶与反光。",
    "用远景暗影和冷色气流把人物托起来，背景边缘对比要低于主体。",
    "先定光源：冷光扫过发丝、袖缘和蝶翼，暗部保留空气感。",
    "剪影要一眼可读：鼻底、唇珠和边线补清楚，该硬的硬、该收的收。",
    "金属、发丝、布料反光不同：亮边窄、暗面整，别把材质画成同一种光。",
    "补环境反光、统一色温，把跳出来的边压回去，让边缘融进空间。",
    "先柔化生硬过渡，再修前臂与裙面的结构断点；大面干净后再加细节。",
    "细线只画在结构转折上：丝带、衣褶的边线跟形体走，别画无意义白线。",
    "清理突兀暗斑，让反射从亮到暗有过渡，保留大面的体积和湿度。",
    "最后收锋：眼神定神，银饰亮边沿弧面走，指缝暗角压住；水膜先透底，再叠断续高光，皮肤保持体积与边缘。",
]

REVISION_TITLES = {
    "R58": "R58 · 起点",
    "R60": "R60 · 银饰结构",
    "R61": "R61 · 银饰反光",
    "R62": "R62 · 抬手双环",
    "R63": "R63 · 水膜与透光",
    "R64": "R64 · 暗面与罩色",
    "R65": "R65 · 断光与彩边",
    "R66": "R66 · 手背与翅面",
    "R67": "R67 · 皮肤体积与柔化",
    "R68": "R68 · 发影、肤色与水膜反光",
    "OUTRO": "R62 · 成稿",
}

REVISION_NOTES = {
    "R58": "这是 R58：先看全幅基准。接下来按版本顺序，逐笔看银饰、双环、水膜、断光与手背翅面怎么改。",
    "R60": "银饰结构：重整导线和内外两道弧，撤下重复描边与尖角处交叠的亮笔。",
    "R61": "银饰反光：填实凹口底色，沿弧面收亮线，补跨过金属的断续反光。",
    "R62": "抬手双环：调正灰面，收尾沿原弧分开上环两边、下环转面和指缝暗角。",
    "R63": "先接好银饰和臂侧底色，再按透色、边缘反射与断续高光叠水痕。新增 3 个水膜层、39 笔入画，撤下 8 笔旧高光与接缝。",
    "R64": "先调银饰暗面与斜边，再计算水膜覆盖色和透明度，保留上下断光。新增 10 笔，改 10 笔。",
    "R65": "保留上沿连续暗线，下沿在白光两侧错开收笔；分开控制青绿、紫红反光与白芯宽度。",
    "R66": "先修手背遮光与指缝，再提翅面的反光和折面；沿受光方向交替用青绿、紫红收边，翅根留柔。",
    "R67": "保留皮肤的体积和边缘：先调下巴与双臂铺色硬度，在原图层内局部柔化脸颊和手臂阴影。",
    "R68": "分开画硬边发影、肤色明暗转折和水膜反光。以 R67 为底层，回到两处早期阴影柔化接缝。",
    "OUTRO": "R58 → R62：22 处改笔、21 笔新增、2 笔撤下；左侧是实际像素重放的成稿。",
}

REVISION_OP_NOTES = {
    "R60": "重整导线与结构边：把重复描边并掉，让内外两道弧读成一条清楚的结构；撤笔前先看它原来压在哪儿。",
    "R61": "沿弧面补断续反光：亮线要绕着转面走，冷色、紫色和白色细芯各管一段，别画成平涂白条。",
    "R62": "双环先分背光面、受光面和指缝暗角，再用细亮边把两道环带分开；投影贴指根，亮边贴弧面。",
    "R63": "水膜先透底，再叠边缘折光和不连续高光；暗线在水下也要连续，柔光只放在扩散处。",
    "R64": "银饰暗面与斜边先定调，再算水膜罩色和透明度；暗面压下去，上下断光要保留。",
}

CHAPTER_SHORT = [
    "构图小稿", "空间与人体", "黑白灰", "大色稿", "人物焦点",
    "衣物与双手", "环境与空间", "光效收束", "收紧边缘", "材质和反光",
    "环境收光", "柔光与结构修复", "细线与反光", "柔化暗斑与反射过渡", "眼神与饰品收锋",
]


# ---------------------------------------------------------------------------
# 字体与绘图小工具
# ---------------------------------------------------------------------------
@lru_cache(maxsize=256)
def F(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_MONO if mono else (FONT_BOLD if bold else FONT_REG)
    try:
        return ImageFont.truetype(path, int(size))
    except Exception:
        try:
            return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(size))
        except Exception:
            return ImageFont.load_default()


def clamp(v, a, b):
    return a if v < a else (b if v > b else v)


def ease_out(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 1.0 - (1.0 - t) ** 3


def smoothstep(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def fmt_clock(sec: float) -> str:
    sec = max(0, int(round(sec)))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def clean_title(s: str) -> str:
    return re.sub(r"^\s*\d+\s*", "", s or "").strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_intent(intent: str) -> tuple[str, str]:
    parts = [p.strip() for p in (intent or "").split(" · ") if p.strip()]
    if not parts:
        return "未命名笔触", ""
    return parts[0], " · ".join(parts[1:])


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, maxw: float) -> list[str]:
    """中文逐字换行，避免行首标点。"""
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        cur = ""
        for ch in paragraph:
            if not cur:
                cur = ch
                continue
            if draw.textlength(cur + ch, font=font) > maxw:
                if ch in "，。、；：！？）】》”’·…":
                    cur += ch
                    lines.append(cur)
                    cur = ""
                else:
                    lines.append(cur)
                    cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
    return lines or [""]


def draw_wrap(draw: ImageDraw.ImageDraw, x: float, y: float, text: str, font, fill,
              maxw: float, lh: float, max_lines: int | None = None) -> float:
    lines = wrap_text(draw, text, font, maxw)
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines and draw.textlength(lines[-1] + "…", font=font) > maxw:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    for i, line in enumerate(lines):
        draw.text((x, y + i * lh), line, font=font, fill=fill)
    return y + len(lines) * lh


def fit_font(draw: ImageDraw.ImageDraw, text: str, maxw: float, size: int,
             bold: bool = False, min_size: int = 14) -> ImageFont.FreeTypeFont:
    s = size
    while s > min_size and draw.textlength(text, font=F(s, bold)) > maxw:
        s -= 1
    return F(s, bold)


def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    return m


def paste_rounded(img: Image.Image, im: Image.Image, x: int, y: int, radius: int = 14,
                  outline: tuple | None = None, width: int = 2) -> None:
    img.paste(im, (x, y), rounded_mask(im.size, radius))
    if outline is not None:
        ImageDraw.Draw(img).rounded_rectangle(
            (x, y, x + im.size[0] - 1, y + im.size[1] - 1),
            radius=radius, outline=outline, width=width,
        )


def pill(draw: ImageDraw.ImageDraw, x: float, y: float, text: str, font, fg=TEXT,
         bg=PANEL2, outline=None, padx: int = 12, pady: int = 6, radius: int = 12) -> tuple[int, int]:
    bb = draw.textbbox((0, 0), text, font=font)
    tw = bb[2] - bb[0]
    th = bb[3] - bb[1]
    w = int(tw + 2 * padx)
    h = int(th + 2 * pady + 2)
    draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=bg,
                           outline=outline, width=2 if outline else 0)
    draw.text((x + padx, y + pady - bb[1] + 1), text, font=font, fill=fg)
    return w, h


def dashed_rect(draw: ImageDraw.ImageDraw, box, fill, width: int = 2, dash: int = 12, gap: int = 8):
    x0, y0, x1, y1 = box
    for ax, ay, bx, by in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        length = math.hypot(bx - ax, by - ay)
        if length <= 1e-6:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        t = 0.0
        while t < length:
            e = min(t + dash, length)
            draw.line((ax + ux * t, ay + uy * t, ax + ux * e, ay + uy * e), fill=fill, width=width)
            t += dash + gap


@lru_cache(maxsize=1)
def make_background() -> Image.Image:
    """深靛蓝摄影棚背景：细颗粒 + 左上冷光 + 底部渐变。"""
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    base = np.zeros((H, W, 3), dtype=np.float32)
    base[..., 0] = 5.5 + 4.5 * yy + 2.2 * xx
    base[..., 1] = 9.0 + 7.5 * yy + 3.0 * xx
    base[..., 2] = 18.0 + 16.0 * yy + 5.0 * xx
    # 左上冷光
    glow = np.exp(-(((xx - 0.16) / 0.52) ** 2 + ((yy - 0.02) / 0.55) ** 2))
    base[..., 0] += 8.0 * glow
    base[..., 1] += 14.0 * glow
    base[..., 2] += 30.0 * glow
    # 细颗粒，避免压缩后色带
    rng = np.random.default_rng(20261216)
    noise = rng.normal(0.0, 1.35, (H, W, 1)).astype(np.float32)
    arr = np.clip(base + noise + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


@lru_cache(maxsize=1)
def load_reference() -> Image.Image:
    im = Image.open(REF_JPG).convert("RGB")
    if im.size != (SRC_W, SRC_H):
        im = im.resize((SRC_W, SRC_H), Image.Resampling.LANCZOS)
    return im.resize((REF_W, REF_H), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# 增量图层合成器：只导出正在变化的活动层，静态层缓存成 below / above
# ---------------------------------------------------------------------------
class ReplayRenderer:
    """Draws a Moon run from blank layers via the real libmypaint engine."""

    def __init__(self, events: list[dict], background=(6, 10, 21)):
        self.W, self.H = SRC_W, SRC_H
        self.bg = background
        self.creates = [e for e in events if e.get("op") == "layer.create"]
        self.updates = sorted([e for e in events if e.get("op") == "layer.update"],
                              key=lambda e: float(e.get("t0_ms", 0.0)))
        self.strokes = sorted([e for e in events if e.get("op") == "stroke"],
                              key=lambda e: float(e.get("t0_ms", 0.0)))
        self.starts = [float(e["t0_ms"]) for e in self.strokes]
        self.ends = [float(e["t0_ms"]) + float(e["samples"][-1][3]) for e in self.strokes]
        self.t_end = max(self.ends) if self.ends else 0.0
        self.c = Canvas(self.W, self.H)
        for e in self.creates:
            self.c.apply_event(e)
        self.order = [l.id for l in self.c.layers]
        self.bg_img = Image.new("RGBA", (self.W, self.H), tuple(background) + (255,))
        self.transparent = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        self._reset_runtime()

    def _reset_runtime(self):
        self.idx = 0
        self.upd_idx = 0
        self.active: dict[str, list] = {}
        self.cur_layer = None
        self.below = None
        self.above = None
        self.version = 0
        self._full_ver = -1
        self._full_im = None
        self._full_view_ver = -1
        self._full_view = None
        self.last_brush = None
        self.started = 0
        self.finished = 0

    def close(self):
        try:
            self.c.close()
        except Exception:
            pass

    @staticmethod
    def _premult_arr(rgba: np.ndarray, opacity: float) -> Image.Image:
        if opacity >= 0.9999:
            return Image.fromarray(rgba)
        arr = rgba.copy()
        arr[..., 3] = np.clip(arr[..., 3].astype(np.float32) * opacity + 0.5, 0, 255).astype(np.uint8)
        return Image.fromarray(arr)

    def _build_static(self):
        ci = self.order.index(self.cur_layer)
        below = self.transparent.copy()
        above = self.transparent.copy()
        for i, lid in enumerate(self.order):
            if i == ci:
                continue
            layer = self.c._get_layer(lid)
            if not layer.visible or layer.role == "mask":
                continue
            arr = self.c.export_layer(lid)
            im = self._premult_arr(arr, float(layer.opacity))
            if i < ci:
                below = Image.alpha_composite(below, im)
            else:
                above = Image.alpha_composite(above, im)
        self.below, self.above = below, above

    def advance(self, t_ms: float):
        """Feed every sample due by absolute original-event time t_ms."""
        changed = False
        while self.idx < len(self.strokes) and self.starts[self.idx] <= t_ms + 1e-9:
            ev = self.strokes[self.idx]
            self.idx += 1
            self.started = self.idx
            self.c.stroke_begin(ev)
            self.active[ev["id"]] = [ev, 0]
            if self.cur_layer != ev["layer"]:
                self.cur_layer = ev["layer"]
                self.below = None
                self.above = None
            s0 = ev["samples"][0]
            self.last_brush = (float(s0[0]), float(s0[1]), float(s0[2]),
                               float(ev["t0_ms"]) + float(s0[3]), ev["id"])
            changed = True
        for sid, st in list(self.active.items()):
            ev, si = st
            ss = ev["samples"]
            t0 = float(ev["t0_ms"])
            while si < len(ss) and t0 + float(ss[si][3]) <= t_ms + 1e-6:
                prev = ss[si - 1][3] if si > 0 else None
                self.c.stroke_sample(ev, ss[si], prev)
                self.last_brush = (float(ss[si][0]), float(ss[si][1]), float(ss[si][2]),
                                   t0 + float(ss[si][3]), ev["id"])
                si += 1
                changed = True
            st[1] = si
            self.c._get_layer(ev["layer"]).invalidate()
            if si >= len(ss) and t_ms >= t0 + float(ss[-1][3]) - 1e-6:
                self.c.stroke_end(ev)
                self.finished += 1
                del self.active[sid]
                changed = True
        while self.upd_idx < len(self.updates) and float(self.updates[self.upd_idx]["t0_ms"]) <= t_ms + 1e-9:
            self.c.apply_event(self.updates[self.upd_idx])
            self.upd_idx += 1
            self.below = None
            self.above = None
            changed = True
        if changed:
            self.version += 1

    def full_image(self, t_ms: float) -> Image.Image:
        self.advance(t_ms)
        return self._compose_current()

    def _compose_current(self) -> Image.Image:
        if self._full_ver == self.version and self._full_im is not None:
            return self._full_im
        if self.cur_layer is None:
            comp = self.transparent
        else:
            if self.below is None:
                self._build_static()
            layer = self.c._get_layer(self.cur_layer)
            arr = self.c.export_layer(self.cur_layer)
            active_im = self._premult_arr(arr, float(layer.opacity))
            comp = Image.alpha_composite(self.below, active_im)
            comp = Image.alpha_composite(comp, self.above)
        self._full_im = Image.alpha_composite(self.bg_img, comp).convert("RGB")
        self._full_ver = self.version
        return self._full_im

    def full_view(self, t_ms: float) -> Image.Image:
        self.full_image(t_ms)
        if self._full_view_ver != self.version or self._full_view is None:
            self._full_view = self._full_im.resize((FULL_W, FULL_H), Image.Resampling.BICUBIC)
            self._full_view_ver = self.version
        return self._full_view

    def stroke_index_at(self, t_ms: float) -> int:
        i = bisect.bisect_right(self.starts, t_ms + 1e-9) - 1
        return max(0, min(i, len(self.strokes) - 1))

    def stroke_at(self, t_ms: float) -> dict | None:
        if not self.strokes:
            return None
        return self.strokes[self.stroke_index_at(t_ms)]

    def layer_states(self) -> list[dict]:
        return [{"id": l.id, "opacity": float(l.opacity), "visible": bool(l.visible)} for l in self.c.layers]

    def current_layer_state(self) -> dict | None:
        if self.cur_layer is None:
            return None
        l = self.c._get_layer(self.cur_layer)
        return {"id": l.id, "opacity": float(l.opacity), "visible": bool(l.visible)}


# ---------------------------------------------------------------------------
# 时间线
# ---------------------------------------------------------------------------
class FullTimeline:
    """Original event time → playback time. Every stroke keeps >= 2 frames."""

    def __init__(self, renderer: ReplayRenderer, fps: int = FPS, speed: float = SPEED,
                 pre_roll: float = PRE_ROLL, post_roll: float = POST_ROLL):
        self.fps = fps
        self.speed = speed
        self.pre_roll = pre_roll
        self.post_roll = post_roll
        st = renderer.strokes
        self.strokes = st
        self.t0 = [float(e["t0_ms"]) for e in st]
        self.d = [float(e["samples"][-1][3]) for e in st]
        self.t1 = [a + b for a, b in zip(self.t0, self.d)]
        self.out0: list[float] = []
        self.out_d: list[float] = []
        self.out1: list[float] = []
        self.gap_out: list[float] = []
        cursor = pre_roll
        for i in range(len(st)):
            dur = max(self.d[i] / 1000.0 / speed, MIN_STROKE_FRAMES / fps)
            self.out0.append(cursor)
            self.out_d.append(dur)
            self.out1.append(cursor + dur)
            if i + 1 < len(st):
                gap = max(0.0, self.t0[i + 1] - self.t1[i]) / 1000.0 / speed
                gap = max(gap, MIN_GAP_FRAMES / fps)
            else:
                gap = post_roll
            self.gap_out.append(gap)
            cursor += dur + gap
        self.total = self.out1[-1] + post_roll if st else pre_roll + post_roll
        self.n_frames = int(math.ceil(self.total * fps))
        self._out2orig = None

    def orig_time(self, out_t: float) -> float:
        if not self.strokes:
            return 0.0
        if out_t <= self.pre_roll:
            return 0.0
        if out_t >= self.total - self.post_roll:
            return self.t1[-1]
        i = bisect.bisect_right(self.out0, out_t) - 1
        i = max(0, min(i, len(self.strokes) - 1))
        if out_t <= self.out1[i]:
            frac = (out_t - self.out0[i]) / max(self.out_d[i], 1e-9)
            return self.t0[i] + clamp(frac, 0.0, 1.0) * self.d[i]
        nxt = min(i + 1, len(self.strokes) - 1)
        frac = (out_t - self.out1[i]) / max(self.out1[nxt] - self.out1[i], 1e-9)
        return self.t1[i] + clamp(frac, 0.0, 1.0) * max(0.0, self.t0[nxt] - self.t1[i])

    def out_time_for_stroke(self, index: int) -> float:
        return self.out0[max(0, min(index, len(self.strokes) - 1))]


def timeline_from_chapters(timeline: FullTimeline, chapters: list[dict]) -> list[dict]:
    """Chapter boundaries in output time, aligned to each chapter's first stroke."""
    out = []
    for i, ch in enumerate(chapters):
        start_orig = float(ch["start_ms"])
        end_orig = float(ch["end_ms"])
        # first stroke at/after chapter start
        j = bisect.bisect_left(timeline.t0, start_orig - 0.5)
        j2 = bisect.bisect_left(timeline.t0, end_orig - 0.5)
        s = timeline.out0[j] if j < len(timeline.strokes) else timeline.total
        e = timeline.out0[j2] if j2 < len(timeline.strokes) else timeline.total - timeline.post_roll
        out.append({"start": s, "end": max(e, s + 0.01), "index": i,
                    "title": clean_title(ch.get("stage") or ch.get("title") or ""),
                    "raw": ch.get("stage") or ch.get("title") or ""})
    if out:
        out[0]["start"] = 0.0
        out[-1]["end"] = timeline.total
    return out


# ---------------------------------------------------------------------------
# 跟笔镜头
# ---------------------------------------------------------------------------
def stroke_bbox(ev: dict) -> tuple[float, float, float, float]:
    ss = ev["samples"]
    xs = [float(s[0]) for s in ss]
    ys = [float(s[1]) for s in ss]
    pmax = max(float(s[2]) for s in ss)
    r = max(10.0, float(ev.get("diameter_px", 4.0)) * pmax * 0.5)
    return min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r


_BBOX_CACHE: dict[str, tuple[float, float, float, float]] = {}


def cached_bbox(ev: dict) -> tuple[float, float, float, float]:
    key = str(ev.get("id"))
    if key not in _BBOX_CACHE:
        _BBOX_CACHE[key] = stroke_bbox(ev)
    return _BBOX_CACHE[key]


class FollowCamera:
    """Smoothly follows a stroke; crop aspect matches the detail viewport."""

    def __init__(self, aspect: float = DETAIL_W / DETAIL_H, tau: float = 0.23,
                 pad: float = 68.0, min_crop_w: float = 360.0):
        self.aspect = aspect
        self.tau = tau
        self.pad = pad
        self.min_crop_w = min_crop_w
        self.cx = SRC_W / 2
        self.cy = SRC_H / 2
        self.crop_w = self._fit_full()[0]
        self.crop_h = self._fit_full()[1]
        self.initialized = False

    def _fit_full(self) -> tuple[float, float]:
        cw = SRC_W
        ch = cw / self.aspect
        if ch > SRC_H:
            ch = SRC_H
            cw = ch * self.aspect
        return cw, ch

    def full_target(self) -> tuple[float, float, float]:
        cw, _ = self._fit_full()
        return SRC_W / 2, SRC_H / 2, cw

    def target_for_bbox(self, bb: tuple[float, float, float, float]) -> tuple[float, float, float]:
        x0, y0, x1, y1 = bb
        x0 -= self.pad
        y0 -= self.pad
        x1 += self.pad
        y1 += self.pad
        bw = max(x1 - x0, self.min_crop_w)
        bh = max(y1 - y0, self.min_crop_w / self.aspect)
        cw = max(bw, bh * self.aspect)
        ch = cw / self.aspect
        max_w, max_h = self._fit_full()
        if ch > max_h:
            ch = max_h
            cw = ch * self.aspect
        if cw > max_w:
            cw = max_w
            ch = cw / self.aspect
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2
        cx = clamp(cx, cw / 2, SRC_W - cw / 2)
        cy = clamp(cy, ch / 2, SRC_H - ch / 2)
        return cx, cy, cw

    def snap(self, target: tuple[float, float, float] | None):
        if target is None:
            target = self.full_target()
        self.cx, self.cy, self.crop_w = target
        self.crop_h = self.crop_w / self.aspect
        self.initialized = True

    def update(self, target: tuple[float, float, float] | None, dt: float = 1.0 / FPS, snap: bool = False):
        if target is None:
            target = self.full_target()
        if not self.initialized or snap:
            self.snap(target)
            return
        a = 1.0 - math.exp(-max(dt, 1e-4) / self.tau)
        tx, ty, tw = target
        self.cx += (tx - self.cx) * a
        self.cy += (ty - self.cy) * a
        # 在对数域平滑缩放，避免大笔/小笔切换时跳变
        self.crop_w = math.exp(math.log(self.crop_w) * (1 - a) + math.log(tw) * a)
        self.crop_h = self.crop_w / self.aspect
        # 边界钳制
        self.cx = clamp(self.cx, self.crop_w / 2, SRC_W - self.crop_w / 2)
        self.cy = clamp(self.cy, self.crop_h / 2, SRC_H - self.crop_h / 2)

    def box(self) -> tuple[float, float, float, float]:
        x0 = clamp(self.cx - self.crop_w / 2, 0.0, SRC_W - self.crop_w)
        y0 = clamp(self.cy - self.crop_h / 2, 0.0, SRC_H - self.crop_h)
        return x0, y0, x0 + self.crop_w, y0 + self.crop_h

    def zoom_label(self) -> float:
        return SRC_W / self.crop_w


def crop_detail(full_rgb: Image.Image, cam: FollowCamera) -> Image.Image:
    x0, y0, x1, y1 = cam.box()
    x0 = max(0.0, min(float(SRC_W), x0))
    y0 = max(0.0, min(float(SRC_H), y0))
    x1 = max(x0 + 1.0, min(float(SRC_W), x1))
    y1 = max(y0 + 1.0, min(float(SRC_H), y1))
    return full_rgb.resize((DETAIL_W, DETAIL_H), Image.Resampling.BICUBIC, box=(x0, y0, x1, y1))


# ---------------------------------------------------------------------------
# 侧栏、HUD 与画面合成
# ---------------------------------------------------------------------------
def note_for_full(chapter_idx: int, ev: dict | None) -> str:
    if ev is None:
        return CHAPTER_NOTES[chapter_idx]
    main, treat = parse_intent(ev.get("intent", ""))
    layer = ev.get("layer", "")
    group = ev.get("group", "")
    if chapter_idx == 14:
        if group == "金属反光":
            return "银饰看转面：亮边贴弧面走、反光要断续；指缝暗角压住，金属才有体积。"
        if layer in ("hand_structure", "hand_shadow", "hand_wings"):
            return "手背先定指骨和投影，白蝶再收翅面与细边；前后遮挡别画反。"
        if layer in ("wet_shade", "wet_light"):
            return "水痕分暗、亮两笔走：转折处压住，亮点只留最小的水珠。"
        if treat == "轮廓两侧的固有色":
            return "轮廓两侧先接固有色，再收紧边缘；别让描边浮在画面上。"
    if treat == "压平局部灰斑":
        return "先统合色面，再把突兀灰斑压平；宁可少一笔，不破坏大面干净。"
    if treat == "统合色面":
        return "同一块色面用同一种笔意统合，别让细碎笔触跳出大形。"
    if treat == "柔化":
        return "把边缘和明暗过渡柔下来；先保住大形，再让笔触消失。"
    return CHAPTER_NOTES[chapter_idx]


def preset_label(name: str) -> str:
    return {"taper": "taper 锥形", "airbrush": "airbrush 喷笔", "eraser": "eraser 橡皮"}.get(name, str(name))


def format_px(v: float) -> str:
    return f"{v:.1f}" if v < 10 else f"{v:.0f}"


def draw_chips(draw: ImageDraw.ImageDraw, x: int, y: int, ev: dict, extra: str | None = None,
               color_override: str | None = None):
    """两行参数小胶囊。"""
    f = F(15, True)
    fg = (209, 223, 246)
    bg = (19, 33, 61)
    outline = (39, 60, 101)
    cx, cy = x, y
    color = color_override or ev.get("color", "#888888")
    # color swatch
    tw = draw.textlength(color.upper(), font=F(14, True, mono=False))
    w = int(18 + 8 + tw + 22)
    draw.rounded_rectangle((cx, cy, cx + w, cy + 30), radius=10, fill=bg, outline=outline, width=1)
    draw.rounded_rectangle((cx + 9, cy + 8, cx + 23, cy + 22), radius=4, fill=color, outline=(235, 240, 255))
    draw.text((cx + 30, cy + 7), color.upper(), font=F(14, True), fill=fg)
    cx += w + 7
    for text in (preset_label(ev.get("preset", "")), "直径 " + format_px(float(ev.get("diameter_px", 0))) + " px"):
        w = int(draw.textlength(text, font=f) + 22)
        if cx + w > x + 432:
            cx = x
            cy += 36
        draw.rounded_rectangle((cx, cy, cx + w, cy + 30), radius=10, fill=bg, outline=outline, width=1)
        draw.text((cx + 11, cy + 7), text, font=f, fill=fg)
        cx += w + 7
    if cx + 170 > x + 432:
        cx = x
        cy += 36
    op = float(ev.get("opacity", 1.0))
    text = f"不透明度 {op * 100:.0f}%"
    w = int(draw.textlength(text, font=f) + 22)
    if cx + w > x + 432:
        cx = x
        cy += 36
    draw.rounded_rectangle((cx, cy, cx + w, cy + 30), radius=10, fill=bg, outline=outline, width=1)
    draw.text((cx + 11, cy + 7), text, font=f, fill=fg)
    cx += w + 7
    text = f"层 {ev.get('layer', '')}"
    w = int(draw.textlength(text, font=f) + 22)
    if cx + w > x + 432:
        cx = x
        cy += 36
    draw.rounded_rectangle((cx, cy, cx + w, cy + 30), radius=10, fill=bg, outline=outline, width=1)
    draw.text((cx + 11, cy + 7), text, font=f, fill=fg)
    if extra:
        cx += w + 7
        w = int(draw.textlength(extra, font=f) + 22)
        if cx + w > x + 432:
            cx = x
            cy += 36
        draw.rounded_rectangle((cx, cy, cx + w, cy + 30), radius=10, fill=(38, 30, 26), outline=(115, 78, 39), width=1)
        draw.text((cx + 11, cy + 7), extra, font=f, fill=WARM)
    return cy + 30


def draw_sidebar(img: Image.Image, state: dict) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    # 侧栏底板与分隔
    d.rectangle((SIDEBAR_X, 0, W, H), fill=(9, 16, 32, 250))
    d.line((SIDEBAR_X, 0, SIDEBAR_X, H), fill=(38, 61, 104), width=2)
    d.line((SIDEBAR_X + 1, 0, SIDEBAR_X + 1, H), fill=(15, 26, 49), width=4)
    # 顶部标题
    d.text((REF_X, 15), "原图参考", font=F(24, True), fill=WHITE)
    d.text((REF_X + REF_W, 22), "REFERENCE", font=F(13, True), fill=DIM, anchor="ra")
    # 参考图
    ref = load_reference()
    paste_rounded(img, ref, REF_X, REF_Y, radius=12, outline=(61, 91, 143), width=2)
    # 参考图角标
    badge_f = F(13, True)
    bw = int(d.textlength("ORIGINAL", font=badge_f) + 20)
    d.rounded_rectangle((REF_X + 12, REF_Y + 12, REF_X + 12 + bw, REF_Y + 38), radius=9,
                        fill=(5, 10, 21, 200), outline=(110, 145, 204, 190), width=1)
    d.text((REF_X + 22, REF_Y + 18), "ORIGINAL", font=badge_f, fill=(220, 233, 255))
    d.text((REF_X, REF_Y + REF_H + 8), "原图 1727 × 2428 · 仅作对照", font=F(15), fill=MUTED)
    d.line((REF_X, 660, REF_X + REF_W, 660), fill=EDGE_SOFT, width=1)

    x = REF_X
    y = 672
    # 步骤胶囊
    step_font = F(16, True)
    step = state["step_pill"]
    w, h = pill(d, x, y, step, step_font, fg=(8, 15, 31), bg=ACCENT, padx=13, pady=7, radius=11)
    # 计数
    d.text((x + REF_W, y + 13), state["counter"], font=F(15, True), fill=TEXT, anchor="ra")
    y += h + 9
    # 标题
    title_f = fit_font(d, state["title"], REF_W, 31, True, 22)
    d.text((x, y), state["title"], font=title_f, fill=WHITE)
    y += 39
    # 注重点
    d.text((x, y), "注重点", font=F(14, True), fill=CYAN)
    d.line((x + 56, y + 10, x + REF_W, y + 10), fill=(39, 63, 103), width=1)
    y += 21
    note_f = F(18)
    yn = draw_wrap(d, x, y, state["note"], note_f, TEXT, REF_W, 26, max_lines=3)
    y = max(yn, 850)
    # 画的什么
    d.text((x, y), "画的什么", font=F(14, True), fill=WARM)
    d.line((x + 70, y + 10, x + REF_W, y + 10), fill=(39, 63, 103), width=1)
    y += 21
    main_f = fit_font(d, state["what_main"], REF_W, 24, True, 17)
    ym = draw_wrap(d, x, y, state["what_main"], main_f, (247, 245, 255), REF_W, 30, max_lines=2)
    y = ym + 3
    if state.get("what_treat"):
        d.text((x, y), "处理 · " + state["what_treat"], font=F(15), fill=MUTED)
        y += 23
    else:
        y += 5
    # 参数胶囊：固定在底部
    draw_chips(d, x, 956, state["event"], extra=state.get("extra_chip"), color_override=state.get("color_override"))
    # 侧栏页脚
    d.text((x, 1049), state.get("footer", ""), font=F(13), fill=DIM)
    d.text((x + REF_W, 1049), state.get("footer_right", "无声 · 无配音"), font=F(13), fill=DIM, anchor="ra")


def draw_progress(img: Image.Image, x: int, y: int, width: int, segments: list[dict],
                  current_idx: int, frac: float) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    gap = 3
    n = len(segments)
    for i, seg in enumerate(segments):
        sx0 = x + width * seg["start"]
        sx1 = x + width * seg["end"]
        # 用等宽小段表示章节，避免短章节看不见
        pass

    # 等宽 15 段，填充只由总进度决定；当前章节以暖色描边
    segw = (width - gap * (n - 1)) / n
    for i in range(n):
        a = x + i * (segw + gap)
        b = a + segw
        col = (22, 37, 66)
        d.rounded_rectangle((a, y, b, y + 7), radius=3, fill=col)
    # 已完成部分
    filled_w = width * clamp(frac, 0, 1)
    # 用 mask 切出已完成段
    for i in range(n):
        a = x + i * (segw + gap)
        b = a + segw
        fill_frac = clamp((filled_w - (a - x)) / max(segw, 1e-6), 0, 1)
        if fill_frac > 0:
            c = WARM if i == current_idx else (78, 126, 207)
            d.rounded_rectangle((a, y, a + segw * fill_frac, y + 7), radius=3, fill=c)
    # 播放头
    px = x + width * clamp(frac, 0, 1)
    d.ellipse((px - 6, y - 3, px + 6, y + 10), fill=WHITE, outline=ACCENT, width=2)


def draw_topbar(img: Image.Image, state: dict) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 0, W, 72), fill=(6, 11, 22, 245))
    d.line((0, 72, LEFT_W, 72), fill=EDGE_SOFT, width=2)
    d.rectangle((24, 16, 30, 57), fill=ACCENT)
    d.text((44, 10), state["header_title"], font=F(31, True), fill=WHITE)
    d.text((45, 47), state["header_sub"], font=F(15), fill=MUTED)
    # 右侧时间码
    d.text((1414, 9), state["timecode"], font=F(27, True, mono=True), fill=WARM, anchor="ra")
    d.text((1414, 46), state["header_right"], font=F(14), fill=MUTED, anchor="ra")


def draw_image_badges(img: Image.Image, state: dict, cam: FollowCamera | None, detail_img: Image.Image | None):
    d = ImageDraw.Draw(img, "RGBA")
    # 画布全览
    w, h = pill(d, FULL_X + 14, FULL_Y + 12, "画布全览", F(15, True), fg=(235, 243, 255),
                bg=(5, 10, 22, 205), outline=(91, 124, 180, 170), padx=12, pady=6, radius=11)
    # 跟笔特写
    pill(d, DETAIL_X + 14, DETAIL_Y + 12, "跟笔特写", F(15, True), fg=(235, 243, 255),
         bg=(5, 10, 22, 205), outline=(91, 124, 180, 170), padx=12, pady=6, radius=11)
    if cam is not None:
        z = cam.zoom_label()
        txt = f"局部 ×{z:.1f}"
        tw = d.textlength(txt, font=F(14, True))
        d.rounded_rectangle((DETAIL_X + DETAIL_W - tw - 38, DETAIL_Y + DETAIL_H - 48,
                             DETAIL_X + DETAIL_W - 12, DETAIL_Y + DETAIL_H - 14),
                            radius=10, fill=(5, 10, 22, 200), outline=(91, 124, 180, 150), width=1)
        d.text((DETAIL_X + DETAIL_W - tw - 25, DETAIL_Y + DETAIL_H - 41), txt, font=F(14, True), fill=WARM)
    # 全览右下角标
    d.text((FULL_X + FULL_W - 14, FULL_Y + FULL_H - 28), f"{state.get('latest', LATEST)} · 1727 × 2428", font=F(13, True),
           fill=(210, 223, 246), anchor="ra", stroke_width=2, stroke_fill=(5, 10, 22))


def draw_stroke_highlight(full_view: Image.Image, cam: FollowCamera | None, ev: dict | None,
                          detail_img: Image.Image | None = None, tip: tuple[float, float] | None = None) -> tuple[Image.Image, Image.Image | None]:
    """在画布全览上画活动笔包围框；在特写上画包围框和笔尖。"""
    fv = full_view.copy()
    if ev is not None:
        x0, y0, x1, y1 = cached_bbox(ev)
        sx = FULL_W / SRC_W
        sy = FULL_H / SRC_H
        box = (x0 * sx, y0 * sy, x1 * sx, y1 * sy)
        box = (clamp(box[0], 2, FULL_W - 2), clamp(box[1], 2, FULL_H - 2),
               clamp(box[2], 2, FULL_W - 2), clamp(box[3], 2, FULL_H - 2))
        dd = ImageDraw.Draw(fv, "RGBA")
        pad = 4
        bb = (max(2, box[0] - pad), max(2, box[1] - pad),
              min(FULL_W - 2, box[2] + pad), min(FULL_H - 2, box[3] + pad))
        if bb[2] - bb[0] > 6 and bb[3] - bb[1] > 6:
            dd.rounded_rectangle(bb, radius=8, outline=(255, 214, 139, 225), width=2)
            # 角标
            L = min(18.0, (bb[2] - bb[0]) / 3, (bb[3] - bb[1]) / 3)
            for (cx, cy, dx, dy) in ((bb[0], bb[1], 1, 1), (bb[2], bb[1], -1, 1),
                                      (bb[2], bb[3], -1, -1), (bb[0], bb[3], 1, -1)):
                dd.line((cx, cy, cx + dx * L, cy), fill=(255, 241, 194, 255), width=3)
                dd.line((cx, cy, cx, cy + dy * L), fill=(255, 241, 194, 255), width=3)
    dv = detail_img
    if dv is not None and cam is not None:
        dv = dv.copy()
        x0, y0, x1, y1 = cam.box()
        dd = ImageDraw.Draw(dv, "RGBA")
        if ev is not None:
            bx0, by0, bx1, by1 = cached_bbox(ev)
            bb = ((bx0 - x0) / (x1 - x0) * DETAIL_W,
                  (by0 - y0) / (y1 - y0) * DETAIL_H,
                  (bx1 - x0) / (x1 - x0) * DETAIL_W,
                  (by1 - y0) / (y1 - y0) * DETAIL_H)
            # 只在框不超出太多时画
            if bb[2] - bb[0] < DETAIL_W * 1.3 and bb[3] - bb[1] < DETAIL_H * 1.3:
                dashed_rect(dd, bb, (255, 214, 139, 210), width=2, dash=11, gap=7)
        if tip is not None:
            tx = (tip[0] - x0) / (x1 - x0) * DETAIL_W
            ty = (tip[1] - y0) / (y1 - y0) * DETAIL_H
            if 0 <= tx <= DETAIL_W and 0 <= ty <= DETAIL_H:
                r = 17
                dd.ellipse((tx - r, ty - r, tx + r, ty + r), outline=(255, 226, 160, 245), width=3)
                dd.ellipse((tx - 4, ty - 4, tx + 4, ty + 4), fill=(255, 245, 210, 255))
                dd.line((tx - r - 10, ty, tx - r - 2, ty), fill=(255, 226, 160, 245), width=3)
                dd.line((tx + r + 2, ty, tx + r + 10, ty), fill=(255, 226, 160, 245), width=3)
                dd.line((tx, ty - r - 10, tx, ty - r - 2), fill=(255, 226, 160, 245), width=3)
                dd.line((tx, ty + r + 2, tx, ty + r + 10), fill=(255, 226, 160, 245), width=3)
    return fv, dv


def paste_intro_overlay(img: Image.Image, state: dict) -> Image.Image:
    pre = state.get("pre_roll", PRE_ROLL)
    out_t = state["out_t"]
    if out_t >= pre:
        return img
    alpha = int(255 * clamp((pre - 0.25 - out_t) / 0.55, 0, 1))
    if alpha <= 0:
        return img
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle((0, 73, LEFT_W, H), fill=(4, 8, 18, int(205 * alpha / 255)))
    cx = LEFT_W // 2
    is_rev = str(state.get("header_title", "")).startswith("MOON 改笔")
    big = state.get("intro_big") or ("R58 → " + LATEST if is_rev else "MOON")
    sub = state.get("intro_sub") or ("改笔逐笔 · 银饰 / 双环 / 水膜 / 断光 / 翅面 / 皮肤 / 发影反光" if is_rev else f"从空白画布，逐笔到 {LATEST}")
    line3 = state.get("intro_line") or (
        f"{state.get('stroke_total', 0)} 步逐笔改动  ·  先高亮旧笔  ·  再重画新笔  ·  无配音"
        if is_rev else f"{state.get('stroke_total', 0):,} 笔真实笔触  ·  15 个阶段  ·  12× 快放  ·  先不做配音"
    )
    od.text((cx, 388), big, font=F(100 if is_rev else 116, True), fill=(243, 247, 255, alpha), anchor="mm")
    od.line((cx - 160, 470, cx + 160, 470), fill=(*ACCENT, alpha), width=3)
    od.text((cx, 528), sub, font=F(42 if is_rev else 46, True), fill=(*WHITE, alpha), anchor="mm")
    od.text((cx, 602), line3, font=F(23), fill=(*TEXT, alpha), anchor="mm")
    od.text((cx, 682), "左侧：画布全览 + 自动跟笔特写     右侧：原图参考 / 步骤 / 注重点 / 画的什么",
            font=F(19), fill=(*MUTED, alpha), anchor="mm")
    base = img.convert("RGBA")
    out = Image.alpha_composite(base, overlay)
    return out.convert("RGB")


def draw_chapter_banner(img: Image.Image, state: dict) -> None:
    local = state.get("chapter_local")
    if local is None or local < 0 or local > 1.35:
        return
    alpha = 1.0
    if local < 0.16:
        alpha = local / 0.16
    elif local > 0.95:
        alpha = max(0.0, 1.0 - (local - 0.95) / 0.40)
    a = int(235 * alpha)
    if a <= 0:
        return
    d = ImageDraw.Draw(img, "RGBA")
    text = state["banner_text"]
    f = F(24, True)
    tw = d.textlength(text, font=f)
    bx = DETAIL_X + (DETAIL_W - tw) / 2 - 26
    by = DETAIL_Y + 86
    d.rounded_rectangle((bx, by, bx + tw + 52, by + 52), radius=16,
                        fill=(6, 12, 25, a), outline=(*ACCENT, a), width=2)
    d.text((bx + 26, by + 14), text, font=f, fill=(*WHITE, a))


def draw_outro_banner(img: Image.Image, state: dict) -> None:
    local = state.get("outro_local")
    if local is None or local < 0:
        return
    alpha = clamp(local / 0.5, 0, 1)
    a = int(230 * alpha)
    d = ImageDraw.Draw(img, "RGBA")
    text = state.get("outro_text", f"成稿 · {state.get('stroke_total', 0):,} 笔全部完成")
    f = F(25, True)
    tw = d.textlength(text, font=f)
    bx = DETAIL_X + (DETAIL_W - tw) / 2 - 28
    by = DETAIL_Y + DETAIL_H - 116
    d.rounded_rectangle((bx, by, bx + tw + 56, by + 58), radius=18,
                        fill=(6, 12, 25, a), outline=(*WARM, a), width=2)
    d.text((bx + 28, by + 15), text, font=f, fill=(*WARM, a))


def compose_full_frame(renderer: ReplayRenderer, timeline: FullTimeline, chapters_out: list[dict],
                       chapters_raw: list[dict], cam: FollowCamera, out_t: float) -> Image.Image:
    orig_t = timeline.orig_time(out_t)
    full_rgb = renderer.full_image(orig_t)
    full_view = renderer.full_view(orig_t)
    detail = crop_detail(full_rgb, cam)
    ev = renderer.stroke_at(orig_t)
    tip = (float(renderer.last_brush[0]), float(renderer.last_brush[1])) if renderer.last_brush else None
    full_hl, detail_hl = draw_stroke_highlight(full_view, cam, ev, detail, tip)
    img = make_background().copy()
    paste_rounded(img, full_hl, FULL_X, FULL_Y, radius=14, outline=(53, 80, 130), width=2)
    paste_rounded(img, detail_hl, DETAIL_X, DETAIL_Y, radius=14, outline=(53, 80, 130), width=2)
    # 当前章节
    ci = bisect.bisect_right([c["start"] for c in chapters_out], out_t) - 1
    ci = max(0, min(ci, len(chapters_out) - 1))
    ch = chapters_out[ci]
    si = renderer.stroke_index_at(orig_t)
    main, treat = parse_intent(ev.get("intent", "")) if ev else ("—", "")
    state = {
        "header_title": f"MOON 逐笔绘画 · {LATEST} 成稿",
        "header_sub": f"R58 → {LATEST} 银饰、双环、水膜、皮肤与发影反光  ·  {len(renderer.strokes):,} 笔  ·  15 个阶段  ·  12× 快放  ·  先不做配音",
        "stroke_total": len(renderer.strokes),
        "latest": LATEST,
        "timecode": f"{fmt_clock(out_t)} / {fmt_clock(timeline.total)}",
        "header_right": "真实笔触逐样本重放  ·  每笔至少停留 2 帧",
        "step_pill": f"步骤 {ci + 1:02d} / {len(chapters_out):02d}",
        "counter": f"第 {si + 1:,} / {len(renderer.strokes):,} 笔",
        "title": ch["title"],
        "note": note_for_full(ci, ev),
        "what_main": main,
        "what_treat": treat,
        "event": ev,
        "extra_chip": None,
        "color_override": None,
        "footer": "无声版 · 每笔真实入画 · 先不做配音",
        "footer_right": "75% 画布 / 25% 导览",
        "out_t": out_t,
        "pre_roll": timeline.pre_roll,
        "chapter_local": out_t - ch["start"] if out_t >= timeline.pre_roll else None,
        "banner_text": f"步骤 {ci + 1:02d} / {len(chapters_out):02d}  ·  {ch['title']}",
        "outro_local": out_t - (timeline.total - timeline.post_roll) - 0.25 if out_t > timeline.total - timeline.post_roll else None,
    }
    draw_topbar(img, state)
    draw_sidebar(img, state)
    draw_image_badges(img, state, cam, detail_hl)
    draw_progress(img, 24, 1068, 1390, chapters_out, ci, out_t / timeline.total)
    draw_chapter_banner(img, state)
    draw_outro_banner(img, state)
    img = paste_intro_overlay(img, state)
    return img


# ---------------------------------------------------------------------------
# ffmpeg 编码 / 探测
# ---------------------------------------------------------------------------
def ffmpeg_proc(out_path: Path, crf: int = 18, preset: str = "medium", threads: int = 0):
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        *(["-threads", str(threads)] if threads else []),
        "-pix_fmt", "yuv420p", "-g", str(FPS * 2), "-movflags", "+faststart", str(out_path),
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def ffprobe(path: Path) -> dict:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,duration,bit_rate:format=duration,size,bit_rate",
        "-of", "json", str(path),
    ])
    return json.loads(out)


def moov_before_mdat(path: Path) -> bool:
    with open(path, "rb") as f:
        head = f.read(min(path.stat().st_size, 8 << 20))
    i_moov = head.find(b"moov")
    i_mdat = head.find(b"mdat")
    return i_moov != -1 and (i_mdat == -1 or i_moov < i_mdat)


def video_checks(path: Path, expected_frames: int | None = None) -> dict:
    info = ffprobe(path)
    v = [s for s in info["streams"] if s.get("codec_type") == "video"]
    a = [s for s in info["streams"] if s.get("codec_type") == "audio"]
    s = v[0]
    num, den = s["r_frame_rate"].split("/")
    fr = float(num) / float(den)
    nb = int(s.get("nb_frames", 0) or 0)
    return {
        "file": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "width": int(s.get("width", 0)), "height": int(s.get("height", 0)),
        "codec": s.get("codec_name"), "pix_fmt": s.get("pix_fmt"),
        "fps": fr, "nb_frames": nb,
        "duration_s": float(info["format"]["duration"]),
        "bitrate": int(info["format"].get("bit_rate", 0) or 0),
        "audio_streams": len(a),
        "moov_before_mdat": moov_before_mdat(path),
        "expected_frames": expected_frames,
        "pass": bool(int(s.get("width", 0)) == W and int(s.get("height", 0)) == H and
                     s.get("codec_name") == "h264" and s.get("pix_fmt") == "yuv420p" and
                     abs(fr - FPS) < 1e-6 and len(a) == 0 and moov_before_mdat(path) and
                     (expected_frames is None or nb == expected_frames)),
    }


# ---------------------------------------------------------------------------
# 模式：full
# ---------------------------------------------------------------------------
def load_events(run_dir: Path) -> list[dict]:
    with open(run_dir / "events.jsonl", "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_full_context():
    events = load_events(ROOT_LATEST)
    meta = json.loads((ROOT_LATEST / "run.json").read_text())
    renderer = ReplayRenderer(events)
    timeline = FullTimeline(renderer)
    chapters_raw = meta["chapters"]
    chapters_out = timeline_from_chapters(timeline, chapters_raw)
    return renderer, timeline, chapters_out, chapters_raw, meta


def render_full(out_path: Path | None, preview_times: list[float] | None = None,
                preview_dir: Path | None = None, start_s: float = 0.0, end_s: float | None = None,
                crf: int = 18, preset: str = "medium", log_every: int = 300, threads: int = 0) -> dict:
    t_build = time.time()
    renderer, timeline, chapters_out, chapters_raw, meta = build_full_context()
    total = timeline.total
    preview_dir = preview_dir or (OUT_DIR / "preview")
    if out_path is None and preview_times:
        preview_dir.mkdir(parents=True, exist_ok=True)
        cam = FollowCamera()
        cam.snap(None)
        saved = []
        for out_t in sorted(preview_times):
            orig_t = timeline.orig_time(out_t)
            ev = renderer.stroke_at(orig_t)
            cam.snap(cam.target_for_bbox(cached_bbox(ev)) if ev is not None and timeline.pre_roll <= out_t < total - timeline.post_roll else None)
            img = compose_full_frame(renderer, timeline, chapters_out, chapters_raw, cam, out_t)
            fp = preview_dir / f"full_{out_t:06.2f}s.png"
            img.save(fp)
            saved.append(str(fp))
        renderer.close()
        return {"preview": saved, "timeline_total": total}
    start_frame = max(0, int(round(start_s * FPS)))
    if end_s is None or end_s >= total - 1e-6:
        end_frame = timeline.n_frames
    else:
        end_frame = min(timeline.n_frames, int(round(end_s * FPS)))
    cam = FollowCamera()
    cam.snap(None)
    proc = None
    out_f = None
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        proc = ffmpeg_proc(out_path, crf=crf, preset=preset, threads=threads)
    targets = sorted(preview_times or [])
    target_frames = {int(round(t * FPS)): t for t in targets}
    if target_frames:
        preview_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    written = 0
    print(f"[full] timeline {total:.2f}s · {timeline.n_frames} frames @ {FPS}fps · render {start_frame}..{end_frame}", flush=True)
    try:
        # 跳过已渲染帧：只推进镜头，不合成；然后一次性推进 libmypaint 状态
        if start_frame > 0:
            for gi in range(0, start_frame):
                out_t = gi / FPS
                orig_t = timeline.orig_time(out_t)
                ev = renderer.stroke_at(orig_t)
                if out_t < timeline.pre_roll or out_t >= total - timeline.post_roll:
                    target = None
                elif ev is not None:
                    target = cam.target_for_bbox(cached_bbox(ev))
                else:
                    target = None
                cam.update(target, dt=1.0 / FPS, snap=(gi == 0))
            renderer.advance(timeline.orig_time(start_frame / FPS))
        for gi in range(start_frame, end_frame):
            out_t = gi / FPS
            orig_t = timeline.orig_time(out_t)
            ev = renderer.stroke_at(orig_t)
            if out_t < timeline.pre_roll or out_t >= total - timeline.post_roll:
                target = None
            elif ev is not None:
                target = cam.target_for_bbox(cached_bbox(ev))
            else:
                target = None
            cam.update(target, dt=1.0 / FPS, snap=(gi == 0))
            img = compose_full_frame(renderer, timeline, chapters_out, chapters_raw, cam, out_t)
            if proc is not None:
                proc.stdin.write(np.asarray(img, dtype=np.uint8).tobytes())
            written += 1
            if gi in target_frames:
                fp = preview_dir / f"full_{out_t:06.2f}s.png"
                img.save(fp)
                print(f"[full] saved {fp.name}", flush=True)
            if written % log_every == 0 or gi == end_frame - 1:
                el = time.time() - t0
                fps_ = written / max(el, 1e-6)
                eta = (end_frame - gi - 1) / max(fps_, 1e-6)
                print(f"[full] {written}/{end_frame - start_frame} · {el:.0f}s · {fps_:.1f} fps · ETA {eta:.0f}s", flush=True)
        if proc is not None:
            proc.stdin.close()
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(f"ffmpeg failed rc={rc}")
            info = video_checks(out_path, written)
            info["render_seconds"] = round(time.time() - t0, 2)
            info["timeline_seconds"] = round(total, 3)
            print(json.dumps(info, ensure_ascii=False, indent=2), flush=True)
            return {"info": info, "frames": timeline.n_frames, "timeline_total": total}
    finally:
        renderer.close()
    return {"frames": written, "timeline_total": total, "preview_dir": str(preview_dir) if target_frames else ""}


def render_full_parallel(out_path: Path, workers: int = 6, crf: int = 18,
                         preset: str = "veryfast", threads: int = 2) -> dict:
    """Render contiguous frame chunks in parallel, then losslessly concat."""
    renderer, timeline, chapters_out, chapters_raw, meta = build_full_context()
    n_frames = timeline.n_frames
    total = timeline.total
    latest = LATEST
    renderer.close()
    chunk_dir = OUT_DIR / "chunks_full"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    bounds = [int(round(i * n_frames / workers)) for i in range(workers + 1)]
    env = os.environ.copy()
    env["MOON_LATEST"] = latest
    script = str(Path(__file__).resolve())
    procs: list[tuple[int, int, int, subprocess.Popen, Any]] = []
    t0 = time.time()
    print(f"[parallel-full] latest {latest} · {n_frames} frames · {total:.2f}s · {workers} workers", flush=True)
    for i in range(workers):
        a, b = bounds[i], bounds[i + 1]
        chunk = chunk_dir / f"chunk_{i:02d}.mp4"
        logpath = chunk_dir / f"chunk_{i:02d}.log"
        logf = open(logpath, "w", encoding="utf-8")
        cmd = [sys.executable, "-B", script, "render", "--mode", "full", "--out", str(chunk),
               "--start", repr(a / FPS), "--end", repr(b / FPS),
               "--crf", str(crf), "--preset", preset, "--threads", str(threads)]
        p = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env)
        procs.append((i, a, b, p, logf))
        print(f"[parallel-full] worker {i}: frames {a}..{b} ({b - a}) · pid {p.pid}", flush=True)
    last_print = 0.0
    while True:
        alive = [x for x in procs if x[3].poll() is None]
        now = time.time()
        if now - last_print > 30 or not alive:
            done = workers - len(alive)
            tails = []
            for i, a, b, p, _ in procs:
                try:
                    lines = (chunk_dir / f"chunk_{i:02d}.log").read_text(encoding="utf-8", errors="ignore").strip().splitlines()
                    tail = lines[-1] if lines else ""
                except Exception:
                    tail = ""
                tails.append(f"  w{i} {'done' if p.poll() is not None else 'run'}: {tail[:150]}")
            print(f"[parallel-full] {now - t0:.0f}s · {done}/{workers} done\n" + "\n".join(tails), flush=True)
            last_print = now
        if not alive:
            break
        time.sleep(5)
    for i, a, b, p, logf in procs:
        logf.close()
        if p.returncode != 0:
            raise RuntimeError(f"chunk {i} failed rc={p.returncode}; see {chunk_dir}/chunk_{i:02d}.log")
    # concat
    listfile = chunk_dir / "concat.txt"
    with open(listfile, "w", encoding="utf-8") as f:
        for i in range(workers):
            f.write("file '" + str(chunk_dir / f"chunk_{i:02d}.mp4").replace("'", "'\\''") + "'\n")
    print("[parallel-full] concatenating chunks ...", flush=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat",
                    "-safe", "0", "-i", str(listfile), "-c", "copy", "-an",
                    "-movflags", "+faststart", str(out_path)], check=True)
    info = video_checks(out_path, n_frames)
    info["render_seconds"] = round(time.time() - t0, 2)
    info["timeline_seconds"] = round(total, 3)
    info["latest"] = latest
    info["chunks"] = [{"start_frame": bounds[i], "end_frame": bounds[i + 1]} for i in range(workers)]
    info["workers"] = workers
    info["crf"] = crf
    info["preset"] = preset
    (OUT_DIR / "full_render_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2))
    print(json.dumps(info, ensure_ascii=False, indent=2), flush=True)
    return info


def cmd_preview(args):
    mode = args.mode
    times = [float(x) for x in args.times.split(",") if x.strip()]
    if mode == "full":
        render_full(None, preview_times=times, preview_dir=Path(args.out) if args.out else OUT_DIR / "preview")
    else:
        render_revision(None, preview_times=times, preview_dir=Path(args.out) if args.out else OUT_DIR / "preview_rev")


def cmd_render(args):
    if args.mode == "full" and args.workers > 1 and args.start == 0 and args.end is None:
        render_full_parallel(Path(args.out), workers=args.workers, crf=args.crf,
                             preset=args.preset, threads=args.threads or 2)
    elif args.mode == "full":
        render_full(Path(args.out), start_s=args.start, end_s=args.end, crf=args.crf,
                    preset=args.preset, threads=args.threads)
    elif args.workers > 1 and args.start == 0 and args.end is None:
        render_revision_parallel(Path(args.out), crf=args.crf, preset=args.preset,
                                 threads=args.threads or 2, max_parallel=args.workers)
    else:
        render_revision(Path(args.out), start_s=args.start, end_s=args.end, crf=args.crf,
                        preset=args.preset, threads=args.threads)


# ---------------------------------------------------------------------------
# 改笔版：R58 基准 → R60 → R61 → R62 → R63 → R64 … 每处改动逐笔回放
# ---------------------------------------------------------------------------
REV_FIELD_NAMES = {
    "color": "颜色", "diameter_px": "直径", "opacity": "不透明度",
    "control_points": "控制点", "intent": "意图", "preset": "笔刷",
    "layer": "图层", "group": "分组", "samples": "采样", "flow": "流量",
    "sample_step_px": "采样步距", "fit_rule": "拟合", "tags": "标签",
}


def strokes_by_layer(events: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for e in events:
        if e.get("op", "stroke") == "stroke":
            out.setdefault(e["layer"], []).append(e)
    return out


def union_bbox(events: Iterable[dict | None]) -> tuple[float, float, float, float] | None:
    boxes = [e if isinstance(e, tuple) else cached_bbox(e) for e in events if e]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def pseudo_bbox_event(eid: str, bb: tuple[float, float, float, float]) -> dict:
    """Visual-only event used to draw one amber box around several deleted strokes."""
    x0, y0, x1, y1 = bb
    return {"id": eid, "layer": "", "intent": "撤笔", "preset": "taper", "color": "#ff7c87",
            "diameter_px": 1.0, "opacity": 1.0, "group": "", "samples": [[x0, y0, 1, 0], [x1, y1, 1, 1]]}


def rev_title(rev: str) -> str:
    return REVISION_TITLES.get(rev, f"{rev} · 改笔")


def revision_op_note(op: dict) -> str:
    rev, kind = op["revision"], op["kind"]
    layer = op.get("layer", "")
    if rev == "R60":
        if kind == "delete":
            return "撤下两笔交叠的亮笔：尖角处不再重复描边，让内外两道弧读成一条结构。"
        return "重整导线与结构边：把重复描边并掉，让内外两道弧读成一条清楚的结构。"
    if rev == "R61":
        return "沿弧面补断续反光：亮线要绕着转面走，冷色、紫色和白色细芯各管一段，别画成平涂白条。"
    if rev == "R62":
        return "双环先分背光面、受光面和指缝暗角，再用细亮边把两道环带分开；投影贴指根，亮边贴弧面。"
    if rev == "R63":
        if kind == "delete":
            return "撤下银饰边上 8 笔旧高光与接缝：给新的水膜让出透光通道，上下断光重新安排。"
        if kind == "create_layer":
            return "新建水膜图层：罩色、边缘反射、镜面高光分开叠，透明度才好控制。"
        if layer == "stream_body":
            return "水膜先做透底与罩色：薄染水色，暗面仍透出底色；柔光只在扩散处放亮。"
        if layer == "stream_edge":
            return "边缘反射分冷、暖、紫、青绿：每条边只画在折射的刀口上，别把整条水痕描死。"
        if layer == "stream_light":
            return "最后叠不连续的镜面高光：亮点断开、粗细变化，越过金属和皮肤处要收细。"
        return "银饰与臂侧先接好底色和暗面，再让水膜从上面透过去；暗线在水下也要连续。"
    if rev == "R64":
        if kind == "patch":
            return "改了旧水膜的覆盖色、透明度或形状：暗面压下去，亮边仍要断开，别把水痕补成一条实线。"
        if layer == "detail21":
            return "先调银饰暗面与斜边：明暗两面、浅角、灰绿反射和暖灰都压在转折上。"
        return "水膜的罩色和透明度跟着暗面重算：右缘青绿窄光，左侧冷光转向暗面，保留上下断光。"
    if rev == "R65":
        if kind == "patch":
            return "重排旧水膜反光：先定上沿连续暗线，再按白光两侧错开收笔；青绿、紫红与白芯各管宽度和透明度。"
        return "补一笔水膜断光：贴上沿暗线、白芯或下沿，只画在断开的窄面，别把整条水痕连成实线。"
    if rev == "R66":
        if layer == "hand_shadow":
            return "先修手背遮光与指缝：白蝶下的投影压暗，指背亮面与指缝重新留出来，影子边缘跟着折面走。"
        return "再提翅面的反光和折面：沿受光方向交替用青绿、紫红收边，翅根留软，亮边只贴在转折上。"
    if rev == "R67":
        if kind == "patch":
            return "调整铺色硬度：前臂下缘、下颌尖与颊部、抬臂体块先保留体积和边缘，只把突兀的硬边压软。"
        return "局部柔化明暗交界：斜前臂、右前臂、面颊与上臂各补一笔柔边，别把大形和受光面一起抹平。"
    if rev == "R68":
        if kind == "create_layer":
            return "先建三个透明层，把硬边发影、肤色反射和沿手臂流下的水痕分开；同层内再按小组逐笔叠。"
        if layer == "lustre_planes":
            return "硬边发影层：刘海内侧尖影、两侧发梢与下颌悬滴分开压暗，边缘要硬、发束要成组。"
        if layer == "lustre_light":
            return "肤色明暗与反射层：锁骨、胸前弧面和大片反光沿衣缘走，暖灰、肤色、紫灰分层接住。"
        if layer == "lustre_trails":
            return "水膜反光层：上臂纵向水痕、斜前臂分流水迹和抬臂透亮皮肤，白芯窄、旁边留细影。"
        return "回到两处早期阴影柔化接缝：胸前阴影接缝重新晕开，给水线留出转面。"
    return REVISION_OP_NOTES.get(rev, "")


def revision_op_what(op: dict) -> tuple[str, str]:
    kind = op["kind"]
    if kind == "insert":
        ev = op["event"]
        main, treat = parse_intent(ev.get("intent", "新增笔触"))
        return main, treat or f"新增 · 层 {ev.get('layer', '')}"
    if kind == "patch":
        ev = op["event"]
        main, treat = parse_intent(ev.get("intent", "改笔"))
        old = op["old_event"]
        changed = []
        for k in ("color", "diameter_px", "opacity", "control_points", "intent", "preset", "layer", "flow", "sample_step_px"):
            if old.get(k) != ev.get(k):
                changed.append(REV_FIELD_NAMES.get(k, k))
        return main, "改笔 · " + ("、".join(changed[:4]) if changed else "重画")
    if kind == "delete":
        olds = op["olds"]
        if len(olds) > 1:
            if op["revision"] == "R60":
                return f"撤下 {len(olds)} 笔交叠亮笔", "撤下 · 让结构边更干净"
            return f"撤下 {len(olds)} 笔旧高光与接缝", "撤下 · 给水膜让出透光通道"
        main, treat = parse_intent(olds[0].get("intent", "撤笔"))
        return main, "撤下 · 让出透光通道"
    if kind == "create_layer":
        ev = op["event"]
        return ev.get("name") or op["layer"], f"新建图层 · {op['layer']}"
    return "—", ""


def build_revision_context(latest: str | None = None) -> dict:
    latest = latest or LATEST
    vers = [v for v in VERSIONS if int(v[1:]) <= int(latest[1:])]
    events_by = {v: load_events(ROOT / "runs" / ("Moon_" + v)) for v in vers}
    latest_events = events_by[vers[-1]]
    creates = [e for e in latest_events if e.get("op") == "layer.create"]
    base_updates = [e for e in events_by["R58"] if e.get("op") == "layer.update"]
    targets = {v: strokes_by_layer(events_by[v]) for v in vers}
    ops: list[dict] = []
    sections: list[dict] = []
    for v in vers:
        if v == "R58":
            continue
        plan = json.loads((ROOT / "runs" / ("Moon_" + v) / "plan.json").read_text())
        cmap = {e["id"]: e for e in events_by[v] if e.get("op") == "stroke"}
        parent = str(plan.get("base", "Moon_R58")).replace("Moon_", "")
        pmap = {e["id"]: e for e in events_by.get(parent, []) if e.get("op") == "stroke"}
        start = len(ops)
        for po in plan.get("operations", []):
            k = po.get("op")
            if k == "insert":
                ev = cmap.get(po["event"]["id"], po["event"])
                op = {"kind": "insert", "revision": v, "event": ev, "layer": ev["layer"],
                      "old_event": None, "olds": [], "ids": [ev["id"]],
                      "highlight_event": ev, "bbox": union_bbox([ev])}
            elif k == "patch":
                oid = po["id"]
                old = pmap.get(oid)
                ev = cmap.get(oid)
                if ev is None:
                    ev = dict(old or {})
                    ev.update(po.get("values", {}))
                op = {"kind": "patch", "revision": v, "event": ev, "layer": ev.get("layer") or (old or {}).get("layer", ""),
                      "old_event": old, "olds": [old] if old else [], "ids": [oid],
                      "highlight_event": ev, "bbox": union_bbox([old, ev])}
            elif k == "delete":
                ids = list(po.get("ids") or ([po["id"]] if "id" in po else []))
                olds = [pmap[i] for i in ids if i in pmap]
                bb = union_bbox(olds)
                hlev = pseudo_bbox_event(f"_del_{v}_{len(ops)}", bb) if bb else None
                op = {"kind": "delete", "revision": v, "event": hlev, "layer": (olds[0].get("layer") if olds else ""),
                      "old_event": olds[0] if olds else None, "olds": olds, "ids": ids,
                      "highlight_event": hlev, "bbox": bb}
                by_layer: dict[str, list[str]] = {}
                for e in olds:
                    by_layer.setdefault(e.get("layer", ""), []).append(e["id"])
                op["olds_by_layer"] = by_layer
            elif k == "create_layer":
                lid = po.get("layer") or po.get("id", "")
                name = po.get("name") or lid
                pseudo = {"id": lid, "layer": lid, "intent": name, "preset": "layer",
                          "color": "#0b1a2f", "diameter_px": 0.0, "opacity": 1.0,
                          "group": "新建图层", "samples": [[0, 0, 1, 0]]}
                op = {"kind": "create_layer", "revision": v, "event": pseudo, "layer": lid,
                      "old_event": None, "olds": [], "ids": [lid],
                      "highlight_event": None, "bbox": None, "layer_name": name}
            else:
                continue
            ops.append(op)
        sections.append({"rev": v, "start": start, "end": len(ops), "parent": parent})
    for sec in sections:
        sec_ops = ops[sec["start"]:sec["end"]]
        sec["bbox"] = union_bbox([o["bbox"] for o in sec_ops if o["bbox"]])
        sec["counts"] = {
            "insert": sum(1 for o in sec_ops if o["kind"] == "insert"),
            "patch": sum(1 for o in sec_ops if o["kind"] == "patch"),
            "delete": sum(len(o["ids"]) for o in sec_ops if o["kind"] == "delete"),
            "create_layer": sum(1 for o in sec_ops if o["kind"] == "create_layer"),
        }
    return {"latest": latest, "versions": vers, "events_by": events_by, "creates": creates,
            "base_updates": base_updates, "targets": targets, "ops": ops, "sections": sections,
            "base_events": [e for e in events_by["R58"] if e.get("op") == "stroke"]}


class RevisionRenderer(ReplayRenderer):
    """A layered canvas that can rebuild one layer in its target stroke order."""

    def __init__(self, layer_create_events: list[dict], layer_update_events: list[dict] | None = None):
        self.W, self.H = SRC_W, SRC_H
        self.bg = (6, 10, 21)
        self.creates = layer_create_events
        self.updates = list(layer_update_events or [])
        self.strokes = []
        self.starts = []
        self.ends = []
        self.t_end = 0.0
        self.c = Canvas(self.W, self.H)
        for e in layer_create_events:
            self.c.apply_event(e)
        for e in self.updates:
            self.c.apply_event(e)
        self.order = [l.id for l in self.c.layers]
        self.bg_img = Image.new("RGBA", (self.W, self.H), self.bg + (255,))
        self.transparent = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        self._reset_runtime()

    def full_image(self, t_ms=None) -> Image.Image:
        return self._compose_current()

    def full_view(self, t_ms=None) -> Image.Image:
        self._compose_current()
        if self._full_view_ver != self.version or self._full_view is None:
            self._full_view = self._full_im.resize((FULL_W, FULL_H), Image.Resampling.BICUBIC)
            self._full_view_ver = self.version
        return self._full_view

    def rebuild_layer(self, layer_id: str, events: list[dict]):
        layer = self.c._get_layer(layer_id)
        self.c.adapter.surface_clear(layer.surface)
        layer.invalidate()
        for ev in events:
            self.c.draw_stroke(ev)
        layer.invalidate()
        self.cur_layer = layer_id
        self.below = None
        self.above = None
        self.version += 1

    def begin_live_stroke(self, ev: dict):
        self.c.stroke_begin(ev)
        self.cur_layer = ev["layer"]
        self.below = None
        self.above = None
        self.version += 1

    def feed_live_sample(self, ev: dict, sample, prev_t):
        self.c.stroke_sample(ev, sample, prev_t)
        self.c._get_layer(ev["layer"]).invalidate()
        self.version += 1

    def end_live_stroke(self, ev: dict):
        self.c.stroke_end(ev)
        self.version += 1


class RevisionTimeline:
    def __init__(self, ctx: dict):
        self.ctx = ctx
        self.blocks: list[dict] = []
        cursor = 0.0

        def add(kind: str, dur: float, **kw):
            nonlocal cursor
            b = {"type": kind, "start": cursor, "end": cursor + dur, **kw}
            self.blocks.append(b)
            cursor += dur
            return b

        add("pre", PRE_ROLL)
        add("base", 2.2, section_idx=0, section_start=0.0)
        for si, sec in enumerate(ctx["sections"], start=1):
            rev = sec["rev"]
            b = add("section", 1.35, rev=rev, section_idx=si)
            sec["intro_start"] = b["start"]
            sec["intro_end"] = b["end"]
            for oi in range(sec["start"], sec["end"]):
                op = ctx["ops"][oi]
                k = op["kind"]
                if k == "insert":
                    hl, dr, hd = 0.28, 0.85, 0.22
                elif k == "patch":
                    hl, dr, hd = 0.46, 0.95, 0.26
                elif k == "delete":
                    hl, dr, hd = 0.78, 0.30, 0.24
                else:  # create_layer
                    hl, dr, hd = 0.62, 0.42, 0.24
                add("op_highlight", hl, op=oi, rev=rev, section_idx=si, section_start=sec["intro_start"])
                add("op_draw", dr, op=oi, rev=rev, section_idx=si, section_start=sec["intro_start"])
                add("op_hold", hd, op=oi, rev=rev, section_idx=si, section_start=sec["intro_start"])
            b2 = add("section_outro", 1.0, rev=rev, section_idx=si, section_start=sec["intro_start"])
            sec["outro_end"] = b2["end"]
        add("outro", POST_ROLL, section_idx=len(ctx["sections"]) + 1,
            section_start=cursor)
        self.starts = [b["start"] for b in self.blocks]
        self.total = cursor
        self.n_frames = int(math.ceil(self.total * FPS))

    def index_at(self, out_t: float) -> int:
        return max(0, min(len(self.blocks) - 1, bisect.bisect_right(self.starts, out_t + 1e-9) - 1))

    def block(self, out_t: float) -> dict:
        return self.blocks[self.index_at(out_t)]

    def op_target(self, op: dict):
        bb = op.get("bbox")
        return bb

    def section_target(self, rev: str):
        for sec in self.ctx["sections"]:
            if sec["rev"] == rev:
                return sec.get("bbox")
        return None


class RevisionPlayer:
    def __init__(self, ctx: dict, timeline: RevisionTimeline,
                 base_version: str = "R58", start_block: int = 0):
        self.ctx = ctx
        self.tl = timeline
        self.renderer = RevisionRenderer(ctx["creates"], ctx["base_updates"])
        base_lists = ctx["targets"].get(base_version, ctx["targets"]["R58"])
        self.layer_lists: dict[str, list[dict]] = {
            lid: list(base_lists.get(lid, [])) for lid in self.renderer.order
        }
        self.applied: dict[str, set[str]] = {
            lid: {e["id"] for e in self.layer_lists[lid]} for lid in self.renderer.order
        }
        # 初始基准：R58 全量重放
        for lid in self.renderer.order:
            self.renderer.rebuild_layer(lid, self.layer_lists[lid])
        self.cam = FollowCamera()
        self.cam.snap(None)
        self.block_idx = start_block
        self.phase = "pre"
        self.op_idx: int | None = None
        self.stroke_started = False
        self.sample_idx = 0
        self.prev_t = None
        self.tip: tuple[float, float] | None = None
        self.section_rev: str | None = None
        self._enter_block(start_block)
        b = timeline.blocks[start_block]
        if b["type"] in ("section", "section_outro"):
            bb = timeline.section_target(b.get("rev", ""))
            self.cam.snap(self.cam.target_for_bbox(bb) if bb else None)
        elif b["type"] in ("op_highlight", "op_draw", "op_hold"):
            bb = timeline.op_target(ctx["ops"][b["op"]])
            self.cam.snap(self.cam.target_for_bbox(bb) if bb else None)
        else:
            self.cam.snap(None)

    @classmethod
    def at_block(cls, ctx: dict, timeline: "RevisionTimeline", start_block: int) -> "RevisionPlayer":
        """Restore the exact logical state before an arbitrary section/op block.

        Used to split long sections across parallel workers without changing a pixel.
        """
        b = timeline.blocks[start_block]
        if b["type"] == "outro":
            return cls(ctx, timeline, ctx["latest"], start_block)
        sec_block_idx = None
        for i in range(start_block, -1, -1):
            if timeline.blocks[i]["type"] == "section":
                sec_block_idx = i
                break
        if sec_block_idx is None:
            return cls(ctx, timeline, "R58", start_block)
        sec = next(s for s in ctx["sections"] if s["rev"] == timeline.blocks[sec_block_idx]["rev"])
        player = cls(ctx, timeline, sec["parent"], sec_block_idx)
        if start_block == sec_block_idx:
            return player
        op_idx = b.get("op")
        if op_idx is not None:
            for oi in range(sec["start"], op_idx):
                op = ctx["ops"][oi]
                player._begin_draw(op)
                if op["kind"] in ("insert", "patch"):
                    player._feed(op, 1.0)
                    player._end_draw(op)
        player.block_idx = start_block
        player._enter_block(start_block)
        if b["type"] in ("op_highlight", "op_draw", "op_hold"):
            bb = timeline.op_target(ctx["ops"][b["op"]])
            player.cam.snap(player.cam.target_for_bbox(bb) if bb else None)
        elif b["type"] in ("section", "section_outro"):
            bb = timeline.section_target(b.get("rev", ""))
            player.cam.snap(player.cam.target_for_bbox(bb) if bb else None)
        else:
            player.cam.snap(None)
        return player

    def _op(self) -> dict | None:
        return self.ctx["ops"][self.op_idx] if self.op_idx is not None else None

    def _enter_block(self, idx: int):
        self.block_idx = idx
        b = self.tl.blocks[idx]
        self.phase = b["type"]
        self.section_rev = b.get("rev")
        if b["type"] == "op_highlight":
            self.op_idx = b["op"]
            self.tip = None
        elif b["type"] == "op_draw":
            self.op_idx = b["op"]
            self._begin_draw(self.ctx["ops"][self.op_idx])
        elif b["type"] == "op_hold":
            self.op_idx = b["op"]
            self._end_draw(self.ctx["ops"][self.op_idx])

    def _begin_draw(self, op: dict):
        k = op["kind"]
        if k == "insert":
            ev = op["event"]
            self.renderer.begin_live_stroke(ev)
            self.stroke_started = True
            self.sample_idx = 0
            self.prev_t = None
            s = ev["samples"][0]
            self.tip = (float(s[0]), float(s[1]))
        elif k == "patch":
            old = op["old_event"]
            layer = op["layer"]
            if old is not None:
                self.applied[layer].discard(old["id"])
                newlist = [e for e in self.layer_lists[layer] if e["id"] != old["id"]]
            else:
                newlist = list(self.layer_lists[layer])
            self.layer_lists[layer] = newlist
            self.renderer.rebuild_layer(layer, newlist)
            ev = op["event"]
            self.renderer.begin_live_stroke(ev)
            self.stroke_started = True
            self.sample_idx = 0
            self.prev_t = None
            s = ev["samples"][0]
            self.tip = (float(s[0]), float(s[1]))
        elif k == "delete":
            for layer, id_list in op.get("olds_by_layer", {op["layer"]: op["ids"]}).items():
                ids = set(id_list)
                self.applied[layer].difference_update(ids)
                newlist = [e for e in self.layer_lists[layer] if e["id"] not in ids]
                self.layer_lists[layer] = newlist
                self.renderer.rebuild_layer(layer, newlist)
            self.tip = None
        # create_layer: 图层其实已预建，只为讲解留一个停帧

    def _feed(self, op: dict, p: float):
        if op["kind"] not in ("insert", "patch") or not self.stroke_started:
            return
        ev = op["event"]
        ss = ev["samples"]
        dur = max(float(ss[-1][3]), 1e-6)
        target = clamp(p, 0.0, 1.0) * dur
        fed = False
        while self.sample_idx < len(ss) and float(ss[self.sample_idx][3]) <= target + 1e-6:
            s = ss[self.sample_idx]
            self.renderer.feed_live_sample(ev, s, self.prev_t)
            self.prev_t = float(s[3])
            self.tip = (float(s[0]), float(s[1]))
            self.sample_idx += 1
            fed = True
        if fed:
            self.renderer.c._get_layer(ev["layer"]).invalidate()

    def _end_draw(self, op: dict):
        if op["kind"] in ("insert", "patch") and self.stroke_started:
            self._feed(op, 1.0)
            ev = op["event"]
            layer = ev["layer"]
            self.renderer.end_live_stroke(ev)
            self.stroke_started = False
            self.applied[layer].add(ev["id"])
            target_ids = [e["id"] for e in self.ctx["targets"][op["revision"]].get(layer, [])
                          if e["id"] in self.applied[layer]]
            cur_ids = [e["id"] for e in self.layer_lists[layer]]
            if cur_ids + [ev["id"]] == target_ids:
                # 新笔就在该层末尾：live stroke 已经落好，无需重建
                self.layer_lists[layer].append(ev)
            else:
                self.layer_lists[layer] = list(self.ctx["targets"][op["revision"]].get(layer, []))
                self.layer_lists[layer] = [e for e in self.layer_lists[layer]
                                           if e["id"] in self.applied[layer]]
                self.renderer.rebuild_layer(layer, self.layer_lists[layer])
        self.tip = None

    def update(self, out_t: float):
        target_idx = self.tl.index_at(out_t)
        while self.block_idx < target_idx:
            self._enter_block(self.block_idx + 1)
        b = self.tl.blocks[self.block_idx]
        if b["type"] == "op_draw":
            p = (out_t - b["start"]) / max(b["end"] - b["start"], 1e-9)
            self._feed(self.ctx["ops"][b["op"]], p)
        # camera
        if b["type"] in ("op_highlight", "op_draw", "op_hold"):
            bb = self.tl.op_target(self.ctx["ops"][b["op"]])
            target = self.cam.target_for_bbox(bb) if bb else None
        elif b["type"] in ("section", "section_outro"):
            bb = self.tl.section_target(b.get("rev", ""))
            target = self.cam.target_for_bbox(bb) if bb else None
        else:
            target = None
        first = (self.block_idx == 0 and out_t == 0.0)
        self.cam.update(target, dt=1.0 / FPS, snap=first)
        return b

    def highlight_event(self) -> dict | None:
        b = self.tl.blocks[self.block_idx]
        if b["type"] in ("op_highlight", "op_draw", "op_hold"):
            return self.ctx["ops"][b["op"]].get("highlight_event")
        return None


def rev_section_summary(sec: dict) -> str:
    c = sec["counts"]
    parts = []
    if c.get("insert"):
        parts.append(f"{c['insert']} 笔新增")
    if c.get("patch"):
        parts.append(f"{c['patch']} 笔改笔")
    if c.get("delete"):
        parts.append(f"{c['delete']} 笔撤下")
    if c.get("create_layer"):
        parts.append(f"{c['create_layer']} 个新层")
    return " · ".join(parts) if parts else "逐笔改动"


def compose_rev_frame(player: RevisionPlayer, timeline: RevisionTimeline, out_t: float) -> Image.Image:
    ctx = player.ctx
    full_rgb = player.renderer.full_image()
    full_view = player.renderer.full_view()
    detail = crop_detail(full_rgb, player.cam)
    ev_hl = player.highlight_event()
    tip = player.tip if player.phase == "op_draw" else None
    full_hl, detail_hl = draw_stroke_highlight(full_view, player.cam, ev_hl, detail, tip)
    img = make_background().copy()
    paste_rounded(img, full_hl, FULL_X, FULL_Y, radius=14, outline=(53, 80, 130), width=2)
    paste_rounded(img, detail_hl, DETAIL_X, DETAIL_Y, radius=14, outline=(53, 80, 130), width=2)

    b = timeline.blocks[player.block_idx]
    op = player._op()
    total_ops = len(ctx["ops"])
    latest = ctx["latest"]
    section_idx = b.get("section_idx", 0)
    state: dict[str, Any]
    if b["type"] in ("pre", "base"):
        base_ev = ctx["base_events"][0] if ctx["base_events"] else None
        state = {
            "step_pill": "起点 · R58",
            "counter": f"{len(ctx['base_events']):,} 笔基准",
            "title": rev_title("R58"),
            "note": REVISION_NOTES["R58"],
            "what_main": "全幅基准 · 银饰与双环",
            "what_treat": "R58 成稿；后续每处改动逐笔叠加",
            "event": base_ev,
            "extra_chip": "基准",
            "color_override": None,
        }
        banner_text = "起点 · R58 成稿"
        chapter_local = None
        progress_idx = 0
    elif b["type"] in ("section", "section_outro"):
        rev = b["rev"]
        sec = next(s for s in ctx["sections"] if s["rev"] == rev)
        first_op = ctx["ops"][sec["start"]] if sec["start"] < len(ctx["ops"]) else None
        first_ev = first_op.get("event") if first_op else None
        if first_op and first_op["kind"] == "delete":
            first_ev = first_op.get("old_event") or first_ev
        state = {
            "step_pill": f"改笔 {(sec['start'] + 1):03d} / {total_ops:03d}",
            "counter": f"{rev} · {sec['end'] - sec['start']} 个步骤",
            "title": rev_title(rev),
            "note": REVISION_NOTES.get(rev) or revision_op_note(first_op or {}),
            "what_main": rev_section_summary(sec),
            "what_treat": "本节逐笔：高亮 → 重画 → 停帧",
            "event": first_ev,
            "extra_chip": "本节",
            "color_override": None,
        }
        banner_text = f"{rev}  ·  {rev_section_summary(sec)}"
        chapter_local = out_t - b["start"] if b["type"] == "section" else None
        progress_idx = section_idx
    elif b["type"] == "outro":
        last_op = ctx["ops"][-1] if ctx["ops"] else None
        state = {
            "step_pill": f"改笔 {total_ops:03d} / {total_ops:03d}",
            "counter": f"R58 → {latest} · 全部改笔完成",
            "title": rev_title(latest),
            "note": f"R58 → {latest}：{total_ops} 步逐笔改动已全部回放完；左侧是 {latest} 成稿。",
            "what_main": f"{latest} 成稿 · 逐笔回放完成",
            "what_treat": f"共 {total_ops} 步改动 · 每步都有高亮、重画与停帧",
            "event": last_op.get("event") if last_op else None,
            "extra_chip": "成稿",
            "color_override": None,
        }
        banner_text = f"{latest} 成稿"
        chapter_local = None
        progress_idx = section_idx
    else:  # op phases
        op = ctx["ops"][b["op"]]
        rev = op["revision"]
        sec = next(s for s in ctx["sections"] if s["rev"] == rev)
        k_in_sec = b["op"] - sec["start"] + 1
        n_in_sec = sec["end"] - sec["start"]
        main, treat = revision_op_what(op)
        extra = {"insert": "新增", "patch": "改笔", "delete": "撤下", "create_layer": "建层"}[op["kind"]]
        if op["kind"] == "delete" and len(op["ids"]) > 1:
            extra = f"撤下 {len(op['ids'])} 笔"
        state = {
            "step_pill": f"改笔 {b['op'] + 1:03d} / {total_ops:03d}",
            "counter": f"{rev} · 第 {k_in_sec} / {n_in_sec} 步",
            "title": rev_title(rev),
            "note": revision_op_note(op),
            "what_main": main,
            "what_treat": treat,
            "event": op.get("event"),
            "extra_chip": extra,
            "color_override": None,
        }
        banner_text = f"{rev}  ·  {extra}"
        chapter_local = out_t - b["section_start"] if b["section_start"] is not None else None
        progress_idx = section_idx
    state.update({
        "header_title": f"MOON 改笔逐笔 · R58 → {latest}",
        "header_sub": f"银饰 → 双环 → 水膜 → 断光 → 翅面 → 皮肤 → 发影反光  ·  {total_ops} 步逐笔改动  ·  无配音",
        "stroke_total": len(ctx["ops"]),
        "latest": latest,
        "timecode": f"{fmt_clock(out_t)} / {fmt_clock(timeline.total)}",
        "header_right": "每处改动：高亮旧笔 → 重画新笔 → 停帧",
        "footer": f"无声改笔回放 · R58 → {latest} · 先不做配音",
        "footer_right": "75% 画布 / 25% 导览",
        "out_t": out_t,
        "pre_roll": PRE_ROLL,
        "chapter_local": chapter_local,
        "banner_text": banner_text,
        "outro_local": out_t - (timeline.total - POST_ROLL) if b["type"] == "outro" else None,
    })
    draw_topbar(img, state)
    draw_sidebar(img, state)
    draw_image_badges(img, state, player.cam, detail_hl)
    # 进度条：R58 基准 + 每个改笔版本
    segs = [{"start": 0.0, "end": 1.0 / (len(ctx["sections"]) + 1)} for _ in range(len(ctx["sections"]) + 1)]
    draw_progress(img, 24, 1068, 1390, segs, progress_idx, out_t / timeline.total)
    draw_chapter_banner(img, state)
    draw_outro_banner(img, state)
    img = paste_intro_overlay(img, state)
    return img


def render_revision(out_path: Path | None, preview_times: list[float] | None = None,
                    preview_dir: Path | None = None, start_s: float = 0.0, end_s: float | None = None,
                    crf: int = 18, preset: str = "veryfast", log_every: int = 150,
                    threads: int = 0) -> dict:
    t0 = time.time()
    ctx = build_revision_context()
    timeline = RevisionTimeline(ctx)
    preview_dir = preview_dir or (OUT_DIR / "preview_rev")
    print(f"[rev] {len(ctx['ops'])} ops · {timeline.total:.2f}s · {timeline.n_frames} frames · latest {ctx['latest']}", flush=True)
    player = RevisionPlayer(ctx, timeline)
    print(f"[rev] R58 base rebuilt in {time.time() - t0:.1f}s", flush=True)
    targets = sorted(preview_times or [])
    preview_only = out_path is None and bool(preview_times)
    start_frame = 0 if preview_only else max(0, int(round(start_s * FPS)))
    if end_s is None or end_s >= timeline.total - 1e-6:
        end_frame = timeline.n_frames
    else:
        end_frame = min(timeline.n_frames, int(round(end_s * FPS)))
    target_frames = {int(round(t * FPS)): t for t in targets}
    proc = None
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        proc = ffmpeg_proc(out_path, crf=crf, preset=preset, threads=threads)
    if preview_only:
        preview_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    try:
        for gi in range(0, end_frame):
            out_t = gi / FPS
            player.update(out_t)
            if preview_only and gi not in target_frames:
                continue
            if gi < start_frame:
                continue
            img = compose_rev_frame(player, timeline, out_t)
            if proc is not None:
                proc.stdin.write(np.asarray(img, dtype=np.uint8).tobytes())
            written += 1
            if gi in target_frames:
                fp = preview_dir / f"rev_{out_t:06.2f}s.png"
                img.save(fp)
                print(f"[rev] saved {fp.name}", flush=True)
            if written % log_every == 0 or gi == end_frame - 1:
                el = time.time() - t0
                print(f"[rev] frame {gi + 1}/{end_frame} · {el:.0f}s · {written / max(el, 1e-6):.1f} fps", flush=True)
        if proc is not None:
            proc.stdin.close()
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(f"ffmpeg failed rc={rc}")
            info = video_checks(out_path, written)
            info["render_seconds"] = round(time.time() - t0, 2)
            info["timeline_seconds"] = round(timeline.total, 3)
            print(json.dumps(info, ensure_ascii=False, indent=2), flush=True)
            return {"info": info, "frames": timeline.n_frames, "timeline_total": timeline.total}
    finally:
        player.renderer.close()
    return {"frames": written, "timeline_total": timeline.total, "preview_dir": str(preview_dir) if preview_only else ""}


def render_revision_chunk(out_path: Path, start_frame: int, end_frame: int,
                          base_version: str, start_block: int, crf: int = 18,
                          preset: str = "veryfast", threads: int = 2) -> dict:
    t0 = time.time()
    ctx = build_revision_context()
    timeline = RevisionTimeline(ctx)
    player = RevisionPlayer.at_block(ctx, timeline, start_block)
    print(f"[revchunk] {base_version} block {start_block} · frames {start_frame}..{end_frame} · init {time.time() - t0:.1f}s", flush=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = ffmpeg_proc(out_path, crf=crf, preset=preset, threads=threads)
    written = 0
    try:
        for gi in range(start_frame, end_frame):
            out_t = gi / FPS
            player.update(out_t)
            img = compose_rev_frame(player, timeline, out_t)
            proc.stdin.write(np.asarray(img, dtype=np.uint8).tobytes())
            written += 1
            if written % 300 == 0 or gi == end_frame - 1:
                print(f"[revchunk] {written}/{end_frame - start_frame} · {time.time() - t0:.0f}s", flush=True)
        proc.stdin.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg failed rc={rc}")
        info = video_checks(out_path, written)
        print(json.dumps(info, ensure_ascii=False, indent=2), flush=True)
        return info
    finally:
        try:
            player.renderer.close()
        except Exception:
            pass


def render_revision_parallel(out_path: Path, crf: int = 18, preset: str = "veryfast",
                             threads: int = 2, max_parallel: int = 3) -> dict:
    ctx = build_revision_context()
    timeline = RevisionTimeline(ctx)
    n_frames = timeline.n_frames
    latest = ctx["latest"]
    chunks: list[dict] = []
    first_sec = round(ctx["sections"][0]["intro_start"] * FPS)
    chunks.append({"label": "R58", "base": "R58", "block": 0, "a": 0, "b": first_sec})
    op_hl_idx = {b["op"]: i for i, b in enumerate(timeline.blocks) if b["type"] == "op_highlight"}
    for sec in ctx["sections"]:
        bi = next(i for i, b in enumerate(timeline.blocks)
                  if b["type"] == "section" and b.get("rev") == sec["rev"])
        sec_frames = round(sec["outro_end"] * FPS) - round(sec["intro_start"] * FPS)
        n_sub = max(1, int(math.ceil(sec_frames / 1000.0)))
        n_ops = sec["end"] - sec["start"]
        for k in range(n_sub):
            oi_start = sec["start"] + (k * n_ops) // n_sub
            oi_end = sec["start"] + ((k + 1) * n_ops) // n_sub
            block = bi if k == 0 else op_hl_idx[oi_start]
            a = round(sec["intro_start"] * FPS) if k == 0 else round(timeline.blocks[block]["start"] * FPS)
            b = (round(sec["outro_end"] * FPS) if k == n_sub - 1
                 else round(timeline.blocks[op_hl_idx[oi_end]]["start"] * FPS))
            label = sec["rev"] if n_sub == 1 else f"{sec['rev']}.{k + 1}"
            chunks.append({"label": label, "base": sec["parent"], "block": block, "a": a, "b": b})
    oi = next(i for i, b in enumerate(timeline.blocks) if b["type"] == "outro")
    chunks.append({"label": "outro", "base": latest, "block": oi,
                   "a": round(timeline.blocks[oi]["start"] * FPS), "b": n_frames})
    # 连续性校验
    for i in range(len(chunks)):
        if i == 0:
            assert chunks[i]["a"] == 0
        else:
            assert chunks[i]["a"] == chunks[i - 1]["b"], (chunks[i - 1], chunks[i])
    assert chunks[-1]["b"] == n_frames
    chunk_dir = OUT_DIR / "chunks_rev"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["MOON_LATEST"] = latest
    script = str(Path(__file__).resolve())
    pending = list(enumerate(chunks))
    running = []
    procs = []
    t0 = time.time()
    print(f"[parallel-rev] latest {latest} · {n_frames} frames · {timeline.total:.2f}s · {len(chunks)} chunks · max {max_parallel} workers", flush=True)
    last = 0.0
    while pending or running:
        while pending and len(running) < max_parallel:
            i, ch = pending.pop(0)
            mp4 = chunk_dir / f"chunk_{i:02d}_{ch['label']}.mp4"
            logf = open(chunk_dir / f"chunk_{i:02d}_{ch['label']}.log", "w", encoding="utf-8")
            cmd = [sys.executable, "-B", script, "revchunk", "--out", str(mp4),
                   "--start-frame", str(ch["a"]), "--end-frame", str(ch["b"]),
                   "--base", ch["base"], "--block", str(ch["block"]),
                   "--crf", str(crf), "--preset", preset, "--threads", str(threads)]
            p = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env)
            running.append((i, ch, p, logf, mp4))
            print(f"[parallel-rev] chunk {i} {ch['label']}: frames {ch['a']}..{ch['b']} · pid {p.pid}", flush=True)
        time.sleep(3)
        for item in list(running):
            i, ch, p, logf, mp4 = item
            rc = p.poll()
            if rc is not None:
                logf.close()
                running.remove(item)
                procs.append(item)
                if rc != 0:
                    raise RuntimeError(f"rev chunk {ch['label']} failed rc={rc}")
        now = time.time()
        if now - last > 30 or (not running and not pending):
            print(f"[parallel-rev] {now - t0:.0f}s · {len(procs)}/{len(chunks)} done · {len(running)} running", flush=True)
            for i, ch, p, _, _ in running:
                try:
                    lines = (chunk_dir / f"chunk_{i:02d}_{ch['label']}.log").read_text(encoding="utf-8", errors="ignore").strip().splitlines()
                    tail = lines[-1] if lines else ""
                except Exception:
                    tail = ""
                print(f"   {ch['label']} run: {tail[:120]}", flush=True)
            last = now
    procs.sort(key=lambda x: x[0])
    listfile = chunk_dir / "concat.txt"
    with open(listfile, "w", encoding="utf-8") as f:
        for _, ch, _, _, mp4 in procs:
            f.write("file '" + str(mp4).replace("'", "'\\''") + "'\n")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat",
                    "-safe", "0", "-i", str(listfile), "-c", "copy", "-an",
                    "-movflags", "+faststart", str(out_path)], check=True)
    info = video_checks(out_path, n_frames)
    info.update({"render_seconds": round(time.time() - t0, 2), "timeline_seconds": round(timeline.total, 3),
                 "latest": latest, "chunks": [{k: c[k] for k in ("label", "a", "b")} for c in chunks]})
    (OUT_DIR / "revision_render_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2))
    print(json.dumps(info, ensure_ascii=False, indent=2), flush=True)
    return info


def cmd_revchunk(args):
    render_revision_chunk(Path(args.out), args.start_frame, args.end_frame,
                          args.base, args.block, crf=args.crf, preset=args.preset,
                          threads=args.threads)


def cmd_checks(args):
    out = {}
    for label, p in (("full", ROOT / f"moon_{LATEST}_full_strokes_1080p.mp4"),
                     ("revisions", ROOT / f"moon_R58_to_{LATEST}_revisions_1080p.mp4")):
        if p.exists():
            out[label] = video_checks(p)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview")
    p.add_argument("--mode", choices=["full", "revisions"], default="full")
    p.add_argument("--times", required=True, help="comma-separated output seconds")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_preview)
    p = sub.add_parser("render")
    p.add_argument("--mode", choices=["full", "revisions"], default="full")
    p.add_argument("--out", required=True)
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float, default=None)
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--preset", default="medium")
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--workers", type=int, default=1)
    p.set_defaults(func=cmd_render)
    p = sub.add_parser("checks")
    p.set_defaults(func=cmd_checks)
    p = sub.add_parser("revchunk")
    p.add_argument("--out", required=True)
    p.add_argument("--start-frame", type=int, required=True)
    p.add_argument("--end-frame", type=int, required=True)
    p.add_argument("--base", default="R58")
    p.add_argument("--block", type=int, default=0)
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--preset", default="veryfast")
    p.add_argument("--threads", type=int, default=2)
    p.set_defaults(func=cmd_revchunk)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
