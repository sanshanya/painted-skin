"""Small light-study helpers. Inputs are geometry and authored swatches.

Coordinates are in canvas units, +Z toward an orthographic viewer. All
outputs are scalars or brush colors. No pixel buffer is involved.
"""

import re
from dataclasses import dataclass
from math import acos, hypot, isfinite, pi, sqrt


def clamp01(v):
    if not isfinite(v):
        raise ValueError("expected a finite value")
    return min(1.0, max(0.0, v))


def mix(a, b, amount):
    """Interpolate two sRGB paint swatches, not radiometric intensities."""
    if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", s) for s in (a, b)):
        raise ValueError("expected two #RRGGBB colors")
    t = clamp01(amount)
    return "#" + "".join(
        f"{round((1 - t) * int(a[i : i + 2], 16) + t * int(b[i : i + 2], 16)):02X}"
        for i in (1, 3, 5)
    )


def disk_visibility(distance, light_radius, blocker_radius):
    """Visible fraction of a uniform disk behind a nearer circular silhouette."""
    if (
        not all(map(isfinite, (distance, light_radius, blocker_radius)))
        or light_radius <= 0
        or blocker_radius < 0
        or distance < 0
    ):
        raise ValueError("expected positive light radius and nonnegative blocker and distance")
    d, a, b = distance, light_radius, blocker_radius
    if d >= a + b:
        return 1.0
    if d <= abs(a - b):
        return clamp01(1.0 - (b / a) ** 2)

    def angle(r, other):
        return acos(min(1.0, max(-1.0, (d * d + r * r - other * other) / (2 * d * r))))

    lens = (
        a * a * angle(a, b)
        + b * b * angle(b, a)
        - 0.5 * sqrt(max(0.0, ((a + b) ** 2 - d * d) * (d * d - (a - b) ** 2)))
    )
    return clamp01(1.0 - lens / (pi * a * a))


def dot(a, b):
    return sum(i * j for i, j in zip(a, b))


def unit(v):
    length = hypot(*v)
    if len(v) != 3 or not isfinite(length) or length <= 1e-10:
        raise ValueError("undefined direction")
    return tuple(x / length for x in v)


@dataclass(frozen=True)
class Sphere:
    center: tuple
    radius: float

    def __post_init__(self):
        if len(self.center) != 3 or not all(map(isfinite, self.center)):
            raise ValueError("expected a finite 3-D center")
        if not isfinite(self.radius) or self.radius <= 0:
            raise ValueError("expected positive sphere radius")


def illumination(point, normal, light, blockers=(), gloss=24):
    """Direct diffuse and Blinn glint, with a soft sphere shadow estimate.

    A disk approximation on a plane perpendicular to the central light ray
    models a penumbra. Returns diffuse, specular and visible light fraction.
    This is a placement aid for artists, not a radiance integrator.
    """
    if len(point) != 3 or not all(map(isfinite, point)) or not (isfinite(gloss) and gloss > 0):
        raise ValueError("expected a 3-D point and a positive gloss exponent")
    delta = tuple(v - p for v, p in zip(light.center, point))
    distance = hypot(*delta)
    direction = unit(delta)
    n = unit(normal)
    visible = 1.0
    for s in blockers:
        offset = tuple(v - p for v, p in zip(s.center, point))
        depth = dot(offset, direction)
        if 0 < depth < distance:
            miss = sqrt(max(0.0, dot(offset, offset) - depth * depth))
            visible *= disk_visibility(miss, light.radius * depth / distance, s.radius)
    front = clamp01(dot(n, direction))
    half = (direction[0], direction[1], direction[2] + 1.0)
    peak = clamp01(dot(n, unit(half))) ** gloss if front and hypot(*half) > 1e-10 else 0.0
    return front * visible, peak * visible, visible
