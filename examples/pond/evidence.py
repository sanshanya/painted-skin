"""Evidence collected from controls and recorded footprints, before encoding."""

import hashlib
import json

import numpy as np

from painted_skin.motion import xy

from .study import metrics
from .swim import PIN
from .water import sheet


def digest(buf):
    return hashlib.sha256(buf).hexdigest()


def score_hash(events):
    return digest(
        json.dumps(
            events, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
        ).encode()
    )


def controls(events):
    paths = [e for e in events if e["op"] == "stroke"]
    points = np.array([p[:2] for e in paths for p in e["control_points"]])
    colors = np.array([[*bytes.fromhex(e["color"][1:]), 255 * e["opacity"]] for e in paths])
    return points, colors


def outline(scene, i, poses, placements, events):
    """Authoring coordinates, including exact roots and delayed sources."""

    def path(z):
        return xy(z).round(2).tolist()

    data = {}
    _, history = sheet(scene, i / scene.count)
    strokes = {e["id"]: e for e in events}
    for name, b in scene.bodies.items():
        spine, sway = poses[name]
        _, z, _, _ = placements[name]
        rays = []
        # Draw the actual paths of load-bearing and reflected strokes.
        for k in ("_veil_003", "_veil_013", "_veil_023", "_veil_033", "_veil_031", "_veil_041"):
            rays.append(path(z[b.spans[name + k]]))
        hinges = [spine.place(u, root * b.width) for _, u, _, root, _ in b.paddles]
        active = strokes[name + "_veil_014"]
        data[name] = dict(
            axis=path(spine.frame(np.linspace(0.04, 0.988, 37))[0]),
            pin=path(spine.frame(PIN)[0]),
            hinges=path(hinges),
            rays=rays,
            beat=round(float(sway % (2 * np.pi)), 4),
            fronts=[
                [*path(f.ring.center), round(f.ring.radius, 1), round(f.ring.height, 3)]
                for f in history[name]
            ],
            selected=dict(
                ink=active["color"], opacity=active["opacity"], points=active["control_points"]
            ),
        )
    return data


def measures(scene, poses, placements):
    rows = {}
    for name, body in scene.bodies.items():
        spine = poses[name][0]
        points, z, _, _ = placements[name]
        arm = (
            (points[body.lobes] - spine.frame(body.u[body.lobes])[0])
            / spine.frame(body.u[body.lobes])[1]
        ).imag
        k = np.interp(body.u[body.lobes], spine.u, spine.curvature)
        row = metrics(body, z, scene.size, scene.center)
        row["inner_factor"] = float((1 - k * arm).min())
        row["length_error"] = float(abs(abs(np.diff(spine.center)).sum() - body.length))
        row["max_refraction"] = float(abs(z - points).max())
        rows[name] = row
    return rows


def boxes(footprints, spans):
    """Every dab fits inside its axis-aligned square, including antialiasing.

    Bound short consecutive groups to make the separation test affordable.
    Bounds deliberately include low-opacity, shadow and occluded footprints.
    """
    # The pond's two consecutive layers per fish share a contiguous dab range.
    if not spans or any(a[1] != b[0] for a, b in zip(spans, spans[1:])):
        raise ValueError("the contact test needs contiguous fish strokes")
    x, y, r = footprints[spans[0][0] : spans[-1][1], :3].T
    r = r + 1
    s = np.cumsum(np.hypot(np.diff(x), np.diff(y)), dtype=np.float64)
    starts = np.r_[0, np.flatnonzero(np.diff(np.r_[0, np.floor(s / 12)])) + 1]
    return (
        np.minimum.reduceat(x - r, starts),
        np.minimum.reduceat(y - r, starts),
        np.maximum.reduceat(x + r, starts),
        np.maximum.reduceat(y + r, starts),
    )


def separation(a, b):
    """Lower bound on the 2-D distance between two unions of closed boxes."""
    left, top, right, bottom = b
    x, y, x1, y1 = a
    best = np.inf
    for start in range(0, len(x), 96):
        idx = slice(start, start + 96)
        keep = (
            (right >= x[idx].min() - best)
            & (left <= x1[idx].max() + best)
            & (bottom >= y[idx].min() - best)
            & (top <= y1[idx].max() + best)
        )
        if not keep.any():
            continue
        gap = np.maximum(x[idx, None] - right[keep], left[keep] - x1[idx, None])
        np.maximum(gap, 0, out=gap)
        vertical = np.maximum(y[idx, None] - bottom[keep], top[keep] - y1[idx, None])
        np.maximum(vertical, 0, out=vertical)
        best = min(best, float(np.sqrt((gap * gap + vertical * vertical).min())))
    return best


def bounds(scene, meta, raw):
    groups = {name: [] for name in scene.bodies}
    w, h = scene.size
    dabs = np.frombuffer(raw, dtype="<f4").reshape(-1, 12)
    start = 0
    for uid, _, n in meta["strokes"]:
        name = scene.origins.get(uid)
        if name in groups and n:
            groups[name].append((start, start + n))
        start += n
    if start != len(dabs):
        raise ValueError("incomplete capture")
    area = {}
    edges = {}
    for name, spans in groups.items():
        x, y, x1, y1 = area[name] = boxes(dabs, spans)
        edges[name] = round(float(min(x.min(), y.min(), w - x1.max(), h - y1.max())), 4)
    return dict(edge=edges, separation=round(separation(*area.values()), 4))


class Continuity:
    """Measure the closing step just like every other step, without a duplicate frame."""

    def __init__(self):
        self.previous = None
        self.velocity = None
        self.report = {}

    def add(self, events, i):
        pts, colors = controls(events)
        signature = [(e["id"], len(e["control_points"])) for e in events if e["op"] == "stroke"]
        if self.previous is None:
            self.first = events
            self.previous = (pts, colors)
            self.structure = signature
            self.ids = [uid for uid, n in signature for _ in range(n)]
            return
        if self.structure != signature:
            raise ValueError(f"frame {i}: changed the gesture topology")

        def note(key, values, ids):
            index = int(values.argmax())
            row = self.report.setdefault(key, {"value": -1})
            if values[index] > row["value"]:
                row.update(value=float(values[index]), frame=i, stroke=ids[index])
            if i == 0:
                row["wrap"] = float(values[index])

        delta = pts - self.previous[0]
        note("speed", np.linalg.norm(delta, axis=1), self.ids)
        note("ink", abs(colors - self.previous[1]).max(axis=1), [s[0] for s in signature])
        if self.velocity is not None:
            note("acceleration", np.linalg.norm(delta - self.velocity, axis=1), self.ids)
        else:
            self.first_velocity = delta
        if i == 0:
            i = 1
            note("acceleration", np.linalg.norm(self.first_velocity - delta, axis=1), self.ids)
        self.velocity = delta
        self.previous = (pts, colors)
