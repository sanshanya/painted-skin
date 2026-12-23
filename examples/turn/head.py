"""Two ways to steer this portrait's sparse pressure controls. No image input."""

import argparse
import json
from math import cos, radians, sin
from pathlib import Path

import numpy as np

from examples.guides import reveal
from painted_skin import project, series

PARTS = Path(__file__).with_name("parts.json")
RANGE = 12
PIVOT = np.array([714.0, 566.0, 0.0])
ROLL = 0.035
ACROSS = np.array([cos(ROLL), sin(ROLL), 0.0])
DOWN = np.array([-sin(ROLL), cos(ROLL), 0.0])
# From the painted fringe and its shadow. One canvas unit on the Z axis has
# the same scale as a pixel in the original orthographic view.
RAY = np.array([12.0, 11.0, -60.0]) / 60
GAIN = {"cast": 60, "castLow": 26}

# Only these mixtures take extra light. Keep the rest of the artist's palette.
WASH = {
    "skin": "s0090 s0091 s0092 s0093 s0094 s0095 s0096 s0097 s0102 s0103",
    "blush": "s0106 s0107 s0703",
    "cheek": "s0719 s0701 s0737 s0992",
    "silver": (
        "s0194 lock_under s0174 s0177 s0178 s0171 s0162 s0163 s0166 s0168 "
        "s0185 s0190 s0196 s0199 s0733 s0734 s0751 s1006 "
        "lustre_left_03 lustre_right_03 lustre_right_15"
    ),
    "shadow": "lock_cast lustre_right_05 lustre_left_00 ink_left_14 ink_finehair_11 s0732",
    "specular": "lock_lustre s0918 s0919 moth_wet_lash_r moth_wet_lash_l",
}
TINT = {
    "skin": ("#af8da0", "#fffef8", 0.30),
    "cheek": ("#a1a6bc", "#fff2ed", 1.13),
    "blush": ("#443366", "#fffbef", 3.8),
    "silver": ("#6b70a4", "#fcfbff", 0.72),
    "shadow": ("#463658", "#bbb2ce", 0.92),
}


def light_patches(table):
    """A broad swatch uses its actual pressure profile to average the surface normals."""
    out = {}
    for family, ids in WASH.items():
        for uid in ids.split():
            e = table[uid]
            x, y, p = np.asarray(e["control_points"])[:, :3].T
            out[uid] = (family, float(np.average(x, weights=p)), x, y, p)
    return out


def ink(e, patch, degrees, mode):
    family, x, u, v, weight = patch
    t = degrees / RANGE
    if mode == "flat":
        # Two graded swatches for each side in the flat key drawings.
        change = t * np.interp(x, [485, 725, 966], [0.084, -0.036, -0.16]) - 0.014 * t * t
    else:
        n = np.average(normal(u, v), axis=0, weights=weight)
        change = float((n @ rotation(degrees).T - n) @ (-RAY / np.linalg.norm(RAY)))
    if family == "specular":
        opacity = e.get("opacity", 1.0)
        e["opacity"] = round(float(np.clip(opacity * (1 + 1.9 * change), 0.06, 1)), 5)
    else:
        dark, light, strength = TINT[family]
        rgb = np.array(list(bytes.fromhex(e["color"][1:])))
        target = np.array(list(bytes.fromhex((dark if change < 0 else light)[1:])))
        value = np.rint(rgb + (target - rgb) * min(abs(change) * strength, 0.65)).astype(np.uint8)
        e["color"] = "#" + value.tobytes().hex()
    if e["id"] == "lock_cast":
        e["opacity"] = round(float(e["opacity"] * (1 + 2 * change)), 5)


def rotation(degrees):
    a = radians(degrees)
    # Rotate about DOWN, leaving the small roll of the original head intact.
    x, y, _ = DOWN
    cross = np.array([[0, 0, y], [0, 0, -x], [-y, x, 0]])
    return cos(a) * np.eye(3) + (1 - cos(a)) * np.outer(DOWN, DOWN) + sin(a) * cross


