"""Two fish drawn from the same SVG score as 洄. No input raster."""

import json
import math
import re
from math import cos, sin, tau
from pathlib import Path

import numpy as np

from painted_skin import project, sketch
from painted_skin.motion import (
    Cue,
    Loop,
    Ribbon,
    Spine,
    Surface,
    smooth,
    soften_bend,
    spring,
)

from .water import group_marks, marks, sheet, wake_strokes

SCENE = Path(__file__).with_name("scene.json")
PIN = 0.125
BONES = 400
FINS = ("tail_left", "tail_right", "pectoral_left", "pectoral_right", "pelvic_left", "pelvic_right")
ROLES = {
    "depth",
    "current",
    "lunar_disk",
    "lunar_halo",
    "reflection",
    "mote",
    "star",
    "surface_line",
    "shadow",
    *FINS,
    "volume",
    "pigment",
    "brow",
    "rim",
    "gill",
    "eye_left",
    "eye_right",
    "barbel",
    "scale",
    "dorsal",
    "gloss",
    "mouth",
}


def read_scene(file):
    """The original shot predates named attachments. Resolve it once on input."""
    data = json.loads(Path(file).read_text(encoding="utf8"))
    if "anchors" not in data:
        data["anchors"] = json.loads(SCENE.read_text(encoding="utf8"))["anchors"]
    return data


def validate(config):
    """Keep the artist's knobs separate from the files that may be read."""

    def bounded(obj, key, lo, hi):
        v = obj[key]
        if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
            raise ValueError(f"{key} must be in [{lo},{hi}]")

    if set(config["fish"]) != {"gold", "pearl"}:
        raise ValueError("this drawing uses gold and pearl")
    if not isinstance(config["anchors"], dict) or config["anchors"].keys() != config["fish"].keys():
        raise ValueError("each fish needs its own anchors")
    for key, maximum in [("seconds", 300), ("fps", 240)]:
        bounded(config, key, 1, maximum)
        if type(config[key]) is not int:
            raise ValueError("use integral seconds and fps")
    motion = config["motion"]
    for k, lo, hi in [
        ("amplitude", 0, 0.8),
        ("wave_length", 0.3, 4),
        ("fin_rate", 0.01, 10),
        ("damping", 0.15, 4),
        ("fin_sweep", 0, 0.65),
        ("head_yaw", 0, 0.25),
        ("wing_span", 0.2, 1.3),
        ("tail_span", 0.2, 1.3),
        ("tail_radius", 0, 400),
        ("tuck", 0, 0.8),
        ("fold_start", 0, 1),
        ("follow_seconds", 0, 5),
    ]:
        bounded(motion, k, lo, hi)
    for k, lo, hi in [
        ("rx", 1, 1024),
        ("ry", 1, 1024),
        ("round_x", -0.12, 0.12),
        ("round_y", -0.12, 0.12),
        ("start", 0, 1),
    ]:
        bounded(config["track"], k, lo, hi)
    for k, lo, hi in [
        ("azimuth", -360, 360),
        ("elevation", 0, 90),
        ("power", 0, 2),
        ("moon_mix", 0, 1),
    ]:
        bounded(config["light"], k, lo, hi)
    water = config["water"]
    for k, lo, hi in [("wake", 0, 2), ("wind", 0, 2), ("index", 1, 2), ("refraction", 0, 3)]:
        bounded(water, k, lo, hi)
    Surface(water["waves"], 0.0)
    for fish in config["fish"].values():
        for k, lo, hi in [
            ("depth", 4, 180),
            ("length", 100, 1500),
            ("width", 0.1, 2),
            ("beats", 2, 60),
            ("phase", -100, 100),
            ("offset", -1, 1),
        ]:
            bounded(fish, k, lo, hi)
        if type(fish["beats"]) is not int or not re.fullmatch(r"#[a-fA-F0-9]{6}", fish["tint"]):
            raise ValueError("invalid fish beat count or color")
    cues = config["cues"]
    if not isinstance(cues, list) or len(cues) > 32:
        raise ValueError("expected at most 32 direction cues")
    frames = config["seconds"] * config["fps"]
    for item in cues:
        if (
            not isinstance(item, dict)
            or set(item) != {"fish", "frame", "width", "dx", "dy"}
            or item["fish"] not in config["fish"]
            or type(item["frame"]) is not int
        ):
            raise ValueError("invalid direction cue")
        bounded(item, "frame", 0, frames - 1)
        bounded(item, "width", 0.2, config["seconds"] / 2)
        bounded(item, "dx", -160, 160)
        bounded(item, "dy", -160, 160)


