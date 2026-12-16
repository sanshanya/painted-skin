#!/usr/bin/env python3
"""H1 — human-followable hand / wrist / forearm study (M1.2).

H-group rules: every mark is a hand-authored, continuous or segmented brush
stroke on a generic preset (pencil / taper / flat / airbrush / eraser).
No fill_polygon(), no blob(), no scanline / region auto-fill, no reference
image read at generation or replay time.  Geometry control points are authored
by hand in the 647x1410 study viewport; structure is checked on the RENDERED
canvas (warm-skin mask), never on the authored geometry.

One continuous event stream (chapters):
  bg -> 01 observe/sketch -> 02 proportion check & eraser -> 03 base block-in
  -> 04 erase overshoot / clean silhouette -> 05 value / cast shadows
  -> 06 details / nails / cord -> 07 highlights / finish

Usage:
  python3 scripts/paint_h1.py                 # build runs/H1 and checkpoints
  python3 scripts/paint_h1.py --stage base    # only bg+sketch+base (probe)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PIL import Image  # noqa: E402

import paint_b1 as b1  # noqa: E402
from src.engine import read_events_jsonl, replay_events  # noqa: E402
from src.paintlib import Painter  # noqa: E402

W, H = 647, 1410
ORIGIN = (1080.0, 120.0)
SEED = 20261216
BG = "#0e172d"
BG2 = "#111b36"

# palette (warm pale skin family; warm-mask compatible)
SKIN = "#f7e1e2"
WARM = "#f9e7e6"
PINK = "#f6dde0"
DEEP = "#edcfd6"
SHADE = "#c99aaf"
SHADE_DEEP = "#b889a6"
SHADE_COOL = "#b992ae"
LIGHT = "#fff6f0"
SPEC = "#fffbf8"
NAIL = "#9fb0dc"
NAIL_LIGHT = "#c3d5f2"
NAIL_EDGE = "#6f86b6"
LINE = "#b58da9"
LINE_DARK = "#9f7b98"
SKETCH = "#8fb6ee"
SKETCH2 = "#6f97d6"

F = b1.FINGERS
THUMB = b1.THUMB_CENTER
THUMB_W = b1.THUMB_WIDTHS
ZH = {"thumb": "拇指", "index": "食指", "middle": "中指", "ring": "无名指", "little": "小指"}
# phalanx segment ranges along each digit centreline (base -> tip)
SEG = {"index": [0, 3, 6, 10], "middle": [0, 3, 6, 10], "ring": [0, 3, 6, 10], "little": [0, 3, 5, 8]}


# ---------------------------------------------------------------------------
# stroke helpers
# ---------------------------------------------------------------------------
def _cumlen(pts: Sequence[Sequence[float]]) -> List[float]:
    c = [0.0]
    for a, b in zip(pts, pts[1:]):
        c.append(c[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    return c


def _norm(v: Tuple[float, float]) -> Tuple[float, float]:
    l = math.hypot(v[0], v[1]) or 1.0
    return (v[0] / l, v[1] / l)


def _ext(a, b, d):
    """point beyond b in direction a->b by d."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    l = math.hypot(dx, dy) or 1.0
    return (b[0] + dx / l * d, b[1] + dy / l * d)


def _offset(center: Sequence[Sequence[float]], frac: float) -> List[Tuple[float, float]]:
    """Polyline offset to the left-normal side by frac * local half-width."""
    out = []
    n = len(center)
    for i, (x, y) in enumerate(center):
        p = center[max(0, i - 1)]
        q = center[min(n - 1, i + 1)]
        tx, ty = q[0] - p[0], q[1] - p[1]
        l = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / l, tx / l
        hw = F_DUMMY.get(i, 0) if False else 0.0
        out.append((x, y))
    return out


def sweep(
    p: Painter,
    layer: str,
    preset: str,
    color: str,
    diameter: float,
    pts: Sequence[Sequence[float]],
    *,
    intent: str,
    group: str,
    tags: Sequence[str],
    opacity: float = 1.0,
    flow: float = 1.0,
    speed_px_s: Optional[float] = None,
    total_ms: Optional[float] = None,
    post_gap_ms: float = 140.0,
    sample_step_px: Optional[float] = None,
    flat_angle: Optional[float] = None,
    stage: Optional[str] = None,
) -> dict:
    """Author one continuous stroke with explicit pressure & timing.

    pts: [(x, y, pressure), ...] (>=2).  Timing follows arc length; total_ms
    sets a human-plausible duration (clamped >= 200ms for body strokes).
    For `flat` preset the elliptical dab is kept perpendicular to the path.
    """
    assert len(pts) >= 2
    cum = _cumlen(pts)
    total_len = max(cum[-1], 1e-6)
    if total_ms is None:
        sp = float(speed_px_s or (220.0 if preset in ("taper", "flat") else 170.0))
        total_ms = max(220.0, total_len / sp * 1000.0)
    controls = []
    for i, (x, y, pr) in enumerate(pts):
        frac = cum[i] / total_len
        controls.append([x, y, float(pr), round(total_ms * frac, 1)])
    kw: Dict[str, Any] = {}
    if preset == "flat":
        if flat_angle is None:
            dx, dy = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
            ang = math.degrees(math.atan2(dy, dx)) + 90.0
        else:
            ang = flat_angle
        kw["angle_deg"] = ang % 180.0
    if sample_step_px is None:
        sample_step_px = max(2.2, min(12.0, diameter * 0.12))
    ev = p.stroke(
        layer, preset, color, diameter, controls, local=True, opacity=opacity, flow=flow,
        intent=intent, group=group, stage=stage, post_gap_ms=post_gap_ms,
        sample_step_px=sample_step_px, tags=list(tags), **kw,
    )
    return ev


