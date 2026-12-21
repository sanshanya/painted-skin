"""Local coordinates for stroke controls along a directed SVG guide."""

import math

import numpy as np

from . import svg

# Upper bound on the distance to a chord, in project pixels. For a twice
# differentiable segment this is max |f''| * delta_t ** 2 / 8.
TOLERANCE = 0.002
MAX_CHORDS = 65536


def _bezier(points, t):
    row = np.broadcast_to(points, (len(t), *points.shape))
    u = t[:, None, None]
    while row.shape[1] > 1:
        row = row[:, :-1] * (1 - u) + row[:, 1:] * u
    return row[:, 0]


def _flatten(guide):
    if isinstance(guide, svg.Ellipse):
        extent = max(guide.rx, guide.ry)
        n = max(32, math.ceil(math.tau * math.sqrt(extent / (8 * TOLERANCE))))
        a = np.linspace(0.0, math.tau, n + 1)
        c, s = math.cos(guide.angle), math.sin(guide.angle)
        rotate = np.array([[c, s], [-s, c]])
        f = np.stack([guide.rx * np.cos(a), guide.ry * np.sin(a)], axis=1)
        d = np.stack([-guide.rx * np.sin(a), guide.ry * np.cos(a)], axis=1)
        yield f @ rotate + [guide.cx, guide.cy], d @ rotate
    else:
        for segment in guide.segments:
            pts = np.asarray(segment, dtype=float)
            d = np.diff(pts, axis=0) * (len(pts) - 1)
            if len(d) == 1:
                yield pts, np.repeat(d, 2, axis=0)
                continue
            dd = np.diff(d, axis=0) * (len(d) - 1)
            bound = max(np.linalg.norm(dd, axis=1))
            n = max(8, math.ceil(math.sqrt(bound / (8 * TOLERANCE))))
            t = np.linspace(0.0, 1.0, n + 1)
            yield _bezier(pts, t), _bezier(d, t)


def _unit(v):
    norm = float(np.linalg.norm(v))
    if norm < 1e-10:
        raise ValueError("undefined tangent on guide")
    return v / norm


class Arc:
    """Directed arc length; local X is tangent, positive Y points right of travel."""

    def __init__(self, guide):
        self.guide = guide
        a, b, c, d = [], [], [], []
        count = 0
        for points, derivatives in _flatten(guide):
            count += len(points) - 1
            if count > MAX_CHORDS:
                raise ValueError("guide too long to sample")
            a.append(points[:-1])
            b.append(points[1:])
            c.append(derivatives[:-1])
            d.append(derivatives[1:])
        self.starts = np.concatenate(a)
        self.steps = np.concatenate(b) - self.starts
        self.before = np.concatenate(c)
        self.after = np.concatenate(d)
        self.lengths = np.linalg.norm(self.steps, axis=1)
        if self.lengths.min() < 1e-10:
            raise ValueError("degenerate guide")
        self.distances = np.r_[0.0, np.cumsum(self.lengths)]
        self.length = float(self.distances[-1])

    def frame(self, fraction):
        """Position and 2x2 matrix whose columns are unit tangent and normal."""
        if not 0 <= fraction <= 1:
            raise ValueError("expected guide fraction in [0,1]")
        dist = fraction * self.length
        i = min(int(np.searchsorted(self.distances, dist, side="right")) - 1, len(self.steps) - 1)
        t = (dist - self.distances[i]) / self.lengths[i]
        p = self.starts[i] + self.steps[i] * t
        velocity = self.before[i] * (1 - t) + self.after[i] * t
        if np.linalg.norm(velocity) < 1e-10:
            velocity = self.steps[i]
        x, y = _unit(velocity)
        return p, np.array([[x, -y], [y, x]])

    def nearest(self, xy):
        """Project onto every chord; ties choose the first along the curve."""
        diff = np.asarray(xy, dtype=float) - self.starts
        t = np.clip(np.einsum("ij,ij->i", diff, self.steps) / self.lengths**2, 0, 1)
        gaps = diff - self.steps * t[:, None]
        i = int(np.argmin(np.einsum("ij,ij->i", gaps, gaps)))
        return min(1.0, float((self.distances[i] + t[i] * self.lengths[i]) / self.length))

    def attach(self, xy, at=None):
        fraction = self.nearest(xy) if at is None else at
        origin, axes = self.frame(fraction)
        along, offset = axes.T @ (np.asarray(xy, dtype=float) - origin)
        return fraction, float(along), float(offset)

    def point(self, fraction, along=0, offset=0):
        origin, axes = self.frame(fraction)
        return origin + axes @ [along, offset]


def check_correspondence(rest, target):
    """Refuse ambiguous edits instead of silently reversing pressure and offsets."""
    if set(rest) != set(target):
        raise ValueError("guide IDs changed")
    for name, new in target.items():
        old = rest[name]
        if type(old) is not type(new) or old.closed != new.closed:
            raise ValueError(f"{name}: guide type or closure changed")
        if old == new or isinstance(old, svg.Ellipse):
            continue
        if old.closed:

            def winding(shape):
                curve = Arc(shape)
                x, y = (curve.starts - curve.starts[0]).T
                dx, dy = curve.steps.T
                return np.sum(x * dy - y * dx)

            consistent = winding(old) * winding(new) > 0
        else:
            a, b = old.segments[0][0], old.segments[-1][-1]
            c, d = new.segments[0][0], new.segments[-1][-1]
            consistent = (b[0] - a[0]) * (d[0] - c[0]) + (b[1] - a[1]) * (d[1] - c[1]) > 0
        if not consistent:
            raise ValueError(f"{name}: reversed or ambiguous direction, rebind explicitly")
