"""Brush responses to a swimming pair. Time is periodic, including the history."""

from dataclasses import dataclass
from math import cos, sin, tau

import numpy as np

from painted_skin.motion import Packet, Surface, smooth


@dataclass(frozen=True)
class Front:
    ring: Packet
    axis: complex
    age: float
    energy: float
    station: float


def fronts(fish, q, strength):
    """Retarded sources in world space. A fixed set of delays can be scrubbed."""
    for u, age in (
        (0.082, 0.06),
        (0.082, 0.235),
        (0.89, 0.14),
        (0.89, 0.39),
        (0.89, 0.71),
        (0.89, 1.08),
    ):
        spine, phase = fish.pose((q - age / fish.seconds) % 1)
        center, axis = spine.frame(u)
        if u < 0.2:
            # Narrow bow front at the surface, ahead of the submerged mouth.
            radius = 37 + 83 * age
            energy = 0.84 + 0.16 * sin(phase + 0.52)
        else:
            # Lateral motion is largest away from the turning points.
            bend = phase - tau * (u - 0.125) / fish.settings["wave_length"]
            radius = 33 + 79 * age
            energy = (0.5 + 0.5 * cos(bend) ** 2) * min(1.4, fish.settings["amplitude"] / 0.35)
        height = strength * energy * 0.57 * np.exp(-1.1 * age)
        yield Front(Packet(center, radius, 12 + 7 * age, height, 1.36), axis, age, energy, u)


def sheet(scene, q):
    water = scene.config["water"]
    history = {name: list(fronts(body, q, water["wake"])) for name, body in scene.bodies.items()}
    packets = [front.ring for trail in history.values() for front in trail]
    waves = ((d, w, h * water["wind"], n, p) for d, w, h, n, p in water["waves"])
    return Surface(waves, q, packets), history


def marks(scene, poses, surface, q):
    """Advect stable brush groups. Fade distractions as a head passes beneath."""
    t = tau * q
    center = scene.center
    # Triplets (halo and two strokes of one star) share the same movement.
    anchors = scene.mark_anchors
    z = anchors - center
    slope = surface.gradient(anchors)
    theta = np.angle(z.real + 1.55j * z.imag)
    drift = np.cos(t + theta) * 10 + np.sin(2 * t - 2 * theta) * 6
    current = (z.real + 1.6j * z.imag) * np.exp(
        1j * (0.014 * np.sin(t + theta) + 0.02 * np.sin(2 * t - theta))
    )
    current = current.real + 1j * current.imag / 1.6 - z
    disk = surface.gradient(center) * 19 + 1.3 * np.sin(t * 2) + 1j * 1.05 * np.cos(3 * t)
    guard = np.ones(len(anchors))
    for spine, _ in poses.values():
        axis = spine.frame(np.linspace(0.045, 0.8, 21))[0]
        d = abs(anchors[:, None] - axis)
        head = smooth(60, 124, d[:, :6].min(axis=1))
        body = smooth(36, 108, d.min(axis=1))
        guard *= (0.018 + 0.982 * head) * (0.22 + 0.78 * body)
    for j, (uid, points) in enumerate(scene.background.items()):
        role = scene.roles[uid]
        n = scene.groups[j]
        key = n * 2.39996323
        phase = key + t * (1 + n % 2)
        scale = 1.0
        opacity = 1.0
        offset = 0j
        if role == "current":
            offset = current[j] + 21 * slope[j] + 1.1j * sin(phase)
            opacity = 0.91 + 0.2 * cos(phase)
        elif role == "lunar_disk":
            offset = disk
            if n < 3:
                opacity = 0.93 + 0.07 * cos(3 * t + 0.18 * n)
        elif role == "lunar_halo":
            offset = disk + current[j] * 1.25 + 37 * slope[j] + 2 * np.exp(1j * phase)
            opacity = 0.87 + 0.23 * cos(phase)
        elif role == "reflection":
            offset = disk + 23 * slope[j] + (8 * sin(phase) + 1.6j * cos(phase))
            opacity = 0.67 + 0.26 * cos(phase + 1)
            scale = 1.0 + 0.14 * sin(phase - 0.83)
        elif role in ("mote", "star"):
            ripple = 0.74 + 0.26 * cos(t * (3 + n % 4) + key)
            if role == "star":
                offset = 0.45 * current[j] + 16 * slope[j] + 3 * np.exp(1j * phase)
                scale = 0.91 + 0.14 * cos(5 * t + key)
                opacity = (0.56 + 0.44 * ripple) * guard[j]
            else:
                offset = (
                    0.76 * current[j]
                    + 24 * slope[j]
                    + (6.5 * sin(phase) + 4.8j * cos(phase))
                    + 0.34 * drift[j]
                )
                opacity = ripple * guard[j]
        elif role == "surface_line":
            offset = 1.35 * current[j] + 36 * slope[j] + 1.9j * sin(phase)
            opacity = (0.82 + 0.16 * cos(phase)) * (0.18 + 0.82 * guard[j])
        origin = anchors[j]
        yield uid, (points - origin) * scale + origin + offset, opacity


