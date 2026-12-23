"""Replay the two endpoint paintings and the rest pose as ordinary 2D keys.

There is deliberately no import of head, mesh or any lighting code. This is
a separate test of how much spatial work needs to run at playback time.
"""

import argparse
from math import cos, radians, sin
from pathlib import Path

import numpy as np

from painted_skin import project, series


class Keys:
    def __init__(self, left, rest, right):
        changed = set()
        for side in (left, right):
            for edit in series.patch_between(rest, side):
                if set(edit["values"]) - {"control_points", "color", "opacity"}:
                    raise ValueError("the three keys must share the same brush settings")
                changed.add(edit["id"])
        self.keys = left, rest, right
        self.rows = []
        points = [[], [], []]
        for i, e in enumerate(rest):
            if e["id"] not in changed:
                continue
            family = [key[i] for key in self.keys]
            start = len(points[0])
            for controls, event in zip(points, family):
                if [p[2:] for p in e["control_points"]] != [p[2:] for p in event["control_points"]]:
                    raise ValueError(f"{e['id']}: different pressure, timing or topology")
                controls.extend(p[:2] for p in event["control_points"])
            self.rows.append((i, slice(start, len(points[0]))))
        a, self.home, b = np.array(points, dtype=float)
        self.slope = (b - a) / 2
        self.bend = (a + b) / 2 - self.home

    def pose(self, t):
        if type(t) not in (int, float) or not -1 <= t <= 1:
            raise ValueError("2D interpolation requires -1 <= t <= 1")
        if t in (-1, 0, 1):
            return self.keys[1 + int(t)]
        # Orthographic yaw combines sin(angle) and 1-cos(angle). Recover the
        # odd and even parts directly from three screen-space key drawings.
        limit = radians(12)
        odd = sin(t * limit) / sin(limit)
        even = (1 - cos(t * limit)) / (1 - cos(limit))
        xy = (self.home + odd * self.slope + even * self.bend).round(3).tolist()
        out = list(self.keys[1])
        side = self.keys[2 if t > 0 else 0]

        # Piecewise linear pigment avoids overshooting a near-white highlight.
        def mix(a, b):
            return a + (b - a) * abs(t)

        for i, s in self.rows:
            base, end = out[i], side[i]
            cp = [[*p, *b[2:]] for p, b in zip(xy[s], base["control_points"])]
            e = dict(base, control_points=cp)
            if base.get("color") != end.get("color"):
                a, b = (bytes.fromhex(k["color"][1:]) for k in (base, end))
                e["color"] = "#" + bytes(round(mix(u, v)) for u, v in zip(a, b)).hex()
            if base.get("opacity") != end.get("opacity"):
                e["opacity"] = round(mix(base["opacity"], end["opacity"]), 5)
            out[i] = e
        return out


def read(folder):
    """Only read the 0 and ±12° anchors. Keep intermediate paintings held out."""
    import json

    info, size, base = series.read(folder)
    anchors = {0: base}
    for index, row in enumerate(info["views"]):
        if row["mode"] == "volume" and row["degrees"] in (-12, 12):
            plan = json.loads((folder / "plans" / f"{index:02}.json").read_text(encoding="utf8"))
            anchors[row["degrees"]] = series.verify_branch(base, plan)
    if set(anchors) != {-12, 0, 12}:
        raise ValueError("missing turn anchors")
    return size, Keys(anchors[-12], anchors[0], anchors[12])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("editions", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--degrees", type=float, required=True)
    args = parser.parse_args()
    size, keys = read(args.editions)
    events = keys.pose(args.degrees / 12)
    project.compile_score(events, size)
    project.save(args.folder, size, events)