def track(settings, center):
    t = np.linspace(0, tau, 4097)
    a, b = settings["round_x"], settings["round_y"]
    x = settings["rx"] * ((1 + a) * np.cos(t) - a * np.cos(3 * t))
    y = settings["ry"] * ((1 + b) * np.sin(t) + b * np.sin(3 * t))
    return Loop(center + x + 1j * y)


def skin(source, owners):
    """Attach each original brush ID once; flag stale or ambiguous mappings."""
    spec = {}
    for layer, ranges in owners.items():
        for first, last, role in ranges:
            if (
                type(first) is not int
                or type(last) is not int
                or first > last
                or first < 1
                or last > 2048
                or role not in ROLES
            ):
                raise ValueError("bad role range")
            for i in range(first, last + 1):
                uid = f"{layer}_{i:03d}"
                if uid in spec:
                    raise ValueError(f"two owners for {uid}")
                spec[uid] = role
    if set(spec) != set(source):
        raise ValueError(f"check ownership for {sorted(set(spec) ^ set(source))[:3]}")
    return spec


def rgb(color):
    return np.array(tuple(bytes.fromhex(color[1:])), float)


def hexes(colors):
    return ["#" + bytes(row).hex() for row in np.clip(np.rint(colors), 0, 255).astype(np.uint8)]


