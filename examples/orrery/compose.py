"""Tidal Orrery. A study of linked lighting decisions made with ordinary brushes.

Run from the repository root using python3 -m examples.orrery.compose OUTPUT.
Positive z points at the viewer. No image, texture, path tracer or baked frame
is read by this drawing program.
"""

import argparse
from math import atan2, cos, dist, exp, hypot, pi, sin, sqrt, tau
from pathlib import Path
from random import Random

from painted_skin import series, svg
from painted_skin.light import Sphere, clamp01, disk_visibility, illumination, mix

SIZE = (1280, 800)
CX, CY, HORIZON = 643, 321, 551
MOON = Sphere((CX, CY, 47.0), 72.0)
GUIDES = Path(__file__).with_name("rings.svg")
RINGS = ("dial", "orbit", "meridian")


def read_rings(file=GUIDES):
    guides = svg.read(file, SIZE)
    if set(guides) != set(RINGS):
        raise ValueError("expected dial, orbit and meridian")
    for name in RINGS:
        g = guides[name]
        if not isinstance(g, svg.Ellipse) or (g.cx, g.cy) != (CX, CY):
            raise ValueError(f"{name} must be an ellipse centred on the moon")
        if not 0 < g.ry <= g.rx:
            raise ValueError(f"{name} needs a horizontal major axis before rotation")
    if (
        not MOON.radius + abs(MOON.center[2])
        < guides["meridian"].rx
        < guides["dial"].rx
        < guides["orbit"].rx
    ):
        raise ValueError("preserve concentric radii order for depth sorting")
    return guides


LABELS = [
    "初升",
    "越岭",
    "流金",
    "将合",
    "初亏",
    "渐隐",
    "弦光",
    "一隙",
    "全食",
    "复明",
    "新弦",
    "重燃",
    "将圆",
    "离月",
    "浮银",
    "清昼",
    "天青",
]


