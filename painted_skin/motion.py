"""Geometry for cyclic, brush-authored scenes. Coordinates are complex x + i*y.

Time is measured in turns of the whole loop. Only brush controls are moved.
The solvers have no access to a reference image, a previous frame or a texture.
"""

from dataclasses import dataclass
from math import atan2, hypot, isfinite, tau

import numpy as np


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def pair(v):
    return [float(v.real), float(v.imag)]


def xy(z):
    a = np.array(z)
    return np.stack([a.real, a.imag], axis=-1)


class Ribbon:
    """Attach an arbitrary group of pressure strokes to one animated guide.

    Profiles follow the checked output of sketch.structure(). A numerical
    anchor attaches the entire shape to a local frame. Strokes that name a
    different guide are left alone. The application owns its materials.
    """

    def __init__(self, guide, profiles):
        self.guide = guide
        self.spans = {}
        local = []
        for uid, stroke in profiles.items():
            if stroke["guide"] != guide:
                continue
            anchor = stroke.get("anchor")
            if anchor == "center":
                raise ValueError(f"{guide}: a centre-based ellipse needs a rigid transform")
            start = len(local)
            offsets = stroke.get("along_px")
            for i, (s, n, *_) in enumerate(stroke["profile"]):
                along = offsets[i] if offsets is not None else 0.0
                local.append((s, along, n) if anchor is None else (anchor, s, n))
            self.spans[uid] = slice(start, len(local))
        if not local:
            raise ValueError(f"{guide}: empty binding")
        self.ids = list(self.spans)
        self.index = {uid: i for i, uid in enumerate(self.ids)}
        self.u, self.along, self.normal = np.asarray(local, dtype=float).T
        self.strokes = np.repeat(
            np.arange(len(self.ids)), [r.stop - r.start for r in self.spans.values()]
        )

    def place(self, spine, width=1.0):
        if not isfinite(width) or width <= 0:
            raise ValueError("invalid ribbon width")
        return spine.place(self.u, self.normal * width, self.along * width)

    def write(self, events, points):
        """Return a new draft with the local pressures, order and time samples intact."""
        z = np.asarray(points, dtype=complex)
        if z.shape != self.u.shape or not np.isfinite(z).all():
            raise ValueError("expected one finite position per control")
        result = []
        updated = set()
        for e in events:
            uid = e["id"]
            if uid in self.spans:
                part = z[self.spans[uid]]
                if uid in updated or e["op"] != "stroke" or len(e["control_points"]) != len(part):
                    raise ValueError(f"{uid}: the attachment changed")
                pts = [
                    [round(float(p.real), 3), round(float(p.imag), 3), *row[2:]]
                    for p, row in zip(part, e["control_points"])
                ]
                e = dict(e, control_points=pts)
                updated.add(uid)
            result.append(e)
        if updated != self.spans.keys():
            raise ValueError(f"{self.guide}: removed stroke")
        return result


def spring(rate, natural, damping):
    """Gain and lag of a driven, damped hinge in its periodic steady state.

    frequency units for rate and natural must match; damping is a ratio.
    No state integration from the beginning is needed for scrubbing backwards.
    """
    if not all(map(isfinite, (natural, damping, rate))) or natural <= 0 or damping <= 0 or rate < 0:
        raise ValueError("expected positive spring parameters")
    ratio = rate / natural
    a, b = 1.0 - ratio**2, 2 * damping * ratio
    return 1 / hypot(a, b), atan2(b, a)


@dataclass(frozen=True)
class Cue:
    """A compact position edit. Centre and half-width are fractions of one loop.

    The displacement and its first two derivatives vanish at both ends.
    Sampling at a retarded time lets the edit propagate along a stroke group.
    """

    phase: float
    width: float
    delta: complex

    def __post_init__(self):
        if not (0 <= self.phase < 1 and 0 < self.width <= 0.5 and np.isfinite(self.delta)):
            raise ValueError("invalid periodic cue")

    def sample(self, q):
        x = np.clip(((np.asarray(q) - self.phase + 0.5) % 1 - 0.5) / self.width, -1.0, 1.0)
        w = 1 - x * x
        return self.delta * w**3, -6 * self.delta * x * w**2 / self.width


def soften_bend(angles, length, radius, weight):
    """Blend a minimum turning radius into a ribbon before laying down links.

    At weight 1 the turn per link is bounded by link_length / radius.
    Weight is sampled between consecutive links; the first heading is fixed.
    """
    a = np.asarray(angles, dtype=float)
    w = np.asarray(weight, dtype=float)
    if (
        a.ndim != 1
        or len(a) < 2
        or w.shape != (len(a) - 1,)
        or not np.isfinite(w).all()
        or not np.isfinite(a).all()
        or not np.all((0 <= w) & (w <= 1))
        or not length > 0
        or not radius > 0
    ):
        raise ValueError("invalid bend constraint")
    step = length / len(a) / radius
    turn = np.diff(a)
    return np.r_[a[0], a[0] + np.cumsum(turn + w * (step * np.tanh(turn / step) - turn))]


