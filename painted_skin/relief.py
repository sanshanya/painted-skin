"""Orthographic ellipsoid proxies for planning sparse brush marks.

Coordinates are (right, down, towards the viewer), all in the same units.
Only light coefficients are returned. No pixels or textures enter the score.
"""

from dataclasses import dataclass
import math
import numpy as np


def _unit(vec):
    length = np.linalg.norm(vec, axis=-1, keepdims=True)
    if not np.all(np.isfinite(length)) or np.any(length < 1e-9):
        raise ValueError("expected a nonzero direction")
    return vec / length


@dataclass(frozen=True)
class Ellipsoid:
    center: tuple
    radii: tuple
    angle: float = 0

    def __post_init__(self):
        if (
            len(self.center) != 3
            or len(self.radii) != 3
            or min(self.radii) <= 0
            or not np.isfinite([*self.center, *self.radii, self.angle]).all()
        ):
            raise ValueError("invalid ellipsoid")

    @property
    def axes(self):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])

    def surface(self, xy):
        """Front intersection, exact outward normal, and valid footprint mask."""
        p = np.asarray(xy, float)
        if p.ndim == 0 or p.shape[-1] != 2 or not np.isfinite(p).all():
            raise ValueError("expected 2D samples")
        uv = ((p - self.center[:2]) @ self.axes[:2, :2]) / self.radii[:2]
        z2 = 1 - (uv * uv).sum(axis=-1)
        unit = np.concatenate((uv, np.sqrt(np.maximum(z2, 0))[..., None]), axis=-1)
        return (
            (unit * self.radii) @ self.axes.T + self.center,
            _unit((unit / self.radii) @ self.axes.T),
            z2 >= 0,
        )

    def blocks(self, point, direction):
        """Test the forward half ray in scaled object space."""
        p = ((np.asarray(point) - self.center) @ self.axes) / self.radii
        d = (np.asarray(direction) @ self.axes) / self.radii
        t = -(p @ d) / (d @ d)
        return (t > 0) & (np.sum((p + t[..., None] * d) ** 2, axis=-1) < 1)


@dataclass(frozen=True)
class Material:
    roughness: float
    wrap: float
    reflection: float

    def __post_init__(self):
        if not (0.05 <= self.roughness <= 1 and 0 <= self.wrap <= 1 and 0 <= self.reflection <= 1):
            raise ValueError("invalid material coefficients")


def lighting(shape, xy, light, material, blockers=()):
    """Wrapped diffuse and a roughness-controlled Blinn lobe under a directional key."""
    L = np.asarray(light, float)
    if L.shape != (3,) or L[2] <= 0:
        raise ValueError("expected a front-facing key light")
    L = _unit(L)
    H = _unit(L + [0, 0, 1])
    p, n, valid = shape.surface(xy)
    visible = valid.copy()
    for blocker in blockers:
        if blocker is not shape:
            visible &= ~blocker.blocks(p, L)
    dot = n @ L
    diffuse = np.maximum(0, (dot + material.wrap) / (1 + material.wrap)) * visible
    exponent = max(1, 2 / material.roughness**2 - 2)
    specular = np.clip(n @ H, 0, 1) ** exponent * material.reflection * (dot > 0) * visible
    return dict(
        valid=valid, visible=visible, depth=p[..., 2], normal=n, diffuse=diffuse, specular=specular
    )


def skin_transport(shape, xy, light, extinction, surroundings=(), blockers=(), roughness=0.74):
    """Approximate backlit skin and reflected surroundings at sparse guide samples.

    Linear RGB extinction is per model unit. Each environment pair supplies
    a direction toward a broad patch and its RGB weight (including solid angle).
    Returns additive light terms, not a replacement for the painted base.
    """

    def vector3(values, positive=False):
        vec = np.asarray(values, dtype=float)
        if vec.shape != (3,) or not np.isfinite(vec).all() or (positive and (vec < 0).any()):
            raise ValueError("expected a finite 3-vector with valid signs")
        return vec

    if not 0.05 <= roughness <= 1:
        raise ValueError("roughness outside [.05, 1]")
    k = vector3(extinction, positive=True)
    key = _unit(vector3(light))
    point, normal, valid = shape.surface(xy)
    blockers = tuple(b for b in blockers if b is not shape)

    def clear(origin, direction):
        result = valid.copy()
        for body in blockers:
            result &= ~body.blocks(origin, direction)
        return result

    # Starting on the surface, the positive second root gives the distance
    # to the light-facing side in the original model units.
    local = ((point - shape.center) @ shape.axes) / shape.radii
    d = (key @ shape.axes) / shape.radii
    thickness = np.where(valid, np.maximum(0.0, -2 * (local @ d) / (d @ d)), 0.0)
    entry = point + thickness[..., None] * key
    incoming = np.maximum(0.0, -(normal @ key)) * clear(entry, key)
    transmitted = incoming[..., None] * np.exp(-thickness[..., None] * k)

    view = np.array([0.0, 0.0, 1.0])
    cosine = normal[..., 2:3]
    reflected = 2 * cosine * normal - view
    fresnel = 0.028 + 0.972 * (1 - cosine) ** 5
    indirect = np.zeros_like(point)
    for direction, weight in surroundings:
        direction = _unit(vector3(direction))
        weight = vector3(weight, positive=True)
        lambert = np.maximum(0.0, normal @ direction)
        sheen = np.clip(reflected @ direction, 0.0, 1.0) ** (2 / roughness**2)
        energy = (1 - fresnel) * lambert[..., None] + fresnel * sheen[..., None]
        indirect += weight * energy * (clear(point, direction) & (lambert > 0))[..., None]
    return dict(valid=valid, thickness=thickness, transmission=transmitted, environment=indirect)