class Drawing:
    def __init__(self, t, *, rings=None, reverse_orbit=False):
        self.rings = read_rings() if rings is None else rings
        self.reverse_orbit = reverse_orbit
        self.rand = Random(19590122)
        self.events = []
        self.t = t
        self.sun = Sphere((CX + 222 * t, CY - 113 * t + 20 * t * t, -360.0), 66.0)
        self.sx, self.sy, _ = self.sun.center
        self.distance = hypot(self.sx - CX, self.sy - CY)
        self.aperture = disk_visibility(self.distance, self.sun.radius, MOON.radius)
        self.day = self.aperture**0.6
        self.hot = mix("#FFA450", "#FFF1D3", 0.5 + 0.5 * t)
        self.rim = mix("#FEAD6A", "#FFEBB0", 0.5 + 0.5 * t)
        self.shadow = "#0C192A"

    def tone(self, night, dawn, high, exposure=1.0):
        return mix(night, mix(dawn, high, 0.5 + 0.5 * self.t), self.day * exposure)

    def group(self, id, label, why):
        self.layer, self.stage, self.why = id, label, why
        self.events.append(
            dict(op="layer.create", id="layer_" + id, layer=id, stage=label, name=label[3:])
        )
        self.number = 0

    def line(self, rgb, width, pts, alpha=1.0, hard=0.97, tool="taper", note=None):
        self.number += 1
        controls = [[round(x, 3), round(y, 3), round(p, 4)] for x, y, p in pts]
        self.events.append(
            dict(
                op="stroke",
                id=f"{self.layer}_{self.number:04d}",
                layer=self.layer,
                stage=self.stage,
                intent=note or self.why,
                color=rgb,
                diameter_px=round(width, 3),
                opacity=round(alpha, 4),
                hardness=round(hard, 4),
                preset=tool,
                aspect_ratio=1,
                sample_step_px=round(max(0.7, min(5.0, width / 4)), 3),
                control_points=controls,
            )
        )

    def dot(self, x, y, radius, color, opacity=1.0, hard=0.99, note=None):
        # A short press with a circular flat brush. Calibrated first dab at
        # about .17 diameters from touchdown on the stock brush.
        d = max(1.0, radius * 2 / 1.174)
        if d < 11:
            reach = 0.8 + 0.38 * radius
            self.line(
                color,
                max(1.0, 1.35 * radius),
                [(x - reach, y - 0.13, 0.4), (x + reach, y + 0.16, 0.83)],
                opacity,
                hard,
                note=note,
            )
        else:
            self.line(
                color, d, [(x - 0.17 * d, y, 1), (x + 0.065 * d, y, 1)], opacity, hard, "flat", note
            )

    def star(self, x, y, r, c, angle=0):
        self.dot(x, y, r * 1.8, c, 0.35, 0.07)
        for a, span in [(angle, 0.57), (angle + pi / 2, 1)]:
            dx, dy = cos(a) * span * r, sin(a) * span * r
            self.line(
                c,
                max(1, r * 0.21),
                [(x - dx, y - dy, 0.05), (x, y, 0.83), (x + dx, y + dy, 0.045)],
                0.99,
            )
        self.dot(x, y, r * 0.15, "#FFFDEC")

    def sky(self):
        r = self.rand.uniform
        self.group("sky", "01 天光", "宽笔从天顶向海平面推进，给画面留出最亮的一线。")
        bands = [
            (315, 767, "#071629", "#152744", "#0F375D", 1, 0.99),
            (368, 741, "#21496B", "#785574", "#5298BA", 0.95, 0.32),
            (424, 580, "#21516D", "#C77777", "#AACAD7", 0.99, 0.3),
            (498, 371, "#42ACA4", "#F89968", "#FFE1A6", 0.96, 0.28),
            (529, 201, "#98D1B9", "#FFCD88", "#FFE1A8", 0.94, 0.24),
        ]
        for i, (y, w, a, b, c, op, hard) in enumerate(bands):
            self.line(
                self.tone(a, b, c),
                w,
                [(-700, y + 2, 1), (644, y - 8 + i, 1), (1922, y, 1)],
                op,
                hard,
                "flat",
            )
        self.dot(self.sx, self.sy, 454, self.tone("#41C5BB", "#FF9C4A", "#FFE688"), 0.79, 0.08)
        self.dot(self.sx, self.sy, 313, self.tone("#6DDAE5", "#FD893D", "#FFBE5F"), 0.59, 0.23)
        self.group("cloud", "02 流云和星轨", "顺风向收锋。只给云的下缘留受光的碎边。")
        for side in (-1, 1):
            for _ in range(6):
                y = r(66, 410)
                x = r(20, 325) if side < 0 else r(963, 1280)
                angle = r(-0.19, -0.055) * (-side)
                length = r(155, 405)
                thick = r(9, 58)
                for k in range(6):
                    shift = r(-0.4, 0.4) * thick
                    reach = r(0.45, 1.18)
                    lift = r(4, 25)
                    base = x + r(-80, 70)
                    path = []
                    for u, p in [
                        (-1, 0.15),
                        (-0.55, 0.8),
                        (-0.17, 0.97),
                        (0.34, 0.63),
                        (0.65, 0.35),
                        (1, 0.05),
                    ]:
                        d = length * reach * u
                        path.append((base - side * d, y + shift + angle * d + lift * u * u, p))
                    cloud = self.tone("#224265", "#A85E73", "#D8D7D0")
                    if k in (2, 5):
                        cloud = self.tone("#548198", "#FFAB77", "#FFF5CE")
                    self.line(cloud, thick * r(0.12, 0.78), path, r(0.18, 0.52), r(0.22, 0.88))
                self.line(
                    self.tone("#6BA7A9", "#FFD394", "#FFEFAA"),
                    1.8 + r(0, 2),
                    [
                        (
                            x - side * u * length,
                            y + angle * u * length + thick * 0.43 + 9 * u * u,
                            p,
                        )
                        for u, p in [(-0.69, 0.1), (-0.15, 0.91), (0.46, 0.44), (0.91, 0.01)]
                    ],
                    0.84,
                )
        for _ in range(84):
            x, y = r(18, 1264), r(10, 372)
            self.dot(x, y, r(0.43, 1.53), self.tone("#DFFAFF", "#FFDEA2", "#FFEDD4"), r(0.45, 0.98))
        for x, y, a in [
            (170, 155, 8),
            (303, 74, 7),
            (955, 121, 12),
            (1018, 242, 5),
            (382, 281, 10.6),
            (708, 58, 6),
            (89, 295, 3.9),
        ]:
            self.star(x, y, a, "#FFEDB4", 0.05 + 0.025 * a)

    def hills(self):
        r = self.rand.uniform
        self.group("land", "04 海岬", "逆光让远岸偏浅。相邻山岬错开尖端，近岸压成深蓝。")
        for j, (base, depth, col) in enumerate(
            [
                (527, 55, self.tone("#397489", "#D28C73", "#C99485")),
                (540, 73, self.tone("#224560", "#845776", "#7D7F97")),
                (560, 93, self.tone("#14374A", "#613F60", "#445A75")),
                (575, 104, self.tone("#152336", "#342D4A", "#293D58")),
            ]
        ):
            for s in [-1, 1]:
                x0 = 0 if s == 1 else 1280
                length = r(580, 724) - j * 72
                ridge = []
                for k in range(18):
                    u = k / 17
                    x = x0 + s * (u * (length + 106) - 106)
                    high = depth * (0.97 - u) + r(-24, 24) * (0.8 - u * 0.28)
                    ridge.append((x, base - high + 26, r(0.6, 1)))
                ridge[-1] = (ridge[-1][0], base + 19, 0.03)
                self.line(col, 92, ridge, 1, 0.985)
                crest = [(x, y - 48 * p, p * 0.62) for x, y, p in ridge]
                self.line(col, 19, crest, 0.7, 0.85)
                for k in range(2, 13):
                    x, y, p = ridge[k]
                    self.line(
                        col,
                        r(20, 39),
                        [
                            (x - 20 * s, y + 72, 0.95),
                            (x, y - 36 * p, 0.98),
                            (x + s * r(30, 88), y - 60 * p, 0.09),
                        ],
                        0.92,
                    )
        self.line(
            self.tone("#8AE2C9", "#FFD892", "#FFFFBE"),
            38,
            [(-95, 558, 0.5), (648, 557, 0.91), (1436, 555, 0.6)],
            0.69,
            0.22,
        )

    def arc(self, point, a, b, width, rgb, alpha=1, pressure=0.86, note=None):
        # Foreshortening compresses the tips. Keep the two endpoints and the
        # pressure, but use fewer handles on short, almost stationary arcs.
        for n in range(6, 1, -1):
            pts = [(*point(a + (b - a) * i / n)[:2], pressure) for i in range(n + 1)]
            if sum(dist(p, q) for p, q in zip(pts, pts[1:])) >= 2.003 * n:
                break
        self.line(
            rgb,
            width,
            pts,
            alpha,
            0.993,
            note=note,
        )

    def ring(self, index, front):
        # Orthographic projection of a tilted circle. Split at z=0; the
        # instrument's two halves are separated by the moon's paint layer.
        guide = self.rings[RINGS[index]]
        r, tilt, angle = guide.rx, guide.ry / guide.rx, guide.angle
        half = (5.4, 5.2, 3.6)[index]
        ca, sa = cos(angle), sin(angle)
        depth = sqrt(1 - tilt * tilt)
        direction = -1 if index == 2 or (index == 1 and self.reverse_orbit) else 1
        a = 0 if front == (direction > 0) else pi

        def point(u, dr=0):
            v = (r + dr) * cos(u)
            w = (r + dr) * tilt * sin(u)
            return (
                guide.cx + ca * v - sa * w,
                guide.cy + sa * v + ca * w,
                direction * (r + dr) * sin(u) * depth,
            )

        dark = self.tone("#0C2233", "#382739", "#25364A")
        # Mechanical silhouette and cut edges.
        for j in range(2):
            self.arc(point, a + j * pi / 2 - 0.008, a + (j + 1) * pi / 2 + 0.008, half * 2.32, dark)
        for k in range(20):
            p = a + pi * k / 20
            u = p + pi / 40
            pos = point(u)
            x, y, z = pos
            v = point(u, 1)
            normal = [v[0] - x, v[1] - y, v[2] - z]
            # Curved brass catches the source on the inner bevel. Test
            # occlusion against the moon independently of sky exposure.
            diffuse, shine, vis = illumination(
                pos, [-normal[0], -normal[1], 0.24 - normal[2]], self.sun, (MOON,), 8
            )
            lit = clamp01((diffuse + 0.25 * vis) * 0.7 + 0.21 * sin(6 * u + index) + 0.13)
            metal = mix("#243A49", mix("#A96B41", "#EFC896", 0.63 + 0.34 * sin(4 * u)), lit)
            highlight = mix("#92735A", "#FFF3BB", lit + 0.4 * shine)
            self.arc(point, p - 0.003, p + pi / 20 + 0.005, half * 1.33, metal, 0.99)
            self.arc(
                lambda q: point(q, -half * 0.7),
                p - 0.0031,
                p + pi / 20 + 0.007,
                1.42,
                highlight,
                0.96,
            )
            if k % 3 != 1:
                self.arc(
                    lambda q: point(q, half * 0.57),
                    p + 0.006,
                    p + pi / 20 - 0.004,
                    1.08,
                    highlight,
                    0.82,
                )
            if k % 5 == 0:
                self.dot(x, y, half * 1.38, dark)
                # Against the dark disk, lead the stud's glint towards the
                # projected sun. Blend back into the sky-facing top-left accent
                # over one stud width at the limb.
                on_disk = clamp01((MOON.radius + half - hypot(x - CX, y - CY)) / (2 * half))
                bearing = atan2(self.sy - y, self.sx - x)
                dx = (1 - on_disk) * -1 + on_disk * 1.5 * cos(bearing)
                dy = (1 - on_disk) * -1 + on_disk * 1.5 * sin(bearing)
                self.dot(x + dx, y + dy, half * 0.86, highlight)
        if not index:
            for j in range(3):
                self.arc(
                    lambda t: point(t, 14),
                    a + j * pi / 3 - 0.002,
                    a + (j + 1) * pi / 3 + 0.002,
                    1.18,
                    "#F5CB82",
                    0.81,
                )
                self.arc(
                    lambda t: point(t, -22),
                    a + j * pi / 3 - 0.004,
                    a + (j + 1) * pi / 3 + 0.004,
                    1.25,
                    "#FFE19A",
                    0.72,
                )
            for k in range(60):
                u = a + k * pi / 60
                pad = 4 + (4 if k % 3 == 0 else 0) + (7 if k % 6 == 0 else 0)
                self.line(
                    "#F4CC83",
                    1.6 if k % 3 == 0 else 1.05,
                    [(*point(u, -9)[:2], 0.93), (*point(u, -9 - pad)[:2], 0.45)],
                    0.92,
                )
        for u in [a + 0.21 * pi, a + 0.63 * pi]:
            x, y, z = point(u)
            self.star(x, y, 9.5 - index + 1.83 * cos(u), "#FFF0AE", angle + u)

    def light(self):
        self.group("corona", "03 日冕", "日轮移向月背，外圈变冷。保留内圈散射的微光。")
        x, y = self.sx, self.sy
        for radius, op, hard, c in [
            (274, 0.68, 0.26, self.tone("#399BA4", "#FFAB47", "#FA9675")),
            (174, 0.82, 0.4, self.tone("#70D1C2", "#FFB43D", "#FFD47D")),
            (109, 0.94, 0.46, self.tone("#9CFBEC", "#FFE185", "#FFEA97")),
            (79, 0.97, 0.72, self.tone("#F1FFF7", "#FFE880", "#FFF9CA")),
            (66, 1, 0.998, "#FFFCD9"),
        ]:
            self.dot(x, y, radius, c, op, hard)
        # Short tendrils in the solar atmosphere. Their positions follow the
        # emitting disk, even during the eclipse.
        for _ in range(27):
            a = self.rand.uniform(0, tau)
            length = self.rand.uniform(83, 141)
            self.line(
                "#FFFADE",
                self.rand.uniform(1.4, 5.5),
                [
                    (x + cos(a + j * 0.023) * rad, y + sin(a + j * 0.023) * rad, p)
                    for j, (rad, p) in enumerate([(61, 0.67), (75, 0.51), (length, 0.035)])
                ],
                0.4 - 0.32 * self.day,
                0.49,
            )

    def eclipse(self):
        x, y = self.sx, self.sy
        self.group("sphere", "06 月影", "先落下月体，再根据光源方向收出明暗交界和细边。")
        self.dot(CX, CY, MOON.radius, "#0F1E34", 1, 0.998)
        self.dot(CX, CY, 67, "#274156", 0.75, 0.38)
        self.dot(CX + 2, CY + 3, 52, "#274765", 0.45, 0.29)
        a = atan2(y - CY, x - CX)
        # Orthographic phase: the apparent width of a bright crescent is
        # proportional to (1 + cos(phase)). The viewer lies on the +Z axis.
        z = self.sun.center[2] - MOON.center[2]
        crescent = MOON.radius * (1 + z / hypot(z, self.distance))
        for amount, thick, color, opacity in [
            (0.5, 0.87, "#CC8862", 0.84),
            (0.26, 0.46, "#FFDA8D", 0.97),
            (0.11, 0.22, "#FFFFDB", 0.99),
        ]:
            path = []
            for k in range(-7, 8):
                u = 1.58 * k / 7
                radius = 70.8 - amount * crescent * cos(u) ** 2
                path.append(
                    (CX + radius * cos(a + u), CY + radius * sin(a + u), max(0.05, cos(u) ** 2))
                )
            self.line(
                color, 1.65 + thick * crescent, path, opacity * (0.27 + 0.73 * self.day), 0.87
            )
        # The dark limb carries a cool reflected line. It is intentionally
        # not a uniform outline.
        self.line(
            "#82D9D9",
            2.2,
            [
                (CX + 71 * cos(a + u), CY + 71 * sin(a + u), p)
                for u, p in [
                    (1.47, 0.1),
                    (1.9, 0.5),
                    (2.23, 0.7),
                    (2.69, 0.87),
                    (3.22, 0.74),
                    (3.91, 0.52),
                    (4.46, 0.08),
                ]
            ],
            0.9,
        )
        # Stagger the cloud bands around the limb; the globe has a tilted axis.
        rng = Random(91)
        for _ in range(18):
            yy = rng.uniform(-55, 55)
            rise = sqrt(60**2 - yy**2)
            m = rng.uniform(-0.6, 0.55)
            path = []
            for u, p in [(-0.34, 0.08), (-0.14, 0.47), (0.07, 0.83), (0.23, 0.49), (0.38, 0.06)]:
                q = m + u
                xx = q * rise
                yy1 = yy + 10 * sqrt(max(0, 1 - q * q)) * (1 - abs(yy) / 60)
                path.append((CX + 0.94 * xx + 0.342 * yy1, CY + 0.94 * yy1 - 0.342 * xx, p))
            self.line("#5B99AB", rng.uniform(1.5, 7.2), path, 0.24, 0.62)
        self.arc(
            lambda theta: (CX + 86 * cos(theta), CY + 86 * sin(theta)),
            0.31,
            1.41,
            1.1,
            "#ECA858",
            0.86,
        )
        self.arc(
            lambda theta: (CX + 86 * cos(theta), CY + 86 * sin(theta)),
            1.76,
            3.07,
            1.5,
            "#FFE6BA",
            0.78,
        )
        self.arc(
            lambda theta: (CX + 86 * cos(theta), CY + 86 * sin(theta)),
            3.36,
            4.58,
            1.2,
            "#F9C686",
            0.91,
        )

    def fittings(self):
        self.group(
            "filaments", "08 铅垂与星标", "以一根细垂线定重力方向。黄铜铭刻只在向光一面闪烁。"
        )
        for i, (x, top, bottom) in enumerate(
            [
                (643, 12, 243),
                (643, 399, 531),
                (479, 118, 261),
                (842, 170, 406),
                (750, 96, 188),
                (413, 224, 321),
                (785, 373, 494),
            ]
        ):
            c = mix("#9E7954", "#FFF7BC", exp(-(((x - self.sx) / 174) ** 2)))
            self.line("#4A3A35", 1.9, [(x, top, 0.74), (x + 0.1, bottom, 0.76)])
            self.line(c, 1.1, [(x + 0.67, top, 0.75), (x + 0.74, bottom, 0.96)], 0.94)
            radius = 11.6 if i in (0, 1, 3) else 5.3 + i * 0.6
            self.dot(x, bottom, radius, "#1C2B36")
            angle = atan2(self.sy - bottom, self.sx - x)
            self.line(
                c,
                radius * 0.51,
                [
                    (x + 0.74 * radius * cos(angle + u), bottom + 0.74 * radius * sin(angle + u), p)
                    for u, p in [(-1.7, 0.1), (-1, 0.75), (-0.5, 0.99), (0.2, 0.74), (1.2, 0.2)]
                ],
                0.94,
            )
            self.dot(x + 0.46 * radius * cos(angle), bottom + 0.46 * radius * sin(angle), 2.3, c)
            if i % 2 == 1:
                self.line(
                    "#FFD77B",
                    3.1,
                    [
                        (x, bottom + radius, 0.16),
                        (x + 0.13, bottom + radius + 6, 0.8),
                        (x, bottom + radius + 20, 0.12),
                    ],
                )
        # Needle through the upper pivot and a bright pin between the rings.
        for width, c in [(7, "#342932"), (3.3, "#FFD06E")]:
            self.line(c, width, [(CX, 8, 0.07), (CX, 53, 0.98), (CX, 99, 0.12)])
        self.star(643, 73, 15.2, "#FFF2AF", 0.01)
        self.star(643, 521, 12.8, "#FAD494", 0.07)

    def water(self):
        self.group("sea", "09 海面", "地平线分开空气和海。倒影的横向位置跟随光源。")
        r = self.rand.uniform
        y = HORIZON
        blue = self.tone("#183753", "#393A5D", "#1D5670")
        for offset in (0, 21):
            self.line(
                blue,
                304,
                [(-320, 742 + offset, 1), (635, 737 + offset, 1), (1623, 743 + offset, 1)],
                1,
                0.999,
                "flat",
            )
        self.line(blue, 89, [(-150, 603, 1), (623, 603, 1), (1403, 603, 1)], 1, 0.998, "flat")
        self.line(
            self.tone("#0C1D37", "#171E37", "#0D2640"),
            269,
            [(-255, 842, 1), (572, 835, 1), (1523, 843, 1)],
            0.94,
            0.43,
            "flat",
        )
        self.line(
            self.tone("#4FAFAD", "#F79662", "#EAD3B3"),
            118,
            [
                (-100, 565, 0.25),
                (301, 555, 0.51),
                (651, 568, 0.98),
                (915, 552, 0.44),
                (1450, 553, 0.29),
            ],
            0.76,
            0.26,
        )
        self.line(
            self.tone("#9CDCCE", "#FFE3AA", "#FFF3CB"),
            3,
            [
                (-44, y + 1, 0.34),
                (259, y, 0.61),
                (647, y, 0.83),
                (930, y - 0.23, 0.68),
                (1363, y + 0.28, 0.12),
            ],
            0.91,
        )
        # A broken dark reflection of the lower rim. Separate this material
        # from the warm streaks so the sun can move past it.
        for side in (-1, 1):
            for step in range(16):
                u = step / 16
                x = CX + side * sqrt(1 - (0.9 - u * 0.77) ** 2) * 247 + r(-18, 18)
                v = y + u * 212 + r(-3, 6)
                d = r(21, 87)
                self.line(
                    "#141C32",
                    r(3, 13),
                    [(x - d, v - 1, 0.06), (x, v, 0.91), (x + d * 0.55, v + r(-2, 1), 0.02)],
                    0.74,
                )
        self.group("waves", "10 波纹", "越靠近视点，水平断续和起伏越大。把反光留在波峰。")
        for i in range(117):
            u = r(0, 1)
            yy = y + 6 + 244 * u**1.7
            length = r(31, 196) * (0.48 + u)
            x = r(-61, 1330)
            amplitude = r(-2, 2) * (1 + u)
            c = self.tone("#377782", "#B56968", "#77BFBD") if i % 4 else "#14233D"
            self.line(
                c,
                r(1.3, 5.8) * (0.8 + u),
                [
                    (x + length * j, yy + amplitude * sin(3 * j + 0.4), p)
                    for j, p in [
                        (-0.98, 0.04),
                        (-0.45, 0.72),
                        (0.13, 0.65),
                        (0.53, 0.36),
                        (1, 0.025),
                    ]
                ],
                r(0.38, 0.88),
            )
        self.group("shine", "11 水面反光", "正交近似下用日轮的横坐标定反光带，再让每道波纹扰动它。")
        strength = 0.12 + 0.87 * self.day
        for i in range(6):
            u = i / 5
            x = self.sx + 8 * sin(i * 3.6)
            v = y + 18 + u * 222
            self.line(
                self.hot,
                88,
                [(x - 187, v + 1, 0.03), (x, v, 0.93), (x + 182, v - 3, 0.03)],
                strength * 0.68,
                0.10,
            )
        for _ in range(67):
            u = r(0, 1)
            v = y + 7 + u * u * 247
            x = self.sx + (r(-1, 1) + r(-1, 1)) * (32 + 63 * u)
            d = r(5, 81) * (0.62 + u)
            c = mix(self.rim, "#FFFCD4", r(0.4, 1))
            self.line(
                c,
                r(1.5, 6.5),
                [
                    (x - d * 0.92, v - 1, 0.035),
                    (x - d * 0.38, v, 0.58),
                    (x, v, 0.94),
                    (x + d, v + r(-2, 1), 0.04),
                ],
                strength * r(0.52, 1),
            )

    def paint(self):
        self.sky()
        self.light()
        self.hills()
        self.group("far", "05 远环", "把倾斜圆环投影为椭圆，先画远侧。")
        # At a projected crossing, the largest concentric orbit is furthest
        # away on the back half and closest to the viewer on the front half.
        for k in (1, 0, 2):
            self.ring(k, False)
        self.eclipse()
        self.group("near", "07 近环", "按入射方向和月体遮挡分段画出黄铜内缘的反射。")
        for k in (2, 0, 1):
            self.ring(k, True)
        self.fittings()
        self.water()
        self.shore()
        return self.events

    def shore(self):
        r = self.rand.uniform
        self.group("cliff", "12 礁岸", "把近景留成厚重的负形。岩层用折笔，切开水面反光。")
        rock = self.tone("#061523", "#181629", "#122134")
        edge = self.tone("#274552", "#694557", "#43606C")
        fence = self.tone("#588A90", "#B87562", "#C6A284")
        self.line(
            rock,
            249,
            [(899, 798, 0.1), (1014, 769, 0.83), (1186, 727, 0.98), (1374, 693, 1)],
            1,
            0.998,
            "flat",
        )
        self.line(
            rock, 164, [(959, 791, 0.24), (911, 816, 0.82), (844, 874, 0.97)], 1, 0.998, "flat"
        )
        ridge = [
            (797, 700),
            (802, 676),
            (853, 661),
            (874, 655),
            (918, 632),
            (967, 624),
            (1004, 600),
            (1042, 591),
            (1097, 602),
            (1145, 592),
            (1187, 592),
            (1214, 574),
            (1291, 568),
        ]
        for (x, y), (u, v) in zip(ridge, ridge[1:]):

            def along(t, x=x, y=y, u=u, v=v):
                return x + (u - x) * t, y + (v - y) * t

            self.line(
                rock,
                39,
                [(x - 8, y + 19, 0.1), (*along(0.5), 0.86), (u + 9, v - 6, 0.14)],
                1,
                0.995,
            )
            for _ in range(4):
                a, b = along(r(0.03, 0.97))
                self.line(
                    rock,
                    r(42, 79),
                    [(a, b + 5, 0.19), (a + r(-4, 21), b + 54, 0.95), (a + 29, b + 116, 0.91)],
                    1,
                    0.99,
                )
            self.line(
                edge,
                9,
                [(x - 3, y + 2, 0.12), (u, v - 3, 0.82), (u + 13, v + r(-12, 4), 0.09)],
                0.9,
            )
            self.line(
                fence, 2.8, [(x, y - 9, 0.04), (u - 3, v - 9, 0.83), (u + 13, v - 14, 0.1)], 0.88
            )
            self.line(
                edge,
                6,
                [(x - 3, y + 0.1, 0.19), (x + 7, y + 9, 0.77), (x + r(-10, 4), y + 31, 0.01)],
                0.53,
            )
        self.line(
            rock,
            116,
            [
                (698, 801, 0.07),
                (821, 790, 0.63),
                (913, 767, 0.84),
                (988, 703, 0.61),
                (1174, 690, 1),
            ],
            1,
            0.99,
        )
        for k in range(56):
            x, y = r(872, 1321), r(663, 821)
            dist = r(9, 41)
            self.line(
                edge if k % 4 else "#020D1A",
                r(3, 11),
                [
                    (x, y, 0.01),
                    (x + dist * 0.63, y - dist * 0.28, 0.68),
                    (x + dist, y - dist * 0.67, 0.03),
                ],
                r(0.22, 0.65),
            )
        # Opposing, partly submerged rocks.
        for x, y, d in [
            (24, 699, 169),
            (129, 736, 115),
            (4, 797, 182),
            (237, 761, 69),
            (77, 636, 48),
            (336, 706, 36),
            (751, 730, 38),
        ]:
            self.line(
                rock,
                d * 0.57,
                [
                    (x - d * 1.3, y + 14, 0.08),
                    (x - d * 0.27, y, 0.91),
                    (x, y - 5, 0.64),
                    (x + d * 0.6, y + 13, 0.39),
                    (x + d, y + 19, 0.08),
                ],
                0.997,
                0.999,
            )
            self.line(
                edge,
                d * 0.17,
                [
                    (x - d * 0.77, y - d * 0.21, 0.07),
                    (x - d * 0.27, y - d * 0.31, 0.78),
                    (x + d * 0.6, y + 8, 0.03),
                ],
                0.94,
            )
            self.line(
                fence,
                2.6,
                [
                    (x - 0.46 * d, y - 0.31 * d, 0.15),
                    (x - 0.25 * d, y - 0.29 * d, 0.85),
                    (x + 0.34 * d, y - 0.075 * d, 0.05),
                ],
                0.93,
            )
            self.line(
                rock,
                9,
                [(x - d, y + 22, 0.05), (x + d * 0.4, y + 22, 0.94), (x + d * 1.5, y + 30, 0.05)],
            )
        self.group("traveler", "13 观测者", "远小于仪器的观测者给出尺度，轮廓顺着风向收尖。")
        ink = "#0B1321"
        self.line(ink, 12, [(997, 545, 0.91), (984, 564, 0.67), (978, 602, 0.45), (972, 607, 0.12)])
        self.line(ink, 11, [(997, 549, 0.89), (1001, 570, 0.6), (1006, 601, 0.48), (999, 601, 0.1)])
        self.line(ink, 9, [(977, 606, 0.78), (965, 609, 0.19)])
        self.line(ink, 9, [(1005, 600, 0.75), (994, 603, 0.16)])
        self.line(
            ink,
            20,
            [
                (989, 507, 0.64),
                (995, 525, 0.9),
                (1001, 541, 0.91),
                (1016, 568, 0.51),
                (1032, 573, 0.04),
            ],
        )
        self.line(ink, 21, [(995, 526, 0.61), (988, 548, 0.84), (971, 569, 0.13)])
        self.line(ink, 13, [(982, 518, 0.97), (979, 534, 0.58), (974, 548, 0.29)])
        self.line(ink, 18, [(988, 510, 0.67), (980, 528, 0.36), (976, 529, 0.23)])
        self.dot(989, 497, 10.7, ink, 1, 0.999)
        self.line(
            ink, 12, [(980, 500, 0.27), (989, 492, 0.96), (1003, 503, 0.34), (1012, 502, 0.07)]
        )
        self.line(ink, 11, [(981, 495, 0.22), (987, 503, 0.74), (991, 512, 0.87)])
        self.line("#334052", 7, [(998, 529, 0.26), (1003, 548, 0.92), (1019, 565, 0.06)], 0.93)
        self.line(fence, 2.7, [(984, 488, 0.21), (979, 493, 0.81), (981, 500, 0.17)], 0.93)
        self.line(fence, 2.2, [(983, 511, 0.05), (976, 522, 0.64), (974, 540, 0.04)])
        self.line(
            mix("#6B9399", self.rim, self.day),
            1.6,
            [(973, 575, 0.21), (983, 553, 0.87), (983, 540, 0.02)],
            0.91,
        )
        self.line(
            "#8F3029",
            10,
            [
                (981, 505, 0.36),
                (995, 510, 0.87),
                (1011, 503, 0.81),
                (1033, 499, 0.74),
                (1061, 506, 0.39),
                (1082, 503, 0.06),
            ],
        )
        self.line(
            mix("#CC4335", "#F06939", self.day),
            7,
            [
                (982, 505, 0.6),
                (995, 508, 0.98),
                (1012, 500, 0.86),
                (1032, 497, 0.77),
                (1058, 503, 0.41),
                (1088, 494, 0.03),
            ],
        )
        self.line(
            mix("#F17146", "#FFBA53", self.day),
            2.4,
            [
                (986, 504, 0.3),
                (996, 505, 0.72),
                (1017, 496, 0.89),
                (1036, 496, 0.61),
                (1051, 500, 0.05),
            ],
        )
        self.line(
            "#DD4A2F",
            5,
            [(996, 511, 0.73), (1008, 507, 0.84), (1036, 517, 0.41), (1055, 513, 0.04)],
        )
        self.group("reed", "14 海风", "草叶向同一侧弯，近处压暗，远处只留零星的穗子。")
        for i in range(114):
            x = r(1055, 1301) if i < 82 else r(-25, 146)
            y = (607 - 0.22 * (x - 1065)) if i < 82 else (675 + 0.49 * x)
            y += r(-13, 31)
            height = r(13, 89) * (0.7 + 0.002 * abs(x - 1055)) if i < 82 else r(17, 133)
            wind = r(0.19, 0.89)
            hue = fence if i % 19 == 0 else (edge if i % 5 == 0 else ink)
            self.line(
                hue,
                r(2.4, 7.3),
                [
                    (x - 4, y + 18, 0.035),
                    (x, y, 0.73),
                    (x + 4, y - 0.36 * height, 0.73),
                    (x + height * wind, y - height, 0.02),
                ],
                0.97,
            )
            if i % 7 == 0:
                self.line(
                    hue,
                    r(3, 8),
                    [
                        (x + 5, y - 0.4 * height, 0.17),
                        (x + 0.65 * height * wind, y - 0.74 * height, 0.91),
                        (x + 1.2 * height * wind, y - height, 0.06),
                    ],
                )
        self.group("birds", "15 飞鸟", "翅尖提起，让最后几笔越过天光。")
        for x, y, d, lean in [
            (252, 310, 34, -6),
            (330, 328, 22, 4),
            (216, 348, 19, -5),
            (289, 375, 12, 2),
            (123, 225, 20, 8),
            (1007, 308, 16, 2),
            (1041, 293, 10, 3),
        ]:
            self.line(
                ink,
                max(1.6, d * 0.12),
                [
                    (x - d, y - d * 0.29, 0.03),
                    (x - d * 0.41, y + lean, 0.65),
                    (x, y + 5, 0.94),
                    (x + d * 0.46, y - lean - 6, 0.58),
                    (x + d * 0.93, y - lean - 9, 0.02),
                ],
                0.96,
            )


