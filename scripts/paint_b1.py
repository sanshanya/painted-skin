#!/usr/bin/env python3
"""B1 structural rebuild (M1.1): hand / wrist / forearm / cuff / butterfly.

All marks are ordinary libmypaint stroke events generated from hand-authored
geometry; replay from blank surfaces yields the checkpoint images.  Nothing
here reads reference pixels at replay time.  The reference is used only by
the analysis scripts under reference/analysis and scripts/structure_metrics.py.

Usage:
  python3 scripts/paint_b1.py --stage final --out runs/B1
  python3 scripts/paint_b1.py --stage silhouette --out runs/B1_silhouette
  python3 scripts/paint_b1.py --stage skeleton --out runs/B1_skeleton
  python3 scripts/paint_b1.py --stage value --out runs/B1_value
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.paintlib import Painter  # noqa: E402
from src.engine import read_events_jsonl, replay_events  # noqa: E402
from PIL import Image  # noqa: E402

import paint_study as b0  # noqa: E402

W, H = 647, 1410
ORIGIN = (1080.0, 120.0)

# Palette (B1)
SKIN = "#f7e1e2"
SKIN_WARM = "#f9e6e5"
SKIN_PINK = "#f6dde0"
SKIN_DEEP = "#edcfd6"
SKIN_SHADE = "#d2a9bc"
SKIN_SHADE_DEEP = "#bf90a9"
SKIN_SHADE_COOL = "#bd9ab8"
SKIN_LIGHT = "#fff6f0"
SKIN_SPEC = "#fffbf8"
NAIL = "#8da4d6"
NAIL_LIGHT = "#bfd2f1"
NAIL_EDGE = "#6f86b6"
LINE = "#b58da9"
LINE_DARK = "#9f7b98"


# ---------------------------------------------------------------------------
# small geometry helpers
# ---------------------------------------------------------------------------
def _smooth_closed(points: Sequence[Sequence[float]], samples: int = 6) -> List[Tuple[float, float]]:
    pts = [(float(p[0]), float(p[1])) for p in points]
    n = len(pts)
    out: List[Tuple[float, float]] = []
    for i in range(n):
        p0, p1, p2, p3 = pts[(i - 1) % n], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        for k in range(samples):
            u = k / samples
            u2, u3 = u * u, u * u * u
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * u + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * u2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * u3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * u + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * u2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * u3)
            out.append((x, y))
    return out


def capsule(center: Sequence[Sequence[float]], widths: Sequence[float], base_cap: bool = True) -> List[Tuple[float, float]]:
    """Closed, rounded-tip silhouette of a tapered finger along a centreline."""
    n = len(center)
    left, right = [], []
    for i, (x, y) in enumerate(center):
        a = center[max(0, i - 1)]
        b = center[min(n - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        hw = widths[i] * 0.5
        left.append((x + nx * hw, y + ny * hw))
        right.append((x - nx * hw, y - ny * hw))
    poly: List[Tuple[float, float]] = list(left)
    # rounded tip
    x, y = center[-1]
    hw = widths[-1] * 0.5
    ang = math.atan2(center[-1][1] - center[-2][1], center[-1][0] - center[-2][0])
    for k in range(1, 7):
        a = ang + math.pi / 2 - math.pi * k / 7
        poly.append((x + math.cos(a) * hw, y + math.sin(a) * hw))
    poly += list(reversed(right))
    if base_cap:
        x, y = center[0]
        hw = widths[0] * 0.5
        ang0 = math.atan2(center[1][1] - center[0][1], center[1][0] - center[0][0])
        for k in range(1, 6):
            a = ang0 - math.pi / 2 - math.pi * k / 6
            poly.append((x + math.cos(a) * hw, y + math.sin(a) * hw))
    return poly


def strip(center: Sequence[Sequence[float]], widths: Sequence[float], lo: float, hi: float) -> List[Tuple[float, float]]:
    """Band along one side of a centreline.

    lo/hi are fractions of the half-width; positive = left normal
    (-ty, tx); negative = right normal.
    """
    n = len(center)
    a_side, b_side = [], []
    for i, (x, y) in enumerate(center):
        p = center[max(0, i - 1)]
        q = center[min(n - 1, i + 1)]
        tx, ty = q[0] - p[0], q[1] - p[1]
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        hw = widths[i] * 0.5
        a_side.append((x + nx * hw * lo, y + ny * hw * lo))
        b_side.append((x + nx * hw * hi, y + ny * hw * hi))
    return a_side + list(reversed(b_side))


def blob(p: Painter, layer: str, color: str, pts: Sequence[Sequence[float]], *,
         angle: float = 80.0, diameter: float = 46.0, opacity: float = 1.0,
         intent: str = "", spacing: float = 0.12, post_gap_ms: float = 34.0,
         smooth: bool = True, preset: str = "taper") -> None:
    """Fill a hand-authored closed shape with legal round-brush strokes.

    The taper preset renders a round dab; scanning a polygon with it gives a
    smooth, anti-aliased silhouette (flat dabs leave stair-steps on long
    curved edges, which is unacceptable for the hand).
    """
    p.fill_polygon(layer, color, [(float(x), float(y)) for x, y in pts], diameter=diameter,
                   angle_deg=angle, spacing_ratio=spacing, opacity=opacity,
                   intent=intent, smooth=smooth, smooth_samples=5,
                   post_gap_ms=post_gap_ms, speed_px_s=820.0, preset=preset)


def ellipse_pts(cx: float, cy: float, rx: float, ry: float, rot: float = 0.0, n: int = 24):
    r = math.radians(rot)
    cr, sr = math.cos(r), math.sin(r)
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    return out


# ---------------------------------------------------------------------------
# Hand / wrist / forearm geometry (local 647x1410)
# ---------------------------------------------------------------------------
# One continuous silhouette: palm -> wrist -> forearm.  No seam at the wrist.
PALM_FOREARM = [
    # left edge, wrist -> palm -> thenar -> thumb web
    (384, 880), (381, 862), (376, 842), (367, 822), (354, 806), (341, 790), (329, 770),
    (318, 748), (311, 728), (304, 706), (303, 690), (306, 668), (313, 648), (323, 631),
    (340, 610), (365, 592), (395, 578), (425, 568),
    # top web boundary under the fingers
    (445, 578), (458, 594), (475, 604), (495, 606), (507, 596), (508, 580),
    (503, 566), (505, 550), (516, 538), (523, 520), (520, 500), (513, 480),
    (505, 458), (507, 446), (516, 444), (526, 456), (533, 474), (537, 498),
    (542, 524), (545, 550), (544, 574), (540, 596), (536, 618), (532, 638),
    # right edge, palm -> wrist -> forearm (measured: 515 @700, 505 @760, 500 @800)
    (528, 655), (522, 672), (517, 690), (514, 706), (511, 724), (508, 742),
    (505, 760), (503, 778), (501, 800), (502, 820), (510, 842), (516, 862),
    (522, 884), (531, 906),
    (541, 930), (552, 955), (561, 980), (571, 1008), (581, 1040), (590, 1070),
    (600, 1098), (611, 1128), (621, 1158), (631, 1188), (640, 1218), (647, 1255),
    (647, 1410),
    # bottom, with corner guards so the closed spline does not overshoot the frame edge
    (620, 1410), (560, 1410), (505, 1410), (480, 1410), (476, 1398),
    # left edge, forearm bottom -> wrist
    (474, 1385), (468, 1355), (460, 1320), (453, 1285), (446, 1245), (441, 1210),
    (435, 1175), (430, 1140), (425, 1105), (420, 1075), (414, 1040), (408, 1000),
    (401, 960), (396, 930), (390, 902),
]

# Centre lines base -> tip; widths taper from knuckle to tip.
FINGERS = {
    "index": {
        "center": [(522, 458), (503, 432), (480, 404), (457, 379), (432, 355), (408, 333),
                   (385, 313), (363, 295), (341, 278), (322, 264), (307, 254)],
        "widths": [56, 53, 51, 48, 43, 39, 36, 32, 28, 22, 10],
        "color": SKIN_WARM, "side": -1,
        "intent": "食指：掌指关节宽、近节略鼓、PIP 收窄、远节向指尖收细",
    },
    "middle": {
        "center": [(524, 487), (495, 480), (463, 472), (432, 460), (402, 446), (370, 436),
                   (340, 430), (310, 428), (283, 427), (260, 429), (241, 432)],
        "widths": [56, 54, 51, 47, 44, 40, 37, 34, 30, 24, 10],
        "color": SKIN, "side": -1,
        "intent": "中指：掌指关节最宽，中节微鼓、远端收尖，整体略向上抬",
    },
    "ring": {
        "center": [(530, 546), (503, 541), (474, 535), (446, 528), (417, 521), (388, 515),
                   (358, 509), (329, 506), (302, 505), (278, 507), (260, 511)],
        "widths": [54, 51, 48, 45, 42, 40, 36, 32, 27, 21, 9],
        "color": SKIN_WARM, "side": -1,
        "intent": "无名指：从指根斜向左上，中节微拱、PIP 处折下，与中指留出负形",
    },
    "little": {
        "center": [(516, 590), (491, 588), (464, 589), (436, 591), (408, 595), (381, 598),
                   (356, 600), (337, 600), (322, 601)],
        "widths": [48, 46, 43, 40, 36, 32, 27, 21, 9],
        "color": SKIN_PINK, "side": -1,
        "intent": "小指：最短最细，从无名指下缘后方探出，指尖略向下",
    },
}

THUMB_CENTER = [(348, 650), (343, 620), (338, 590), (334, 560), (330, 528), (327, 496),
                (324, 468), (322, 445), (323, 428)]
THUMB_WIDTHS = [70, 64, 58, 54, 51, 49, 47, 45, 42]


def draw_hand_base(p: Painter, mono: bool = False) -> None:
    """Single-tone structural block-in: thumb, continuous palm/forearm, four fingers."""
    # thumb first (behind palm and fingers)
    blob(p, "skin_base", SKIN if mono else SKIN_DEEP, capsule(THUMB_CENTER, THUMB_WIDTHS), angle=88, diameter=32,
         spacing=0.08, intent="拇指柱：起于掌根后方，向上伸到食指/中指根部之后（先画后层）")
    # continuous palm + wrist + forearm silhouette, scanned along the arm axis
    blob(p, "skin_base", SKIN, _smooth_closed(PALM_FOREARM, 4), angle=87, diameter=54,
         spacing=0.075, intent="掌—腕—前臂连续剪影：腕口 136px，向下外扩到 173px，无横向接缝")
    # fingers from back to front: little, ring, middle, index
    for name in ("little", "ring", "middle", "index"):
        f = FINGERS[name]
        blob(p, "skin_base", SKIN if mono else f["color"], capsule(f["center"], f["widths"]), angle=math.degrees(
            math.atan2(f["center"][-1][1] - f["center"][0][1], f["center"][-1][0] - f["center"][0][0])),
            diameter=20, spacing=0.08, intent=f["intent"])


def draw_hand_value(p: Painter) -> None:
    """Major shadow / light planes only (no nails, no fine lines, no decorations)."""
    # ---- palm / wrist / forearm form shadows ----
    # thenar / left-side broad shadow
    blob(p, "skin_shade", SKIN_SHADE, [(304, 660), (303, 690), (304, 706), (311, 728), (318, 748), (329, 770),
                                      (341, 790), (354, 806), (367, 822), (376, 842), (381, 862), (385, 880),
                                      (392, 900), (405, 890), (428, 858), (407, 824), (390, 788), (369, 748),
                                      (357, 706), (356, 668), (346, 644), (325, 640)],
         angle=60, diameter=44, opacity=0.62, intent="大鱼际与掌左缘的宽暗面：顺拇指根到腕骨，交代掌的厚度")
    # cast shadow under index/middle web
    blob(p, "skin_shade", SKIN_SHADE, [(492, 462), (506, 478), (509, 498), (497, 520), (468, 540), (430, 558),
                                      (392, 576), (365, 588), (348, 580), (362, 558), (396, 532), (436, 504),
                                      (470, 480)],
         angle=140, diameter=36, opacity=0.72, intent="食指/中指指根投在掌背上的斜向影子：从指缝向左下切")
    # cast shadow under ring finger
    blob(p, "skin_shade", SKIN_SHADE, [(500, 548), (513, 560), (514, 578), (500, 600), (468, 622), (430, 642),
                                      (392, 658), (362, 664), (350, 652), (378, 626), (416, 602), (456, 578),
                                      (482, 560)],
         angle=142, diameter=34, opacity=0.74, intent="无名指投在掌心的长影：上缘贴指根，下缘虚化")
    # cast shadow under little finger
    blob(p, "skin_shade", SKIN_SHADE, [(498, 590), (516, 600), (520, 618), (506, 640), (478, 660), (442, 680),
                                      (408, 698), (380, 708), (364, 698), (392, 676), (426, 654), (462, 632),
                                      (486, 612)],
         angle=146, diameter=32, opacity=0.70, intent="小指投下的短影：与无名指影分开，说明两指的层次")
    # lower palm / heel of hand turning into the wrist
    blob(p, "skin_shade", SKIN_SHADE_COOL, [(368, 752), (400, 742), (432, 756), (458, 782), (482, 800),
                                           (498, 830), (492, 858), (470, 866), (442, 840), (412, 812),
                                           (380, 786)],
         angle=125, diameter=36, opacity=0.42, intent="掌根向腕部转折的冷紫灰暗面：把掌背与腕骨分开")
    # wrist ring shadow (soft, not a seam)
    blob(p, "skin_shade", SKIN_SHADE_COOL, [(391, 886), (418, 896), (449, 900), (482, 898), (510, 890),
                                           (524, 900), (519, 918), (493, 928), (455, 932), (417, 924), (392, 910)],
         angle=8, diameter=20, opacity=0.26, intent="腕横纹的柔影：一条窄的冷色折面，不画成腕带")
    # ---- forearm cylinder: left turning shadow, right inner shade ----
    blob(p, "skin_shade", "#d6b0c2", [(388, 900), (398, 950), (408, 1000), (416, 1050), (424, 1100), (429, 1150),
                                      (436, 1200), (442, 1250), (451, 1300), (463, 1350), (474, 1410),
                                      (542, 1410), (526, 1330), (512, 1250), (497, 1170), (483, 1100),
                                      (468, 1035), (452, 975), (437, 925), (420, 890)],
         angle=83, diameter=54, opacity=0.38, intent="前臂左侧大转折面：从腕骨一路向左下外扩，顺圆柱走")
    blob(p, "skin_shade", SKIN_SHADE_DEEP, [(388, 900), (398, 950), (408, 1000), (416, 1050), (424, 1100), (429, 1150),
                                           (436, 1200), (442, 1250), (451, 1300), (463, 1350), (474, 1410),
                                           (502, 1410), (495, 1330), (485, 1260), (472, 1190), (459, 1120),
                                           (447, 1050), (435, 990), (422, 940), (408, 900)],
         angle=83, diameter=30, opacity=0.34, intent="前臂左缘核心暗带：窄一层，压出外轮廓的圆度")
    blob(p, "skin_shade", "#d9b6c8", [(523, 886), (544, 930), (564, 980), (584, 1040), (604, 1100), (624, 1160),
                                      (640, 1218), (647, 1270), (647, 1410), (602, 1410), (592, 1310),
                                      (574, 1220), (552, 1130), (530, 1040), (510, 960), (496, 900)],
         angle=83, diameter=32, opacity=0.42, intent="前臂右缘内侧的反暗面：窄，保留右缘的冷色反光")
    # ---- finger shadow strips (turn of each cylinder) ----
    for name in ("index", "middle", "ring", "little"):
        f = FINGERS[name]
        c, w = f["center"], f["widths"]
        blob(p, "skin_shade", "#dfbcc9" if name != "little" else "#dcb7c5",
             strip(c, w, -0.95, -0.15), angle=70, diameter=15, opacity=0.78,
             intent=f"{name} 下缘/背光侧：沿指骨方向的窄暗面，交代圆柱转折")
        # knuckle pads (PIP / DIP) slightly darker
        if name == "index":
            kp = [(432, 355), (415, 343)]
        elif name == "middle":
            kp = [(434, 461), (398, 446)]
        elif name == "ring":
            kp = [(447, 553), (415, 555)]
        else:
            kp = [(436, 580), (404, 582)]
        for kx, ky in kp:
            blob(p, "skin_shade", "#dbb5c6", ellipse_pts(kx, ky, 15, 8, rot=-25 if name == "index" else 0),
                 angle=20, diameter=10, opacity=0.38, intent=f"{name} 指节转折处的浅暗面")
    # ---- highlights: palm, wrist, fingers, forearm ----
    blob(p, "skin_light", SKIN_LIGHT, [(420, 690), (452, 674), (484, 680), (502, 706), (492, 742), (466, 764),
                                     (432, 770), (404, 748), (398, 716)],
         angle=120, diameter=38, opacity=0.40, intent="掌背中央受光面：大块柔光，形状顺掌骨转")
    blob(p, "skin_light", SKIN_LIGHT, [(500, 812), (516, 830), (528, 860), (532, 886), (520, 896), (504, 878),
                                     (496, 850), (490, 830)],
         angle=100, diameter=24, opacity=0.58, intent="掌右缘受光：窄亮带，贴住外轮廓")
    blob(p, "skin_light", SKIN_LIGHT, [(438, 868), (462, 870), (488, 880), (498, 894), (478, 902), (452, 896),
                                     (432, 884)],
         angle=15, diameter=20, opacity=0.52, intent="腕骨上的小提亮：让腕部有骨点，不是直筒")
    # finger highlight strips on the light-facing side
    for name in ("index", "middle", "ring", "little"):
        f = FINGERS[name]
        c, w = f["center"], f["widths"]
        blob(p, "skin_light", SKIN_SPEC if name in ("index", "middle") else SKIN_LIGHT,
             strip(c, w, 0.30, 0.82), angle=70, diameter=9, opacity=0.58,
             intent=f"{name} 上缘受光：窄亮带，只贴受光侧，不画成第二道轮廓")
    # forearm light: broad plane + narrow specular + cold rim
    blob(p, "skin_light", SKIN_LIGHT, [(464, 940), (500, 928), (520, 970), (538, 1040), (558, 1120), (580, 1200),
                                     (600, 1280), (612, 1350), (600, 1400), (560, 1410), (552, 1320),
                                     (538, 1230), (516, 1140), (494, 1060), (474, 990)],
         angle=82, diameter=44, opacity=0.56, intent="前臂中右部受光面：从腕向下的长条柔光")
    blob(p, "skin_light", SKIN_SPEC, [(497, 965), (512, 1002), (530, 1060), (550, 1130), (570, 1200),
                                     (588, 1270), (600, 1330), (610, 1380), (594, 1400), (578, 1320),
                                     (562, 1230), (542, 1140), (521, 1050), (505, 988)],
         angle=82, diameter=13, opacity=0.66, intent="前臂高光脊：一条窄而长的亮带，顺圆柱轴")
    blob(p, "skin_light", "#f6e9f7", [(600, 1110), (618, 1150), (632, 1195), (644, 1240), (647, 1270),
                                     (647, 1320), (632, 1300), (616, 1230), (604, 1170)],
         angle=80, diameter=14, opacity=0.48, intent="前臂右缘的冷粉反光：把外轮廓从暗场里切出来")


def draw_hand_details(p: Painter) -> None:
    """Nails, selective silhouette contour, knuckle creases, tendons, ring, cords."""
    # ---- nails: elongated, aligned with the distal phalanx ----
    nail_specs = {"index": (307, 254), "middle": (241, 432), "ring": (260, 511), "little": (322, 602)}
    for name, (tx, ty) in nail_specs.items():
        f = FINGERS[name]
        c = f["center"]
        px, py = c[-2]
        dx, dy = tx - px, ty - py
        ln = math.hypot(dx, dy) or 1.0
        ux, uy = dx / ln, dy / ln
        nx, ny = -uy, ux
        L = {"index": 44, "middle": 42, "ring": 38, "little": 30}[name]
        Wn = {"index": 12.5, "middle": 12.5, "ring": 12.0, "little": 9.5}[name]
        # nail plate: base (cuticle) -> rounded tip
        plate = [
            (tx - ux * L + nx * Wn * 0.42, ty - uy * L + ny * Wn * 0.42),
            (tx - ux * L * 0.55 + nx * Wn * 0.60, ty - uy * L * 0.55 + ny * Wn * 0.60),
            (tx - ux * 2 + nx * Wn * 0.48, ty - uy * 2 + ny * Wn * 0.48),
            (tx + ux * 2, ty + uy * 2),
            (tx - ux * 2 - nx * Wn * 0.48, ty - uy * 2 - ny * Wn * 0.48),
            (tx - ux * L * 0.55 - nx * Wn * 0.60, ty - uy * L * 0.55 - ny * Wn * 0.60),
            (tx - ux * L - nx * Wn * 0.42, ty - uy * L - ny * Wn * 0.42),
        ]
        blob(p, "details", NAIL, plate, angle=math.degrees(math.atan2(uy, ux)), diameter=7,
             opacity=0.94, intent=f"{name} 指甲：沿远节指骨轴拉长，甲面为冷蓝紫")
        # inner translucent lighter plate
        plate_l = [(tx - ux * L * 0.82 + nx * Wn * 0.18, ty - uy * L * 0.82 + ny * Wn * 0.18),
                   (tx - ux * L * 0.50 + nx * Wn * 0.30, ty - uy * L * 0.50 + ny * Wn * 0.30),
                   (tx - ux * 4 + nx * Wn * 0.22, ty - uy * 4 + ny * Wn * 0.22),
                   (tx - ux * 4 - nx * Wn * 0.22, ty - uy * 4 - ny * Wn * 0.22),
                   (tx - ux * L * 0.50 - nx * Wn * 0.30, ty - uy * L * 0.50 - ny * Wn * 0.30),
                   (tx - ux * L * 0.82 - nx * Wn * 0.18, ty - uy * L * 0.82 - ny * Wn * 0.18)]
        blob(p, "details", NAIL_LIGHT, plate_l, angle=math.degrees(math.atan2(uy, ux)), diameter=5,
             opacity=0.55, intent=f"{name} 甲面透光：靠甲根浅、甲尖深")
        # specular streak
        p.stroke("details", "taper", "#eff7ff", 2.6,
                 [(tx - ux * L * 0.72 + nx * Wn * 0.12, ty - uy * L * 0.72 + ny * Wn * 0.12),
                  (tx - ux * L * 0.38 + nx * Wn * 0.20, ty - uy * L * 0.38 + ny * Wn * 0.20),
                  (tx - ux * L * 0.16 + nx * Wn * 0.10, ty - uy * L * 0.16 + ny * Wn * 0.10)],
                 opacity=0.82, post_gap_ms=36, intent=f"{name} 甲面高光：窄亮带，顺甲长轴")
        # cuticle / free edge
        p.stroke("details", "taper", NAIL_EDGE, 1.8,
                 [(tx - ux * L + nx * Wn * 0.42, ty - uy * L + ny * Wn * 0.42),
                  (tx - ux * (L + 2) + nx * Wn * 0.15, ty - uy * (L + 2) + ny * Wn * 0.15),
                  (tx - ux * (L + 1) - nx * Wn * 0.22, ty - uy * (L + 1) - ny * Wn * 0.22),
                  (tx - ux * L - nx * Wn * 0.42, ty - uy * L - ny * Wn * 0.42)],
                 opacity=0.65, post_gap_ms=34, intent=f"{name} 甲缘：贴着甲根的一小道深线")
    # ---- selective silhouette contour (heavier on shadow side, broken) ----
    # forearm left edge
    p.stroke("details", "taper", LINE, 3.4,
             [(390, 900), (398, 950), (408, 1000), (416, 1050), (424, 1100), (429, 1150), (436, 1200),
              (442, 1250), (451, 1300), (463, 1350), (474, 1410)],
             opacity=0.60, post_gap_ms=36, intent="前臂左缘：一条顺着外扩弧度的轮廓线，断开不描满")
    # forearm right edge (cool)
    p.stroke("details", "taper", "#b78fac", 2.8,
             [(519, 882), (531, 906), (541, 930), (552, 955), (561, 980), (571, 1008), (581, 1040),
              (590, 1070), (600, 1098), (611, 1128), (621, 1158), (631, 1188), (640, 1218), (647, 1255)],
             opacity=0.55, post_gap_ms=36, intent="前臂右缘：冷色细轮廓，贴外缘")
    # palm left / thumb web
    p.stroke("details", "taper", LINE, 2.8,
             [(318, 650), (311, 680), (306, 704), (306, 720), (311, 740), (320, 762), (332, 784),
              (345, 804), (358, 822), (370, 842), (378, 862), (384, 882)],
             opacity=0.55, post_gap_ms=36, intent="掌左缘：从拇指根到腕骨的剪影线")
    # finger silhouette lines: only the lower/back edge, short and tapered
    for name in ("index", "middle", "ring", "little"):
        f = FINGERS[name]
        c, w = f["center"], f["widths"]
        # lower edge polyline = right normal
        edge = []
        for i in range(0, len(c), 2):
            p0 = c[max(0, i - 1)]
            p1 = c[min(len(c) - 1, i + 1)]
            tx, ty = p1[0] - p0[0], p1[1] - p0[1]
            ln = math.hypot(tx, ty) or 1.0
            nx, ny = ty / ln, -tx / ln  # right normal (negative left)
            edge.append((c[i][0] + nx * w[i] * 0.47, c[i][1] + ny * w[i] * 0.47))
        p.stroke("details", "taper", LINE, 2.6, edge[:max(3, len(edge) - 1)], opacity=0.62,
                 post_gap_ms=34, intent=f"{name} 下缘剪影：只在背光边加重，不描整圈")
    # ---- knuckle creases (short, only at joints) ----
    creases = [
        ("index", 4, "食指 PIP 折纹"), ("index", 6, "食指 DIP 折纹"),
        ("middle", 4, "中指 PIP 折纹"), ("middle", 6, "中指 DIP 折纹"),
        ("ring", 4, "无名指 PIP 折纹"), ("little", 3, "小指 PIP 折纹"),
    ]
    for name, idx, intent in creases:
        f = FINGERS[name]
        c = f["center"]
        x, y = c[idx]
        p0, p1 = c[idx - 1], c[idx + 1]
        tx, ty = p1[0] - p0[0], p1[1] - p0[1]
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        p.stroke("details", "taper", "#b68da7", 2.2,
                 [(x + nx * 10, y + ny * 10), (x - nx * 2 + 1, y - ny * 2 + 1), (x - nx * 11, y - ny * 11)],
                 opacity=0.52, post_gap_ms=32, intent=intent + "：短弧，只落在关节处")
    # ---- palm creases / tendons (very light, broken) ----
    p.stroke("details", "taper", "#c49bb1", 2.4,
             [(414, 690, 0.2), (444, 706, 0.6), (470, 730, 0.6), (486, 760, 0.35)],
             opacity=0.45, post_gap_ms=34, intent="掌背浅腱线：从指根向腕部收，轻而下沉")
    p.stroke("details", "taper", "#c49bb1", 2.0,
             [(402, 760, 0.2), (432, 778, 0.55), (460, 802, 0.5), (478, 828, 0.3)],
             opacity=0.42, post_gap_ms=34, intent="第二道掌背腱线：与第一道略成扇形")
    p.stroke("details", "taper", "#b991ad", 2.4,
             [(422, 900, 0.2), (450, 906, 0.6), (478, 902, 0.55), (500, 892, 0.3)],
             opacity=0.50, post_gap_ms=34, intent="腕横纹：短而浅，只交代腕骨转折")
    p.stroke("details", "taper", "#c09ab0", 2.0,
             [(404, 946, 0.15), (432, 952, 0.52), (462, 948, 0.48), (484, 938, 0.25)],
             opacity=0.40, post_gap_ms=34, intent="腕下第二道短折纹：错开，不平行")
    # ---- thin cords crossing the forearm ----
    p.stroke("details", "taper", "#d9def4", 3.0,
             [(430, 1078, 0.25), (465, 1102, 0.72), (505, 1136, 0.8), (548, 1172, 0.7), (590, 1204, 0.45)],
             opacity=0.78, post_gap_ms=38, intent="细绳 1：斜向跨过前臂，冷白高光")
    p.stroke("details", "taper", "#aeb9dc", 1.6,
             [(432, 1084, 0.2), (467, 1108, 0.55), (507, 1142, 0.6), (550, 1178, 0.5), (588, 1210, 0.25)],
             opacity=0.62, post_gap_ms=34, intent="细绳 1 的下缘暗线：让绳有厚度")
    p.stroke("details", "taper", "#dce2f5", 2.6,
             [(458, 1200, 0.2), (488, 1178, 0.66), (520, 1150, 0.74), (552, 1124, 0.62), (582, 1104, 0.4)],
             opacity=0.74, post_gap_ms=38, intent="细绳 2：与第一道交叉，交点落在前臂中段")
    p.stroke("details", "taper", "#9ca9cf", 1.5,
             [(460, 1206, 0.2), (490, 1184, 0.5), (522, 1156, 0.55), (554, 1130, 0.45), (580, 1110, 0.25)],
             opacity=0.58, post_gap_ms=34, intent="细绳 2 的暗线")
    # small bead at cord crossing
    blob(p, "details", "#e8eefc", ellipse_pts(500, 1166, 5.2, 5.2), angle=40, diameter=5, opacity=0.95,
         intent="两绳交点的小珠：冷白亮点")
    # ---- ring on ring finger ----
    p.stroke("details", "taper", "#91a4cf", 4.2,
             [(495, 537, 0.25), (500, 544, 0.7), (506, 553, 0.66), (509, 562, 0.35)],
             opacity=0.9, post_gap_ms=36, intent="无名指戒圈：绕指一周的冷银细带")
    p.stroke("details", "taper", "#f4f6ff", 2.2,
             [(498, 542, 0.3), (503, 548, 0.88), (506, 554, 0.66)],
             opacity=0.88, post_gap_ms=34, intent="戒圈高光：一小段银白")


# ---------------------------------------------------------------------------
# Butterfly (four membrane wings first, then veins / core / tail)
# ---------------------------------------------------------------------------
def paint_butterfly_b1(p: Painter) -> None:
    """Four membrane wings (pointed, asymmetric), then veins, luminous core, tail."""
    p.begin_chapter("青蓝蝴蝶：翼膜与翼脉", stage="7 环境与空间", group="butterfly")
    # ---- four wing membranes, back to front ----
    LL = [(338, 200), (320, 212), (298, 232), (276, 254), (258, 278), (246, 300), (252, 318),
          (270, 326), (294, 323), (312, 308), (328, 284), (340, 252), (346, 224)]
    UL = [(340, 202), (314, 178), (286, 146), (258, 110), (230, 70), (205, 32), (182, 0),
          (230, 0), (290, 0), (336, 0), (350, 36), (366, 76), (372, 112), (368, 150),
          (356, 180), (350, 198)]
    UR = [(350, 198), (352, 165), (360, 128), (374, 92), (390, 58), (408, 24), (420, 6),
          (436, 0), (464, 0), (476, 22), (482, 52), (482, 82), (474, 112), (458, 138),
          (440, 158), (420, 176), (398, 192), (374, 202)]
    LR = [(362, 206), (400, 204), (440, 208), (482, 216), (525, 228), (568, 240), (605, 252),
          (632, 274), (620, 280), (590, 275), (555, 274), (520, 279), (484, 282), (450, 275),
          (416, 260), (388, 240), (366, 222)]
    for poly, col, ang, dia, intent in [
        (LL, "#1b9fda", 58, 26, "左下翼膜：小块，先立整片边界"),
        (UL, "#1aa6de", 108, 38, "左上翼膜：长叶形，翼尖在上缘收成细尾，不像花瓣"),
        (UR, "#1aa9e2", 102, 42, "右上翼膜：最宽大，顶缘平收、右缘外鼓，先立完整剪影"),
        (LR, "#19a4dd", 13, 32, "右下翼膜：从翼根向右拖长，尾尖收细"),
    ]:
        blob(p, "butterfly", col, _smooth_closed(poly, 5), angle=ang, diameter=dia, opacity=0.97,
             spacing=0.09, intent=intent)
    # ---- translucent inner membranes (offset toward the root / leading edge) ----
    UL_in = [(342, 190), (316, 166), (290, 136), (264, 104), (240, 68), (220, 34), (214, 12),
             (250, 10), (300, 14), (334, 38), (352, 76), (360, 116), (356, 152), (346, 180)]
    UR_in = [(358, 188), (366, 156), (380, 118), (398, 82), (416, 52), (434, 34), (448, 36),
             (462, 58), (470, 88), (468, 118), (454, 144), (434, 166), (410, 182), (380, 194), (368, 198)]
    LR_in = [(368, 214), (404, 212), (444, 216), (484, 224), (524, 234), (562, 246), (592, 258),
             (570, 262), (534, 263), (498, 268), (460, 265), (426, 254), (394, 238)]
    LL_in = [(340, 210), (318, 232), (296, 258), (276, 284), (264, 300), (278, 312), (298, 304),
             (316, 282), (330, 252), (342, 224)]
    for poly, col, op, ang, dia, intent in [
        (UL_in, "#45d3f3", 0.90, 108, 28, "左上翼的透光内层：靠翼根更亮，外缘留深青边"),
        (UR_in, "#5fe2f9", 0.92, 102, 32, "右上翼的透光内层：冷青到冰蓝的过渡主体"),
        (LR_in, "#43d2f2", 0.90, 13, 24, "右下翼内层：沿翼脉方向铺亮，外缘仍深"),
        (LL_in, "#49d9f5", 0.90, 58, 18, "左下翼内层：小亮面托住翼根"),
    ]:
        blob(p, "butterfly", col, _smooth_closed(poly, 5), angle=ang, diameter=dia, opacity=op,
             spacing=0.12, intent=intent)
    # ---- brightest cores: near root + leading edges, never flooding the wing ----
    cores = [
        ([(350, 188), (348, 150), (350, 110), (360, 74), (376, 44), (388, 54), (388, 88), (378, 128), (366, 164), (356, 190)],
         "#c8fbff", 0.78, 104, 26, "右上翼靠翼根的冰白亮核：发光集中在根部"),
        ([(376, 190), (398, 162), (424, 132), (446, 112), (458, 126), (446, 152), (422, 174), (396, 190)],
         "#9cf4ff", 0.70, 126, 20, "右上翼前缘亮带：沿翼缘弧度走，不越过翼脉"),
        ([(332, 186), (310, 162), (288, 134), (270, 102), (260, 74), (276, 84), (298, 114), (320, 146), (338, 174)],
         "#d6fdff", 0.64, 112, 18, "左上翼靠翼根的亮带：只提一条，保留翼尖的深青"),
        ([(366, 216), (402, 220), (442, 228), (484, 238), (522, 248), (546, 256), (516, 256), (478, 252), (438, 244), (402, 234)],
         "#aaf7ff", 0.64, 15, 16, "右下翼前缘亮带：沿翼脉走向，不是放射花瓣"),
    ]
    for poly, col, op, ang, dia, intent in cores:
        blob(p, "butterfly", col, _smooth_closed(poly, 5), angle=ang, diameter=dia, opacity=op,
             spacing=0.13, intent=intent)
    # ---- thin wing rims ----
    for pts, col, dia, op, intent in [
        ([(182, 0), (205, 32), (230, 70), (258, 110), (286, 146), (314, 178), (340, 202)], "#72ecfb", 2.2, 0.80,
         "左上翼外缘冷光边：贴着翼尖到翼根"),
        ([(420, 6), (408, 24), (390, 58), (374, 92), (360, 128), (352, 165), (350, 198)], "#2aa9de", 2.6, 0.80,
         "右上翼左缘深青细边：和背景分开"),
        ([(464, 0), (476, 22), (482, 52), (482, 82), (474, 112), (458, 138), (440, 158), (420, 176), (398, 192)], "#9bf6ff", 2.0, 0.78,
         "右上翼右缘高光：只勾最亮的一侧"),
        ([(632, 274), (620, 280), (590, 275), (555, 274), (520, 279), (484, 282), (450, 275), (416, 260), (388, 240)], "#1659b8", 3.0, 0.82,
         "右下翼下缘深蓝收边：把翼形从暗场里切出来"),
        ([(366, 222), (388, 240), (416, 260), (450, 275), (484, 282)], "#57def5", 1.6, 0.58,
         "右下翼下缘内侧的青色反光：窄，不抢边"),
        ([(632, 274), (605, 252), (568, 240), (525, 228), (482, 216), (440, 208), (400, 204), (362, 206)], "#70eaff", 1.9, 0.74,
         "右下翼上缘冷光：细而亮，顺翼膜边界"),
        ([(246, 300), (252, 318), (270, 326), (294, 323), (312, 308), (328, 284), (340, 252)], "#1d86c8", 2.4, 0.80,
         "左下翼下缘：小块翼膜的收边"),
        ([(338, 200), (328, 170), (330, 140), (340, 110), (352, 84), (360, 60)], "#52d6f2", 1.6, 0.52,
         "两片上翼之间的折痕：从翼根向上挑，交代翼根结构"),
    ]:
        p.stroke("butterfly", "taper", col, dia, pts, opacity=op, post_gap_ms=36, intent=intent)
    # ---- fine venation: dark blue lines from root outward, thin ----
    veins = [
        ([(340, 198), (306, 164), (276, 126), (246, 84), (218, 40), (202, 10)], 2.8,
         "左上翼主脉：从翼根向外上放射"),
        ([(342, 194), (324, 154), (312, 110), (308, 64), (314, 24)], 2.2,
         "左上翼第二主脉：偏内侧，指向上缘"),
        ([(352, 196), (370, 156), (388, 112), (402, 68), (416, 27), (424, 10)], 3.0,
         "右上翼主脉：从翼根指向右上翼尖"),
        ([(360, 198), (386, 170), (416, 142), (446, 119), (466, 102)], 2.4,
         "右上翼前缘脉：向右侧翼尖放射"),
        ([(374, 202), (408, 192), (442, 176), (466, 152), (474, 124)], 2.0,
         "右上翼后缘脉：分出扇区"),
        ([(366, 208), (407, 207), (448, 211), (490, 220), (534, 232), (578, 246), (610, 260), (630, 274)], 2.7,
         "右下翼主脉：沿长轴直达尾尖"),
        ([(372, 216), (406, 236), (446, 252), (490, 264), (536, 266), (574, 262), (604, 268)], 2.0,
         "右下翼下分脉：托住翼缘弧度"),
        ([(338, 202), (326, 236), (306, 270), (284, 300), (262, 318)], 2.0,
         "左下翼主脉：短而清楚，指向左下翼尖"),
        ([(350, 190), (364, 154), (378, 118), (390, 88)], 1.8,
         "右上翼细支脉：从亮核旁分出"),
        ([(364, 196), (392, 180), (420, 166), (442, 150)], 1.6,
         "右上翼横向细脉：连接两条主脉"),
        ([(368, 192), (390, 160), (410, 126), (428, 96)], 1.5,
         "右上翼内部细脉：把亮区分成三片透光叶"),
        ([(420, 232), (456, 240), (494, 250), (530, 256), (560, 258)], 1.6,
         "右下翼内部细脉：顺着长翼分出小扇区"),
    ]
    for pts, dia, intent in veins:
        p.stroke("butterfly", "taper", "#2462bf", dia, pts, opacity=0.66, post_gap_ms=28, intent=intent)
    # pale highlight beside selected main veins
    for pts, dia, intent in [
        ([(344, 198), (314, 168), (290, 130), (268, 86), (252, 44)], 1.4, "左上翼主脉旁的冰蓝高光"),
        ([(356, 198), (374, 158), (392, 114), (406, 72), (420, 32)], 1.4, "右上翼主脉旁的冰蓝高光"),
        ([(372, 211), (414, 212), (456, 216), (496, 226), (538, 238)], 1.2, "右下翼主脉旁的亮边"),
    ]:
        p.stroke("butterfly", "taper", "#c7fbff", dia, pts, opacity=0.58, post_gap_ms=26, intent=intent)
    # ---- body, tail, antennae ----
    p.stroke("butterfly", "taper", "#134a9f", 10,
             [(326, 184), (346, 198), (372, 208), (402, 214), (434, 216), (468, 212), (500, 214)],
             opacity=0.92, post_gap_ms=38, intent="深蓝胸腹：细长一条，从两对翼的交点向右下收")
    p.stroke("butterfly", "taper", "#78e4f8", 3.0,
             [(334, 188), (352, 197), (378, 205), (406, 209), (438, 209)], opacity=0.78, post_gap_ms=32,
             intent="胸腹上的冰蓝亮脊")
    p.stroke("butterfly", "taper", "#1659b5", 4.6,
             [(500, 244), (536, 256), (572, 264), (602, 270), (626, 276), (636, 278)],
             opacity=0.88, post_gap_ms=34, intent="尾迹：一条细弧从右下翼尖拖出")
    p.stroke("butterfly", "taper", "#8cefff", 1.8,
             [(520, 250), (550, 258), (582, 266), (610, 273), (630, 277)], opacity=0.66, post_gap_ms=28,
             intent="尾迹高光：细银蓝一线")
    p.stroke("butterfly", "taper", "#174e9f", 1.7,
             [(328, 181), (314, 160), (298, 144), (282, 126), (270, 110)], opacity=0.64, post_gap_ms=28,
             intent="触角：从翼根向左上轻挑，细而短")
    p.stroke("butterfly", "taper", "#174e9f", 1.7,
             [(338, 179), (350, 158), (366, 142), (380, 128)], opacity=0.64, post_gap_ms=28,
             intent="第二根触角：向右上，与翼脉区分开")
    p.end_chapter()


# ---------------------------------------------------------------------------
# Cuff: 4 overlapping scalloped ruffle lobes with light / turn / valley shadow
# ---------------------------------------------------------------------------
def paint_cuff_b1(p: Painter) -> None:
    p.begin_chapter("白色褶边袖口：四组褶片", stage="5 衣物褶边", group="cuff")
    # under-skirt / dress ground
    blob(p, "cuff", "#ead8dd", [(0, 1040), (120, 1080), (220, 1160), (280, 1260), (310, 1410), (0, 1410)],
         angle=82, diameter=120, opacity=0.95, intent="裙料底色：左下淡粉灰，先定袖口下方的明度")
    blob(p, "cuff", "#f2dfe1", [(0, 1100), (60, 1160), (100, 1280), (110, 1410), (0, 1410)],
         angle=82, diameter=90, opacity=0.7, intent="裙料左侧透光：薄薄提亮")

    # --- lobe 1 (top/back ruffle) ---
    L1 = [(-10, 1010), (20, 900), (70, 862), (130, 846), (195, 852), (250, 876), (292, 916), (318, 958),
          (326, 994), (300, 1018), (255, 1028), (206, 1012), (160, 1004), (110, 1016), (62, 1040), (20, 1058)]
    blob(p, "cuff", "#e4e2ef", _smooth_closed(L1, 5), angle=20, diameter=52, opacity=1.0,
         intent="第 1 组褶片：最上层的翻卷，先立受光面的大形")
    # its shadowed underside (turn face)
    blob(p, "cuff", "#b9b8d4", _smooth_closed([(18, 1010), (60, 1018), (110, 1000), (160, 990), (205, 998), (250, 1012), (292, 1000), (320, 984),
                                               (318, 1014), (284, 1040), (238, 1048), (192, 1034), (144, 1024), (92, 1038), (44, 1054)], 5),
         angle=15, diameter=34, opacity=0.82, intent="第 1 组的下翻转折面：冷灰紫，压在亮面下缘")
    # crest highlight
    blob(p, "cuff", "#ffffff", _smooth_closed([(48, 892), (95, 866), (146, 856), (196, 864), (238, 886), (270, 920), (250, 926), (214, 900), (170, 886), (122, 886), (80, 906)], 5),
         angle=20, diameter=18, opacity=0.75, intent="第 1 组褶脊的高光：窄亮带，顺翻卷弧度")
    # --- lobe 2 (middle left ruffle, scalloped) ---
    L2 = [(-15, 1062), (35, 1038), (88, 1032), (140, 1044), (188, 1068), (232, 1100), (270, 1136), (292, 1170),
          (282, 1202), (246, 1210), (204, 1192), (164, 1176), (122, 1170), (78, 1166), (36, 1160), (-15, 1150)]
    blob(p, "cuff", "#f1edf5", _smooth_closed(L2, 5), angle=28, diameter=52, opacity=1.0,
         intent="第 2 组褶片：叠在第 1 组下方，受光面偏冷白")
    blob(p, "cuff", "#c7c3dd", _smooth_closed([(0, 1132), (42, 1142), (86, 1140), (130, 1134), (172, 1144), (212, 1164), (248, 1184), (280, 1198),
                                              (260, 1214), (218, 1214), (174, 1198), (130, 1184), (86, 1182), (42, 1180), (4, 1174)], 5),
         angle=22, diameter=34, opacity=0.82, intent="第 2 组的褶谷暗面：沿扇贝下缘走，把两片褶分开")
    blob(p, "cuff", "#ffffff", _smooth_closed([(16, 1076), (58, 1054), (104, 1052), (150, 1068), (190, 1094), (224, 1126), (206, 1130), (172, 1106), (132, 1088), (90, 1082), (48, 1094)], 5),
         angle=26, diameter=17, opacity=0.72, intent="第 2 组褶脊高光：只提最靠上的一小条")
    # --- lobe 3 (right/forward ruffle) ---
    L3 = [(250, 1008), (300, 1014), (344, 1042), (378, 1082), (404, 1126), (414, 1168), (398, 1204), (360, 1218),
          (324, 1204), (300, 1174), (284, 1138), (268, 1100), (250, 1062)]
    blob(p, "cuff", "#e9e6f2", _smooth_closed(L3, 5), angle=55, diameter=44, opacity=1.0,
         intent="第 3 组褶片：袖口右侧向前翻出的一片，先立完整扇贝形")
    blob(p, "cuff", "#b7b5d2", _smooth_closed([(266, 1008), (300, 1034), (326, 1072), (350, 1116), (372, 1160), (392, 1192), (360, 1210), (330, 1186),
                                              (312, 1148), (294, 1108), (274, 1068), (252, 1038)], 5),
         angle=58, diameter=30, opacity=0.78, intent="第 3 组的内侧转折：冷灰紫，交代它压在谁上面")
    blob(p, "cuff", "#ffffff", _smooth_closed([(322, 1044), (348, 1072), (372, 1108), (390, 1146), (400, 1174), (384, 1178), (368, 1146), (346, 1108), (324, 1072)], 5),
         angle=58, diameter=15, opacity=0.78, intent="第 3 组褶脊高光：窄白带，顺着翻卷边")
    # --- lobe 4 (front lower drape / long skirt folds) ---
    L4 = [(0, 1188), (60, 1180), (120, 1190), (178, 1210), (236, 1242), (286, 1280), (326, 1326), (354, 1380),
          (362, 1410), (0, 1410)]
    blob(p, "cuff", "#e4dfee", _smooth_closed(L4, 5), angle=70, diameter=64, opacity=1.0,
         intent="第 4 组垂褶：最前面的大片裙料，先铺冷白灰底")
    # long highlight folds
    for pts, wid, col, op, intent in [
        ([(280, 1120), (315, 1180), (352, 1250), (388, 1320), (416, 1390), (428, 1410)], 58, "#f3eff6", 0.92,
         "垂褶亮面 1：从袖口往右下长扫，顺主褶脊"),
        ([(320, 1220), (352, 1280), (382, 1340), (412, 1400)], 22, "#ffffff", 0.72,
         "垂褶高光 1：窄亮带，贴主褶脊"),
        ([(90, 1210), (128, 1280), (168, 1350), (198, 1410)], 46, "#f4f0f6", 0.88,
         "垂褶亮面 2：左侧一道较短的垂褶，让裙料有第二方向"),
        ([(116, 1230), (146, 1290), (176, 1350), (200, 1410)], 16, "#ffffff", 0.62,
         "垂褶高光 2：比主褶窄，亮度略低"),
    ]:
        p.stroke("cuff", "flat", col, wid, [(x, y, 0.75) for x, y in pts], opacity=op, post_gap_ms=60,
                 sample_step_px=12.0, intent=intent)
    # deep valley shadows between long folds
    for pts, wid, col, op, intent in [
        ([(218, 1180), (248, 1250), (282, 1320), (316, 1390), (334, 1410)], 26, "#bcb9d4", 0.82,
         "主褶谷暗面：从袖口垂到底，把两片垂褶分开"),
        ([(58, 1230), (88, 1300), (118, 1360), (140, 1410)], 22, "#c3bfd8", 0.74,
         "次褶谷暗面：左侧较浅的一条"),
        ([(366, 1280), (398, 1330), (430, 1362), (452, 1410)], 30, "#c9c5dd", 0.72,
         "最右侧背光垂褶：压暗，让前面的亮褶跳出来"),
    ]:
        p.stroke("cuff", "flat", col, wid, [(x, y, 0.55) for x, y in pts], opacity=op, post_gap_ms=55,
                 sample_step_px=12.0, intent=intent)
    # --- metallic trim: thinner, flattened, with highlights and segments ---
    p.stroke("cuff", "taper", "#1a2546", 19,
             [(0, 1032, 0.45), (45, 1050, 0.85), (95, 1068, 0.9), (145, 1088, 0.85), (195, 1112, 0.75), (238, 1144, 0.55)],
             opacity=0.95, post_gap_ms=52, intent="金属滚边 A：压扁拉直，沿第 1/2 组褶片交界走")
    p.stroke("cuff", "taper", "#8da6c9", 3.8,
             [(8, 1024, 0.2), (48, 1040, 0.75), (96, 1058, 0.82), (144, 1078, 0.74), (192, 1102, 0.55), (226, 1128, 0.3)],
             opacity=0.84, post_gap_ms=34, intent="滚边 A 的冷银高光：细线贴边，不画成整条亮带")
    p.stroke("cuff", "taper", "#0f1833", 6,
             [(25, 1056, 0.2), (72, 1074, 0.7), (124, 1094, 0.72), (170, 1118, 0.5), (204, 1142, 0.3)],
             opacity=0.8, post_gap_ms=34, intent="滚边 A 的暗面：在金属带下缘压一条深蓝")
    p.stroke("cuff", "taper", "#16223f", 16,
             [(188, 1100, 0.4), (224, 1140, 0.86), (260, 1190, 0.9), (296, 1244, 0.82), (328, 1302, 0.62), (350, 1352, 0.4)],
             opacity=0.94, post_gap_ms=52, intent="金属滚边 B：从袖口斜插入裙褶，分段转折")
    p.stroke("cuff", "taper", "#7f9bbf", 3.2,
             [(198, 1116, 0.2), (232, 1154, 0.72), (266, 1200, 0.76), (298, 1250, 0.62), (322, 1298, 0.4), (340, 1338, 0.2)],
             opacity=0.8, post_gap_ms=32, intent="滚边 B 的冷银高光：分段、细而亮")
    p.stroke("cuff", "taper", "#0d142b", 5,
             [(212, 1136, 0.2), (250, 1182, 0.68), (284, 1234, 0.64), (310, 1284, 0.44), (332, 1326, 0.25)],
             opacity=0.78, post_gap_ms=30, intent="滚边 B 的暗面：压出金属厚度")
    # small metal clasp where the trims meet (single compact bead, no loose loop)
    blob(p, "cuff", "#243458", ellipse_pts(200, 1136, 9.5, 12.5, rot=-24), angle=60, diameter=7,
         opacity=0.95, spacing=0.14, intent="滚边交汇处的金属扣：小而实，只做一个节点")
    blob(p, "cuff", "#9db4d4", ellipse_pts(198, 1132, 3.0, 6.0, rot=-24), angle=60, diameter=4,
         opacity=0.82, spacing=0.14, intent="金属扣上的冷白高光")
    # --- crisp scalloped edges: only at crest silhouettes ---
    for pts, col, dia, op, intent in [
        ([(20, 902), (70, 864), (130, 848), (195, 854), (250, 878), (292, 918), (318, 960), (326, 994)], "#8b91b8", 2.8, 0.62,
         "第 1 组扇贝上缘：冷灰蓝细线，把白褶从暗场切出来"),
        ([(36, 1038), (88, 1034), (140, 1046), (188, 1070), (232, 1102), (270, 1138), (292, 1170), (282, 1200)], "#8f94ba", 2.6, 0.58,
         "第 2 组扇贝上缘：只勾受光侧边缘"),
        ([(300, 1016), (344, 1044), (378, 1084), (404, 1128), (414, 1168), (398, 1202)], "#858bb2", 2.8, 0.62,
         "第 3 组扇贝外缘：一圈完整的转折，但线要细"),
        ([(280, 1120), (315, 1180), (352, 1250), (388, 1320), (416, 1390), (426, 1410)], "#989dc1", 2.4, 0.48,
         "垂褶亮面外边：冷色细线，顺长弧"),
    ]:
        p.stroke("cuff", "taper", col, dia, pts, opacity=op, post_gap_ms=34, intent=intent)
    p.end_chapter()


def paint_hair_front_b1(p: Painter) -> None:
    p.begin_chapter("蓝发压在袖口上：发束与细丝", stage="5 衣物褶边", group="hair_front")
    # three substantial locks (tapered ribbons with edge + highlight), then flyaways
    locks = [
        ([(0, 1004, 0.62), (38, 1030, 0.9), (82, 1030, 0.96), (122, 1044, 0.9), (150, 1076, 0.78), (158, 1116, 0.62), (148, 1152, 0.4)],
         26, "#3657aa", "第一束蓝发：宽笔从左侧甩入，压住第 1 组褶片下缘"),
        ([(0, 1062, 0.5), (36, 1088, 0.84), (76, 1112, 0.9), (112, 1146, 0.84), (130, 1188, 0.7), (122, 1226, 0.5), (100, 1254, 0.32)],
         18, "#466abb", "第二束蓝发：比第一束细，顺裙褶方向垂下后回卷"),
        ([(150, 1060, 0.35), (176, 1092, 0.75), (190, 1130, 0.8), (184, 1172, 0.62), (164, 1208, 0.42), (140, 1236, 0.26)],
         13, "#5b82cc", "第三束蓝发：细，压在滚边旁，末端收成发梢"),
    ]
    for pts, dia, col, intent in locks:
        p.stroke("hair_front", "flat", col, dia, [(x, y, pr) for x, y, pr in pts], opacity=0.96,
                 post_gap_ms=46, sample_step_px=9.0, intent=intent)
        hi = [(x, y - dia * 0.20, min(1.0, pr * 0.92)) for x, y, pr in pts[1:-1]]
        p.stroke("hair_front", "taper", "#b5d6ff", max(2.4, dia * 0.22), hi, opacity=0.82, post_gap_ms=30,
                 intent="发束上缘的银蓝高光：只提一条，顺发流")
        sh = [(x, y + dia * 0.24, max(0.1, pr * 0.8)) for x, y, pr in pts[1:-1]]
        p.stroke("hair_front", "taper", "#1b2e6e", max(1.6, dia * 0.13), sh, opacity=0.68, post_gap_ms=28,
                 intent="发束下缘暗线：把蓝发从白褶上分离")
    # flyaway strands (thin, broken, tapering)
    fly = [
        ([(28, 1046, 0.2), (56, 1070, 0.6), (82, 1104, 0.62), (96, 1148, 0.46), (84, 1190, 0.28), (62, 1224, 0.16)],
         4.0, "#2d4ea4", "飞丝 1：从发束分叉，压在白褶上，末梢收尖"),
        ([(100, 1078, 0.18), (118, 1114, 0.56), (124, 1162, 0.58), (112, 1212, 0.4), (88, 1252, 0.22)],
         3.2, "#4569b8", "飞丝 2：更细，沿裙褶的弧线下垂"),
        ([(184, 1114, 0.2), (210, 1142, 0.58), (224, 1184, 0.54), (214, 1228, 0.36), (190, 1268, 0.18)],
         2.8, "#7899d6", "飞丝 3：最细，冷蓝，只作节奏"),
        ([(0, 1098, 0.3), (42, 1124, 0.62), (78, 1160, 0.56), (94, 1204, 0.36), (86, 1248, 0.18)],
         5.0, "#2f55a8", "飞丝 4：从画框左侧探入，补一条细暗线"),
    ]
    for pts, dia, col, intent in fly:
        p.stroke("hair_front", "taper", col, dia, [(x, y, pr) for x, y, pr in pts], opacity=0.86,
                 post_gap_ms=32, sample_step_px=7.0, intent=intent)
    p.end_chapter()


def paint_fx_b1(p: Painter) -> None:
    p.begin_chapter("收束：冷光与蝴蝶尘", stage="6 细节刻画", group="fx")
    for (x, y, d, col, op) in [
        (543, 342, 9, "#9feaff", 0.60), (600, 455, 7, "#8bd9fb", 0.52), (520, 788, 6, "#bfefff", 0.48),
        (84, 870, 8, "#9bd8ff", 0.42), (566, 590, 7, "#e6f8ff", 0.52), (603, 688, 5, "#ffffff", 0.48),
        (170, 1110, 6, "#c8d8ff", 0.42), (470, 1205, 5, "#fff2f4", 0.42), (596, 330, 5, "#d6fbff", 0.55),
    ]:
        p.stroke("fx", "flat", col, d, [(x, y, 0.5), (x + 1, y + 1, 0.9)], angle_deg=90, opacity=op,
                 post_gap_ms=28, intent="漂浮的冷光尘点，收束画面")
    for (x, y, s, col, op) in [(300, 130, 7, "#e9ffff", 0.85), (536, 170, 6, "#dffcff", 0.75),
                               (612, 70, 5, "#d2f4ff", 0.7), (165, 760, 5, "#d9efff", 0.55)]:
        p.stroke("fx", "taper", col, 2.2, [(x - s, y, 0.1), (x, y, 0.85), (x + s, y, 0.1)], opacity=op,
                 post_gap_ms=28, intent="十字星芒")
        p.stroke("fx", "taper", col, 2.2, [(x, y - s, 0.1), (x, y, 0.85), (x, y + s, 0.1)], opacity=op,
                 post_gap_ms=28, intent="十字星芒")
    p.end_chapter()


# ---------------------------------------------------------------------------
# Skeleton / guide overlay for checkpoint 1
# ---------------------------------------------------------------------------
def draw_skeleton(p: Painter) -> None:
    """Bones and joints as guide strokes on their own layer (checkpoint only)."""
    p.begin_chapter("骨架：腕骨—掌骨—指骨—关节", stage="2 大形", group="skeleton")
    # background dark
    p.fill_polygon("bg", "#0e172d", [(0, 0), (W, 0), (W, H), (0, H)], diameter=360, angle_deg=90,
                   spacing_ratio=0.22, post_gap_ms=30, intent="深色底：让骨架线可读")
    # silhouette hint (very thin, cool)
    for poly in [capsule(THUMB_CENTER, THUMB_WIDTHS), _smooth_closed(PALM_FOREARM, 4)] + [capsule(FINGERS[n]["center"], FINGERS[n]["widths"]) for n in ("index", "middle", "ring", "little")]:
        p.stroke("guide", "taper", "#31456e", 1.6, [(x, y, 0.5) for x, y in (poly[::6] + [poly[0]])], opacity=0.55,
                 post_gap_ms=18, intent="剪影参考线：极细，只提示外轮廓")
    # wrist bones: 4 small circles around the wrist
    for (x, y, r) in [(423, 892, 9), (444, 902, 8), (468, 906, 8), (490, 900, 9)]:
        p.stroke("guide", "taper", "#ffd27a", 5.0, [(x + r * math.cos(a), y + r * math.sin(a), 0.8) for a in [i * math.pi / 6 for i in range(13)]],
                 opacity=0.95, post_gap_ms=24, intent="腕骨：四个小关节，排成弧")
    # metacarpals: wrist -> MCP joints
    mcps = {"index": (522, 458), "middle": (524, 487), "ring": (530, 546), "little": (516, 590), "thumb": (330, 520)}
    wrist_root = {"index": (470, 895), "middle": (460, 892), "ring": (450, 890), "little": (440, 888), "thumb": (425, 895)}
    for name, (mx, my) in mcps.items():
        wx, wy = wrist_root[name]
        if name == "thumb":
            p.stroke("guide", "taper", "#ffd27a", 8, [(wx, wy, 0.7), (385, 760, 0.85), (350, 650, 0.9), (330, 580, 0.8), (326, 520, 0.6)],
                     opacity=0.95, post_gap_ms=26, intent="拇指第一掌骨：从腕骨斜向拇指根，是掌部展开的轴")
        else:
            p.stroke("guide", "taper", "#ffcf72", 7, [(wx, wy, 0.7), ((wx + mx) / 2 + 5, (wy + my) / 2, 0.85), (mx, my, 0.78)],
                     opacity=0.95, post_gap_ms=26, intent=f"第 {name} 掌骨：从腕骨呈扇形展开到掌指关节")
    # phalanges for each finger
    for name in ("index", "middle", "ring", "little"):
        f = FINGERS[name]
        c = f["center"]
        # joints at MCP (base), PIP (index 4), DIP (index 6/7), tip
        if name == "index":
            js = [0, 4, 7, 10]
        elif name == "middle":
            js = [0, 4, 7, 10]
        elif name == "ring":
            js = [0, 4, 7, 10]
        else:
            js = [0, 3, 6, 8]
        for a, b in zip(js[:-1], js[1:]):
            p.stroke("guide", "taper", "#ffe0a0", 6.5, [(c[a][0], c[a][1], 0.85), (c[(a + b) // 2][0], c[(a + b) // 2][1], 0.95), (c[b][0], c[b][1], 0.8)],
                     opacity=0.95, post_gap_ms=26, intent=f"{name} 指骨：{['近节', '中节', '远节'][js.index(a)]}，关节处略收细")
        for j in js:
            x, y = c[j]
            r = 8 if j == 0 else 6
            p.stroke("guide", "taper", "#ff8d6e", 4.5, [(x + r * math.cos(a), y + r * math.sin(a), 0.85) for a in [i * math.pi / 5 for i in range(11)]],
                     opacity=0.98, post_gap_ms=24, intent="关节：指根 / PIP / DIP 的位置标记")
    # palm span / wrist width guides
    p.stroke("guide", "taper", "#65d3ff", 3.0, [(384, 880, 0.7), (450, 886, 0.85), (519, 880, 0.7)], opacity=0.85, post_gap_ms=24,
             intent="腕宽基准：腕掌交界约 136px，这里要收窄")
    p.stroke("guide", "taper", "#65d3ff", 3.0, [(474, 1400, 0.6), (560, 1404, 0.8), (646, 1400, 0.6)], opacity=0.85, post_gap_ms=24,
             intent="前臂下段宽度基准：向下外扩到约 173px")
    p.stroke("guide", "taper", "#ffd27a", 3.0, [(330, 520, 0.6), (400, 600, 0.8), (470, 700, 0.8), (510, 800, 0.6), (490, 880, 0.5)], opacity=0.6,
             post_gap_ms=24, intent="拇指—掌根—腕的受力轴：先定这根斜轴，再铺掌面")
    p.end_chapter()


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
B1_LAYERS = ["bg", "bg_fx", "hair", "butterfly", "ornament", "cuff", "hair_front", "guide",
             "forearm_base", "skin_base", "skin_shade", "skin_light", "details", "fx"]


def _renumber_chapters(p: Painter) -> None:
    for i, ch in enumerate(p.chapters, 1):
        ch["index"] = i
        ch["title"] = f"{i:02d} " + ch["title"].split(" ", 1)[-1] if " " in ch["title"] else ch["title"]


def build_b1(stage: str = "final") -> Painter:
    p = Painter(version={"final": "B1", "silhouette": "B1_silhouette", "value": "B1_value", "skeleton": "B1_skeleton"}.get(stage, "B1"),
                parent_version="B0", width=W, height=H, origin=ORIGIN)
    for layer in B1_LAYERS:
        p.layer_create(layer, name=layer)
    if stage == "skeleton":
        draw_skeleton(p)
        p.end_chapter()
        return p
    if stage == "silhouette":
        p.begin_chapter("纯色剪影：单一肤色", stage="2 大形", group="silhouette")
        p.fill_polygon("bg", "#0e172d", [(0, 0), (W, 0), (W, H), (0, H)], diameter=360, angle_deg=90,
                       spacing_ratio=0.22, post_gap_ms=30, intent="深色底：只检查剪影，不靠明暗和细节")
        draw_hand_base(p, mono=True)
        p.end_chapter()
        return p
    if stage == "value":
        p.begin_chapter("明暗体积：大形 + 转折 + 受光", stage="3 明暗", group="value")
        p.fill_polygon("bg", "#0e172d", [(0, 0), (W, 0), (W, H), (0, H)], diameter=360, angle_deg=90,
                       spacing_ratio=0.22, post_gap_ms=30, intent="深色底：只检查明暗体积，不加细节")
        draw_hand_base(p)
        draw_hand_value(p)
        p.end_chapter()
        return p
    # final full painting, in teaching order: dark ground -> hand -> cuff -> butterfly -> hair/ornament/fx
    b0.paint_background(p)
    p.begin_chapter("手部大形：连续剪影与四指", stage="2 大形", group="hand_blockin")
    draw_hand_base(p)
    p.end_chapter()
    p.begin_chapter("明暗体积：掌、腕、前臂与四指", stage="3 明暗", group="hand_value")
    draw_hand_value(p)
    p.end_chapter()
    p.begin_chapter("细节：指甲、指节、掌纹、细绳与高光", stage="4 光色", group="hand_details")
    draw_hand_details(p)
    p.end_chapter()
    paint_cuff_b1(p)
    paint_butterfly_b1(p)
    b0.paint_hair(p)
    b0.paint_ornament(p)
    paint_hair_front_b1(p)
    paint_fx_b1(p)
    _renumber_chapters(p)
    p.end_chapter()
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["final", "silhouette", "value", "skeleton"], default="final")
    ap.add_argument("--out", default=None)
    ap.add_argument("--preview", default=None)
    args = ap.parse_args()
    p = build_b1(args.stage)
    if args.preview:
        out = Path(args.preview).parent
        out.mkdir(parents=True, exist_ok=True)
        rgba = replay_events(p.width, p.height, p.origin, p.events, background=None)
        Image.fromarray(rgba).save(args.preview)
        print("preview ->", args.preview, "events", len(p.events), "strokes", p.stroke_count)
    if args.out:
        out = Path(args.out)
        p.dump(out)
        rgba = replay_events(p.width, p.height, p.origin, read_events_jsonl(out / "events.jsonl"), background=None)
        Image.fromarray(rgba).save(out / "final.png")
        print("run ->", out, "events", len(p.events), "strokes", p.stroke_count)
        print("chapters:", [(c["index"], c["title"], c.get("start_ms"), c.get("end_ms")) for c in p.chapters])


if __name__ == "__main__":
    main()