def rotate(points, degrees):
    return (points - PIVOT) @ rotation(degrees).T + PIVOT


def smooth(x, lo, hi):
    f = np.clip((x - lo) / (hi - lo), 0, 1)
    return f * f * (3 - 2 * f)


def face(x, y):
    """Local cheek and forehead relief, with two shallow sockets and a raised nose."""

    def lobe(cx, cy, w, h):
        return np.exp(-(((x - cx) / w) ** 2) - ((y - cy) / h) ** 2)

    return (
        222
        - 0.00172 * (x - 727) ** 2
        - 0.00069 * (y - 567) ** 2
        + 31 * lobe(764, 638, 43, 62)
        + 6 * lobe(750, 735, 81, 58)
        - 8 * lobe(585, 574, 90, 48)
        - 7 * lobe(850, 585, 79, 47)
        + 5 * lobe(572, 650, 81, 61)
        + 6 * lobe(904, 655, 76, 54)
    )


def normal(x, y):
    nx = face(x - 0.5, y) - face(x + 0.5, y)
    ny = face(x, y - 0.5) - face(x, y + 0.5)
    v = np.stack([nx, ny, np.ones_like(nx)], axis=-1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def intersect(origin, degrees):
    """World-fixed parallel light, traced in the head frame, not along screen X."""
    direction = RAY @ rotation(degrees)
    start = np.zeros(len(origin))
    end = np.full(len(origin), 220.0)

    def above(t):
        x, y, z = (origin + t[:, None] * direction).T
        return z - face(x, y)

    if np.any(above(start) < 0) or np.any(above(end) > 0):
        raise ValueError("shadow ray misses the calibrated receiver")
    for _ in range(23):
        mid = (start + end) * 0.5
        larger = above(mid) > 0
        start = np.where(larger, mid, start)
        end = np.where(larger, end, mid)
    return origin + (start + end)[:, None] * 0.5 * direction


def lift(role, xy):
    """Lift a control, an authored catchlight or the caster behind a rest shadow."""
    x, y = xy.T
    z = face(x, y)
    if role in GAIN:
        return np.c_[xy, z] - RAY * GAIN[role]
    if role in ("lock", "sheen"):
        z = face(x + 12, y + 11) + 60
    elif role == "hair":
        # Loose strands stand farther forward at the forehead than at the chin.
        height = 25 + 19 * (1 - smooth(y, 515, 714))
        z = face(x + height * RAY[0], y + height * RAY[1]) + height
    elif role in ("catchL", "catchR"):
        # The glint follows the globe's center. Its local, painted offset stays
        # fixed in the viewing frame; it is not a spot painted onto the iris.
        center = np.array([584.0, 582.0]) if role == "catchL" else np.array([850.0, 590.0])
        depth = 44 if role == "catchL" else 24
        return np.tile(np.r_[center, face(*center) - depth], (len(x), 1))
    return np.c_[xy, z]


def outer_delta(x, y, t):
    # Pinned outer hood / hair roots, common to both experiments.
    k = smooth(x, 372, 557) * smooth(x, 1150, 926) * smooth(y, 125, 395) * smooth(y, 1030, 814)
    dx = t * (33 - 9 * ((x - 730) / 280) ** 2) - 0.019 * t * t * (x - 714)
    return k * dx


def flat(role, xy, t):
    """Painted key poses in pixels, with separate near/far and overlay guides."""
    x, y = xy.T
    dx = np.interp(
        x,
        [345, 420, 485, 580, 670, 760, 855, 949, 1030, 1100],
        [1, 13, 24, 37, 44, 46, 40, 27, 13, 1],
    )
    dx -= np.interp(y, [240, 360, 460, 580, 690, 780, 865, 925], [16, 8, 2, 0, 2, 6, 13, 18])
    if role == "nose":
        dx += 7
    if role == "lip":
        dx += 1
    if role == "hair":
        dx += np.interp(y, [300, 500, 690, 805], [8, 9, 5, 4])
    if role in ("lock", "sheen"):
        dx += 11
    if role == "sheen":
        dx -= 2
    if role in ("catchL", "catchR"):
        dx -= 3
    return t * dx - 0.021 * t * t * (x - 714)


def displacement(role, xy, degrees, mode):
    t = degrees / RANGE
    x, y = xy.T
    if role == "outer":
        return outer_delta(x, y, t)
    if mode == "flat":
        if role in GAIN:
            source = xy - ([12.0, 11.0] if role == "cast" else [5.2, 4.76666667])
            return displacement("lock" if role == "cast" else "hair", source, degrees, mode)
        move = flat(role, xy, t)
    elif mode == "volume":
        p = lift(role, xy)
        turned = rotate(p, degrees)[:, :2]
        delta = turned - p[:, :2]
        move = delta @ ACROSS[:2]
        if role == "sheen":
            # The bright strip on a rounded ribbon stays on its lit side.
            # The original bright offset is baked into the painted guide.
            move -= sin(radians(degrees)) * np.interp(y, [478, 553, 600, 644], [11, 15, 13, 4])
    else:
        raise ValueError("unknown turn study")
    if role == "neck":
        return move * smooth(y, 960, 870)
    if role == "hair":
        k = smooth(x, 380, 535) * smooth(x, 1075, 935) * smooth(y, 332, 513) * smooth(y, 962, 812)
        return (1 - k) * outer_delta(x, y, t) + k * move
    if role in ("lock", "sheen"):
        k = smooth(y, 400, 488)
        return move * k + (1 - k) * outer_delta(x, y, t)
    return move


def project_points(role, xy, degrees, mode):
    if mode == "volume" and role in GAIN:
        # A light ray can move the shadow vertically, even in pure yaw.
        return rotate(intersect(lift(role, xy), degrees), degrees)[:, :2]
    return xy + displacement(role, xy, degrees, mode)[:, None] * ACROSS[:2]


class Portrait:
    """Evaluate each request from the same eye-study base; never edit the last pose."""

    def __init__(self):
        self.size, rig = reveal.binding()
        self.events = rig.events
        self.by_id = rig.base
        self.parts = json.loads(PARTS.read_text("utf8"))
        self.roles = {}
        self.lighting = light_patches(self.by_id)
        self.points = {}
        self.ranges = {}
        for role, ids in self.parts.items():
            rows = []
            for uid in ids:
                if uid in self.roles or self.by_id.get(uid, {}).get("op") != "stroke":
                    raise ValueError(f"bad attachment {uid}")
                self.roles[uid] = role
                start = len(rows)
                rows.extend(p[:2] for p in self.by_id[uid]["control_points"])
                self.ranges[uid] = slice(start, len(rows))
            self.points[role] = np.array(rows, float)

    def pose(self, degrees=0, mode="volume"):
        if type(degrees) not in (int, float) or not -RANGE <= degrees <= RANGE:
            raise ValueError("yaw outside the local study")
        if mode not in ("flat", "volume"):
            raise ValueError("choose flat or volume")
        if not degrees:
            return self.events
        moved = {}
        for role, xy in self.points.items():
            moved[role] = project_points(role, xy, degrees, mode).round(3).tolist()
        result = []
        for e in self.events:
            uid = e["id"]
            if uid in self.roles:
                role = self.roles[uid]
                xy = moved[role][self.ranges[uid]]
                cp = [[*p, *b[2:]] for p, b in zip(xy, e["control_points"])]
                e = dict(e, control_points=cp)
                if uid in self.lighting:
                    ink(e, self.lighting[uid], degrees, mode)
            result.append(e)
        return result

    def save(self, folder, degrees, mode):
        folder = Path(folder)
        events = self.pose(degrees, mode)
        project.compile_score(events, self.size)
        project.save(folder, self.size, events)
        plan = series.patch_between(self.events, events)
        if plan:
            project.write_json(folder / "plan.json", plan)
        project.write_json(folder / "pose.json", dict(degrees=degrees, mode=mode))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--degrees", type=float, required=True)
    parser.add_argument("--mode", choices=("flat", "volume"), default="volume")
    Portrait().save(**vars(parser.parse_args()))