def views(*, guides=GUIDES, reverse_orbit=False):
    rings = read_rings(guides)
    for i, label in enumerate(LABELS):
        t = 2 * i / (len(LABELS) - 1) - 1
        art = Drawing(t, rings=rings, reverse_orbit=reverse_orbit)
        if t <= -0.625:
            note = "看左侧海岬。日轮在山后，水面先出现一道碎金。"
        elif t < 0:
            note = "月影侵入日轮，海面上的暖光向右收拢。"
        elif t == 0:
            note = "月体遮住日轮。对着天空的黄铜边缘仍保留一线光。"
        elif t < 0.625:
            note = "亮弧从另一侧出现。月缘和铅垂球上的光斑都转了向。"
        else:
            note = "天光照亮右侧的云，水面闪光带移向观测者。"
        yield (
            dict(label=label, note=note, t=t, sun=[art.sx, art.sy], visible=art.aperture),
            art.paint(),
        )


def generate(folder, *, guides=GUIDES, reverse_orbit=False):
    series.save(
        folder,
        SIZE,
        "潮汐仪",
        views(guides=guides, reverse_orbit=reverse_orbit),
        focus=[485, 567],
        reflection=dict(light_layer="corona", layer="shine", from_y=HORIZON + 1),
        groups=[
            ["日轮", ["corona"]],
            ["天空与远山", ["sky", "cloud", "land"]],
            ["月体与黄铜", ["far", "sphere", "near", "filaments"]],
            ["海面", ["sea", "waves", "shine"]],
            ["近景", ["cliff", "traveler", "reed", "birds"]],
        ],
        landmarks=[
            ["水面", 485, 567],
            ["月缘", 584, 355],
            ["黄铜", 760, 305],
            ["围巾", 1017, 496],
            ["日冕", 699, 268],
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--guides", type=Path, default=GUIDES, help="three centred SVG ellipses")
    parser.add_argument(
        "--reverse-orbit", action="store_true", help="swap which orbit half is nearer"
    )
    args = parser.parse_args()
    generate(args.output, guides=args.guides, reverse_orbit=args.reverse_orbit)