def resample_pressures(n: int, profile: Sequence[float]) -> List[float]:
    if n <= 0:
        return []
    if n == 1:
        return [float(profile[0])]
    out = []
    for i in range(n):
        u = i * (len(profile) - 1) / (n - 1)
        lo = int(math.floor(u))
        hi = min(lo + 1, len(profile) - 1)
        w = u - lo
        out.append(float(profile[lo] * (1 - w) + profile[hi] * w))
    return out


# ---------------------------------------------------------------------------
# geometry (hand-authored local control points)
# ---------------------------------------------------------------------------
# palm / wrist / forearm base sweeps: (pts, pressures, diameter, color, intent)
PALM_KNUCKLE = [(350, 628, 0.84), (388, 616, 0.93), (432, 610, 0.96), (478, 604, 0.94), (516, 610, 0.86)]
PALM_CENTER = [(432, 644, 0.84), (428, 674, 0.94), (423, 706, 0.97), (426, 738, 0.94), (430, 758, 0.80),
               (434, 772, 0.56)]
WRIST = [(447, 772, 0.74), (450, 798, 0.86), (452, 830, 0.92), (455, 864, 0.91), (458, 896, 0.85)]
PALM_THENAR = [(332, 636, 0.82), (323, 684, 0.92), (331, 724, 0.95), (348, 752, 0.88), (368, 768, 0.72),
               (390, 782, 0.48)]
PALM_ULNAR = [(518, 532, 0.82), (530, 560, 0.90), (527, 604, 0.94), (516, 654, 0.96), (505, 712, 0.94),
              (494, 764, 0.86), (486, 800, 0.72)]
FOREARM_CENTER = [(455, 866, 0.80), (462, 900, 0.88), (474, 960, 0.93), (488, 1020, 0.96), (506, 1100, 0.98),
                  (525, 1180, 0.98), (546, 1260, 0.96), (568, 1340, 0.94), (586, 1410, 0.90)]
FOREARM_LEFT = [(444, 1140, 0.82), (452, 1190, 0.90), (464, 1246, 0.94), (480, 1304, 0.94), (497, 1362, 0.92),
                (512, 1410, 0.88)]
FOREARM_RIGHT = [(532, 1016, 0.74), (552, 1068, 0.86), (574, 1130, 0.94), (596, 1192, 0.95), (620, 1248, 0.93),
                 (640, 1300, 0.90), (646, 1354, 0.88), (646, 1408, 0.84)]


def _hand_base_ribbons() -> List[Dict[str, Any]]:
    """List of base silhouette sweeps (thumb, palm, forearm, then fingers little->index)."""
    out: List[Dict[str, Any]] = []
    # thumb: 2 phalanx sweeps, base -> tip, warm deep
    for si, (a, b) in enumerate([(0, 4), (4, 8)]):
        c = THUMB[a:b + 1]
        w = THUMB_W[a:b + 1]
        pts = []
        for i, (x, y) in enumerate(c):
            t = i / max(1, len(c) - 1)
            pts.append((x, y, 0.88 + 0.10 * math.sin(math.pi * t)))
        # extend overlap at the joint
        if a > 0:
            pts[0] = (_ext(THUMB[a + 1], THUMB[a], 5)[0], _ext(THUMB[a + 1], THUMB[a], 5)[1], 0.84)
        if b < len(THUMB) - 1:
            q = _ext(THUMB[b - 1], THUMB[b], 5)
            pts[-1] = (q[0], q[1], 0.86)
        out.append(dict(layer="skin_base", preset="taper", color=SKIN,
                        diameter=sum(w) / len(w) / 1.22, pts=pts,
                        intent=f"拇指{'近节（掌骨→指间关节）' if si == 0 else '远节（指间关节→指尖）'}：起笔轻、中段加压，关节处与相邻节叠压 5px",
                        tags=["h1:hand_base", "h1:thumb", f"h1:thumb_seg{si+1}"], speed=185.0, post_gap=170.0))
    # palm: knuckle row, thenar edge, ulnar edge, central mass
    out += [
        dict(layer="skin_base", preset="taper", color=SKIN, diameter=76.0, pts=PALM_KNUCKLE,
             intent="掌背横带：从桡侧指根扫向尺侧指根，一笔建立掌指关节连线（起笔轻—中段加压—尺侧收）",
             tags=["h1:hand_base", "h1:palm", "h1:palm_knuckle"], speed=230.0, post_gap=170.0),
        dict(layer="skin_base", preset="taper", color=WARM, diameter=44.0, pts=PALM_THENAR,
             intent="大鱼际—掌左缘连续长笔：从拇指根外侧顺势包到腕骨，到腕口前收细，建立掌的厚度",
             tags=["h1:hand_base", "h1:palm", "h1:thenar"], speed=195.0, post_gap=150.0),
        dict(layer="skin_base", preset="taper", color=SKIN, diameter=32.0, pts=PALM_ULNAR,
             intent="掌右缘（尺侧）连续长笔：从指根外侧沿掌缘收到腕口，轮廓一笔到底",
             tags=["h1:hand_base", "h1:palm", "h1:ulnar_edge"], speed=205.0, post_gap=160.0),
        dict(layer="skin_base", preset="taper", color=SKIN, diameter=146.0, pts=PALM_CENTER,
             intent="掌背主体：沿掌骨方向从指根铺到腕根，压力由轻到重再收，腕口前收细避免横向接缝",
             tags=["h1:hand_base", "h1:palm", "h1:palm_mass"], speed=225.0, post_gap=190.0),
        dict(layer="skin_base", preset="taper", color=SKIN, diameter=106.0, pts=WRIST,
             intent="腕部窄带：掌根到腕口收窄到约 130px，再与下方前臂轴叠压；腕部体积靠轮廓与转折，不靠横带",
             tags=["h1:hand_base", "h1:wrist", "h1:wrist_band"], speed=215.0, post_gap=170.0),
        dict(layer="skin_base", preset="taper", color=SKIN, diameter=116.0, pts=FOREARM_CENTER,
             intent="前臂长轴：从腕口顺前臂骨轴扫向画框下缘，腕窄前臂宽，压力中段最重、两端收",
             tags=["h1:hand_base", "h1:forearm", "h1:forearm_axis"], speed=300.0, post_gap=200.0),
        dict(layer="skin_base", preset="taper", color=SKIN, diameter=48.0, pts=FOREARM_LEFT,
             intent="前臂左缘长笔：从腕下方向左下外扩，补足前臂下段宽度；与主轴叠压，不留拼缝",
             tags=["h1:hand_base", "h1:forearm", "h1:forearm_left_edge"], speed=250.0, post_gap=170.0),
        dict(layer="skin_base", preset="taper", color=SKIN, diameter=50.0, pts=FOREARM_RIGHT,
             intent="前臂右缘长笔：从腕右侧顺外扩轮廓扫到画框下缘，建立前臂中下段的体积宽度",
             tags=["h1:hand_base", "h1:forearm", "h1:forearm_right_edge"], speed=265.0, post_gap=180.0),
    ]
    # little -> ring -> middle -> index, each 3 phalanx sweeps, overlapping across joints
    for name in ("little", "ring", "middle", "index"):
        c, w = F[name]["center"], F[name]["widths"]
        js = SEG[name]
        for si, (a, b) in enumerate(zip(js[:-1], js[1:])):
            pts: List[Tuple[float, float, float]] = []
            rng = list(range(a, b + 1))
            for k, i in enumerate(rng):
                t = k / max(1, len(rng) - 1)
                # pressure: light start, swell mid-phalanx, settle at joint; root heavier
                base = 0.90 - 0.04 * si
                pr = base + 0.13 * math.sin(math.pi * t)
                pts.append((float(c[i][0]), float(c[i][1]), pr))
            if a > 0:
                q = _ext(c[a + 1], c[a], 5.0)
                pts[0] = (q[0], q[1], 0.86)
            if b < len(c) - 1:
                q = _ext(c[b - 1], c[b], 5.0)
                pts[-1] = (q[0], q[1], 0.84)
            dia = sum(w[a:b + 1]) / len(w[a:b + 1]) / 1.32
            out.append(dict(layer="skin_base", preset="taper",
                            color=SKIN, diameter=dia, pts=pts,
                            intent=f"{ZH[name]}{('近节','中节','远节')[si]}：指尖/关节两端收、中段加压，沿指骨轴分段铺设并在关节处叠压 5px",
                            tags=["h1:hand_base", f"h1:{name}", f"h1:{name}_seg{si+1}"],
                            speed=175.0 + 25.0 * si, post_gap=135.0))
    return out


