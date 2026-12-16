#!/usr/bin/env python3
"""Hand-authored Phase 1 study: raised hand, wrist, forearm and ruffled cuff.

Coordinates are local to the 647x1410 viewport whose top-left is at
(1080, 120) in the 1727x2428 reference.  The script only writes stroke /
layer events; libmypaint renders them from blank surfaces.

Usage:
  python3 scripts/paint_study.py --out runs/B0 --version B0
  python3 scripts/paint_study.py --preview study/preview.png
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

from src.paintlib import Painter, centerline_polygon  # noqa: E402
from src.engine import read_events_jsonl, replay_events  # noqa: E402
from PIL import Image  # noqa: E402

W, H = 647, 1410
ORIGIN = (1080.0, 120.0)


# ---------------------------------------------------------------------------
# Background
# ---------------------------------------------------------------------------
def paint_background(p: Painter):
    p.begin_chapter("01 观察与暗场", stage="1 构图定位", group="background")
    # opaque deep indigo ground: vertical wide flat strokes (legal brush strokes)
    p.fill_polygon("bg", "#0d152d", [(0, 0), (647, 0), (647, 1410), (0, 1410)],
                   diameter=360, angle_deg=90, spacing_ratio=0.22, post_gap_ms=40,
                   intent="以宽扁笔铺满深靛蓝暗场，建立低明度底")
    # colder top-left mass and vignette (wide soft flat sweeps, no hard polygon edges)
    p.stroke("bg", "flat", "#0a1126", 250, [(10, 40, 0.8), (80, 140, 0.95), (160, 260, 0.85), (200, 380, 0.6)],
             opacity=0.58, angle_deg=35, post_gap_ms=50, intent="左上压暗，预留蓝色光弧")
    p.stroke("bg", "flat", "#080f22", 230, [(560, 20, 0.7), (570, 160, 0.9), (600, 320, 0.8), (610, 450, 0.55)],
             opacity=0.62, angle_deg=110, post_gap_ms=50, intent="右上暗角，让蝴蝶和手背的亮边跳出来")
    p.stroke("bg", "flat", "#070c1c", 280, [(600, 860, 0.8), (610, 1040, 0.95), (615, 1220, 0.9), (600, 1400, 0.75)],
             opacity=0.68, angle_deg=80, post_gap_ms=50, intent="右下暗场，压住前臂外轮廓")
    # luminous indigo swirl behind the hand (large soft airbrush passes)
    glow = "#273f8d"
    p.stroke("bg_fx", "flat", glow, 290,
             [(25, 320, 0.55), (80, 480, 0.8), (155, 610, 0.95), (235, 700, 0.85), (320, 790, 0.55)],
             opacity=0.52, post_gap_ms=80, intent="以柔边喷笔铺第一层蓝紫光弧，方向从左上绕向腕后")
    p.stroke("bg_fx", "flat", "#3152a4", 230,
             [(40, 470, 0.45), (125, 590, 0.8), (205, 700, 0.85), (250, 810, 0.5)],
             opacity=0.42, post_gap_ms=60, intent="叠第二层冷蓝，加强发缘与手之间的负形边")
    p.stroke("bg_fx", "flat", "#253875", 300,
             [(0, 840, 0.5), (110, 860, 0.7), (220, 900, 0.55), (300, 960, 0.3)],
             opacity=0.45, post_gap_ms=60, intent="在袖口后方压出深蓝过渡")
    p.stroke("bg_fx", "flat", "#2a447d", 240,
             [(430, 30, 0.35), (500, 140, 0.55), (590, 290, 0.5), (620, 420, 0.3)],
             opacity=0.42, post_gap_ms=60, intent="右上方冷青蓝环境光，承接蝴蝶辉光")
    p.stroke("bg_fx", "flat", "#1a3264", 200,
             [(580, 340, 0.45), (610, 500, 0.55), (600, 650, 0.45), (640, 800, 0.3)],
             opacity=0.38, post_gap_ms=60, intent="手背右侧压暗，留出指缘的冷反光")
    # blue ribbons / reflected light streaks
    p.stroke("bg_fx", "flat", "#5b7fd0", 44,
             [(65, 210, 0.25), (95, 270, 0.6), (118, 340, 0.45)], opacity=0.42, post_gap_ms=80,
             intent="斜向冷光条，顺着暗场流向")
    p.stroke("bg_fx", "flat", "#6592dc", 34,
             [(150, 300, 0.2), (205, 355, 0.7), (250, 430, 0.45)], opacity=0.5, post_gap_ms=70,
             intent="第二道冷光条，指向手背负形")
    p.stroke("bg_fx", "flat", "#4c73c2", 60,
             [(430, 40, 0.3), (520, 110, 0.65), (590, 170, 0.4)], opacity=0.35, post_gap_ms=70,
             intent="蝴蝶上方斜向流光")
    p.stroke("bg_fx", "flat", "#3f64b1", 46,
             [(420, 400, 0.25), (500, 470, 0.55), (585, 560, 0.35)], opacity=0.34, post_gap_ms=70,
             intent="右侧暗场的柔光折线")
    p.stroke("bg_fx", "flat", "#6ca2e8", 28,
             [(40, 380, 0.15), (78, 460, 0.55), (108, 530, 0.25)], opacity=0.42, post_gap_ms=70,
             intent="左侧发缘旁的细冷光")
    p.stroke("bg_fx", "flat", "#3b5ca8", 54,
             [(110, 760, 0.3), (170, 800, 0.55), (225, 860, 0.35)], opacity=0.38, post_gap_ms=70,
             intent="袖口上方的蓝色反光")
    # bokeh / drifting light specks
    for (x, y, d, col, op) in [
        (574, 70, 16, "#7cc5f2", 0.7), (603, 132, 9, "#a7dcff", 0.75), (631, 205, 12, "#5797e5", 0.6),
        (528, 37, 8, "#6db3ed", 0.55), (598, 315, 6, "#8fc7f5", 0.6), (635, 420, 7, "#4f89d0", 0.5),
        (470, 330, 5, "#7fb7ef", 0.45), (590, 680, 5, "#7eaee2", 0.4), (530, 780, 7, "#5e8fd7", 0.45),
        (90, 88, 7, "#6ca4e8", 0.45), (130, 165, 4, "#a4d0fb", 0.5),
    ]:
        p.stroke("bg_fx", "flat", col, d, [(x, y, 0.4), (x + 2, y + 3, 0.9)], opacity=op,
                 post_gap_ms=25, intent="散景微光，给暗场留呼吸")
    # stronger indigo light waves behind the hand (layered soft sweeps)
    p.stroke("bg_fx", "flat", "#3152a4", 300, [(10, 430, 0.6), (100, 550, 0.9), (195, 670, 0.9), (300, 790, 0.65)],
             angle_deg=50, opacity=0.42, post_gap_ms=80, intent="手后主光弧：宽软笔自左下向腕后卷起，拉开蓝紫层次")
    p.stroke("bg_fx", "flat", "#4a70c8", 150, [(18, 480, 0.5), (98, 590, 0.85), (185, 700, 0.82), (262, 800, 0.55)],
             angle_deg=50, opacity=0.38, post_gap_ms=75, intent="主光弧内芯：更亮的蓝，让暗场有方向")
    p.stroke("bg_fx", "flat", "#7fa9ee", 38, [(42, 405, 0.3), (116, 492, 0.82), (192, 592, 0.78), (262, 692, 0.5)],
             angle_deg=51, opacity=0.55, post_gap_ms=70, intent="光弧上的细亮边：冷蓝高光，与发丝平行")
    p.stroke("bg_fx", "flat", "#3b62b4", 230, [(525, 90, 0.4), (580, 250, 0.66), (612, 420, 0.66), (624, 600, 0.5)],
             angle_deg=105, opacity=0.36, post_gap_ms=80, intent="右上环境蓝：托住蝴蝶与手背的冷反光")
    p.stroke("bg_fx", "flat", "#6290dd", 72, [(486, 60, 0.25), (542, 170, 0.62), (582, 285, 0.55), (602, 390, 0.35)],
             angle_deg=110, opacity=0.4, post_gap_ms=70, intent="右上斜向流光：把视线从蝴蝶引向手")
    p.stroke("bg_fx", "flat", "#324f9c", 190, [(70, 800, 0.5), (160, 830, 0.8), (250, 880, 0.72), (322, 950, 0.45)],
             angle_deg=15, opacity=0.44, post_gap_ms=75, intent="袖口后方蓝色底光：把白褶从背景里托出来")
    p.end_chapter()


# ---------------------------------------------------------------------------
# Hair (left frame)
# ---------------------------------------------------------------------------
def paint_hair(p: Painter):
    p.begin_chapter("02 发缘与光弧", stage="7 环境与空间", group="hair")
    # deep blue hair mass on the left frame: two wide soft sweeps
    p.stroke("hair", "flat", "#14244f", 138,
             [(25, 10, 0.55), (48, 120, 0.78), (72, 230, 0.88), (92, 340, 0.9), (90, 450, 0.88),
              (112, 555, 0.9), (145, 650, 0.88), (160, 730, 0.78), (132, 795, 0.62), (70, 828, 0.45)],
             angle_deg=72, opacity=0.95, post_gap_ms=90,
             intent="大扁笔两笔铺左侧发团：第一笔从顶部落到袖口，冷蓝暗部连成整体")
    p.stroke("hair", "flat", "#1d3167", 95,
             [(28, 280, 0.5), (52, 370, 0.8), (78, 460, 0.9), (108, 545, 0.9), (118, 620, 0.85),
              (92, 700, 0.78), (48, 770, 0.62), (14, 800, 0.4)],
             angle_deg=62, opacity=0.9, post_gap_ms=85,
             intent="第二笔补发团中下段的体积，留出高光走向")
    # long pale blue lock #1
    p.stroke("hair", "flat", "#4a6ec3", 58,
             [(8, 110, 0.6), (42, 165, 0.82), (68, 235, 0.95), (82, 310, 0.95), (72, 380, 0.9),
              (48, 430, 0.78), (22, 468, 0.55)], angle_deg=65, post_gap_ms=115,
             intent="第一束银蓝长发从左上垂下，中段加压")
    p.stroke("hair", "taper", "#bdd9ff", 14,
             [(22, 135, 0.15), (48, 190, 0.55), (68, 255, 0.75), (72, 320, 0.7), (56, 380, 0.55), (36, 420, 0.25)],
             opacity=0.82, post_gap_ms=80, intent="发束受光面亮带，沿弧线中段最亮")
    p.stroke("hair", "taper", "#6b91dc", 5,
             [(34, 163, 0.1), (57, 215, 0.55), (78, 280, 0.65), (83, 330, 0.45)], opacity=0.65,
             post_gap_ms=70, intent="细发丝高光，顺发流不交叉")
    # huge mid lock
    p.stroke("hair", "flat", "#3154a3", 82,
             [(18, 400, 0.55), (65, 465, 0.82), (118, 530, 0.95), (160, 600, 1.0), (182, 675, 0.92),
              (164, 742, 0.78), (122, 798, 0.6), (76, 832, 0.45)], angle_deg=58, post_gap_ms=110,
             intent="第二束大波浪发束，顺肩线转向左下")
    p.stroke("hair", "flat", "#3f66bb", 40,
             [(40, 500, 0.4), (92, 555, 0.75), (142, 618, 0.92), (164, 688, 0.85), (146, 742, 0.58)],
             opacity=0.8, angle_deg=56, post_gap_ms=95, intent="中段加亮，避免发团成一整块死蓝")
    p.stroke("hair", "taper", "#a5c7fa", 18,
             [(52, 502, 0.12), (98, 552, 0.58), (140, 606, 0.82), (163, 665, 0.72), (154, 722, 0.46), (129, 760, 0.2)],
             opacity=0.8, post_gap_ms=80, intent="第二束主高光：中段加压，尾端提笔")
    p.stroke("hair", "taper", "#a6c9fb", 6,
             [(86, 550, 0.1), (130, 600, 0.55), (152, 652, 0.65), (155, 694, 0.45)], opacity=0.65,
             post_gap_ms=65, intent="发丝细亮线")
    # lower curl
    p.stroke("hair", "flat", "#6286d2", 36,
             [(14, 606, 0.5), (54, 654, 0.78), (98, 672, 0.9), (128, 696, 0.85), (112, 735, 0.72),
              (76, 748, 0.52), (38, 742, 0.35)], angle_deg=20, post_gap_ms=95,
             intent="第三束卷发，在下缘卷回，给袖口留出弧线")
    p.stroke("hair", "taper", "#b3d4ff", 13,
             [(28, 628, 0.2), (65, 661, 0.55), (104, 676, 0.7), (120, 698, 0.55), (102, 724, 0.3)],
             opacity=0.8, post_gap_ms=75, intent="卷发高光，顺着卷曲方向由粗到细")
    p.stroke("hair", "taper", "#c2dcff", 4,
             [(44, 650, 0.1), (78, 670, 0.55), (108, 676, 0.6), (126, 693, 0.35)], opacity=0.75,
             post_gap_ms=60, intent="卷发最亮的细反光")
    # dark separations / shadow locks
    p.stroke("hair", "taper", "#0e1c45", 15,
             [(0, 300, 0.3), (45, 365, 0.7), (95, 410, 0.75), (128, 452, 0.45)], opacity=0.62,
             post_gap_ms=70, intent="发束之间的深蓝分界，压暗中间调")
    p.stroke("hair", "taper", "#122456", 11,
             [(150, 400, 0.25), (165, 468, 0.6), (160, 535, 0.5), (135, 580, 0.3)], opacity=0.55,
             post_gap_ms=70, intent="发梢后暗影，推远发缘")
    p.stroke("hair", "taper", "#0f1f4d", 9,
             [(0, 760, 0.25), (50, 780, 0.6), (93, 785, 0.55), (130, 770, 0.35)], opacity=0.5,
             post_gap_ms=65, intent="发梢暗部收边")
    p.end_chapter()


# ---------------------------------------------------------------------------
# Luminous butterfly (top)
# ---------------------------------------------------------------------------
def paint_butterfly(p: Painter):
    p.begin_chapter("03 青蓝蝴蝶与光翼", stage="7 环境与空间", group="butterfly")
    # ambient glow
    p.stroke("butterfly", "flat", "#159cdb", 220,
             [(300, 140, 0.55), (360, 190, 0.8), (430, 230, 0.7), (480, 250, 0.45)],
             opacity=0.46, post_gap_ms=70, intent="翅膀下方铺冷青蓝辉光，先光后形")
    p.stroke("butterfly", "flat", "#56e2f7", 130,
             [(315, 125, 0.4), (365, 160, 0.8), (420, 200, 0.65), (455, 230, 0.35)],
             opacity=0.42, post_gap_ms=65, intent="叠一层更亮的青色内辉光")
    # wing shapes: hand-authored fan of broad brush sweeps from root to outer edge
    def fan(root, targets, width, color, opacity=0.94, intent="", gap=48):
        root = (root[0], root[1], 0.92)
        for i, tip in enumerate(targets):
            mx = root[0] * 0.56 + tip[0] * 0.44
            my = root[1] * 0.56 + tip[1] * 0.44
            # slight bow so the strokes read as a painted wing, not a ruler fan
            dx, dy = tip[0] - root[0], tip[1] - root[1]
            n = math.hypot(dx, dy) or 1.0
            bow = 0.035 * (1 if i % 2 == 0 else -1) * n
            mid = (mx - dy / n * bow, my + dx / n * bow, 0.96)
            t = (tip[0], tip[1], 0.72)
            p.ribbon("butterfly", color, [root, mid, t], width * 0.82, preset="taper", opacity=opacity,
                     post_gap_ms=gap, sample_step_px=max(4.0, width * 0.10), intent=intent)
    # upper-left wing
    fan((350, 160), [(185, 8), (213, 2), (248, 18), (280, 45), (310, 80), (336, 114)], 54, "#2fbbe8",
        intent="上左翼：从翼根向六个外缘点扇形排笔，三笔青蓝、三笔亮青")
    fan((350, 160), [(185, 8), (213, 2), (248, 18), (280, 45), (310, 80), (336, 114)], 22, "#a8f5ff",
        opacity=0.52, gap=32, intent="上左翼透光带：沿扇形中轴轻扫冰白")
    # upper-right wing
    fan((356, 145), [(382, 82), (434, 44), (486, 37), (493, 70), (463, 110), (424, 143)], 46, "#43d5f2",
        intent="上右翼：较短的扇形笔，颜色更亮")
    fan((356, 145), [(400, 65), (450, 42), (486, 37)], 24, "#d3fbff", opacity=0.55, gap=32,
        intent="上右翼亮核")
    # lower-left wing
    fan((346, 186), [(229, 218), (240, 250), (258, 278), (300, 274), (344, 247)], 48, "#27b2e3",
        intent="下左翼：压低青蓝明度，外缘短笔收束")
    fan((346, 186), [(245, 230), (268, 262), (300, 267)], 22, "#78e9f9", opacity=0.5, gap=32,
        intent="下左翼柔光")
    # lower-right wing
    fan((368, 204), [(410, 180), (467, 174), (534, 188), (587, 222), (590, 251), (548, 267), (491, 280), (431, 277)],
        47, "#35c9ec", intent="下右翼：横向展开到右上角，与尾迹相接")
    fan((368, 204), [(430, 182), (495, 188), (555, 213), (585, 240)], 25, "#b5f8ff", opacity=0.55, gap=32,
        intent="下右翼透光带，连接尾迹")
    # wing white cores
    p.stroke("butterfly", "flat", "#e9ffff", 44,
             [(260, 92, 0.55), (300, 142, 0.8), (340, 170, 0.6)], opacity=0.62, post_gap_ms=60,
             intent="上左翼的透光核心，集中提亮")
    p.stroke("butterfly", "flat", "#f2ffff", 34,
             [(382, 114, 0.4), (420, 116, 0.75), (452, 138, 0.45)], opacity=0.55, post_gap_ms=55,
             intent="上右翼亮核")
    p.stroke("butterfly", "flat", "#d9fcff", 38,
             [(418, 220, 0.35), (470, 224, 0.7), (520, 236, 0.45)], opacity=0.5, post_gap_ms=55,
             intent="下右翼透光带，连接尾迹")
    # deep blue edge accents
    p.stroke("butterfly", "taper", "#1768c4", 6,
             [(183, 4, 0.2), (213, 40, 0.55), (270, 95, 0.55), (325, 150, 0.35)], opacity=0.7,
             post_gap_ms=55, intent="上左翼外缘深蓝勾边，压住高光")
    p.stroke("butterfly", "taper", "#1a5fc0", 5,
             [(490, 70, 0.15), (463, 112, 0.55), (422, 145, 0.55), (380, 165, 0.25)], opacity=0.65,
             post_gap_ms=55, intent="上右翼外缘深蓝收边")
    p.stroke("butterfly", "taper", "#1360bb", 6,
             [(591, 251, 0.15), (548, 268, 0.6), (492, 281, 0.5), (432, 278, 0.25)], opacity=0.68,
             post_gap_ms=55, intent="下右翼下缘深蓝，明确翼形")
    p.stroke("butterfly", "taper", "#155fbd", 5,
             [(229, 252, 0.15), (257, 280, 0.55), (300, 275, 0.45), (343, 248, 0.2)], opacity=0.6,
             post_gap_ms=55, intent="下左翼外缘压暗")
    # veins / trailing antennae
    p.stroke("butterfly", "taper", "#ccfbff", 2.6,
             [(332, 150, 0.2), (288, 102, 0.7), (242, 56, 0.45), (207, 20, 0.15)], opacity=0.75,
             post_gap_ms=45, intent="上左翼主翅脉，从翼根向外放射")
    p.stroke("butterfly", "taper", "#bff8ff", 2.3,
             [(345, 150, 0.2), (358, 112, 0.65), (402, 70, 0.4)], opacity=0.7, post_gap_ms=45,
             intent="上右主翅脉")
    p.stroke("butterfly", "taper", "#c9fbff", 2.4,
             [(350, 190, 0.2), (300, 194, 0.65), (260, 222, 0.4)], opacity=0.65, post_gap_ms=45,
             intent="下左主翅脉")
    p.stroke("butterfly", "taper", "#d4fcff", 2.8,
             [(370, 215, 0.2), (434, 210, 0.7), (502, 208, 0.55), (556, 231, 0.2)],
             opacity=0.72, post_gap_ms=45, intent="下右翼横向主翅脉")
    p.stroke("butterfly", "taper", "#dffdff", 1.8,
             [(256, 202, 0.15), (290, 226, 0.6), (326, 221, 0.35)], opacity=0.55, post_gap_ms=40,
             intent="下左翼细分支翅脉")
    p.stroke("butterfly", "taper", "#c7faff", 1.8,
             [(410, 220, 0.15), (438, 246, 0.65), (472, 251, 0.35)], opacity=0.58, post_gap_ms=40,
             intent="下右翼细分支翅脉")
    # body and trailing blue streamer
    p.stroke("butterfly", "taper", "#1655ad", 12,
             [(319, 141, 0.35), (340, 162, 0.8), (363, 181, 0.85), (389, 188, 0.78), (419, 203, 0.7),
              (447, 223, 0.6)], opacity=0.9, post_gap_ms=60, intent="深蓝胸腹，从两对翼的交点向右下延伸")
    p.stroke("butterfly", "taper", "#d9fbff", 4.2,
             [(326, 145, 0.1), (348, 157, 0.75), (370, 169, 0.8), (391, 180, 0.6), (408, 190, 0.35)],
             opacity=0.9, post_gap_ms=50, intent="胸腹上的冰白亮脊")
    p.stroke("butterfly", "taper", "#1b71d1", 7,
             [(420, 208, 0.45), (470, 232, 0.7), (532, 256, 0.8), (585, 276, 0.6), (628, 278, 0.25)],
             opacity=0.88, post_gap_ms=50, intent="下右翼拖出的深蓝流光尾迹")
    p.stroke("butterfly", "taper", "#6fe8ff", 3.2,
             [(431, 214, 0.25), (482, 237, 0.65), (538, 259, 0.55), (584, 272, 0.25)],
             opacity=0.78, post_gap_ms=45, intent="尾迹上的青色反光")
    p.end_chapter()


# ---------------------------------------------------------------------------
# White butterfly ornament behind the hand (right edge)
# ---------------------------------------------------------------------------
def paint_ornament(p: Painter):
    p.begin_chapter("04 手后的白色蝶饰", stage="7 环境与空间", group="ornament")
    def petal(root, targets, width, color, opacity=0.94, intent="", gap=46, layer="ornament"):
        for tip in targets:
            mx = root[0] * 0.5 + tip[0] * 0.5
            my = root[1] * 0.5 + tip[1] * 0.5
            p.ribbon(layer, color, [(root[0], root[1], 0.88), (mx, my, 0.96), (tip[0], tip[1], 0.7)],
                     width * 0.82, preset="taper", opacity=opacity, post_gap_ms=gap,
                     sample_step_px=max(4.0, width * 0.11), intent=intent)
    # upper petal fan
    petal((536, 640), [(612, 540), (640, 538), (647, 560), (647, 600), (618, 632)], 38, "#d8d6e9",
          intent="上方蝶翼：以翼根为轴，冷白紫扇形排笔")
    petal((536, 640), [(600, 555), (633, 545), (646, 560)], 18, "#ffffff", opacity=0.55, gap=30,
          intent="上翼透光提白")
    petal((536, 640), [(560, 600), (590, 575), (625, 555)], 13, "#a4abcf", opacity=0.48, gap=30,
          intent="上翼下缘冷紫阴影")
    # small right petal
    petal((560, 640), [(640, 592), (646, 612), (638, 650)], 30, "#ebe6f3", opacity=0.95,
          intent="右侧小翼：最薄最亮，探出手背外缘")
    # lower petal fan
    petal((540, 648), [(612, 680), (635, 712), (635, 750), (617, 777), (588, 780)], 40, "#d3d1e5",
          intent="下方蝶翼：垂直向下压笔，翼尖垂落")
    petal((540, 648), [(600, 690), (620, 725), (622, 760), (606, 775)], 19, "#f8f5ff", opacity=0.55, gap=30,
          intent="下翼透光提白")
    petal((540, 648), [(560, 690), (575, 730), (590, 765)], 14, "#9aa2cb", opacity=0.48, gap=30,
          intent="下翼外缘冷紫收暗")
    # outline & vein
    p.stroke("ornament", "taper", "#8791bd", 2.6,
             [(550, 610, 0.15), (570, 570, 0.55), (604, 543, 0.65), (638, 530, 0.45), (647, 545, 0.2)], opacity=0.72,
             post_gap_ms=45, intent="上翼外轮廓细线")
    p.stroke("ornament", "taper", "#8992bf", 2.6,
             [(550, 672, 0.15), (570, 670, 0.55), (602, 682, 0.6), (626, 714, 0.55), (635, 748, 0.45), (618, 776, 0.25)],
             opacity=0.68, post_gap_ms=45, intent="下翼外轮廓细线")
    p.stroke("ornament", "taper", "#a9b0d4", 2.0,
             [(566, 622, 0.15), (594, 590, 0.55), (624, 566, 0.35)], opacity=0.62, post_gap_ms=40,
             intent="上翼内翅脉")
    p.stroke("ornament", "taper", "#aab2d6", 2.0,
             [(566, 680, 0.15), (590, 690, 0.55), (611, 722, 0.45), (618, 754, 0.2)], opacity=0.6,
             post_gap_ms=40, intent="下翼内翅脉")
    p.end_chapter()


# ---------------------------------------------------------------------------
# Placeholder for remaining sections
# ---------------------------------------------------------------------------
def paint_cuff(p: Painter):
    p.begin_chapter("05 白色褶边袖口与垂褶", stage="5 衣物褶边", group="cuff")
    # crisp silhouette accents of the top ruffle (drawn first; later fills partly cover them)
    # --- soft pale-pink ground of the dress / lower-left fabric ---
    p.ribbon("cuff", "#ead7dd", [(70, 1100, 0.85), (78, 1210, 0.95), (88, 1330, 0.95), (92, 1410, 0.9)],
             250, opacity=0.95, post_gap_ms=80, sample_step_px=12.0,
             intent="薄涂下层裙料：淡粉灰长笔竖铺，先定左下明度")
    p.ribbon("cuff", "#f1dde0", [(28, 1180, 0.6), (36, 1280, 0.9), (40, 1370, 0.85)], 95, opacity=0.7,
             post_gap_ms=70, sample_step_px=10.0, intent="左侧透光薄纱，提亮边缘")
    # --- large white ruffle rolls: 4 overlapping sweeps, back to front ---
    p.ribbon("cuff", "#bfc2dc", [(260, 1020, 0.7), (300, 1030, 0.9), (342, 1052, 0.92), (378, 1088, 0.82), (398, 1122, 0.62)],
             88, opacity=0.95, post_gap_ms=70, sample_step_px=10.0,
             intent="袖口最右的冷灰紫背折：先压暗，留出前方亮褶")
    p.ribbon("cuff", "#d3d1e4", [(8, 1000, 0.72), (70, 965, 0.92), (140, 960, 0.97), (205, 988, 0.94), (262, 1028, 0.84), (305, 1070, 0.68)],
             112, opacity=0.97, post_gap_ms=75, sample_step_px=11.0,
             intent="第二层荷叶卷：扁笔从左向右上挑，卷出第一道大褶")
    p.ribbon("cuff", "#e9e4ef", [(0, 1070, 0.72), (55, 1040, 0.92), (120, 1032, 0.95), (183, 1052, 0.92), (238, 1090, 0.82), (275, 1128, 0.64)],
             105, opacity=0.96, post_gap_ms=75, sample_step_px=11.0,
             intent="第三层亮褶：压住第二层下缘，沿弧线微微下压")
    p.ribbon("cuff", "#f1ecf3", [(0, 905, 0.75), (52, 880, 0.92), (112, 878, 0.95), (170, 899, 0.92), (220, 935, 0.82), (258, 975, 0.65)],
             92, opacity=0.95, post_gap_ms=75, sample_step_px=10.0,
             intent="最上层的翻卷：从画框左边挑出，白色受光最亮")
    p.ribbon("cuff", "#faf6fa", [(6, 878, 0.55), (52, 858, 0.85), (112, 854, 0.9), (162, 870, 0.78), (194, 893, 0.55)],
             38, opacity=0.62, post_gap_ms=65, sample_step_px=9.0,
             intent="上卷高光：窄一号的亮带贴住褶脊")
    # --- long flowing skirt fold on the right ---
    p.ribbon("cuff", "#d2cfe2", [(215, 1112, 0.8), (250, 1170, 0.93), (285, 1240, 0.95), (322, 1310, 0.92), (360, 1370, 0.82), (392, 1410, 0.68)],
             108, opacity=0.95, post_gap_ms=80, sample_step_px=12.0,
             intent="右侧垂褶暗面：从袖口向画框底部扫出，先铺冷紫")
    p.ribbon("cuff", "#e9e4ef", [(282, 1100, 0.82), (321, 1150, 0.94), (360, 1218, 0.96), (397, 1292, 0.92), (428, 1364, 0.8), (444, 1410, 0.7)],
             102, opacity=0.97, post_gap_ms=80, sample_step_px=12.0,
             intent="主垂褶亮面：压住暗面右缘，沿长弧一泻到底")
    p.ribbon("cuff", "#f7f2f6", [(300, 1110, 0.6), (336, 1160, 0.85), (370, 1215, 0.9), (400, 1278, 0.8), (418, 1335, 0.6)],
             34, opacity=0.62, post_gap_ms=65, sample_step_px=9.0,
             intent="主垂褶脊上提白，强调长弧方向")
    p.ribbon("cuff", "#b9b8d4", [(215, 1130, 0.55), (235, 1200, 0.82), (258, 1260, 0.85), (292, 1325, 0.8), (326, 1380, 0.62), (350, 1410, 0.5)],
             40, opacity=0.72, post_gap_ms=70, sample_step_px=10.0,
             intent="左侧折线阴影：冷紫窄带，把白褶从裙料上托起来")
    # --- highlights and crease lines on the ruffle ---
    p.stroke("cuff", "taper", "#ffffff", 15,
             [(120, 872, 0.25), (154, 884, 0.72), (188, 908, 0.68), (214, 940, 0.45)], opacity=0.7,
             post_gap_ms=60, intent="翻卷褶的缎面高光，中段最亮")
    p.stroke("cuff", "taper", "#ffffff", 18,
             [(92, 1049, 0.25), (130, 1048, 0.72), (168, 1062, 0.7), (201, 1088, 0.45)], opacity=0.62,
             post_gap_ms=60, intent="第二道亮褶高光，顺褶脊走")
    p.stroke("cuff", "taper", "#9ca3c8", 11,
             [(11, 976, 0.2), (62, 944, 0.66), (120, 936, 0.72), (174, 952, 0.55), (214, 980, 0.3)], opacity=0.55,
             post_gap_ms=60, intent="荷叶褶间凹影：冷灰蓝，只压折缝")
    p.stroke("cuff", "taper", "#8f96bb", 13,
             [(10, 1090, 0.2), (64, 1072, 0.66), (123, 1076, 0.72), (177, 1102, 0.58), (210, 1134, 0.35)], opacity=0.55,
             post_gap_ms=60, intent="第三层褶底暗缝，压出层叠厚度")
    p.stroke("cuff", "taper", "#a6a8ca", 4,
             [(0, 940, 0.15), (40, 930, 0.55), (86, 925, 0.65), (128, 940, 0.5), (160, 962, 0.25)], opacity=0.6,
             post_gap_ms=55, intent="细褶线：贴着受光面边缘勾一道冷线")
    p.stroke("cuff", "taper", "#9da4c9", 3.5,
             [(2, 1018, 0.15), (50, 992, 0.55), (104, 986, 0.6), (155, 1003, 0.48), (196, 1032, 0.25)], opacity=0.55,
             post_gap_ms=55, intent="第二道细褶线")
    # --- dark metallic trim / strap across the skirt ---
    p.stroke("cuff", "taper", "#1c223c", 26,
             [(164, 1115, 0.35), (148, 1162, 0.85), (153, 1214, 0.92), (180, 1274, 0.86), (216, 1334, 0.74), (260, 1388, 0.58), (288, 1410, 0.4)],
             opacity=0.95, post_gap_ms=75, intent="深色金属滚边：从袖口下垂，宽笔一次带过")
    p.stroke("cuff", "taper", "#7c8ab0", 5,
             [(160, 1140, 0.15), (150, 1172, 0.58), (160, 1220, 0.62), (187, 1270, 0.5), (216, 1318, 0.3)], opacity=0.72,
             post_gap_ms=55, intent="金属滚边的窄高光，贴着左缘")
    p.stroke("cuff", "taper", "#2a3358", 20,
             [(246, 1124, 0.3), (280, 1158, 0.8), (312, 1206, 0.85), (337, 1262, 0.75), (350, 1320, 0.6), (350, 1372, 0.4)],
             opacity=0.92, post_gap_ms=70, intent="第二道斜向滚边：从袖口穿入裙褶")
    p.stroke("cuff", "taper", "#8d98bb", 4,
             [(254, 1142, 0.15), (285, 1174, 0.55), (310, 1218, 0.55), (328, 1268, 0.35)], opacity=0.68,
             post_gap_ms=55, intent="第二道滚边高光")
    # small metal ring where the trims meet
    p.stroke("cuff", "taper", "#303a5e", 11, [(190, 1114, 0.5), (198, 1124, 0.85), (190, 1137, 0.85), (179, 1130, 0.6), (183, 1118, 0.35)],
             opacity=0.92, post_gap_ms=50, intent="滚边交汇处的金属环：绕圈落笔")
    p.stroke("cuff", "taper", "#aab7da", 3, [(189, 1117, 0.15), (195, 1124, 0.6), (190, 1132, 0.45)], opacity=0.8,
             post_gap_ms=45, intent="金属环上的小高光")
    # --- blue hair wisps crossing in front of the ruffle ---
    p.begin_chapter("06 发丝压在袖口上", stage="5 衣物褶边", group="hair_front")
    p.stroke("hair_front", "flat", "#3d5cae", 30,
             [(0, 1022, 0.65), (48, 1042, 0.92), (96, 1032, 0.96), (140, 1048, 0.9), (160, 1082, 0.72), (140, 1104, 0.45)],
             angle_deg=105, opacity=0.95, post_gap_ms=85, intent="一缕蓝发从发尾甩到白褶上：先铺中蓝")
    p.stroke("hair_front", "taper", "#a8c9f8", 9,
             [(10, 1035, 0.2), (50, 1047, 0.65), (94, 1038, 0.75), (132, 1052, 0.6), (150, 1074, 0.35)], opacity=0.85,
             post_gap_ms=65, intent="发丝上缘的银蓝高光")
    p.stroke("hair_front", "taper", "#223f8c", 5,
             [(20, 1056, 0.1), (62, 1062, 0.55), (108, 1055, 0.6), (141, 1070, 0.45), (152, 1092, 0.25)], opacity=0.7,
             post_gap_ms=55, intent="发丝下缘暗线，把蓝发从白褶上分离")
    p.stroke("hair_front", "flat", "#2f4c9a", 20,
             [(0, 1086, 0.55), (44, 1102, 0.85), (92, 1118, 0.86), (128, 1142, 0.68), (140, 1166, 0.4)], angle_deg=105,
             opacity=0.9, post_gap_ms=75, intent="第二缕较细的蓝发，顺着裙褶下线")
    p.stroke("hair_front", "taper", "#89b0ee", 5,
             [(8, 1094, 0.15), (48, 1108, 0.6), (92, 1124, 0.62), (122, 1146, 0.35)], opacity=0.78,
             post_gap_ms=55, intent="细发丝反光")
    # crisp edges / fold accents over the soft white passages
    p.stroke("cuff", "taper", "#7f86af", 3.4,
             [(0, 907, 0.2), (43, 868, 0.6), (103, 852, 0.72), (158, 860, 0.64), (207, 888, 0.48), (244, 930, 0.3)], opacity=0.6,
             post_gap_ms=55, intent="翻卷上缘的冷色勾边：把白褶从暗场里切出来")
    p.stroke("cuff", "taper", "#8b91b8", 3.0,
             [(0, 1003, 0.25), (55, 964, 0.6), (128, 946, 0.68), (197, 964, 0.6), (263, 1010, 0.45), (314, 1062, 0.25)], opacity=0.55,
             post_gap_ms=55, intent="第二层卷边的冷色折线")
    p.stroke("cuff", "taper", "#8f96bd", 3.0,
             [(0, 1085, 0.25), (52, 1068, 0.58), (114, 1068, 0.66), (170, 1092, 0.55), (218, 1134, 0.35)], opacity=0.52,
             post_gap_ms=55, intent="第三层褶底折线")
    p.stroke("cuff", "taper", "#9ba0c3", 2.6,
             [(282, 1110, 0.2), (322, 1158, 0.52), (360, 1226, 0.58), (396, 1300, 0.48), (426, 1374, 0.3)], opacity=0.5,
             post_gap_ms=55, intent="长垂褶的折脊线：从袖口一路带到底")
    p.stroke("cuff", "taper", "#ffffff", 22,
             [(236, 1010, 0.25), (268, 1040, 0.62), (288, 1076, 0.58), (296, 1100, 0.35)], opacity=0.42,
             post_gap_ms=60, intent="袖口最右侧的大块反光")
    p.end_chapter()


def paint_skin(p: Painter):
    p.begin_chapter("07 手部大形：掌与四指", stage="2 大形", group="hand_blockin")
    # --- palm / back of hand: five overlapping broad sweeps, wide at knuckles and tapering into the wrist ---
    p.ribbon("skin_base", "#f0d4da", [(352, 646, 0.86), (359, 698, 0.95), (370, 752, 0.96)],
             140, opacity=0.98, post_gap_ms=75, sample_step_px=12.0,
             intent="手背左侧上段：宽笔自指根压到掌中，左缘立住")
    p.ribbon("skin_base", "#f1d6dc", [(373, 748, 0.86), (389, 802, 0.95), (409, 852, 0.94), (432, 886, 0.84)],
             112, opacity=0.98, post_gap_ms=75, sample_step_px=11.0,
             intent="手背左侧下段：笔锋收窄，掌根向腕部收进去")
    p.ribbon("skin_base", "#f3d8dd", [(470, 606, 0.84), (489, 654, 0.94), (504, 708, 0.96)],
             134, opacity=0.98, post_gap_ms=75, sample_step_px=12.0,
             intent="手背右侧上段：承接指根，向右鼓起掌丘")
    p.ribbon("skin_base", "#f2d8dd", [(510, 704, 0.86), (516, 766, 0.95), (507, 830, 0.93), (490, 884, 0.82)],
             108, opacity=0.98, post_gap_ms=75, sample_step_px=11.0,
             intent="手背右侧下段：沿外缘收窄，手腕处只留一掌宽")
    p.ribbon("skin_base", "#f3d9df", [(420, 716, 0.86), (438, 776, 0.95), (454, 834, 0.94), (466, 888, 0.84)],
             128, opacity=0.98, post_gap_ms=75, sample_step_px=12.0,
             intent="掌心中央补笔：把左右两条肤色并成完整体积，直落到腕")
    # --- thumb (behind the horizontal fingers) ---
    p.ribbon("skin_base", "#eed1d8", [(307, 452, 0.8), (303, 496, 0.96), (306, 540, 0.96), (316, 578, 0.88), (326, 606, 0.7)],
             37, opacity=0.98, post_gap_ms=75, sample_step_px=8.0,
             intent="拇指：在横指后方竖落的一笔，只露出左侧一小段")
    # --- four fingers: each a single long tapered sweep ---
    p.ribbon("skin_base", "#f3d9dd", [(305, 260, 0.66), (335, 286, 0.82), (371, 313, 0.91), (411, 343, 0.95), (451, 373, 0.97), (483, 406, 0.98), (505, 441, 0.97), (516, 470, 0.9)],
             46, opacity=0.98, post_gap_ms=100, sample_step_px=8.0,
             intent="食指（最上长指）：从指尖向指根一气呵成，起笔轻、中段加压")
    p.ribbon("skin_base", "#f6dfe1", [(243, 432, 0.68), (278, 426, 0.85), (320, 423, 0.93), (365, 428, 0.95), (410, 440, 0.96), (455, 458, 0.97), (492, 478, 0.97), (517, 492, 0.9)],
             44, opacity=0.98, post_gap_ms=95, sample_step_px=8.0,
             intent="中指：近水平向左伸出，指尖到掌根压力渐增")
    p.ribbon("skin_base", "#f5dcdf", [(266, 520, 0.68), (298, 516, 0.85), (340, 510, 0.93), (385, 504, 0.95), (430, 506, 0.96), (475, 518, 0.97), (515, 538, 0.95), (535, 551, 0.86)],
             45, opacity=0.98, post_gap_ms=95, sample_step_px=8.0,
             intent="无名指：略向下弯，与中指留出细长负形")
    p.ribbon("skin_base", "#f4dbde", [(332, 610, 0.68), (360, 601, 0.85), (395, 588, 0.93), (435, 571, 0.95), (475, 562, 0.96), (508, 566, 0.96), (532, 579, 0.88)],
             43, opacity=0.98, post_gap_ms=95, sample_step_px=8.0,
             intent="小指：最短、最靠下，顺着手背上缘回收")
    # knuckle / web volume: shorter overlapping sweeps so the finger roots fuse into the hand
    p.ribbon("skin_base", "#f3d9dd", [(452, 398, 0.82), (475, 420, 0.94), (498, 446, 0.95), (516, 470, 0.86)],
             52, opacity=0.98, post_gap_ms=70, sample_step_px=9.0, intent="食指指根：补一笔短宽笔，让指根与手背长在一起")
    p.ribbon("skin_base", "#f6dfe1", [(448, 454, 0.82), (477, 467, 0.94), (505, 481, 0.95), (525, 493, 0.86)],
             53, opacity=0.98, post_gap_ms=70, sample_step_px=9.0, intent="中指指根：横向短笔加宽，形成关节体积")
    p.ribbon("skin_base", "#f5dcdf", [(452, 512, 0.82), (484, 522, 0.94), (516, 537, 0.95), (538, 551, 0.86)],
             53, opacity=0.98, post_gap_ms=70, sample_step_px=9.0, intent="无名指指根：略斜的短宽笔，连到掌面")
    p.ribbon("skin_base", "#f4dbde", [(462, 560, 0.82), (489, 568, 0.94), (516, 578, 0.95), (538, 588, 0.84)],
             50, opacity=0.98, post_gap_ms=70, sample_step_px=9.0, intent="小指指根：最后一笔，把小指收进手背")
    p.end_chapter()

    p.begin_chapter("08 前臂：从腕到尾", stage="2 大形", group="forearm_blockin")
    p.ribbon("forearm_base", "#f4dce0", [(449, 852, 0.86), (470, 925, 0.95), (493, 1004, 0.97), (521, 1092, 0.98), (551, 1184, 0.98), (583, 1284, 0.96), (609, 1372, 0.92), (622, 1410, 0.86)],
             138, opacity=0.98, post_gap_ms=90, sample_step_px=14.0,
             intent="前臂大形：从腕部向画框底部一笔长扫，保持由窄到宽的透视")
    p.ribbon("forearm_base", "#f8e3e5", [(498, 884, 0.6), (524, 968, 0.82), (552, 1058, 0.88), (580, 1150, 0.8), (604, 1244, 0.6)],
             52, opacity=0.6, post_gap_ms=75, sample_step_px=12.0,
             intent="前臂右侧受光面：提亮外缘，让圆柱体积转过去")
    p.end_chapter()

    # ---------------- shadows ----------------
    p.begin_chapter("09 手与腕的明暗交界", stage="3 明暗", group="hand_shade")
    p.stroke("skin_shade", "flat", "#b897b0", 58,
             [(312, 676, 0.45), (348, 660, 0.85), (394, 650, 0.9), (436, 653, 0.85), (456, 678, 0.62)], angle_deg=10,
             opacity=0.82, post_gap_ms=70, intent="指根下的长条投影：冷紫灰，横压在手背上")
    p.stroke("skin_shade", "flat", "#be9db3", 46,
             [(325, 735, 0.4), (356, 722, 0.82), (394, 716, 0.9), (432, 728, 0.82), (458, 756, 0.6)], angle_deg=-20,
             opacity=0.72, post_gap_ms=70, intent="掌中斜向暗面：顺小指方向切进去，留出掌丘亮面")
    p.ribbon("skin_shade", "#c6a8bb", [(514, 590, 0.5), (535, 650, 0.82), (541, 718, 0.86), (528, 788, 0.8), (507, 846, 0.68), (490, 876, 0.5)],
             36, opacity=0.68, post_gap_ms=70, sample_step_px=10.0,
             intent="手背右缘反暗：沿轮廓压一条冷紫，转出手指平面")
    p.stroke("skin_shade", "flat", "#c7a9ba", 38,
             [(394, 858, 0.45), (432, 870, 0.78), (472, 876, 0.76), (508, 860, 0.55), (524, 842, 0.35)], angle_deg=100,
             opacity=0.58, post_gap_ms=65, intent="腕部横向阴影：把掌与臂的转折压出来")
    # under-finger shadows (thin)
    p.stroke("skin_shade", "taper", "#c09db2", 11,
             [(332, 291, 0.2), (366, 314, 0.68), (407, 344, 0.8), (448, 372, 0.78), (483, 400, 0.65), (503, 430, 0.42)], opacity=0.68,
             post_gap_ms=58, intent="食指下缘的窄暗带，与背景分开")
    p.stroke("skin_shade", "taper", "#c4a0b5", 10,
             [(262, 443, 0.18), (298, 438, 0.62), (340, 437, 0.75), (384, 445, 0.78), (428, 459, 0.66), (468, 477, 0.45)], opacity=0.68,
             post_gap_ms=58, intent="中指下缘的窄暗带")
    p.stroke("skin_shade", "taper", "#c4a0b5", 10,
             [(283, 533, 0.18), (318, 528, 0.62), (360, 524, 0.74), (405, 522, 0.76), (451, 528, 0.64), (489, 544, 0.42)], opacity=0.66,
             post_gap_ms=58, intent="无名指下缘的窄暗带")
    p.stroke("skin_shade", "taper", "#c4a0b5", 10,
             [(342, 622, 0.18), (373, 614, 0.62), (411, 601, 0.74), (452, 585, 0.76), (489, 580, 0.64), (516, 586, 0.42)], opacity=0.66,
             post_gap_ms=58, intent="小指下缘的窄暗带")
    p.stroke("skin_shade", "taper", "#bf9db2", 10,
             [(310, 468, 0.15), (313, 505, 0.58), (317, 542, 0.6), (325, 568, 0.35)], opacity=0.55,
             post_gap_ms=55, intent="拇指侧面的窄影")
    p.end_chapter()

    p.begin_chapter("10 前臂明暗与腕部结构", stage="3 明暗", group="forearm_shade")
    p.ribbon("skin_shade", "#ceadbe", [(420, 916, 0.4), (438, 990, 0.72), (460, 1082, 0.82), (487, 1180, 0.82), (517, 1278, 0.78), (546, 1364, 0.62), (558, 1410, 0.5)],
             38, opacity=0.68, post_gap_ms=70, sample_step_px=12.0,
             intent="前臂左侧转折暗带：从腕一路带到画框底，顺圆柱走")
    p.ribbon("skin_shade", "#c9a9bc", [(510, 884, 0.35), (530, 950, 0.65), (555, 1028, 0.76), (582, 1120, 0.76), (606, 1208, 0.62), (622, 1276, 0.45)],
             30, opacity=0.6, post_gap_ms=70, sample_step_px=12.0,
             intent="前臂右缘内侧的窄暗面，压出外轮廓反光")
    p.stroke("skin_shade", "flat", "#c8a8ba", 34,
             [(414, 900, 0.35), (438, 910, 0.65), (472, 915, 0.72), (504, 902, 0.55)], angle_deg=80,
             opacity=0.5, post_gap_ms=65, intent="腕横纹下的柔影：让腕骨微微鼓起")
    p.stroke("skin_shade", "taper", "#b594aa", 7,
             [(436, 984, 0.15), (468, 992, 0.55), (496, 986, 0.58)], opacity=0.48, post_gap_ms=50,
             intent="腕部短折纹，只用一小笔")
    p.end_chapter()

    # ---------------- highlights ----------------
    p.begin_chapter("11 高光：手指与掌丘", stage="4 光色", group="hand_light")
    p.stroke("skin_light", "taper", "#fff7f2", 13,
             [(323, 279, 0.15), (349, 293, 0.62), (378, 310, 0.8), (413, 330, 0.82), (448, 352, 0.72), (477, 380, 0.55), (498, 414, 0.35)], opacity=0.78,
             post_gap_ms=62, intent="食指上缘长高光：从指节向指尖提亮，中段最宽")
    p.stroke("skin_light", "taper", "#fff6f1", 12,
             [(259, 423, 0.15), (293, 418, 0.62), (332, 415, 0.8), (372, 419, 0.8), (414, 428, 0.7), (452, 444, 0.5), (482, 463, 0.3)], opacity=0.76,
             post_gap_ms=62, intent="中指高光：贴住上侧受光边，尾端逐渐收细")
    p.stroke("skin_light", "taper", "#fff5f0", 12,
             [(282, 512, 0.15), (315, 506, 0.62), (356, 500, 0.8), (398, 500, 0.8), (440, 508, 0.68), (479, 524, 0.48), (506, 542, 0.28)], opacity=0.74,
             post_gap_ms=62, intent="无名指高光：略下弯，顺指骨方向")
    p.stroke("skin_light", "taper", "#fff4ef", 11,
             [(345, 604, 0.15), (375, 594, 0.62), (411, 580, 0.8), (449, 566, 0.78), (485, 560, 0.62), (513, 568, 0.4)], opacity=0.72,
             post_gap_ms=62, intent="小指高光：短而集中，靠近指根")
    p.stroke("skin_light", "flat", "#fff0e9", 70,
             [(366, 712, 0.4), (384, 750, 0.75), (408, 792, 0.78), (436, 824, 0.62)], angle_deg=70, opacity=0.36,
             post_gap_ms=70, intent="掌丘柔光：用很低的透明度扫一大块，避免死白")
    p.stroke("skin_light", "flat", "#ffede8", 46,
             [(496, 700, 0.35), (506, 744, 0.68), (500, 790, 0.68), (488, 830, 0.5)], angle_deg=65, opacity=0.34,
             post_gap_ms=65, intent="手背右侧的柔光面")
    p.stroke("skin_light", "taper", "#fff8f3", 9,
             [(486, 610, 0.2), (503, 650, 0.58), (512, 696, 0.62), (511, 740, 0.45)], opacity=0.55,
             post_gap_ms=58, intent="手背右缘细长反光，把轮廓提起来")
    p.end_chapter()

    p.begin_chapter("12 前臂高光与冷反光", stage="4 光色", group="forearm_light")
    p.stroke("skin_light", "flat", "#fff3ef", 50,
             [(466, 938, 0.35), (488, 1018, 0.72), (516, 1108, 0.78), (546, 1198, 0.74), (576, 1296, 0.68), (598, 1374, 0.52)], angle_deg=105,
             opacity=0.4, post_gap_ms=75, intent="前臂中轴的大面积柔光：一笔长扫，留出两侧暗面")
    p.stroke("skin_light", "taper", "#fffaf5", 22,
             [(482, 988, 0.2), (505, 1066, 0.65), (531, 1148, 0.72), (559, 1236, 0.68), (585, 1324, 0.52), (602, 1388, 0.3)], opacity=0.58,
             post_gap_ms=68, intent="前臂高光脊：更窄更亮，沿骨轴走")
    p.stroke("skin_light", "taper", "#ffeef4", 8,
             [(496, 945, 0.2), (519, 1010, 0.55), (545, 1085, 0.62), (571, 1168, 0.5)], opacity=0.55,
             post_gap_ms=58, intent="靠右的冷粉反光，细长一笔")
    p.stroke("skin_light", "flat", "#fff5f0", 44,
             [(424, 890, 0.35), (460, 902, 0.7), (496, 896, 0.65), (524, 878, 0.45)], angle_deg=100,
             opacity=0.42, post_gap_ms=65, intent="腕骨亮面：横着提一笔，让手腕鼓起来")
    p.end_chapter()

    # ---------------- linework, nails, cords ----------------
    p.begin_chapter("13 轮廓、指甲与细线", stage="6 细节刻画", group="details")
    # nails
    for path, hi_path, col, hi_col, intent in [
        ([(300, 258, 0.8), (311, 260, 0.95), (323, 263, 0.95), (337, 270, 0.7)], [(305, 258, 0.45), (318, 260, 0.75), (330, 265, 0.55)], "#719dd0", "#d7ecff", "食指指甲：蓝紫甲面，顺指轴拉长的一笔"),
        ([(240, 431, 0.8), (251, 431, 0.95), (263, 433, 0.95), (276, 439, 0.7)], [(244, 431, 0.45), (256, 432, 0.75), (268, 435, 0.55)], "#7ca5d5", "#d9edff", "中指指甲"),
        ([(264, 518, 0.8), (276, 518, 0.95), (288, 521, 0.95), (300, 527, 0.7)], [(268, 518, 0.45), (281, 519, 0.75), (292, 523, 0.55)], "#789fd1", "#d4eaff", "无名指指甲"),
        ([(329, 609, 0.8), (340, 607, 0.95), (351, 610, 0.95), (361, 616, 0.7)], [(333, 608, 0.45), (344, 608, 0.75), (354, 612, 0.55)], "#84a9d5", "#ddefff", "小指指甲"),
    ]:
        p.stroke("details", "flat", col, 15.5, path, angle_deg=100, opacity=0.94, post_gap_ms=45, intent=intent + "，先铺蓝紫")
        p.stroke("details", "taper", hi_col, 4.2, hi_path, opacity=0.8, post_gap_ms=40, intent="甲面冷白高光")
    p.stroke("details", "taper", "#4e6292", 2.2,
             [(307, 270, 0.15), (319, 266, 0.55), (331, 270, 0.35), (335, 274, 0.15)], opacity=0.78, post_gap_ms=42,
             intent="食指指甲前缘的细线")
    p.stroke("details", "taper", "#566796", 2.0,
             [(242, 440, 0.15), (254, 437, 0.55), (266, 440, 0.32)], opacity=0.72, post_gap_ms=42,
             intent="中指指甲前缘细线")
    p.stroke("details", "taper", "#566796", 2.0,
             [(267, 528, 0.15), (279, 525, 0.55), (291, 529, 0.32)], opacity=0.72, post_gap_ms=42,
             intent="无名指指甲前缘细线")
    p.stroke("details", "taper", "#566796", 2.0,
             [(331, 618, 0.15), (344, 615, 0.55), (356, 619, 0.32)], opacity=0.72, post_gap_ms=42,
             intent="小指指甲前缘细线")
    # finger outlines
    outlines = [
        ("#7b6595", 3.2, [(303, 252, 0.15), (334, 278, 0.65), (372, 305, 0.8), (412, 334, 0.82), (452, 364, 0.72), (486, 398, 0.6), (506, 435, 0.45), (515, 465, 0.25)], 0.82, "食指上缘：细长紫灰线，贴住受光边"),
        ("#8a719d", 2.7, [(315, 272, 0.15), (350, 302, 0.6), (392, 330, 0.75), (436, 360, 0.75), (472, 392, 0.65), (496, 424, 0.5), (507, 458, 0.3)], 0.68, "食指下缘：轻勾，留出反光"),
        ("#7b6595", 3.0, [(241, 425, 0.15), (276, 419, 0.55), (320, 416, 0.75), (365, 421, 0.8), (410, 432, 0.75), (455, 449, 0.6), (492, 469, 0.45), (515, 485, 0.25)], 0.82, "中指上缘轮廓"),
        ("#8a719d", 2.7, [(246, 443, 0.15), (282, 437, 0.55), (325, 436, 0.7), (372, 443, 0.75), (416, 457, 0.7), (458, 476, 0.55), (494, 495, 0.35)], 0.68, "中指下缘轮廓"),
        ("#7b6595", 2.9, [(264, 513, 0.15), (298, 507, 0.55), (340, 501, 0.75), (386, 496, 0.8), (430, 497, 0.75), (476, 508, 0.6), (512, 528, 0.4)], 0.82, "无名指上缘轮廓"),
        ("#8a719d", 2.6, [(272, 536, 0.15), (306, 530, 0.55), (350, 524, 0.7), (396, 518, 0.75), (438, 521, 0.7), (480, 534, 0.55), (516, 552, 0.35)], 0.68, "无名指下缘轮廓"),
        ("#7b6595", 2.9, [(333, 600, 0.15), (360, 592, 0.55), (396, 579, 0.75), (436, 562, 0.8), (476, 553, 0.72), (508, 558, 0.5), (530, 568, 0.3)], 0.82, "小指上缘轮廓"),
        ("#8a719d", 2.6, [(330, 622, 0.15), (360, 614, 0.55), (398, 601, 0.72), (438, 584, 0.76), (476, 575, 0.7), (506, 579, 0.55), (528, 592, 0.3)], 0.68, "小指下缘轮廓"),
        ("#74608e", 3.5, [(302, 645, 0.2), (312, 695, 0.6), (322, 745, 0.75), (340, 795, 0.78), (365, 838, 0.7), (392, 870, 0.55), (410, 888, 0.3)], 0.82, "手掌左缘：从指根一路落到腕"),
        ("#7c6592", 3.5, [(515, 525, 0.2), (540, 565, 0.55), (552, 620, 0.75), (557, 690, 0.78), (548, 760, 0.72), (528, 820, 0.6), (510, 860, 0.4)], 0.8, "手掌右缘：贴着白色蝶饰一侧"),
        ("#806a96", 2.8, [(291, 455, 0.15), (289, 500, 0.55), (294, 545, 0.6), (304, 575, 0.35)], 0.72, "拇指左缘轮廓"),
        ("#8a719d", 2.6, [(316, 458, 0.15), (319, 500, 0.55), (322, 545, 0.55), (324, 570, 0.3)], 0.65, "拇指右缘轮廓"),
        ("#8c749e", 2.6, [(395, 858, 0.15), (430, 868, 0.55), (468, 873, 0.6), (505, 860, 0.35)], 0.6, "腕部折线：轻描一掌宽"),
        ("#75618f", 3.0, [(389, 892, 0.2), (408, 968, 0.6), (432, 1055, 0.7), (461, 1155, 0.75), (495, 1260, 0.75), (534, 1360, 0.6), (554, 1410, 0.4)], 0.78, "前臂左缘轮廓：长弧一笔到底"),
        ("#806a96", 2.9, [(516, 880, 0.2), (531, 935, 0.55), (557, 1010, 0.7), (584, 1100, 0.72), (610, 1200, 0.65), (629, 1280, 0.5)], 0.74, "前臂右缘轮廓"),
    ]
    for col, dia, pts, op, intent in outlines:
        p.stroke("details", "taper", col, dia, pts, opacity=op, post_gap_ms=48, intent=intent)
    # knuckle creases / tendon hints
    for col, dia, pts, op, intent in [
        ("#b594ad", 4.5, [(444, 388, 0.15), (457, 380, 0.5), (470, 382, 0.45), (481, 393, 0.2)], 0.55, "食指近节折纹：一小段弧，提示指节"),
        ("#b594ad", 4.0, [(447, 450, 0.15), (461, 445, 0.5), (475, 449, 0.42), (486, 460, 0.2)], 0.5, "中指指节折纹"),
        ("#b594ad", 4.0, [(459, 508, 0.15), (473, 505, 0.5), (487, 510, 0.42), (497, 520, 0.2)], 0.5, "无名指指节折纹"),
        ("#b594ad", 3.8, [(471, 557, 0.15), (484, 554, 0.48), (496, 559, 0.4), (506, 568, 0.2)], 0.48, "小指指节折纹"),
        ("#c2a1b5", 5.0, [(372, 735, 0.1), (386, 752, 0.45), (402, 770, 0.4), (415, 790, 0.15)], 0.42, "掌心的斜向掌纹，弱化处理"),
        ("#c2a1b5", 4.0, [(330, 662, 0.1), (350, 676, 0.42), (372, 686, 0.35)], 0.36, "拇指根部的掌纹"),
    ]:
        p.stroke("details", "taper", col, dia, pts, opacity=op, post_gap_ms=45, intent=intent)
    # thin luminous cords
    cords = [
        (3.0, "#d8d6ea", 0.8, [(498, 438, 0.15), (512, 446, 0.55), (525, 460, 0.55), (531, 477, 0.25)], "指根细线：从手背后绕出"),
        (2.4, "#c9c8df", 0.7, [(504, 432, 0.15), (519, 442, 0.5), (532, 455, 0.5), (537, 470, 0.2)], "指根第二道细线"),
        (3.2, "#d9d8eb", 0.85, [(410, 850, 0.15), (444, 880, 0.55), (489, 900, 0.6), (526, 923, 0.35)], "腕部交叉细绳：第一道"),
        (2.6, "#b9bddb", 0.75, [(430, 872, 0.15), (462, 894, 0.52), (499, 916, 0.48), (518, 934, 0.25)], "腕部交叉细绳：第二道，与第一道相交"),
        (3.0, "#dcd9ec", 0.82, [(506, 1000, 0.15), (548, 1054, 0.55), (590, 1117, 0.6), (631, 1186, 0.4)], "前臂上斜向细绳"),
        (2.6, "#c1c2dd", 0.72, [(472, 1032, 0.15), (520, 1092, 0.55), (565, 1162, 0.6), (608, 1238, 0.35)], "前臂第二道细绳"),
        (2.4, "#d5d3e8", 0.7, [(552, 1240, 0.15), (590, 1282, 0.5), (625, 1332, 0.35)], "前臂下段细绳"),
        (2.2, "#b7bcd9", 0.62, [(586, 1080, 0.15), (558, 1128, 0.5), (530, 1180, 0.48), (507, 1228, 0.3)], "前臂交叉细绳：反向斜穿"),
        (2.0, "#c8c9e2", 0.6, [(640, 1138, 0.15), (610, 1198, 0.5), (580, 1262, 0.42), (552, 1328, 0.25)], "前臂下段反向细绳"),
    ]
    for dia, col, op, pts, intent in cords:
        p.stroke("details", "taper", col, dia, pts, opacity=op, post_gap_ms=42, intent=intent)
    # small bead where cords cross
    p.stroke("details", "flat", "#e8e6f3", 10, [(471, 888, 0.7), (476, 893, 0.95), (480, 899, 0.7)], angle_deg=60,
             opacity=0.9, post_gap_ms=42, intent="细绳交点的小珠：一点冷白")
    p.stroke("details", "flat", "#d7d8eb", 8, [(588, 1048, 0.65), (594, 1054, 0.9), (598, 1062, 0.65)], angle_deg=40,
             opacity=0.82, post_gap_ms=42, intent="前臂细绳交点的小珠")
    # ring on ring finger
    p.stroke("details", "taper", "#9ca9d3", 4.0,
             [(486, 512, 0.2), (497, 522, 0.62), (505, 535, 0.55)], opacity=0.82, post_gap_ms=42,
             intent="无名指上的细戒圈：一小段冷银")
    p.stroke("details", "flat", "#f0effa", 7, [(498, 521, 0.65), (503, 527, 0.9), (505, 532, 0.65)], angle_deg=45,
             opacity=0.85, post_gap_ms=42, intent="戒圈上的小亮点")
    p.end_chapter()

    # ---------------- final sparkle / fx ----------------
    p.begin_chapter("14 收束：冷光与蝴蝶尘", stage="6 细节刻画", group="fx")
    for (x, y, d, col, op) in [
        (543, 342, 9, "#9feaff", 0.65), (600, 455, 7, "#8bd9fb", 0.55), (520, 788, 6, "#bfefff", 0.5),
        (84, 870, 8, "#9bd8ff", 0.45), (566, 590, 7, "#e6f8ff", 0.55), (603, 688, 5, "#ffffff", 0.5),
        (170, 1110, 6, "#c8d8ff", 0.45), (470, 1205, 5, "#fff2f4", 0.45),
    ]:
        p.stroke("fx", "flat", col, d, [(x, y, 0.5), (x + 1, y + 1, 0.9)], angle_deg=90, opacity=op,
                 post_gap_ms=30, intent="漂浮的冷光尘点，收束画面")
    # tiny cross glints
    for (x, y, s, col, op) in [(300, 130, 7, "#e9ffff", 0.85), (536, 170, 6, "#dffcff", 0.75), (612, 70, 5, "#d2f4ff", 0.7), (165, 760, 5, "#d9efff", 0.55)]:
        p.stroke("fx", "taper", col, 2.2, [(x - s, y, 0.1), (x, y, 0.85), (x + s, y, 0.1)], opacity=op, post_gap_ms=30, intent="十字星芒")
        p.stroke("fx", "taper", col, 2.2, [(x, y - s, 0.1), (x, y, 0.85), (x, y + s, 0.1)], opacity=op, post_gap_ms=30, intent="十字星芒")
    p.end_chapter()


def build_painter(version: str = "B0") -> Painter:
    p = Painter(version=version, parent_version="blank", width=W, height=H, origin=ORIGIN)
    for layer in ["bg", "bg_fx", "hair", "butterfly", "ornament", "cuff", "hair_front", "forearm_base",
                  "skin_base", "skin_shade", "skin_light", "details", "fx"]:
        p.layer_create(layer, name=layer)
    paint_background(p)
    paint_hair(p)
    paint_butterfly(p)
    paint_ornament(p)
    paint_cuff(p)
    paint_skin(p)
    p.end_chapter()
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--preview", default=None)
    ap.add_argument("--version", default="B0")
    args = ap.parse_args()
    p = build_painter(args.version)
    if args.preview:
        p.dump(Path(args.preview).parent)
        rgba = replay_events(p.width, p.height, p.origin, p.events, background=None)
        Image.fromarray(rgba).save(args.preview)
        print("preview ->", args.preview, "events", len(p.events), "strokes", p.stroke_count)
    if args.out:
        out = Path(args.out)
        p.dump(out)
        rgba = replay_events(p.width, p.height, p.origin, read_events_jsonl(out / "events.jsonl"), background=None)
        Image.fromarray(rgba).save(out / "final.png")
        print("run ->", out, "events", len(p.events), "strokes", p.stroke_count)


if __name__ == "__main__":
    main()
