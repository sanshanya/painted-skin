#!/usr/bin/env python3
"""C-class painting-method reconstruction experiment (M1.1).

Four subject regions, each painted with substantively different methods, using
ordinary libmypaint stroke events only (Painter / fill_polygon / ribbon).
No reference pixels are read here and no pixels are pasted: every variant is
cold-replayed from blank surfaces through src.engine.replay_events.

Regions (new runs/C_* dirs; existing runs are never touched):
  C1 手指   : C1_long (B0-style 5 tapered ribbons) / C1_seg (14 phalanx ribbons)
              / C1_sil (B1-style capsule silhouette + shade + light strips)
  C2 腕部   : shared B1 palm/forearm-base silhouette + C2_band (3 broad marks)
              / C2_landmark (4 carpal dabs + 3 creases + wedge + ulnar light)
              / C2_sil (0 wrist marks)
  C3 前臂   : C3_ribbon (B0-style 2 long ribbons) / C3_planes (silhouette + 5 planes)
              / C3_sil (silhouette only)
  C4 袖口   : C4_flat (8 B0-style broad ribbons) / C4_facet (4 lobes x 7 facets)
              / C4_carve (4 lobe silhouettes + 8 long crease/highlight strokes)

Fixed timing: time_scale = 1.0.  Sample timestamps are the authored frozen
samples (no 0.88 compression, no retiming); T_ms is the project's fixed cost
model T = sum(sample durations) + 220*N + 45*K + 300*S.

Usage:
  python3 scripts/paint_c_variants.py                # build all 12 variants
  python3 scripts/paint_c_variants.py --only C1_seg # rebuild a subset
  python3 scripts/paint_c_variants.py --with-best    # also build C_best (needs winner config)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PIL import Image  # noqa: E402

import paint_b1 as b1  # noqa: E402
from src.engine import read_events_jsonl, replay_events  # noqa: E402
from src.paintlib import Painter  # noqa: E402
from src.sampling import count_switches, estimate_duration_ms  # noqa: E402

W, H = b1.W, b1.H
ORIGIN = b1.ORIGIN
blob = b1.blob
BG = "#0e172d"
TIME_SCALE = 1.0
SEED = 20261216
T_FORMULA = "T = sum(sample durations) + 220*N + 45*K + 300*S (time_scale=1.0; timestamps as authored)"

SKIN = b1.SKIN
SKIN_WARM = b1.SKIN_WARM
SKIN_PINK = b1.SKIN_PINK
SKIN_DEEP = b1.SKIN_DEEP
SKIN_SHADE = b1.SKIN_SHADE
SKIN_SHADE_DEEP = b1.SKIN_SHADE_DEEP
SKIN_SHADE_COOL = b1.SKIN_SHADE_COOL
SKIN_LIGHT = b1.SKIN_LIGHT
SKIN_SPEC = "#fff7f2"  # warm-clean specular (kept warm so the warm-skin mask sees it)
LINE = b1.LINE
LINE_DARK = b1.LINE_DARK

FINGER_ORDER = ("index", "middle", "ring", "little")
SEG_JOINTS = {"index": [0, 4, 7, 10], "middle": [0, 4, 7, 10], "ring": [0, 4, 7, 10], "little": [0, 3, 6, 8]}
SEG_ZH = ("近节（MCP→PIP）", "中节（PIP→DIP）", "远节（DIP→指尖）")


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dir_angle(center: Sequence[Sequence[float]]) -> float:
    return math.degrees(math.atan2(center[-1][1] - center[0][1], center[-1][0] - center[0][0]))


def _resample(profile: Sequence[float], n: int) -> List[float]:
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


def _extend(p_from: Sequence[float], p_to: Sequence[float], dist: float) -> Tuple[float, float]:
    dx, dy = p_to[0] - p_from[0], p_to[1] - p_from[1]
    ln = math.hypot(dx, dy) or 1.0
    return (p_to[0] + dx / ln * dist, p_to[1] + dy / ln * dist)


def _clip_to(poly: Sequence[Sequence[float]], mask: Sequence[Sequence[float]]) -> List[Tuple[float, float]]:
    """Clip an authored polygon to the region silhouette (shapely), so faces never spill onto the dark ground."""
    from shapely.geometry import Polygon

    a = Polygon([(float(x), float(y)) for x, y in poly]).buffer(0)
    if isinstance(mask, list):
        b = Polygon([(float(x), float(y)) for x, y in mask]).buffer(0)
    else:
        b = mask
    g = a.intersection(b)
    if g.is_empty:
        return []
    if g.geom_type in ("MultiPolygon", "GeometryCollection"):
        polys = [q for q in g.geoms if q.geom_type == "Polygon"]
        if not polys:
            return []
        g = max(polys, key=lambda q: q.area)
    pts = [(float(x), float(y)) for x, y in g.exterior.coords[:-1]]
    # drop near-duplicate vertices
    out: List[Tuple[float, float]] = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 0.8:
            out.append(p)
    if len(out) > 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 0.8:
        out.pop()
    return out


def _bg(p: Painter) -> None:
    """Same dark navy ground (#0e172d) for every regional study."""
    p.fill_polygon("bg", BG, [(0, 0), (W, 0), (W, H), (0, H)], diameter=360, angle_deg=90,
                   spacing_ratio=0.22, post_gap_ms=30,
                   intent="统一深蓝暗场 #0e172d：仅作区域研究的底色，不参与区域笔数统计")


# ===========================================================================
# C1 手指 (five digits only, no palm)
# ===========================================================================
C1_LONG_PRESSURE = {
    "index": [0.48, 0.62, 0.76, 0.86, 0.92, 0.95, 0.96, 0.95, 0.92, 0.88, 0.84],
    "middle": [0.48, 0.62, 0.76, 0.86, 0.92, 0.95, 0.96, 0.95, 0.92, 0.88, 0.84],
    "ring": [0.48, 0.62, 0.76, 0.86, 0.92, 0.95, 0.96, 0.95, 0.92, 0.88, 0.84],
    "little": [0.48, 0.64, 0.80, 0.90, 0.95, 0.96, 0.94, 0.90, 0.86],
    "thumb": [0.50, 0.60, 0.70, 0.80, 0.88, 0.93, 0.96, 0.97, 0.97],
}
C1_LONG_DIAMETER = {"index": 44.0, "middle": 44.0, "ring": 44.0, "little": 42.0, "thumb": 54.0}
C1_ZH = {"index": "食指", "middle": "中指", "ring": "无名指", "little": "小指", "thumb": "拇指"}


def _digit_geo(name: str):
    if name == "thumb":
        return b1.THUMB_CENTER, b1.THUMB_WIDTHS, SKIN_DEEP
    f = b1.FINGERS[name]
    return f["center"], f["widths"], f["color"]


def paint_c1_long(p: Painter) -> None:
    """(a) B0-style: one long tapered ribbon per digit, tip -> base (5 strokes)."""
    p.begin_chapter("C1 手指 · C1_long：B0 式单条长带", stage="2 大形", group="C1_long")
    for name in ("thumb", "little", "ring", "middle", "index"):
        c, _w, col = _digit_geo(name)
        path = list(reversed(c))  # tip -> base, like B0's finger ribbons
        prs = C1_LONG_PRESSURE[name]
        assert len(prs) == len(path), (name, len(prs), len(path))
        p.ribbon("skin_base", col, [(x, y, pr) for (x, y), pr in zip(path, prs)],
                 C1_LONG_DIAMETER[name], preset="taper", opacity=0.98, post_gap_ms=90,
                 sample_step_px=8.0,
                 intent=f"{C1_ZH[name]}：单条 tapered ribbon，自指尖一气压到指根（B0 式）")
    p.end_chapter()


def paint_c1_seg(p: Painter) -> None:
    """(b) Phalanx-segmented: 3 ribbons per finger + 2 for the thumb (14 strokes)."""
    p.begin_chapter("C1 手指 · C1_seg：分节指骨带", stage="2 大形", group="C1_seg")
    seg_colors = (SKIN_WARM, SKIN, SKIN_PINK)
    end_profile = [0.74, 0.87, 0.95, 0.98, 0.98, 0.95, 0.87, 0.74]
    for name in ("little", "ring", "middle", "index"):
        c, w, _col = _digit_geo(name)
        js = SEG_JOINTS[name]
        for si, (a, b) in enumerate(zip(js[:-1], js[1:])):
            pts: List[Tuple[float, float]] = [(float(c[i][0]), float(c[i][1])) for i in range(a, b + 1)]
            if a > 0:  # overlap backwards across the joint
                pts = [_extend(c[a + 1], c[a], 4.0)] + pts
            if b < len(c) - 1:  # overlap forwards across the next joint
                pts = pts + [_extend(c[b - 1], c[b], 4.0)]
            prs = _resample(end_profile, len(pts))
            dia = sum(w[a:b + 1]) / len(w[a:b + 1]) / 1.22
            p.ribbon("skin_base", seg_colors[si], [(x, y, pr) for (x, y), pr in zip(pts, prs)],
                     dia, preset="taper", opacity=0.98, post_gap_ms=58, sample_step_px=7.0,
                     intent=f"{C1_ZH[name]}{SEG_ZH[si]}：单节 tapered ribbon，两端在关节处与相邻节重叠 4px，中段加压成梭形")
    # thumb: 2 segments (base -> IP -> tip)
    c, w, _col = _digit_geo("thumb")
    js = [0, 4, 8]
    tcols = (SKIN_DEEP, SKIN_WARM)
    for si, (a, b) in enumerate(zip(js[:-1], js[1:])):
        pts = [(float(c[i][0]), float(c[i][1])) for i in range(a, b + 1)]
        if a > 0:
            pts = [_extend(c[a + 1], c[a], 4.5)] + pts
        if b < len(c) - 1:
            pts = pts + [_extend(c[b - 1], c[b], 4.5)]
        prs = _resample(end_profile, len(pts))
        dia = sum(w[a:b + 1]) / len(w[a:b + 1]) / 1.22
        p.ribbon("skin_base", tcols[si], [(x, y, pr) for (x, y), pr in zip(pts, prs)],
                 dia, preset="taper", opacity=0.98, post_gap_ms=58, sample_step_px=7.0,
                 intent=f"拇指{'近节（掌骨→IP）' if si == 0 else '远节（IP→指尖）'}：分节带，关节处重叠 4.5px")
    p.end_chapter()


def paint_c1_sil(p: Painter) -> None:
    """(c) B1-style: continuous capsule silhouette fill + backlit shade strip + light strip per digit."""
    p.begin_chapter("C1 手指 · C1_sil：连续胶囊剪影 + 背光/受光带", stage="2 大形", group="C1_sil")
    for name in ("thumb", "little", "ring", "middle", "index"):
        c, w, col = _digit_geo(name)
        ang = 88.0 if name == "thumb" else _dir_angle(c)
        blob(p, "skin_base", col, b1.capsule(c, w), angle=ang,
             diameter=32.0 if name == "thumb" else 20.0, spacing=0.08,
             intent=f"{C1_ZH[name]}：B1 式连续胶囊剪影，沿指骨中心线以圆笔扫描铺满")
    for name in FINGER_ORDER:
        f = b1.FINGERS[name]
        c, w = f["center"], f["widths"]
        blob(p, "skin_shade", "#dfbcc9", b1.strip(c, w, -0.95, -0.15), angle=70.0, diameter=15.0,
             spacing=0.26, opacity=0.78, intent=f"{C1_ZH[name]} 背光侧暗带：沿指骨圆柱转折的窄暗面")
        blob(p, "skin_light", SKIN_LIGHT, b1.strip(c, w, 0.30, 0.82), angle=70.0, diameter=9.0,
             spacing=0.34, opacity=0.62, intent=f"{C1_ZH[name]} 受光侧亮带：只贴受光边，不画成第二道轮廓")
    p.end_chapter()


# ===========================================================================
# C2 腕部 (shared B1 palm/forearm base silhouette; wrist articulation varies)
# ===========================================================================
def _c2_base(p: Painter) -> None:
    blob(p, "skin_base", SKIN, b1._smooth_closed(b1.PALM_FOREARM, 4), angle=87.0, diameter=54.0,
         spacing=0.075,
         intent="共享底：B1 掌—腕—前臂连续剪影（单色 SKIN，不含手指/拇指）；三个 C2 变体逐笔相同")


def paint_c2_band(p: Painter) -> None:
    """(a) B0-like wrist binding: one broad band + highlight + under-shadow (3 wrist strokes)."""
    p.begin_chapter("C2 腕部 · C2_band：宽腕带式", stage="3 明暗", group="C2_band")
    _c2_base(p)
    p.stroke("wrist_shade", "flat", SKIN_SHADE, 34.0,
             [(390, 886, 0.45), (422, 896, 0.86), (456, 900, 0.92), (490, 896, 0.86), (518, 884, 0.52)],
             angle_deg=98.0, opacity=0.76, post_gap_ms=60, sample_step_px=6.0,
             intent="腕带：一道 34px 宽扁笔横过腕部，压出腕的暗面转折")
    p.stroke("wrist_light", "flat", SKIN_LIGHT, 22.0,
             [(400, 878, 0.35), (430, 884, 0.80), (464, 886, 0.82), (494, 878, 0.55)],
             angle_deg=98.0, opacity=0.72, post_gap_ms=50, sample_step_px=6.0,
             intent="腕带上缘受光：22px 亮带，贴住腕骨上缘")
    p.stroke("wrist_shade", "taper", SKIN_SHADE_DEEP, 7.0,
             [(396, 898, 0.20), (428, 910, 0.68), (464, 914, 0.72), (500, 906, 0.55), (520, 892, 0.30)],
             opacity=0.62, post_gap_ms=40, intent="腕带下缘暗线：压出腕带厚度，避免一条平带")
    p.end_chapter()


def paint_c2_landmark(p: Painter) -> None:
    """(b) Landmark articulation: 4 carpal dabs + 3 crease arcs + shadow wedge + ulnar highlight."""
    p.begin_chapter("C2 腕部 · C2_landmark：腕骨—腕横纹—尺骨茎突", stage="3 明暗", group="C2_landmark")
    _c2_base(p)
    # 4 carpal bone dabs (short pressure-built highlights, arranged on an arc like B1's guide)
    bones = [(421, 890, "舟骨"), (443, 897, "月骨"), (467, 901, "三角骨"), (489, 896, "尺骨茎突")]
    for bx, by, bname in bones:
        p.stroke("wrist_light", "taper", SKIN_LIGHT, 10.5,
                 [(bx - 8, by + 3, 0.50), (bx, by - 2, 0.96), (bx + 8, by + 1, 0.55)],
                 opacity=0.80, post_gap_ms=40, sample_step_px=3.0,
                 intent=f"腕骨骨点·{bname}：短促加压的骨性突起，排成弧")
    # 3 wrist crease arcs (thin, broken, different curvature)
    creases = [
        ([(396, 892, 0.22), (422, 902, 0.62), (452, 908, 0.72), (484, 904, 0.58), (508, 892, 0.28)], 3.4, LINE_DARK, 0.66,
         "腕横纹 1：贴腕骨下缘的浅弧，中段加压"),
        ([(404, 914, 0.20), (432, 924, 0.62), (462, 928, 0.72), (492, 922, 0.55), (514, 910, 0.25)], 3.6, "#a17f9c", 0.62,
         "腕横纹 2：与第一道略成扇形，中段最深"),
        ([(416, 934, 0.18), (442, 942, 0.56), (470, 944, 0.64), (496, 936, 0.45), (510, 926, 0.22)], 3.0, "#a17f9c", 0.56,
         "腕横纹 3：更短更浅，收在尺侧"),
    ]
    for pts, dia, col, op, intent in creases:
        p.stroke("wrist_details", "taper", col, dia, pts, opacity=op, post_gap_ms=36, intent=intent)
    # shadow wedge (radial side / lower wrist), clipped to the base silhouette
    base_poly = b1._smooth_closed(b1.PALM_FOREARM, 4)
    wedge = _clip_to([(386, 886), (404, 892), (424, 902), (446, 910), (470, 914), (494, 910), (514, 900),
                      (528, 896), (538, 908), (542, 924), (532, 938), (506, 944), (472, 944), (440, 938),
                      (412, 928), (394, 914), (384, 900)], base_poly)
    blob(p, "wrist_shade", SKIN_SHADE_COOL, wedge, angle=8.0, diameter=22.0, spacing=0.14, opacity=0.58,
         intent="腕部楔形暗面：从桡侧腕骨下压到腕横纹，交代腕的方体转折")
    # ulnar (little-finger side) highlight: broad stem + narrow specular
    p.stroke("wrist_light", "taper", SKIN_LIGHT, 15.0,
             [(498, 876, 0.30), (510, 890, 0.72), (516, 908, 0.78), (512, 924, 0.62), (500, 936, 0.35)],
             opacity=0.66, post_gap_ms=44, intent="尺骨茎突受光：腕右缘的宽亮面")
    p.stroke("wrist_light", "taper", SKIN_SPEC, 6.5,
             [(504, 884, 0.25), (512, 898, 0.78), (514, 914, 0.72), (508, 928, 0.42)],
             opacity=0.82, post_gap_ms=38, intent="尺骨茎突高光脊：窄而亮，贴住腕右缘")
    p.end_chapter()


def paint_c2_sil(p: Painter) -> None:
    """(c) Silhouette only: 0 wrist strokes."""
    p.begin_chapter("C2 腕部 · C2_sil：仅共享剪影", stage="2 大形", group="C2_sil")
    _c2_base(p)
    p.end_chapter()


# ===========================================================================
# C3 前臂
# ===========================================================================
def _forearm_poly() -> List[Tuple[float, float]]:
    """B1 PALM_FOREARM boundary from the wrist (y~880) down to the frame bottom."""
    i0 = b1.PALM_FOREARM.index((384, 880))
    i1 = b1.PALM_FOREARM.index((522, 884))
    assert i0 == 0
    return [(float(x), float(y)) for x, y in ([b1.PALM_FOREARM[i0]] + list(b1.PALM_FOREARM[i1:]))]


FOREARM_POLY = _forearm_poly()
FOREARM_SMOOTH = b1._smooth_closed(FOREARM_POLY, 4)

# B1 draw_hand_value forearm planes (hand-authored, same coordinates as B1)
C3_LEFT_SHADOW = [(388, 900), (398, 950), (408, 1000), (416, 1050), (424, 1100), (429, 1150), (436, 1200),
                  (442, 1250), (451, 1300), (463, 1350), (474, 1410), (542, 1410), (526, 1330), (512, 1250),
                  (497, 1170), (483, 1100), (468, 1035), (452, 975), (437, 925), (420, 890)]
C3_RIGHT_SHADE = [(523, 886), (544, 930), (564, 980), (584, 1040), (604, 1100), (624, 1160), (640, 1218),
                  (647, 1270), (647, 1410), (602, 1410), (592, 1310), (574, 1220), (552, 1130), (530, 1040),
                  (510, 960), (496, 900)]
C3_MID_LIGHT = [(464, 940), (500, 928), (520, 970), (538, 1040), (558, 1120), (580, 1200), (600, 1280),
                (612, 1350), (600, 1400), (560, 1410), (552, 1320), (538, 1230), (516, 1140), (494, 1060),
                (474, 990)]
C3_SPEC_RIDGE = [(497, 965), (512, 1002), (530, 1060), (550, 1130), (570, 1200), (588, 1270), (600, 1330),
                 (610, 1380), (594, 1400), (578, 1320), (562, 1230), (542, 1140), (521, 1050), (505, 988)]
C3_COLD_RIM = [(600, 1110), (618, 1150), (632, 1195), (644, 1240), (647, 1270), (647, 1320), (632, 1300),
               (616, 1230), (604, 1170)]


def paint_c3_ribbon(p: Painter) -> None:
    """(a) B0-style: two long flat ribbons (base 138px + light 52px)."""
    p.begin_chapter("C3 前臂 · C3_ribbon：B0 式两条长带", stage="2 大形", group="C3_ribbon")
    p.ribbon("forearm_base", "#f4dce0",
             [(449, 852, 0.86), (470, 925, 0.95), (493, 1004, 0.97), (521, 1092, 0.98), (551, 1184, 0.98),
              (583, 1284, 0.96), (609, 1372, 0.92), (622, 1410, 0.86)],
             138.0, preset="flat", opacity=0.98, post_gap_ms=90, sample_step_px=14.0,
             intent="B0 式前臂大形：一条 138px 宽扁笔从腕部向画框底部扫下，保持由窄到宽的透视")
    p.ribbon("forearm_base", "#f8e3e5",
             [(498, 884, 0.60), (524, 968, 0.82), (552, 1058, 0.88), (580, 1150, 0.80), (604, 1244, 0.60)],
             52.0, preset="flat", opacity=0.60, post_gap_ms=75, sample_step_px=12.0,
             intent="B0 式前臂右侧受光面：52px 亮带，只提外缘")
    p.end_chapter()


def paint_c3_planes(p: Painter) -> None:
    """(b) Continuous silhouette fill + left shadow + right shade + mid light + specular ridge + cold rim."""
    p.begin_chapter("C3 前臂 · C3_planes：剪影 + 五个明暗面", stage="3 明暗", group="C3_planes")
    blob(p, "forearm_base", SKIN, FOREARM_SMOOTH, angle=87.0, diameter=54.0, spacing=0.075,
         intent="连续剪影底：腕到前臂一条完整外形（B1 前臂段）")
    planes = [
        ("forearm_shade", "#d6b0c2", C3_LEFT_SHADOW, 83.0, 54.0, 0.38, "左侧大转折面：从腕骨一路向左下外扩，顺圆柱走"),
        ("forearm_shade", "#d9b6c8", C3_RIGHT_SHADE, 83.0, 32.0, 0.42, "右缘内侧反暗面：窄，保留右缘的冷色反光"),
        ("forearm_light", SKIN_LIGHT, C3_MID_LIGHT, 82.0, 44.0, 0.56, "前臂中右部受光面：从腕向下的长条柔光"),
        ("forearm_light", SKIN_SPEC, C3_SPEC_RIDGE, 82.0, 13.0, 0.66, "前臂高光脊：一条窄而长的亮带，顺圆柱轴"),
        ("forearm_light", "#fdeff4", C3_COLD_RIM, 80.0, 14.0, 0.48, "前臂右缘冷粉反光：把外轮廓从暗场里切出来"),
    ]
    for layer, col, poly, ang, dia, op, intent in planes:
        clipped = _clip_to(poly, FOREARM_SMOOTH)
        blob(p, layer, col, clipped, angle=ang, diameter=dia, spacing=0.12, opacity=op, intent=intent)
    p.end_chapter()


def paint_c3_sil(p: Painter) -> None:
    """(c) Silhouette fill only."""
    p.begin_chapter("C3 前臂 · C3_sil：仅连续剪影", stage="2 大形", group="C3_sil")
    blob(p, "forearm_base", SKIN, FOREARM_SMOOTH, angle=87.0, diameter=54.0, spacing=0.075,
         intent="连续剪影底：只铺外形，不加任何明暗面")
    p.end_chapter()


# ===========================================================================
# C4 袖口 (four scalloped ruffle lobes)
# ===========================================================================
# B1 cuff lobe silhouettes (hand-authored; reused verbatim so B0/B1/C4 share the same design)
L1 = [(-10, 1010), (20, 900), (70, 862), (130, 846), (195, 852), (250, 876), (292, 916), (318, 958),
      (326, 994), (300, 1018), (255, 1028), (206, 1012), (160, 1004), (110, 1016), (62, 1040), (20, 1058)]
L2 = [(-15, 1062), (35, 1038), (88, 1032), (140, 1044), (188, 1068), (232, 1100), (270, 1136), (292, 1170),
      (282, 1202), (246, 1210), (204, 1192), (164, 1176), (122, 1170), (78, 1166), (36, 1160), (-15, 1150)]
L3 = [(250, 1008), (300, 1014), (344, 1042), (378, 1082), (404, 1126), (414, 1168), (398, 1204), (360, 1218),
      (324, 1204), (300, 1174), (284, 1138), (268, 1100), (250, 1062)]
L4 = [(0, 1188), (60, 1180), (120, 1190), (178, 1210), (236, 1242), (286, 1280), (326, 1326), (354, 1380),
      (362, 1410), (0, 1410)]
LOBES = [L1, L2, L3, L4]


def paint_c4_flat(p: Painter) -> None:
    """(a) B0-like: broad scalloped flat ribbons + highlights + shadow (8 strokes)."""
    p.begin_chapter("C4 袖口 · C4_flat：B0 式宽扁笔扇贝 + 高光 + 暗面", stage="5 衣物褶边", group="C4_flat")
    p.ribbon("cuff", "#d3d1e4",
             [(8, 1000, 0.72), (70, 965, 0.92), (140, 960, 0.97), (205, 988, 0.94), (262, 1028, 0.84), (305, 1070, 0.68)],
             112.0, preset="flat", opacity=0.97, post_gap_ms=75, sample_step_px=11.0,
             intent="B0 式荷叶卷：112px 宽扁笔自左向右上挑，卷出第一道大褶")
    p.ribbon("cuff", "#e9e4ef",
             [(0, 1070, 0.72), (55, 1040, 0.92), (120, 1032, 0.95), (183, 1052, 0.92), (238, 1090, 0.82), (275, 1128, 0.64)],
             105.0, preset="flat", opacity=0.96, post_gap_ms=75, sample_step_px=11.0,
             intent="第三层亮褶：压住第二层下缘，沿弧线微微下压")
    p.ribbon("cuff", "#f1ecf3",
             [(0, 905, 0.75), (52, 880, 0.92), (112, 878, 0.95), (170, 899, 0.92), (220, 935, 0.82), (258, 975, 0.65)],
             92.0, preset="flat", opacity=0.95, post_gap_ms=75, sample_step_px=11.0,
             intent="最上层的翻卷：从画框左边挑出，白色受光最亮")
    p.ribbon("cuff", "#faf6fa",
             [(6, 878, 0.55), (52, 858, 0.85), (112, 854, 0.90), (162, 870, 0.78), (194, 893, 0.55)],
             38.0, preset="flat", opacity=0.62, post_gap_ms=65, sample_step_px=9.0,
             intent="上卷高光：窄一号的亮带贴住褶脊")
    p.ribbon("cuff", "#d2cfe2",
             [(215, 1112, 0.80), (250, 1170, 0.93), (285, 1240, 0.95), (322, 1310, 0.92), (360, 1370, 0.82), (392, 1410, 0.68)],
             108.0, preset="flat", opacity=0.95, post_gap_ms=80, sample_step_px=12.0,
             intent="右侧垂褶暗面：从袖口向画框底部扫出，先铺冷紫")
    p.ribbon("cuff", "#e9e4ef",
             [(282, 1100, 0.82), (321, 1150, 0.94), (360, 1218, 0.96), (397, 1292, 0.92), (428, 1364, 0.80), (444, 1410, 0.70)],
             102.0, preset="flat", opacity=0.97, post_gap_ms=80, sample_step_px=12.0,
             intent="主垂褶亮面：压住暗面右缘，沿长弧一泻到底")
    p.ribbon("cuff", "#f7f2f6",
             [(300, 1110, 0.60), (336, 1160, 0.85), (370, 1215, 0.90), (400, 1278, 0.80), (418, 1335, 0.60)],
             34.0, preset="flat", opacity=0.65, post_gap_ms=65, sample_step_px=9.0,
             intent="主垂褶脊上提白：强调长弧方向")
    p.stroke("cuff", "taper", "#9ca3c8", 11.0,
             [(11, 976, 0.20), (62, 944, 0.66), (120, 936, 0.72), (174, 952, 0.55), (214, 980, 0.30)],
             opacity=0.55, post_gap_ms=60, intent="荷叶褶间凹影：冷灰蓝，只压折缝")
    p.end_chapter()


# --- C4_facet: 4 lobes x (lit face, cool turn face, valley shadow, occlusion shadow, ridge highlight, trim, highlight) ---
def _c4_facet_polys() -> List[Dict[str, Any]]:
    specs: List[Dict[str, Any]] = []
    # lobe 1 (top/back ruffle)
    specs.append({
        "zh": "第 1 组（上层翻卷）", "lit_col": "#e4e2ef", "lit_ang": 20.0, "lit_dia": 52.0,
        "lit": L1,
        "turn": [(18, 1010), (60, 1018), (110, 1000), (160, 990), (205, 998), (250, 1012), (292, 1000), (320, 984),
                 (318, 1014), (284, 1040), (238, 1048), (192, 1034), (144, 1024), (92, 1038), (44, 1054)],
        "turn_col": "#b9b8d4", "turn_dia": 34.0,
        "valley": [(34, 1022), (82, 1008), (130, 998), (178, 1004), (224, 1020), (268, 1026), (302, 1014), (322, 996),
                   (324, 1012), (298, 1034), (256, 1040), (210, 1028), (164, 1018), (114, 1026), (64, 1046), (26, 1054)],
        "valley_col": "#9b9bc4", "valley_dia": 22.0,
        "occl": [(4, 1044), (40, 1028), (82, 1016), (126, 1012), (168, 1020), (208, 1036), (244, 1054), (268, 1070),
                 (250, 1086), (214, 1068), (176, 1052), (132, 1042), (88, 1044), (48, 1056), (12, 1066)],
        "occl_col": "#8789b4", "occl_dia": 24.0,
        "ridge": [(48, 892), (95, 866), (146, 856), (196, 864), (238, 886), (270, 920), (250, 926), (214, 900),
                  (170, 886), (122, 886), (80, 906)],
        "ridge_col": "#ffffff", "ridge_dia": 16.0,
        "trim": [(0, 1024, 0.45), (45, 1040, 0.85), (95, 1056, 0.90), (145, 1074, 0.85), (192, 1096, 0.78), (236, 1126, 0.58)],
        "trim_dia": 15.0,
        "hl": [(8, 1016, 0.20), (48, 1030, 0.75), (96, 1046, 0.85), (144, 1064, 0.76), (190, 1086, 0.58), (224, 1110, 0.32)],
        "hl_dia": 4.2, "hl_col": "#a7bfe0",
    })
    # lobe 2 (middle-left ruffle)
    specs.append({
        "zh": "第 2 组（中左扇贝）", "lit_col": "#f1edf5", "lit_ang": 28.0, "lit_dia": 52.0,
        "lit": L2,
        "turn": [(0, 1132), (42, 1142), (86, 1140), (130, 1134), (172, 1144), (212, 1164), (248, 1184), (280, 1198),
                 (260, 1214), (218, 1214), (174, 1198), (130, 1184), (86, 1182), (42, 1180), (4, 1174)],
        "turn_col": "#c7c3dd", "turn_dia": 34.0,
        "valley": [(10, 1160), (50, 1168), (92, 1172), (132, 1174), (170, 1184), (208, 1200), (246, 1212), (280, 1208),
                   (292, 1198), (284, 1218), (252, 1228), (212, 1220), (172, 1206), (132, 1194), (92, 1190), (50, 1182), (8, 1176)],
        "valley_col": "#9c9dc5", "valley_dia": 22.0,
        "occl": [(12, 1178), (48, 1186), (90, 1192), (130, 1198), (170, 1210), (208, 1226), (242, 1234), (262, 1232),
                 (250, 1250), (214, 1244), (176, 1230), (136, 1216), (94, 1208), (52, 1202), (14, 1194)],
        "occl_col": "#8789b4", "occl_dia": 24.0,
        "ridge": [(16, 1076), (58, 1054), (104, 1052), (150, 1068), (190, 1094), (224, 1126), (206, 1130), (172, 1106),
                  (132, 1088), (90, 1082), (48, 1094)],
        "ridge_col": "#ffffff", "ridge_dia": 16.0,
        "trim": [(30, 1130, 0.35), (70, 1142, 0.82), (112, 1160, 0.90), (152, 1186, 0.86), (192, 1216, 0.72), (230, 1250, 0.52)],
        "trim_dia": 14.0,
        "hl": [(36, 1120, 0.20), (76, 1134, 0.72), (118, 1152, 0.80), (156, 1176, 0.72), (194, 1206, 0.56), (224, 1236, 0.32)],
        "hl_dia": 4.0, "hl_col": "#a7bfe0",
    })
    # lobe 3 (right/forward ruffle)
    specs.append({
        "zh": "第 3 组（右前翻卷）", "lit_col": "#e9e6f2", "lit_ang": 55.0, "lit_dia": 44.0,
        "lit": L3,
        "turn": [(266, 1008), (300, 1034), (326, 1072), (350, 1116), (372, 1160), (392, 1192), (360, 1210), (330, 1186),
                 (312, 1148), (294, 1108), (274, 1068), (252, 1038)],
        "turn_col": "#b7b5d2", "turn_dia": 30.0,
        "valley": [(286, 1120), (316, 1146), (344, 1184), (372, 1222), (396, 1258), (414, 1290), (396, 1300), (368, 1262),
                   (340, 1224), (312, 1186), (284, 1150)],
        "valley_col": "#9b9cc4", "valley_dia": 20.0,
        "occl": [(300, 1204), (330, 1200), (362, 1212), (394, 1226), (420, 1248), (440, 1276), (420, 1290), (392, 1262),
                 (360, 1240), (326, 1228), (298, 1222)],
        "occl_col": "#8789b4", "occl_dia": 22.0,
        "ridge": [(322, 1044), (348, 1072), (372, 1108), (390, 1146), (400, 1174), (384, 1178), (368, 1146), (346, 1108), (324, 1072)],
        "ridge_col": "#ffffff", "ridge_dia": 15.0,
        "trim": [(258, 1024, 0.35), (288, 1060, 0.82), (318, 1104, 0.90), (346, 1152, 0.86), (364, 1200, 0.70), (360, 1234, 0.46)],
        "trim_dia": 13.0,
        "hl": [(266, 1032, 0.20), (294, 1066, 0.72), (322, 1108, 0.82), (348, 1154, 0.72), (366, 1196, 0.52), (366, 1224, 0.30)],
        "hl_dia": 3.8, "hl_col": "#a7bfe0",
    })
    # lobe 4 (front lower drape / long skirt fold)
    specs.append({
        "zh": "第 4 组（前垂长褶）", "lit_col": "#e4dfee", "lit_ang": 70.0, "lit_dia": 64.0,
        "lit": L4,
        "turn": [(250, 1260), (290, 1290), (326, 1330), (350, 1380), (356, 1410), (300, 1410), (300, 1370), (280, 1330),
                 (250, 1290), (228, 1260)],
        "turn_col": "#b9b8d6", "turn_dia": 34.0,
        "valley": [(282, 1168), (318, 1224), (350, 1286), (382, 1352), (404, 1410), (444, 1410), (416, 1344), (384, 1276),
                   (350, 1212), (314, 1162)],
        "valley_col": "#a3a3ca", "valley_dia": 28.0,
        "occl": [(10, 1196), (50, 1190), (92, 1194), (132, 1206), (170, 1222), (206, 1242), (240, 1254), (262, 1250),
                 (254, 1272), (222, 1270), (184, 1250), (144, 1232), (102, 1218), (58, 1210), (14, 1212)],
        "occl_col": "#8789b4", "occl_dia": 24.0,
        "ridge": [(286, 1260), (318, 1318), (348, 1380), (360, 1410), (400, 1410), (380, 1360), (350, 1296), (318, 1240), (292, 1200)],
        "ridge_col": "#ffffff", "ridge_dia": 22.0,
        "trim": [(0, 1218, 0.30), (56, 1224, 0.78), (116, 1246, 0.86), (168, 1280, 0.82), (214, 1318, 0.70), (250, 1354, 0.50)],
        "trim_dia": 12.0,
        "hl": [(10, 1208, 0.20), (64, 1216, 0.72), (120, 1238, 0.80), (170, 1272, 0.72), (214, 1310, 0.55), (246, 1342, 0.30)],
        "hl_dia": 4.0, "hl_col": "#a7bfe0",
    })
    return specs


def _c4_union_geom():
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    return unary_union([Polygon(L).buffer(0) for L in LOBES])


C4_UNION_GEOM = _c4_union_geom()


def paint_c4_facet(p: Painter) -> None:
    """(b) B1-style faceted lobes: lit face, cool turn face, valley, occlusion, ridge highlight, trim, highlight."""
    p.begin_chapter("C4 袖口 · C4_facet：四组扇贝 × 七个面（受光/转折/褶谷/遮挡/褶脊/滚边/高光）",
                    stage="5 衣物褶边", group="C4_facet")
    for i, sp in enumerate(_c4_facet_polys(), 1):
        zh = sp["zh"]
        lit = _clip_to(b1._smooth_closed(sp["lit"], 5), C4_UNION_GEOM)
        blob(p, "cuff", sp["lit_col"], lit, angle=sp["lit_ang"], diameter=sp["lit_dia"], spacing=0.14, opacity=1.0,
             intent=f"{zh} 受光面：先立扇贝大形，冷白受光")
        turn = _clip_to(sp["turn"], C4_UNION_GEOM)
        blob(p, "cuff", sp["turn_col"], turn, angle=sp["lit_ang"] - 5.0, diameter=sp["turn_dia"], spacing=0.14,
             opacity=0.84, intent=f"{zh} 冷灰紫转折面：压在受光面下缘，交代翻卷厚度")
        val = _clip_to(sp["valley"], C4_UNION_GEOM)
        blob(p, "cuff", sp["valley_col"], val, angle=sp["lit_ang"] - 2.0, diameter=sp["valley_dia"], spacing=0.16,
             opacity=0.78, intent=f"{zh} 褶谷暗面：沿两片交界压深，把扇贝分开")
        occ = _clip_to(sp["occl"], C4_UNION_GEOM)
        blob(p, "cuff", sp["occl_col"], occ, angle=sp["lit_ang"] + 6.0, diameter=sp["occl_dia"], spacing=0.16,
             opacity=0.68, intent=f"{zh} 遮挡投影：上一片压在下一片上的接触暗部")
        ridge = _clip_to(sp["ridge"], C4_UNION_GEOM)
        blob(p, "cuff", sp["ridge_col"], ridge, angle=sp["lit_ang"], diameter=sp["ridge_dia"], spacing=0.16,
             opacity=0.80, intent=f"{zh} 褶脊高光：窄白带，顺翻卷弧度提亮")
        p.stroke("cuff", "taper", "#1a2546", sp["trim_dia"], sp["trim"], opacity=0.92, post_gap_ms=48,
                 sample_step_px=8.0, intent=f"{zh} 金属滚边：深蓝扁带压出边界")
        p.stroke("cuff", "taper", sp["hl_col"], sp["hl_dia"], sp["hl"], opacity=0.82, post_gap_ms=34,
                 sample_step_px=7.0, intent=f"{zh} 滚边冷银高光：细线贴边")
    p.end_chapter()


def paint_c4_carve(p: Painter) -> None:
    """(c) Carved silhouette: four lobe fills + a few long crease / highlight sweeps (fewer strokes than facet)."""
    p.begin_chapter("C4 袖口 · C4_carve：四片剪影 + 长折痕/长高光", stage="5 衣物褶边", group="C4_carve")
    lit_cols = ["#ece9f3", "#f3eff6", "#efecf4", "#e8e3f0"]
    lit_angs = [20.0, 28.0, 55.0, 70.0]
    lit_dias = [52.0, 52.0, 44.0, 64.0]
    for i, (L, col, ang, dia) in enumerate(zip(LOBES, lit_cols, lit_angs, lit_dias), 1):
        blob(p, "cuff", col, b1._smooth_closed(L, 5), angle=ang, diameter=dia, spacing=0.14, opacity=1.0,
             intent=f"第 {i} 组扇贝剪影：只铺一整片冷白外形，不切面")
    # long highlight sweeps (4)
    hls = [
        ([(48, 892, 0.25), (104, 866, 0.80), (164, 862, 0.86), (216, 882, 0.78), (262, 916, 0.50)], 24.0, "#ffffff", 0.74, "第 1 组长高光：顺翻卷上缘一掠"),
        ([(24, 1078, 0.25), (76, 1060, 0.76), (136, 1058, 0.84), (190, 1082, 0.76), (234, 1116, 0.52)], 24.0, "#fbf8fc", 0.72, "第 2 组长高光：沿扇贝亮面中段"),
        ([(292, 1046, 0.25), (328, 1080, 0.76), (360, 1130, 0.84), (388, 1180, 0.72), (398, 1212, 0.48)], 20.0, "#ffffff", 0.74, "第 3 组长高光：贴右前翻卷的脊线"),
        ([(304, 1178, 0.25), (338, 1240, 0.80), (370, 1308, 0.86), (398, 1372, 0.78), (414, 1410, 0.62)], 34.0, "#ffffff", 0.74, "第 4 组长高光：从袖口一泻到底的主褶亮带"),
    ]
    for pts, dia, col, op, intent in hls:
        p.stroke("cuff", "taper", col, dia, pts, opacity=op, post_gap_ms=50, sample_step_px=9.0, intent=intent)
    # long crease / valley sweeps (4)
    creases = [
        ([(10, 1014, 0.25), (66, 996, 0.72), (128, 996, 0.82), (190, 1014, 0.78), (250, 1040, 0.58), (286, 1052, 0.36)], 16.0, "#9c9dc6", 0.72, "第 1 道折痕：压住第 1/2 组交界，冷紫长带"),
        ([(14, 1156, 0.25), (72, 1162, 0.72), (136, 1174, 0.82), (196, 1196, 0.78), (250, 1224, 0.60), (280, 1250, 0.38)], 18.0, "#989ac2", 0.72, "第 2 道折痕：第 2 组下缘的深谷，一气压到垂褶"),
        ([(228, 1270, 0.25), (266, 1310, 0.70), (304, 1358, 0.82), (332, 1398, 0.72), (340, 1410, 0.55)], 20.0, "#9a9cc4", 0.68, "第 3 道折痕：右侧长垂褶的谷线，顺弧到底"),
        ([(44, 1244, 0.22), (66, 1300, 0.66), (92, 1356, 0.78), (118, 1404, 0.66)], 18.0, "#a3a3ca", 0.66, "第 4 道折痕：左侧短垂褶的暗面，与主褶错开"),
    ]
    for pts, dia, col, op, intent in creases:
        p.stroke("cuff", "taper", col, dia, pts, opacity=op, post_gap_ms=48, sample_step_px=9.0, intent=intent)
    p.end_chapter()


# ===========================================================================
# Variant registry
# ===========================================================================
VARIANTS: List[Dict[str, Any]] = [
    # ---- C1 手指 ----
    {"name": "C1_long", "region": "C1_fingers", "region_zh": "C1 手指", "method": "C1_long",
     "method_family": "B0-style single tapered ribbon per digit", "layers": ["bg", "skin_base"],
     "painter": paint_c1_long,
     "desc": "B0 式单条长带：每个手指/拇指一条 tapered ribbon（共 5 笔），自指尖到指根一气呵成；压力从 0.48-0.50 升到 0.96-0.97 再略收，不单独刻画指节与明暗。",
     "note": "5 条真实 libmypaint 笔触；只画五指，无掌。锚点误差主要来自圆头笔尖超出中心线端点的半径。"},
    {"name": "C1_seg", "region": "C1_fingers", "region_zh": "C1 手指", "method": "C1_seg",
     "method_family": "phalanx-segmented tapered ribbons", "layers": ["bg", "skin_base"],
     "painter": paint_c1_seg,
     "desc": "分节指骨带：四指各 3 条 tapered ribbon（近节/中节/远节），拇指 2 条，共 14 笔；每节按 B1 中心线走，两端在 PIP/DIP 关节处与相邻节重叠 4-4.5px 并形成梭形压力，中段略鼓、关节处略收。",
     "note": "14 条真实笔触；与 C1_long 共用同一 B1 中心线端点与宽度序列，只改变分段方式。"},
    {"name": "C1_sil", "region": "C1_fingers", "region_zh": "C1 手指", "method": "C1_sil",
     "method_family": "B1-style capsule silhouette fill + backlit shade strip + light strip", "layers": ["bg", "skin_base", "skin_shade", "skin_light"],
     "painter": paint_c1_sil,
     "desc": "B1 式连续胶囊剪影：每个手指/拇指用 taper 圆笔沿中心线扫描铺满胶囊形（宽度由 B1 宽度序列控制），再叠背光侧窄暗带与受光侧窄亮带；大量短笔，形状最接近 B1 几何。",
     "note": "B1 式扫描填充：每个 capsule/strip 由多条真实短笔组成；只画五指，无掌。"},
    # ---- C2 腕部 ----
    {"name": "C2_band", "region": "C2_wrist", "region_zh": "C2 腕部", "method": "C2_band",
     "method_family": "B0-like broad wrist binding stroke", "layers": ["bg", "skin_base", "wrist_shade", "wrist_light", "wrist_details"],
     "painter": paint_c2_band,
     "desc": "宽腕带式：共享 B1 掌—腕—前臂剪影底；腕部只加 3 笔——34px 宽扁笔横带 + 22px 上缘受光 + 7px 下缘暗线，靠一条宽笔压出腕的转折。",
     "note": "共享底 skin_base 三变体逐笔相同；N_region 只计腕部 3 笔。"},
    {"name": "C2_landmark", "region": "C2_wrist", "region_zh": "C2 腕部", "method": "C2_landmark",
     "method_family": "carpal landmarks + crease arcs + shadow wedge + ulnar highlight", "layers": ["bg", "skin_base", "wrist_shade", "wrist_light", "wrist_details"],
     "painter": paint_c2_landmark,
     "desc": "腕骨—腕横纹—尺骨茎突：共享剪影底；腕部 4 个腕骨骨点（短促加压 taper dab）+ 3 道腕横纹弧 + 桡侧楔形暗面（扫描填充）+ 尺骨茎突宽/窄两笔高光。",
     "note": "共享底 skin_base 三变体逐笔相同；N_region 只计腕部骨点/横纹/暗面/高光。"},
    {"name": "C2_sil", "region": "C2_wrist", "region_zh": "C2 腕部", "method": "C2_sil",
     "method_family": "silhouette only (0 wrist strokes)", "layers": ["bg", "skin_base"],
     "painter": paint_c2_sil,
     "desc": "仅共享剪影：只铺 B1 掌—腕—前臂单色剪影，不加任何腕部笔触（0 笔），作为腕部结构/明暗的对照下限。",
     "note": "共享底 skin_base 三变体逐笔相同；N_region = 0。"},
    # ---- C3 前臂 ----
    {"name": "C3_ribbon", "region": "C3_forearm", "region_zh": "C3 前臂", "method": "C3_ribbon",
     "method_family": "B0-style 2 long flat ribbons", "layers": ["bg", "forearm_base"],
     "painter": paint_c3_ribbon,
     "desc": "B0 式两条长带：一条 138px 宽 flat 主带从腕扫到底 + 一条 52px 受光带（opacity 0.60），共 2 笔；沿用 B0 前臂中心线，宽度恒定不随外扩。",
     "note": "2 条真实 flat 扁笔；无剪影底，无独立暗面。"},
    {"name": "C3_planes", "region": "C3_forearm", "region_zh": "C3 前臂", "method": "C3_planes",
     "method_family": "silhouette fill + 5 value planes (left shadow / right shade / mid light / specular ridge / cold rim)", "layers": ["bg", "forearm_base", "forearm_shade", "forearm_light"],
     "painter": paint_c3_planes,
     "desc": "剪影 + 五个明暗面：B1 前臂连续剪影底，再叠左侧大转折暗面、右缘反暗面、中右部受光面、高光脊、右缘冷粉反光；各面用 shapely 裁到剪影内，绝不外溢到暗场。",
     "note": "6 个 B1 式 blob 填充（1 底 + 5 面），每个 blob 由多条真实短笔组成；N_region 为前臂全部笔触。"},
    {"name": "C3_sil", "region": "C3_forearm", "region_zh": "C3 前臂", "method": "C3_sil",
     "method_family": "silhouette fill only", "layers": ["bg", "forearm_base"],
     "painter": paint_c3_sil,
     "desc": "仅连续剪影：只铺 B1 前臂单色剪影（1 个 blob），不加任何明暗面，作为前臂宽度/明暗对照下限。",
     "note": "只有剪影底；N_region 全部为剪影填充笔触。"},
    # ---- C4 袖口 ----
    {"name": "C4_flat", "region": "C4_cuff", "region_zh": "C4 袖口", "method": "C4_flat",
     "method_family": "B0-like broad scallop ribbons + highlights + shadow", "layers": ["bg", "cuff"],
     "painter": paint_c4_flat,
     "desc": "B0 式宽扁笔扇贝：6 条 34-112px 的 flat 长带铺受光/转折/垂褶 + 2 条高光/凹影 taper，共 8 笔；每个受光面是一条宽笔，靠叠压形成扇贝。",
     "note": "8 条真实笔触（6 flat + 2 taper）；B0 袖口笔法，无独立褶谷/遮挡层。"},
    {"name": "C4_facet", "region": "C4_cuff", "region_zh": "C4 袖口", "method": "C4_facet",
     "method_family": "B1-style faceted scalloped lobes (7 facets per lobe)", "layers": ["bg", "cuff"],
     "painter": paint_c4_facet,
     "desc": "B1 式分面褶片：4 组扇贝，每组 7 个面——冷白受光面、冷灰紫转折面、褶谷暗面、遮挡投影、褶脊高光（blob 扫描填充）+ 深蓝金属滚边 + 冷银细高光；共 28 个 authored 笔迹。",
     "note": "B1 式 blob 扫描填充使实际笔数远多于 authored 笔迹数；所有面用 shapely 裁到四片并集内。"},
    {"name": "C4_carve", "region": "C4_cuff", "region_zh": "C4 袖口", "method": "C4_carve",
     "method_family": "lobe silhouette fills + long crease / highlight sweeps", "layers": ["bg", "cuff"],
     "painter": paint_c4_carve,
     "desc": "四片剪影 + 长折痕/长高光：4 个扇贝整片冷白剪影（blob 填充），再叠 4 条长高光 + 4 条长折痕 taper 笔，用长弧交代褶的方向；笔数介于 flat 与 facet 之间。",
     "note": "4 个剪影 blob + 8 条长笔；不切受光/转折/遮挡面。"},
]

VARIANT_BY_NAME = {v["name"]: v for v in VARIANTS}


# ===========================================================================
# build / render / persist
# ===========================================================================
def build_variant(spec: Dict[str, Any], out_root: Path) -> Dict[str, Any]:
    name = spec["name"]
    p = Painter(version=name, parent_version="blank", width=W, height=H, origin=ORIGIN, seed=SEED)
    for layer in spec["layers"]:
        p.layer_create(layer, name=layer)
    _bg(p)
    spec["painter"](p)
    p.end_chapter()
    if p.chapters:
        p.chapters[0]["title"] = "01 暗场与区域起形"
    # ---- counts / timing (fixed time_scale = 1.0; T = sum(sample durations) + 220*N + 45*K + 300*S) ----
    strokes = [e for e in p.events if e.get("op") == "stroke"]
    by_layer: Dict[str, int] = {}
    for e in strokes:
        by_layer[e["layer"]] = by_layer.get(e["layer"], 0) + 1
    n_total = len(strokes)
    n_bg = by_layer.get("bg", 0)
    n_base = by_layer.get("skin_base", 0) if spec["region"] == "C2_wrist" else 0
    n_region = n_total - n_bg - n_base
    region_events = [e for e in strokes if e["layer"] not in (("bg", "skin_base") if spec["region"] == "C2_wrist" else ("bg",))]
    base_events = [e for e in strokes if e["layer"] == "skin_base"] if spec["region"] == "C2_wrist" else []
    bg_events = [e for e in strokes if e["layer"] == "bg"]
    K = sum(len(e["control_points"]) for e in strokes)
    S = count_switches(p.events)
    sample_count = sum(len(e["samples"]) for e in strokes)
    T_ms = estimate_duration_ms(p.events)
    T_region = estimate_duration_ms(region_events)
    T_base = estimate_duration_ms(base_events)
    T_bg = estimate_duration_ms(bg_events)
    mean_dur = sum(float(e["samples"][-1][3]) for e in strokes) / max(n_total, 1)
    mean_region_dur = (sum(float(e["samples"][-1][3]) for e in region_events) / max(len(region_events), 1)) if region_events else 0.0

    outdir = out_root / name
    outdir.mkdir(parents=True, exist_ok=True)
    extra = {
        "experiment": "C",
        "experiment_title": "C 类画法重构实验（M1.1）",
        "region": spec["region"],
        "region_zh": spec["region_zh"],
        "method": spec["method"],
        "method_family": spec["method_family"],
        "description": spec["desc"],
        "time_scale": TIME_SCALE,
        "T_formula": T_FORMULA,
        "n_total_strokes": n_total,
        "n_region_strokes": n_region,
        "n_base_strokes": n_base,
        "n_bg_strokes": n_bg,
        "strokes_by_layer": by_layer,
        "n_events": len(p.events),
        "T_ms": T_ms,
        "T_region_ms": T_region,
        "T_base_ms": T_base,
        "T_bg_ms": T_bg,
        "sample_count": sample_count,
        "mean_stroke_duration_ms": round(mean_dur, 2),
        "mean_region_stroke_duration_ms": round(mean_region_dur, 2),
        "control_point_count_K": K,
        "switches_S": S,
        "seed": SEED,
        "notes": spec["note"] + " 固定时间尺度 time_scale=1.0，采样时间戳为作者原始值；T_ms 为固定计时模型估计，不是真人实测时间。",
    }
    p.dump(outdir, notes=spec["note"], extra_meta=extra)
    # ---- cold replay from the written event log, from blank surfaces ----
    ev_read = read_events_jsonl(outdir / "events.jsonl")
    t0 = time.time()
    rgba = replay_events(W, H, ORIGIN, ev_read, background=None)
    replay_s = time.time() - t0
    Image.fromarray(rgba, mode="RGBA").save(outdir / "final.png")
    run = json.loads((outdir / "run.json").read_text())
    run.update({
        "events_sha256": sha256_file(outdir / "events.jsonl"),
        "final_png_sha256": sha256_file(outdir / "final.png"),
        "replay": {"from": "blank", "engine": "src.engine.replay_events (libmypaint)", "seconds": round(replay_s, 3),
                   "width": W, "height": H, "origin": [ORIGIN[0], ORIGIN[1]],
                   "n_events": len(ev_read), "n_strokes": sum(1 for e in ev_read if e.get("op") == "stroke")},
    })
    (outdir / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n")
    return {"name": name, "n_total": n_total, "n_region": n_region, "n_base": n_base, "n_bg": n_bg,
            "T_ms": T_ms, "T_region_ms": T_region, "samples": sample_count, "replay_s": round(replay_s, 2),
            "out": str(outdir)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="comma separated variant names")
    ap.add_argument("--out-root", default=str(ROOT / "runs"))
    args = ap.parse_args()
    out_root = Path(args.out_root)
    names = [n.strip() for n in args.only.split(",") if n.strip()] or [v["name"] for v in VARIANTS]
    for name in names:
        if name not in VARIANT_BY_NAME:
            raise SystemExit(f"unknown variant: {name}")
    for name in names:
        info = build_variant(VARIANT_BY_NAME[name], out_root)
        print(f"[{name}] total={info['n_total']} region={info['n_region']} base={info['n_base']} bg={info['n_bg']} "
              f"T={info['T_ms']:.1f}ms Trem={info['T_region_ms']:.1f}ms samples={info['samples']} replay={info['replay_s']}s")
    print("built", len(names), "variants ->", out_root)


if __name__ == "__main__":
    main()