def group_marks(scene):
    groups = []
    anchors = []
    for uid, points in scene.background.items():
        n = int(uid.split("_")[-1])
        if scene.roles[uid] == "star":
            n = 89 + 3 * ((n - 89) // 3)
            # The intersection is the middle control of the horizontal stroke.
            anchor = scene.background[f"goldleaf_{n + 1:03}"][1]
        else:
            anchor = np.mean(points)
        anchors.append(anchor)
        groups.append(n)
    return np.array(anchors), groups


def wake_strokes(scene, history, q):
    """Broken, pressure-shaped sections of the same fronts as the refraction."""
    stage = "08 游痕"
    layer = "wake"
    yield dict(op="layer.create", id="layer_wake", layer=layer, name=stage, stage=stage)
    pressure = [0.025, 0.36, 0.71, 0.89, 0.7, 0.45, 0.19, 0.028]
    strength = scene.config["water"]["wake"]
    for name, trail in history.items():
        tint = scene.bodies[name].opts["tint"]
        for j, front in enumerate(trail):
            ring = front.ring
            bow = front.station < 0.2
            for side in (-1, 1):
                phase = 3 * tau * q + j * 2.15 + 2.7 * side
                if bow:
                    start = 0.07 + 0.46 * j + 0.09 * sin(phase) + 0.1 * side
                    end = 1.79 + 0.12 * cos(phase) - 0.21 * j
                    heading = -front.axis
                    width = 2.65 - 0.66 * j
                    opacity = (0.51 - 0.24 * j) * (0.79 + 0.2 * cos(phase))
                else:
                    start = 0.21 + 0.12 * sin(phase) + 0.17 * (j - 2) + 0.12 * side
                    end = 1.86 + 0.22 * cos(phase) + 0.10 * (j - 2)
                    heading = front.axis
                    width = 2.85 - 0.18 * (j - 2)
                    opacity = (0.46 - 0.082 * (j - 2)) * (0.83 + 0.17 * sin(phase))
                alpha = opacity * front.energy * strength
                # Penumbra and glint have different ends, widths and pigments.
                for edge in (0, 1):
                    a = np.linspace(start - 0.082 * edge, end - 0.15 * edge, len(pressure))
                    r = ring.radius + (2.4 if edge else 0.0) + 2 * np.sin(a * 2 + phase)
                    points = ring.center + heading * np.exp(1j * side * a) * r
                    ink = tint if j < 2 and edge else ("#b7f6df" if edge else "#389b9f")
                    controls = [
                        [round(float(p.real), 3), round(float(p.imag), 3), w]
                        for p, w in zip(points, pressure)
                    ]
                    yield dict(
                        op="stroke",
                        id=f"wake_{name}_{j}_{'a' if side < 0 else 'b'}{edge}",
                        layer=layer,
                        stage=stage,
                        intent=(
                            "鱼吻推开水面，分两侧运笔，亮边留出缺口。"
                            if bow
                            else "在尾鳍经过的位置画短弧，离开鱼尾越久，水纹越宽越淡。"
                        ),
                        preset="taper",
                        color=ink,
                        diameter_px=round(width * (1 if edge else 4.25), 3),
                        opacity=round(min(1.0, alpha * (1 if edge else 0.45)), 4),
                        hardness=0.88 if edge else 0.38,
                        aspect_ratio=1,
                        sample_step_px=0.9 if edge else 1.7,
                        control_points=controls,
                    )