class Loop:
    """Closed C1 track tabulated by distance, with continuous tangent angles."""

    def __init__(self, path):
        path = np.asarray(path, dtype=complex)
        if path.ndim != 1 or len(path) < 5 or not np.all(np.isfinite(path)):
            raise ValueError("expected a finite closed path")
        if abs(path[0] - path[-1]) > 1e-6:
            raise ValueError("close the path")
        increments = np.diff(path)
        if abs(increments).min() < 1e-8:
            raise ValueError("repeated point")
        self.points = path
        self.s = np.r_[0.0, np.cumsum(abs(increments))]
        self.length = self.s[-1]
        d = increments / abs(increments)
        tangents = d + np.roll(d, 1)
        if abs(tangents).min() < 0.01:
            raise ValueError("track reverses at a cusp")
        self.angle = np.unwrap(np.angle(np.r_[tangents, tangents[0]]))
        self.turn = self.angle[-1] - self.angle[0]

    def at(self, distance):
        return np.interp(distance % self.length, self.s, self.points)

    def heading(self, distance):
        laps, rest = np.divmod(distance, self.length)
        return np.interp(rest, self.s, self.angle) + laps * self.turn


class Spine:
    """Inextensible links, integrated at midpoints from a named body station."""

    def __init__(self, origin, pin, length, tangent):
        angles = np.asarray(tangent, dtype=float)
        count = angles.size
        if (
            angles.ndim != 1
            or count < 4
            or length <= 0
            or not isfinite(length)
            or not np.isfinite(origin)
            or not 0 <= pin <= 1
            or not np.isfinite(angles).all()
        ):
            raise ValueError("invalid spine")
        self.u = np.linspace(0, 1, count + 1)
        self.length = length
        self.center = np.r_[0j, np.cumsum(np.exp(1j * angles) * (length / count))]
        self.center += origin - np.interp(pin, self.u, self.center)
        self.theta = np.r_[angles[0], 0.5 * (angles[1:] + angles[:-1]), angles[-1]]
        self.curvature = np.gradient(self.theta, length / count)

    def frame(self, s):
        p = np.interp(s, self.u, self.center)
        angle = np.interp(s, self.u, self.theta)
        return p, np.exp(1j * angle)

    def place(self, s, normal, along=0):
        p, axis = self.frame(s)
        return p + axis * (along + 1j * normal)


@dataclass(frozen=True)
class Packet:
    center: complex
    radius: float
    spread: float
    height: float
    winding: float

    def __post_init__(self):
        if (
            not np.isfinite(self.center)
            or self.radius < 0
            or self.spread <= 0
            or not all(map(isfinite, (self.radius, self.spread, self.height, self.winding)))
        ):
            raise ValueError("invalid wave packet")

    def sample(self, points):
        diff = np.asarray(points) - self.center
        distance = np.hypot(abs(diff), 3)
        t = (distance - self.radius) / self.spread
        # Smooth ring envelope; a regularized centre is flat.
        value = self.height * np.exp(-0.5 * t * t)
        rate = (
            -value
            * (t * np.cos(self.winding * t) + self.winding * np.sin(self.winding * t))
            / self.spread
        )
        return value * np.cos(self.winding * t), rate * diff / distance

    def gradient(self, points):
        return self.sample(points)[1]


class Surface:
    """Analytic surface slopes from wind waves and finite wave packets."""

    def __init__(self, waves, phase, packets=()):
        if not isfinite(phase):
            raise ValueError("invalid phase")
        self.terms = []
        for degrees, wavelength, amplitude, cycles, initial in waves:
            if (
                not all(map(isfinite, (degrees, wavelength, amplitude, cycles, initial)))
                or wavelength <= 0
                or int(cycles) != cycles
            ):
                raise ValueError("waves need positive wavelength and integral cycles")
            k = (tau / wavelength) * np.exp(1j * np.deg2rad(degrees))
            self.terms.append((k, amplitude, initial - tau * cycles * phase))
        self.packets = tuple(packets)

    def sample(self, points):
        points = np.asarray(points)
        z = np.zeros_like(points, dtype=float)
        result = np.zeros_like(points, dtype=complex)
        for k, height, phase in self.terms:
            a = (points * k.conjugate()).real + phase
            z += height * np.sin(a)
            result += k * height * np.cos(a)
        for packet in self.packets:
            h, s = packet.sample(points)
            z += h
            result += s
        return z, result

    def gradient(self, points):
        return self.sample(points)[1]

    def project(self, points, depth, index=1.333, gain=1.0):
        """Two fixed-point steps for the surface intersection above a mark."""
        if not isfinite(gain) or gain < 0 or np.any(np.asarray(depth) < 0):
            raise ValueError("invalid projection")
        points = np.asarray(points)
        pos = points
        for _ in range(2):
            h, slope = self.sample(pos)
            pos = points + gain * self.apparent_offset(slope, np.maximum(0, depth + h), index)
        return pos, slope

    @staticmethod
    def apparent_offset(slope, depth, index=1.333):
        """Top view. Refract a vertical camera ray and back-project the hit.

        Single intersection evaluated at the unperturbed XY, with z up.
        A zero slope or equal indices leave the mark in place.
        """
        depth = np.asarray(depth)
        if not (isfinite(index) and np.isfinite(depth).all()) or index < 1 or np.any(depth < 0):
            raise ValueError("invalid water depth or index")
        slope = np.asarray(slope)
        eta = 1 / index
        cos_i = 1 / np.sqrt(1 + abs(slope) ** 2)
        cos_t = np.sqrt(1 - eta**2 * (1 - cos_i**2))
        side = (cos_t - eta * cos_i) * cos_i
        return -depth * slope * side / (eta + side)