def build(stage: str = "final", out_dir: Optional[Path] = None) -> Tuple[Painter, Dict[str, Any]]:
    out_dir = out_dir or (ROOT / "runs" / "H1")
    p = Painter(version="H1", parent_version="blank", width=W, height=H, origin=ORIGIN, seed=SEED)
    p.layer_create("bg", "暗蓝背景", opacity=1.0)
    p.begin_chapter("00 背景：暗场铺色", stage="0 环境", group="bg")
    # broad flat passes, bottom -> top; each a continuous wrist/arm sweep
    for i, (yy, col) in enumerate([(40, BG2), (185, BG), (330, BG2), (475, BG), (620, BG2), (765, BG), (910, BG2), (1055, BG), (1200, BG2), (1345, BG)]):
        pts = [(18, yy, 0.94), (120, yy - 5, 0.98), (320, yy + 4, 1.0), (520, yy - 2, 0.99), (634, yy + 3, 0.94)]
        sweep(p, "bg", "flat", col, 330.0, pts, intent=f"背景第 {i+1} 道：宽扁笔横向铺暗蓝底，笔间叠压约 40%，整幅无透底",
              group="bg", tags=["h1:background", "h1:flat_pass"], speed_px_s=560.0, total_ms=880.0,
              post_gap_ms=100.0, sample_step_px=24.0, flat_angle=90.0, opacity=1.0)
    p.end_chapter()

    # ---------------- 01 sketch / observation ----------------
    p.layer_create("sketch", "草稿·骨架与比例", opacity=0.58)
    p.begin_chapter("01 观察·起稿：关节定位与负形检查", stage="1 起稿", group="sketch")
    # finger centre axes (base -> tip) — pencil, slightly overshooting the tip
    for name in ("index", "middle", "ring", "little"):
        c = F[name]["center"]
        pts = [(float(x), float(y), 0.42 + 0.18 * math.sin(math.pi * i / (len(c) - 1))) for i, (x, y) in enumerate(c)]
        # overshoot the tip a touch like a construction line
        q = _ext(c[-2], c[-1], 10.0)
        pts.append((q[0], q[1], 0.28))
        sweep(p, "sketch", "pencil", SKETCH, 2.6, pts,
              intent=f"{ZH[name]}中轴：先定指根→PIP→DIP→指尖的折线方向，线条略过指尖以便检查长度",
              group="sketch", tags=["h1:sketch", "h1:axis", f"h1:{name}_axis"], speed_px_s=300.0,
              post_gap_ms=110.0, sample_step_px=5.0, opacity=0.80)
    # thumb axis
    pts = [(float(x), float(y), 0.45 + 0.15 * math.sin(math.pi * i / (len(THUMB) - 1))) for i, (x, y) in enumerate(THUMB)]
    sweep(p, "sketch", "pencil", SKETCH, 2.6, pts, intent="拇指中轴：从掌根后方斜立到指间关节，检查与食指根的遮挡",
          group="sketch", tags=["h1:sketch", "h1:axis", "h1:thumb_axis"], speed_px_s=280.0, post_gap_ms=110.0,
          sample_step_px=5.0, opacity=0.80)
    # joint ticks across each finger
    tick_idx = {"index": [2, 5, 8], "middle": [2, 5, 8], "ring": [2, 5, 8], "little": [2, 4, 6]}
    for name in ("index", "middle", "ring", "little"):
        c, w = F[name]["center"], F[name]["widths"]
        for k, i in enumerate(tick_idx[name]):
            a = c[max(0, i - 1)]
            b = c[min(len(c) - 1, i + 1)]
            tx, ty = _norm((b[0] - a[0], b[1] - a[1]))
            nx, ny = -ty, tx
            hw = w[i] * 0.40
            x, y = c[i]
            pts = [(x - nx * hw, y - ny * hw, 0.34), (x, y, 0.58), (x + nx * hw, y + ny * hw, 0.36)]
            sweep(p, "sketch", "pencil", SKETCH2, 2.2, pts,
                  intent=f"{ZH[name]}关节定位刻线：横切中轴标出{'PIP' if k == 0 else ('DIP' if k == 1 else '指尖')}的宽度与转折",
                  group="sketch", tags=["h1:sketch", "h1:joint_tick", f"h1:{name}_tick{k+1}"], speed_px_s=190.0,
                  post_gap_ms=90.0, sample_step_px=3.0, opacity=0.78)
    # palm / wrist / forearm axes + contour guides
    guides = [
        ([(456, 890, 0.34), (438, 800, 0.55), (424, 710, 0.58), (432, 630, 0.44)], "掌骨轴：腕口→掌中心→指根，检查掌的朝向"),
        ([(346, 640, 0.32), (326, 700, 0.52), (344, 775, 0.55), (380, 842, 0.50), (410, 882, 0.36)], "大鱼际轮廓导引：从拇指根包到腕骨外侧"),
        ([(522, 548, 0.32), (534, 600, 0.50), (512, 700, 0.52), (500, 790, 0.48), (512, 860, 0.40)], "掌右缘导引：沿尺侧轮廓向下收进腕口"),
        ([(384, 886, 0.30), (396, 960, 0.48), (420, 1060, 0.52), (462, 1210, 0.52), (520, 1360, 0.46)], "前臂左缘导引：腕窄→前臂外扩，一条长弧线"),
        ([(522, 890, 0.30), (548, 960, 0.46), (588, 1080, 0.52), (632, 1220, 0.50), (644, 1360, 0.44)], "前臂右缘导引：从腕右缘顺前臂外扩到画框下缘"),
        ([(468, 930, 0.32), (500, 1010, 0.50), (548, 1130, 0.52), (600, 1280, 0.50), (622, 1390, 0.42)], "前臂骨轴：从腕中心斜向下，确定前臂的倾斜方向"),
    ]
    for pts, it in guides:
        sweep(p, "sketch", "pencil", SKETCH, 2.4, pts, intent="起稿导引：" + it, group="sketch",
              tags=["h1:sketch", "h1:guide"], speed_px_s=260.0, post_gap_ms=120.0, sample_step_px=6.0, opacity=0.76)
    # negative-space hatching: two small zig-zags inside finger gaps
    for gi, (gx, gy) in enumerate([(462, 400), (444, 492)]):
        pts = [(gx - 9, gy - 14, 0.34), (gx + 6, gy - 3, 0.52), (gx - 6, gy + 5, 0.42), (gx + 8, gy + 16, 0.36)]
        sweep(p, "sketch", "pencil", SKETCH2, 2.0, pts,
              intent=f"负形排线 {gi+1}：在指间空隙里轻排几笔，确认负形是窄三角形而不是白缝",
              group="sketch", tags=["h1:sketch", "h1:negative_space"], speed_px_s=170.0, post_gap_ms=100.0,
              sample_step_px=2.6, opacity=0.74)
    p.end_chapter()

    # ---------------- 02 proportion check & eraser ----------------
    p.begin_chapter("02 检查比例·修正草稿：擦掉过长的辅助线", stage="1 起稿", group="sketch_fix")
    # erase the over-long index tip guide and a too-low palm axis stub, then restate the tip
    p.stroke("sketch", "eraser", "#000000", 9.0,
             [[353, 286, 0.58, 0.0], [372, 300, 0.66, 130.0], [392, 320, 0.55, 260.0]], local=True,
             opacity=1.0, flow=1.0, intent="擦除食指指尖过长的辅助线：原线超出指尖约 10px，会让指尖显长",
             group="sketch_fix", stage="1 起稿", post_gap_ms=130.0, sample_step_px=3.0, tags=["h1:eraser", "h1:sketch_fix"])
    p.stroke("sketch", "eraser", "#000000", 8.0,
             [[404, 846, 0.50, 0.0], [424, 868, 0.62, 150.0], [442, 892, 0.48, 300.0]], local=True,
             opacity=1.0, flow=1.0, intent="擦除腕部一条多余的横向定位短线：避免形成腕带暗示",
             group="sketch_fix", stage="1 起稿", post_gap_ms=130.0, sample_step_px=3.0, tags=["h1:eraser", "h1:sketch_fix"])
    sweep(p, "sketch", "pencil", SKETCH, 2.2, [(326, 266, 0.38), (312, 258, 0.56), (299, 250, 0.34)],
          intent="补画食指指尖收束线：擦掉超长线后，按真实指尖位置重新定收笔点",
          group="sketch_fix", tags=["h1:sketch", "h1:sketch_fix", "h1:index_tip_fix"], speed_px_s=150.0,
          post_gap_ms=120.0, sample_step_px=2.6, opacity=0.78)
    p.layer_update("sketch", opacity=0.32)
    p.hold(420.0)
    p.end_chapter()

    # ---------------- 03 base block-in ----------------
    p.layer_create("skin_base", "大形·肤色底", opacity=1.0)
    p.begin_chapter("03 铺大形·指骨分段与腕臂连续剪影", stage="2 大形", group="hand_base")
    base_events = []
    for spec in _hand_base_ribbons():
        ev = sweep(p, spec["layer"], spec["preset"], spec["color"], spec["diameter"], spec["pts"],
                   intent=spec["intent"], group="hand_base", tags=spec["tags"], speed_px_s=spec["speed"],
                   post_gap_ms=spec["post_gap"], sample_step_px=max(3.5, spec["diameter"] * 0.085),
                   opacity=1.0, stage="2 大形")
        base_events.append(ev["id"])
    p.end_chapter()

    if stage == "base":
        p.dump(out_dir)
        return p, {"base_events": base_events}

    # ---------------- 04 erase overshoot / clean silhouette ----------------
    p.begin_chapter("04 修整剪影：擦掉越界与接缝，补回转折", stage="2 大形", group="silhouette_fix")
    # erase a small overshoot at the ulnar palm edge (right) and at the wrist left pinch
    p.stroke("skin_base", "eraser", "#000000", 20.0,
             [[538, 590, 0.46, 0.0], [544, 610, 0.64, 130.0], [540, 632, 0.52, 270.0]], local=True,
             opacity=1.0, flow=1.0, intent="修边：擦掉掌右缘在 y≈610 处多出的圆弧，让尺侧边缘从指根顺到腕口",
             group="silhouette_fix", stage="2 大形", post_gap_ms=150.0, sample_step_px=3.5, tags=["h1:eraser", "h1:silhouette_fix"])
    p.stroke("skin_base", "eraser", "#000000", 16.0,
             [[388, 870, 0.44, 0.0], [380, 888, 0.62, 140.0], [378, 904, 0.50, 280.0]], local=True,
             opacity=1.0, flow=1.0, intent="修边：擦掉腕左缘过宽的一小块，让腕口收窄到参考的 132px 节奏",
             group="silhouette_fix", stage="2 大形", post_gap_ms=150.0, sample_step_px=3.2, tags=["h1:eraser", "h1:silhouette_fix"])
    # repaint a corrective contour pass along the right palm edge (warm, medium)
    sweep(p, "skin_base", "taper", SKIN, 30.0,
          [(522, 588, 0.44), (530, 606, 0.66), (527, 632, 0.72), (518, 668, 0.64), (510, 700, 0.44)],
          intent="补笔：沿掌右缘重新压一道窄边，把擦掉的轮廓接回，边缘略硬于底色",
          group="silhouette_fix", tags=["h1:hand_base", "h1:silhouette_fix", "h1:palm_edge_retouch"],
          speed_px_s=150.0, post_gap_ms=160.0, sample_step_px=3.2, opacity=0.94)
    p.end_chapter()

    # ---------------- 05 value / form / cast shadows ----------------
    p.begin_chapter("05 明暗·体积与遮挡：先大面，再投影，最后窄高光", stage="3 明暗", group="hand_value")
    p.layer_create("skin_shade", "明暗·暗面与投影", opacity=1.0)
    p.layer_create("skin_light", "明暗·受光与高光", opacity=1.0)

    def shade(layer, preset, color, dia, pts, intent, tags, opacity=0.6, speed=190.0, gap=130.0, step=None):
        return sweep(p, layer, preset, color, dia, pts, intent=intent, group="hand_value", tags=["h1:hand_value"] + list(tags),
                     opacity=opacity, speed_px_s=speed, post_gap_ms=gap, sample_step_px=step or max(3.2, dia * 0.10),
                     stage="3 明暗")

    # ---- T2: wrist as continuous turn, NOT a horizontal band ----
    # thenar/left palm broad shadow: follows the thumb-root -> wrist bone, one long curved sweep
    shade("skin_shade", "taper", SHADE, 38.0,
          [(330, 674, 0.40), (326, 700, 0.64), (342, 736, 0.78), (364, 774, 0.76), (386, 814, 0.66),
           (400, 850, 0.50), (404, 882, 0.34)],
          "大鱼际暗面（T2）：从拇指根沿掌左缘一路包到腕骨，压力中段最重；用一条连续弧面交代掌的厚度",
          ["h1:shadow", "h1:palmshade_thenar"], opacity=0.62, speed=175.0, gap=150.0)
    # lower palm / heel of hand turning into the wrist: diagonal sweep (not horizontal)
    shade("skin_shade", "taper", SHADE_COOL, 56.0,
          [(378, 742, 0.34), (404, 756, 0.62), (430, 780, 0.74), (450, 812, 0.70), (462, 846, 0.52),
           (470, 880, 0.30)],
          "掌根→腕的冷紫灰转折（T2）：斜向扫过腕骨上方，压低掌根、托出腕骨；刻意不画横向腕带",
          ["h1:shadow", "h1:wrist_turn", "h1:T2_wrist_turn"], opacity=0.52, speed=165.0, gap=150.0)
    # ulnar wrist light: one narrow ridge on the little-finger side, following the forearm axis
    shade("skin_light", "taper", LIGHT, 15.0,
          [(500, 878, 0.26), (514, 890, 0.58), (522, 910, 0.68), (518, 932, 0.58), (506, 950, 0.36)],
          "尺骨茎突受光（T2）：腕右缘的短窄亮脊，顺前臂轴向下；不是一圈腕带，只是骨点受光",
          ["h1:light", "h1:wrist_light", "h1:T2_wrist_light"], opacity=0.74, speed=150.0, gap=140.0)

    # ---- T3: finger cast shadows on the palm (hard-ish flat edge, directional) ----
    # index/middle web cast shadow: from the web down-left across the back of the hand
    shade("skin_shade", "flat", SHADE_DEEP, 46.0,
          [(502, 470, 0.42), (474, 482, 0.74), (438, 500, 0.92), (404, 526, 0.90), (380, 552, 0.74),
           (364, 576, 0.48), (354, 598, 0.30)],
          "食指/中指指根投影（T3）：从指缝沿斜下方向扫到掌背，用 flat 硬边扁笔；靠指根处压实，远端收虚",
          ["h1:shadow", "h1:cast_web", "h1:T3_cast_shadow"], opacity=0.70, speed=175.0, gap=150.0)
    # ring-finger cast shadow: a longer narrower band, slightly fanning
    shade("skin_shade", "flat", SHADE_DEEP, 40.0,
          [(514, 542, 0.42), (484, 556, 0.76), (450, 576, 0.90), (414, 600, 0.88), (386, 622, 0.70),
           (368, 644, 0.48), (358, 664, 0.30)],
          "无名指投影（T3）：上缘贴指根、下缘压到掌心；与食指影错开角度，形成两片有方向的投影",
          ["h1:shadow", "h1:cast_ring", "h1:T3_cast_shadow"], opacity=0.66, speed=180.0, gap=150.0)
    # little-finger cast shadow: short, darker, tucked under the little finger
    shade("skin_shade", "flat", SHADE_DEEP, 34.0,
          [(512, 594, 0.40), (484, 608, 0.74), (452, 626, 0.88), (422, 646, 0.84), (398, 664, 0.66),
           (384, 682, 0.42)],
          "小指投影（T3）：短而深的一片，贴住小指根下方；压力比前两片更重，暗示小指在前的层次",
          ["h1:shadow", "h1:cast_little", "h1:T3_cast_shadow"], opacity=0.66, speed=170.0, gap=150.0)
    # soft unifying shadow field across the back of the hand (airbrush, no hard outline)
    shade("skin_shade", "airbrush", SHADE, 128.0,
          [(482, 556, 0.52), (448, 592, 0.68), (416, 636, 0.74), (392, 684, 0.64), (380, 724, 0.40)],
          "掌背整体暗场（T3 打底）：先用软笔把三片投影连成一片有方向的暗场，再用硬边扁笔压出各指投影边缘",
          ["h1:shadow", "h1:palm_shadow_field"], opacity=0.38, speed=170.0, gap=160.0, step=14.0)
    # thenar / thumb root shadow (the thumb column casts onto the palm)
    shade("skin_shade", "taper", SHADE_DEEP, 38.0,
          [(342, 620, 0.34), (330, 648, 0.58), (332, 684, 0.76), (346, 720, 0.70), (360, 752, 0.48)],
          "拇指柱投影：拇指在掌根后方，投下一条斜向暗带；压住掌左缘，让拇指柱退到掌后",
          ["h1:shadow", "h1:thumb_cast"], opacity=0.56, speed=170.0, gap=140.0)

    # ---- forearm planes: long, axis-following sweeps ----
    shade("skin_shade", "taper", "#c49ab2", 50.0,
          [(394, 900, 0.34), (402, 952, 0.62), (414, 1018, 0.78), (432, 1100, 0.84), (456, 1200, 0.82),
           (484, 1300, 0.74), (512, 1382, 0.54), (528, 1410, 0.42)],
          "前臂左侧大转折面：从腕骨沿前臂轴一路向左下外扩，一条长笔；中段最重，两端收",
          ["h1:shadow", "h1:forearm_left"], opacity=0.56, speed=245.0, gap=170.0)
    shade("skin_shade", "taper", "#cba4ba", 24.0,
          [(524, 892, 0.30), (542, 934, 0.54), (562, 984, 0.68), (588, 1050, 0.70), (614, 1124, 0.64),
           (636, 1198, 0.52), (646, 1260, 0.36)],
          "前臂右缘反暗面：窄长一条，贴住右缘内侧；保留最外缘的冷粉反光",
          ["h1:shadow", "h1:forearm_right"], opacity=0.32, speed=230.0, gap=160.0)

    # ---- finger cylinder shadows: one long sweep per finger along the backlit side ----
    for name in ("index", "middle", "ring", "little"):
        c, w = F[name]["center"], F[name]["widths"]
        # offset toward right side (backlit) by 0.58 half width; width 0.52 * local width
        pts = []
        n = len(c)
        for i, (x, y) in enumerate(c):
            p0, p1 = c[max(0, i - 1)], c[min(n - 1, i + 1)]
            tx, ty = _norm((p1[0] - p0[0], p1[1] - p0[1]))
            nx, ny = -ty, tx  # left normal
            hw = w[i] * 0.5
            # right side = -normal; place center at -0.48*hw
            px, py = x - nx * hw * 0.46, y - ny * hw * 0.46
            pr = (0.34 + 0.20 * math.sin(math.pi * i / (n - 1))) if i < n - 1 else 0.16
            pts.append((px, py, pr))
        shade("skin_shade", "taper", "#d0a5b8", 15.0, pts,
              f"{ZH[name]}下缘/背光侧：沿指骨方向一条窄暗带，交代圆柱转折；不在指节处横切",
              [f"h1:shadow", f"h1:{name}_shade"], opacity=0.46, speed=185.0, gap=120.0, step=4.0)
        # knuckle pads: 2 short elliptical dabs (PIP / DIP), pressure swell
        for ki, i in enumerate(tick_idx[name][:2]):
            x, y = c[i]
            a = c[max(0, i - 1)]
            b = c[min(n - 1, i + 1)]
            tx, ty = _norm((b[0] - a[0], b[1] - a[1]))
            nx, ny = -ty, tx
            hw = w[i] * 0.30
            pts2 = [(x - nx * hw, y - ny * hw, 0.32), (x, y, 0.62), (x + nx * hw, y + ny * hw, 0.34)]
            shade("skin_shade", "taper", "#cfa3b7", 10.0, pts2,
                  f"{ZH[name]}指节转折浅暗面 {ki+1}：在关节背光侧轻压一小块，暗示骨节鼓起",
                  [f"h1:shadow", f"h1:{name}_knuckle{ki+1}"], opacity=0.40, speed=140.0, gap=100.0, step=3.0)

    # ---- thumb cylinder shadow ----
    shade("skin_shade", "taper", SHADE_DEEP, 21.0,
          [(360, 638, 0.32), (350, 602, 0.56), (338, 558, 0.68), (332, 512, 0.64), (332, 470, 0.56), (330, 440, 0.34)],
          "拇指柱背光侧：从掌根斜上到指间关节，一条长暗带；让拇指是圆柱而不是竖板",
          ["h1:shadow", "h1:thumb_shade"], opacity=0.64, speed=180.0, gap=150.0)
    p.end_chapter()

    # ---------------- 06 details ----------------
    p.begin_chapter("06 细节·指甲、指节纹与腕绳", stage="4 细节", group="hand_details")
    p.layer_create("skin_details", "细节·指甲/纹/绳", opacity=1.0)

    def detail(preset, color, dia, pts, intent, tags, opacity=0.9, speed=150.0, gap=100.0, step=2.6):
        return sweep(p, "skin_details", preset, color, dia, pts, intent=intent, group="hand_details",
                     tags=["h1:hand_details"] + list(tags), opacity=opacity, speed_px_s=speed,
                     post_gap_ms=gap, sample_step_px=step, stage="4 细节")

    # nails: small tapered blue strokes along distal phalanx (tip side), 4 fingers + thumb
    nail_specs = {
        "index": (0.76, 0.94, 9.6),
        "middle": (0.76, 0.94, 9.2),
        "ring": (0.75, 0.94, 8.8),
        "little": (0.72, 0.94, 7.6),
    }
    for name, (u0, u1, dia) in nail_specs.items():
        c = F[name]["center"]
        n = len(c)
        i0 = int(round((n - 1) * u0))
        i1 = n - 1
        i0 = max(0, min(i0, i1 - 1))
        # nail plate: start slightly before the tip, end at the tip, blue-lavender
        pts = []
        for i in range(i0, i1 + 1):
            t = (i - i0) / max(1, i1 - i0)
            pts.append((float(c[i][0]), float(c[i][1]), 0.46 + 0.34 * math.sin(math.pi * (0.18 + 0.64 * t))))
        detail("taper", NAIL, dia, pts,
               f"{ZH[name]}指甲：沿远节指骨轴拉长的椭圆甲板，起笔轻、甲床中段实、指尖收；方向随指骨转",
               [f"h1:nail", f"h1:{name}_nail"], opacity=0.76, speed=115.0, gap=95.0, step=2.4)
        # nail edge (darker cool line at the cuticle side)
        ex, ey = c[i0]
        a = c[max(0, i0 - 1)]
        b = c[min(n - 1, i0 + 1)]
        tx, ty = _norm((b[0] - a[0], b[1] - a[1]))
        nx, ny = -ty, tx
        hw = F[name]["widths"][i0] * 0.24
        detail("pencil", NAIL_EDGE, 2.0,
               [(ex - nx * hw, ey - ny * hw, 0.34), (ex + tx * 1.6, ey + ty * 1.6, 0.52), (ex + nx * hw, ey + ny * hw, 0.30)],
               f"{ZH[name]}甲缘：甲根处一条细弧，压住甲板、不画成粗黑边",
               [f"h1:nail_edge", f"h1:{name}_nail_edge"], opacity=0.62, speed=110.0, gap=75.0, step=2.0)
        # nail highlight: a short clean glint
        j = i0 + max(1, (i1 - i0) // 2)
        hx, hy = c[j]
        detail("taper", NAIL_LIGHT, 2.8, [(hx - 3.5, hy + 2.5, 0.30), (hx + 2.5, hy - 2.0, 0.68), (hx + 7.0, hy - 5.0, 0.28)],
               f"{ZH[name]}甲面高光：短促一点，顺甲板方向，不铺满",
               [f"h1:nail_glint", f"h1:{name}_nail_glint"], opacity=0.86, speed=95.0, gap=70.0, step=1.8)

    # knuckle crease arcs (pencil, short, slightly curved) at PIP of 4 fingers
    for name in ("index", "middle", "ring", "little"):
        c, w = F[name]["center"], F[name]["widths"]
        i = tick_idx[name][0]
        x, y = c[i]
        a, b = c[max(0, i - 1)], c[min(len(c) - 1, i + 1)]
        tx, ty = _norm((b[0] - a[0], b[1] - a[1]))
        nx, ny = -ty, tx
        hw = w[i] * 0.26
        pts = [(x - nx * hw, y - ny * hw + 1.5, 0.28), (x - nx * hw * 0.2, y - ny * hw * 0.2 - 2.0, 0.52),
               (x + nx * hw * 0.6, y + ny * hw * 0.6 + 1.0, 0.40), (x + nx * hw, y + ny * hw + 2.2, 0.24)]
        detail("pencil", LINE_DARK, 2.2, pts,
               f"{ZH[name]}PIP 指节纹：短弧，顺着关节鼓起的方向；只画一条，不横切整个手指",
               [f"h1:crease", f"h1:{name}_pip"], opacity=0.62, speed=120.0, gap=80.0, step=2.0)
        # DIP smaller crease
        i2 = tick_idx[name][1]
        x2, y2 = c[i2]
        hw2 = w[i2] * 0.20
        pts2 = [(x2 - nx * hw2, y2 - ny * hw2 + 1.0, 0.28), (x2, y2 - 1.2, 0.48), (x2 + nx * hw2, y2 + ny * hw2 + 1.4, 0.26)]
        detail("pencil", LINE, 1.9, pts2,
               f"{ZH[name]}DIP 细纹：更短更浅，只提示远节转折",
               [f"h1:crease", f"h1:{name}_dip"], opacity=0.54, speed=110.0, gap=70.0, step=1.8)

    # wrist cord: two thin crossing curves around the wrist (visible in reference)
    cord1 = [(398, 894, 0.30), (432, 902, 0.48), (468, 910, 0.52), (502, 914, 0.46), (528, 908, 0.32)]
    cord2 = [(392, 908, 0.30), (426, 916, 0.50), (460, 922, 0.52), (492, 922, 0.44), (520, 916, 0.30)]
    for ci, pts in enumerate([cord1, cord2]):
        detail("pencil", "#d8dff2", 2.4, pts,
               f"腕绳 {'上' if ci == 0 else '下'}股：细而偏冷的曲线横过腕部，压住腕骨转折；不是腕带，是细绳遮挡",
               ["h1:cord", f"h1:cord{ci+1}"], opacity=0.62, speed=150.0, gap=95.0, step=2.2)
    # small cord knot / crossing point
    detail("pencil", "#eef2ff", 2.8,
           [(458, 906, 0.32), (464, 916, 0.62), (470, 924, 0.34)],
           "腕绳交叉点：两股交汇处略微加压，点出遮挡与厚度",
           ["h1:cord", "h1:cord_knot"], opacity=0.72, speed=100.0, gap=80.0, step=1.8)
    # palm crease (short curved line under ring/little)
    detail("pencil", LINE, 2.2,
           [(470, 676, 0.26), (486, 690, 0.44), (498, 710, 0.42), (504, 732, 0.28)],
           "掌纹：在掌右缘内侧一条短弧，顺掌骨方向弯；只作提示，不抢投影",
           ["h1:palm_crease"], opacity=0.48, speed=120.0, gap=90.0, step=2.0)
    # forearm subtle highlight ridge & cold rim (details layer, long light strokes)
    detail("taper", SPEC, 11.0,
           [(504, 972, 0.24), (522, 1016, 0.56), (546, 1090, 0.68), (572, 1170, 0.64), (596, 1250, 0.48),
            (612, 1320, 0.28)],
           "前臂高光脊：一条窄长亮带，顺圆柱轴从腕下扫到前臂中段；中段最亮，两端收尖",
           ["h1:highlight", "h1:forearm_ridge"], opacity=0.66, speed=230.0, gap=140.0, step=4.0)
    detail("taper", "#f8ecff", 12.0,
           [(602, 1112, 0.26), (620, 1150, 0.52), (636, 1196, 0.60), (646, 1244, 0.48), (646, 1290, 0.28)],
           "前臂右缘冷粉反光：贴外轮廓的窄亮边，把前臂从暗场里切出来",
           ["h1:highlight", "h1:forearm_cold_rim"], opacity=0.52, speed=210.0, gap=130.0, step=3.6)
    # palm / wrist lights: broad soft light + small wrist bone light
    detail("taper", LIGHT, 34.0,
           [(432, 690, 0.22), (452, 682, 0.50), (478, 688, 0.58), (494, 712, 0.50), (488, 742, 0.34),
            (464, 762, 0.22)],
           "掌背中央受光面：一块柔光顺掌骨转，起笔轻—中段最亮—收笔淡出",
           ["h1:highlight", "h1:palm_light"], opacity=0.50, speed=190.0, gap=140.0, step=4.0)
    detail("taper", LIGHT, 19.0,
           [(440, 866, 0.24), (458, 866, 0.52), (478, 874, 0.60), (494, 886, 0.50), (498, 900, 0.30)],
           "腕骨小提亮：腕右缘骨点上的短亮面，让腕部有骨性转折",
           ["h1:highlight", "h1:wrist_bone_light"], opacity=0.56, speed=150.0, gap=120.0, step=3.0)
    # finger light strips: one narrow highlight per finger along the light-facing edge
    for name in ("index", "middle", "ring", "little"):
        c, w = F[name]["center"], F[name]["widths"]
        n = len(c)
        pts = []
        for i, (x, y) in enumerate(c[:-1]):
            p0, p1 = c[max(0, i - 1)], c[min(n - 1, i + 1)]
            tx, ty = _norm((p1[0] - p0[0], p1[1] - p0[1]))
            nx, ny = -ty, tx
            hw = w[i] * 0.5
            px, py = x + nx * hw * 0.46, y + ny * hw * 0.46
            pr = 0.24 + 0.38 * math.sin(math.pi * (i + 0.6) / (n - 0.4))
            pts.append((px, py, pr))
        detail("taper", SPEC if name in ("index", "middle") else LIGHT, 8.0, pts,
               f"{ZH[name]}上缘受光：窄亮带，只贴受光侧；顺指骨走，不画成第二道轮廓",
               [f"h1:highlight", f"h1:{name}_light"], opacity=0.68, speed=180.0, gap=110.0, step=3.2)
    p.end_chapter()

    # ---------------- 07 finish / hide sketch ----------------
    p.begin_chapter("07 收束：隐藏草稿，检查成图", stage="5 收束", group="finish")
    p.layer_update("sketch", visible=False)
    p.hold(600.0)
    p.end_chapter()
    p.end_chapter()

    meta_extra = {
        "m1_2": True, "h_group": "H", "auto_region_fill": False,
        "scope": "hand + wrist + forearm study; cuff/butterfly excluded from H1",
        "notes": "H1 continuous event stream: bg -> sketch -> opacity/eraser -> base -> erase/retouch -> value/cast shadows -> details -> hide sketch",
    }
    p.dump(out_dir, notes="H1 human-followable hand/wrist/forearm study", extra_meta=meta_extra)
    return p, {"base_events": base_events, "meta": meta_extra}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="final", choices=["base", "final"])
    ap.add_argument("--out", default=str(ROOT / "runs" / "H1"))
    args = ap.parse_args()
    out = Path(args.out)
    p, info = build(stage=args.stage, out_dir=out)
    ev = read_events_jsonl(out / "events.jsonl")
    rgba = replay_events(W, H, ORIGIN, ev)
    Image.fromarray(rgba, mode="RGBA").save(out / "final.png")
    print("wrote", out / "events.jsonl", "events", len(ev), "strokes", p.stroke_count,
          "duration_s", round(p.cursor_ms / 1000, 2), "sha", hashlib.sha256((out / "final.png").read_bytes()).hexdigest()[:16])


if __name__ == "__main__":
    main()