class Body:
    def __init__(self, scene, name, rail):
        self.name = name
        self.opts = scene.config["fish"][name]
        self.settings = scene.config["motion"]
        self.track = scene.track
        self.seconds = scene.config["seconds"]
        self.first = scene.config["track"]["start"] + self.opts["offset"]
        self.length = self.opts["length"]
        self.width = self.opts["width"]
        self.beats = self.opts["beats"]
        self.cues = [
            Cue(
                item["frame"] / scene.count,
                item["width"] / self.seconds,
                complex(item["dx"], item["dy"]),
            )
            for item in scene.config["cues"]
            if item["fish"] == name
        ]
        # Preserve the authored facial curvature relative to the line of the eyes.
        self.s = (np.arange(BONES) + 0.5) / BONES
        self.limit = smooth(0.59, 0.83, np.arange(1, BONES) / BONES)
        self.rest = np.unwrap(
            np.array([np.angle(complex(*rail.frame(i)[1][:, 0])) for i in self.s])
        )
        self.rest -= np.interp(PIN, self.s, self.rest)
        binding = Ribbon(name, scene.profiles)
        self.ids, self.index, self.spans = binding.ids, binding.index, binding.spans
        self.u, self.dx, self.dy = binding.u, binding.along, binding.normal
        self.role = np.array([scene.roles[uid] for uid in self.ids])
        self.roles = self.role[binding.strokes]
        # Precompute hinge coordinates once. The art uses both attached and
        # distributed fin rays; neither can drift away from the shoulder.
        self.paddles = []
        for role, station, side in [
            ("pectoral_left", 0.2, -1),
            ("pectoral_right", 0.2, 1),
            ("pelvic_left", 0.46, -1),
            ("pelvic_right", 0.46, 1),
        ]:
            mask = self.roles == role
            root = side * (30 if station < 0.3 else 16)
            local = (
                (self.u[mask] - station) * rail.length + self.dx[mask] + 1j * (self.dy[mask] - root)
            )
            self.paddles.append((mask, station, side, root, local))
        self.lobes = np.char.startswith(self.roles, "tail")
        self.rays = binding.strokes[self.lobes]
        self.shadow = self.roles == "shadow"
        self.barb = self.roles == "barbel"
        self.centres = np.array([(part.start + part.stop - 1) // 2 for part in self.spans.values()])
        self.color = np.array([rgb(scene.by_id[uid]["color"]) for uid in self.ids])
        self.alpha = np.array([scene.by_id[uid]["opacity"] for uid in self.ids])
        self.spec = np.isin(self.role, ["scale", "gloss", "dorsal", "rim", "brow"])
        self.fin = (
            np.char.startswith(self.role, "tail")
            | np.char.startswith(self.role, "pectoral")
            | np.char.startswith(self.role, "pelvic")
        )
        self.eyes = np.char.startswith(self.role, "eye_")
        self.bind(scene.config["anchors"][name], scene.roles)
        half = self.half_width(self.u)
        self.cross = np.clip(self.dy / half, -1, 1)
        self.depth = (
            self.opts["depth"] + 14 * (1 - np.sqrt(1 - self.cross**2)) + 9 * smooth(0.55, 1, self.u)
        )
        self.depth[self.shadow] += 26
        self.initial = self.opts["phase"]
        self.spring = spring(
            self.beats / self.seconds, self.settings["fin_rate"], self.settings["damping"]
        )

    def bind(self, anchors, roles):
        """Pick the authored strokes by identity. Paint order only controls stacking."""
        eye_roles = ("eye_left", "eye_right")
        if not isinstance(anchors, dict) or set(anchors) != {
            *FINS,
            *eye_roles,
            "barbels",
            "dorsal",
            "probe",
        }:
            raise ValueError(f"{self.name}: check the named anchors")

        def check(uid, *allowed):
            if not isinstance(uid, str) or uid not in self.spans or roles[uid] not in allowed:
                raise ValueError(f"{self.name}: expected {' or '.join(allowed)}, got {uid}")
            return uid

        self.pupils, self.sparks = [], []
        for role in eye_roles:
            eye = anchors[role]
            if not isinstance(eye, dict) or set(eye) not in ({"pupil"}, {"pupil", "glint"}):
                raise ValueError(f"{self.name}: {role} needs a pupil and optional glint")
            pupil = self.spans[check(eye["pupil"], role)]
            self.pupils.append(pupil)
            if "glint" in eye:
                spark = self.spans[check(eye["glint"], role)]
                if spark == pupil:
                    raise ValueError(f"{self.name}: a pupil cannot be its own glint")
                self.sparks.append((pupil, spark))
        whiskers = anchors["barbels"]
        if not isinstance(whiskers, list) or len(whiskers) != 2 or whiskers[0] == whiskers[1]:
            raise ValueError(f"{self.name}: expected a pair of distinct barbels")
        self.fins = [check(anchors[k], k) for k in FINS]
        self.outline = (
            self.fins
            + [check(uid, "barbel") for uid in whiskers]
            + [check(anchors["dorsal"], "dorsal")]
        )
        self.probe = check(anchors["probe"], "tail_left", "tail_right")

    @staticmethod
    def half_width(s):
        return np.interp(s, [0, 0.1, 0.26, 0.38, 0.54, 0.7, 1], [25, 37, 54, 43, 26, 11, 4])

    def pose(self, q):
        """Steer the head by arc distance; propagate one bending wave to the tail."""
        opt = self.settings
        s = self.s
        t = tau * q
        # A shared coast and a small phase offset preserve the following distance.
        travel = q + 0.014 * sin(t * 2 - 0.35) + 0.008 * sin(t * 3 + self.initial)
        d = (self.first - travel) * self.track.length
        sway = (
            self.beats * t
            + self.initial
            + 0.44 * sin(t * 2 - 0.35)
            + 0.17 * sin(t * 3 + self.initial)
        )
        amp = opt["amplitude"] * (
            0.89 + 0.11 * cos(t * 2 - 0.35) + 0.09 * cos(t * 3 + self.initial)
        )
        head = self.track.at(d)
        yaw = opt["head_yaw"] * sin(sway)
        head += (
            1j
            * np.exp(1j * self.track.heading(d))
            * (7 * sin(3 * t + self.initial) + 2.3 * sin(sway - 0.8))
        )
        spine_angle = self.track.heading(d + (s - PIN) * self.length)
        face_angle = self.track.heading(d) + self.rest + yaw
        drive = sway - tau * (s - PIN) / opt["wave_length"]
        angle = face_angle + smooth(0.155, 0.29, s) * (spine_angle - face_angle)
        angle += amp * smooth(0.14, 0.89, s) * np.sin(drive)
        # A pull on the head changes the downstream headings with a delay.
        # Reintegrating links avoids stretching the body to hit the new point.
        delay = opt["follow_seconds"] / self.seconds
        for cue in self.cues:
            head += cue.sample(q)[0]
            derivative = cue.sample(q - delay * np.maximum(s - PIN, 0))[1]
            angle += np.angle(1 - delay * derivative * np.exp(-1j * angle) / self.length)
        if opt["tail_radius"]:
            angle = soften_bend(angle, self.length, opt["tail_radius"], self.limit)
        body = Spine(head, PIN, self.length, angle)
        return body, sway

    def anatomy(self, body, sway):
        scale = self.width
        u = self.u
        along = self.dx * scale
        normal = self.dy * scale
        # The tail membrane opens and folds after the caudal peduncle.
        end = self.lobes
        f = smooth(0.62, 1, u[end])
        gain, lag = self.spring
        flap = sway - tau * (u[end] - PIN) / self.settings["wave_length"] - lag
        normal[end] *= self.settings["tail_span"] * (1 + f * (0.12 * np.sin(flap) - 0.04))
        along[end] += f * (10 * np.cos(flap) * np.sign(normal[end]))
        # A wide ribbon on the inside of a tight turn would fold over itself.
        # A compressible distal fin can tuck in while axial links keep length.
        k = np.interp(u[end], body.u, body.curvature)
        pressure = smooth(self.settings["fold_start"], 1.1, k * normal[end])
        normal[end] *= 1 - self.settings["tuck"] * pressure
        normal[self.barb] += (
            3.8
            * np.sin(sway - abs(normal[self.barb]) * 0.03)
            * smooth(20, 57, abs(normal[self.barb]))
        )
        points = body.place(u, normal, along)
        for mask, s, side, root, local in self.paddles:
            base, axis = body.frame(s)
            weight = smooth(0, 110, abs(local))
            beat = sway - lag - 1.7 * weight - 3 * (s - 0.2) + 0.32 * side
            angle = side * (-0.06 + self.settings["fin_sweep"] * gain * np.sin(beat))
            span = self.settings["wing_span"] * (0.94 if s > 0.3 else 1)
            points[mask] = base + axis * scale * (1j * root + span * local * np.exp(1j * angle))
        return points

    def shade(self, scene, body, sway, points, slope):
        """A rounded cross-section gives each painted scale its own normal."""
        opt = scene.config["light"]
        middle = self.centres
        u = self.u[middle]
        _, axis = body.frame(u)
        lateral = self.cross[middle]
        roll = 0.16 * np.sin(sway - tau * (u - 0.125) / self.settings["wave_length"])
        normal = 1j * axis * np.clip(0.76 * lateral + roll, -0.9, 0.9)
        nz = np.sqrt(np.maximum(0.001, 1 - abs(normal) ** 2))
        to_moon = scene.center - points[middle]
        mix = opt["moon_mix"]
        elev = np.deg2rad(opt["elevation"])
        # Mix radiances. Summing opposed unit directions and normalizing would
        # make a specular highlight snap when the moon crosses the far side.
        diffuse = shine = 0.0
        for direction, weight in [
            (scene.light, 1 - mix),
            (to_moon / np.maximum(1, abs(to_moon)), mix),
        ]:
            incident = direction * np.cos(elev) - slope[middle] * 0.67
            zenith = np.sin(elev)
            length = np.sqrt(abs(incident) ** 2 + zenith**2)
            proj = (incident * normal.conjugate()).real
            diffuse += weight * np.maximum(0, (proj + nz * zenith) / np.maximum(0.001, length))
            dot = (proj + (zenith + length) * nz) / np.maximum(
                0.001, np.sqrt(abs(incident) ** 2 + (zenith + length) ** 2)
            )
            shine += weight * np.clip(dot, 0, 1) ** 27
        shine = np.clip(opt["power"] * shine, 0, 1)
        base = self.color
        gain = np.clip(0.84 + 0.19 * diffuse * opt["power"], 0.75, 1.075)
        target = base * gain[:, None] + np.array([3, 9, 14]) * (1 - diffuse[:, None])
        target += np.array([23, 19, 13]) * shine[:, None]
        target[self.eyes] = base[self.eyes]
        target[self.spec] = (
            base[self.spec] * (0.77 + 0.26 * diffuse[self.spec, None]) + shine[self.spec, None] * 51
        )
        alpha = self.alpha.copy()
        alpha[self.spec] *= 0.45 + 0.23 * diffuse[self.spec] + 0.5 * shine[self.spec]
        alpha[self.fin] *= 0.9 + 0.12 * diffuse[self.fin]
        power = min(1.0, opt["power"])
        return hexes(base + power * (target - base)), (
            self.alpha + power * (alpha - self.alpha)
        ).clip(0.001, 1)

    def place(self, scene, pose, surface):
        body, sway = pose
        points = self.anatomy(body, sway)
        light = scene.config["light"]
        head = body.frame(PIN)[0]
        lunar = (scene.center - head) / max(1, abs(scene.center - head))
        direction = (1 - light["moon_mix"]) * scene.light + light["moon_mix"] * lunar
        power = min(1.0, light["power"])
        points[self.shadow] -= direction * power * 16 * cos(math.radians(light["elevation"]))
        # Glints stay on the pupils as their host turns under the light.
        for pupil, spark in self.sparks:
            relative = points[pupil].mean() + 1.95 * direction - points[spark].mean()
            points[spark] += power * relative
        water = scene.config["water"]
        depth = np.maximum(1.0, self.depth + 2.8 * np.sin(sway - tau * self.u))
        projected, slope = surface.project(points, depth, water["index"], water["refraction"])
        colors, opacity = self.shade(scene, body, sway, points, slope)
        return points, projected, colors, opacity


class Pond:
    def __init__(self, file=SCENE, options=None):
        self.file = Path(file)
        self.config = read_scene(self.file)
        for family, values in (options or {}).items():
            if family == "cues":
                self.config[family] = values
                continue
            if (
                family not in {"motion", "light", "water", "track"}
                or not isinstance(values, dict)
                or set(values) - self.config[family].keys()
            ):
                raise ValueError(f"unknown setting in {family}")
            self.config[family].update(values)
        validate(self.config)
        self.size = project.dimensions(self.config["canvas"])
        self.center = complex(*self.size) / 2
        self.track = track(self.config["track"], self.center)
        self.light = np.exp(1j * np.deg2rad(self.config["light"]["azimuth"]))
        self.seconds = self.config["seconds"]
        self.count = self.seconds * self.config["fps"]
        self.source = self.file.parent / self.config["source"]
        data = self.source.read_bytes()
        self.rest_size, self.events, self.origins, rails, self.profiles = sketch.structure(data)
        self.by_id = {e["id"]: e for e in self.events}
        if len(self.by_id) != len(self.events):
            raise ValueError("duplicate brush ID")
        self.roles = skin(self.origins, self.config["owners"])
        self.bodies = {name: Body(self, name, rails[name]) for name in self.config["fish"]}
        self.background = {}
        for e in self.events:
            if e["op"] == "stroke" and self.origins[e["id"]] not in self.bodies:
                self.background[e["id"]] = (
                    np.array([complex(x, y) for x, y, *_ in e["control_points"]])
                    + self.center
                    - complex(*self.rest_size) / 2
                )
        self.mark_anchors, self.groups = group_marks(self)

    def frame(self, q):
        if not math.isfinite(q):
            raise ValueError("nonfinite time")
        q = q % 1
        poses = {name: b.pose(q) for name, b in self.bodies.items()}
        surface, history = sheet(self, q)
        background = {uid: (ps, alpha) for uid, ps, alpha in marks(self, poses, surface, q)}
        placements = {name: b.place(self, poses[name], surface) for name, b in self.bodies.items()}
        events = []
        for original in self.events:
            if original["op"] != "stroke":
                events.append(original.copy())
                continue
            e = original.copy()
            uid = e["id"]
            owner = self.origins[uid]
            if owner in placements:
                b = self.bodies[owner]
                i = b.index[uid]
                _, points, colors, opacity = placements[owner]
                ps = points[b.spans[uid]]
                e["color"] = colors[i]
                e["opacity"] = round(float(opacity[i]), 4)
                e["diameter_px"] = max(1, round(e["diameter_px"] * b.width, 3))
            else:
                ps, alpha = background[uid]
                e["opacity"] = round(min(1.0, float(alpha) * e["opacity"]), 5)
            e["control_points"] = [
                [round(float(p.real), 3), round(float(p.imag), 3), *a[2:]]
                for p, a in zip(ps, e["control_points"])
            ]
            events.append(e)
        events.extend(wake_strokes(self, history, q))
        return events, poses, placements
