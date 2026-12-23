"""Transfer selected brush gestures from a rest SVG to edited geometry.

The original score is immutable. Look up gestures by stable ID, compute only
new XY and, for paired edges, pressure. Time, order and paint stay local.
"""

import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from . import project, series, svg
from .arc import Arc, check_correspondence


def _index(events):
    table = {e["id"]: e for e in events}
    if len(table) != len(events):
        raise ValueError("duplicate event id")
    return table


def _weight(value):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError("weights must be in [0,1]")
    return value


def _xy(e):
    return [p[:2] for p in e["control_points"]]


class Rig:
    """Explicit stroke ownership. No selection by color, position or filename."""

    def __init__(self, events, guides, spec):
        if (
            not isinstance(spec, dict)
            or set(spec) != {"format", "bindings"}
            or type(spec["format"]) is not int
            or spec["format"] != 1
        ):
            raise ValueError("expected bindings format 1")
        if not isinstance(spec["bindings"], list) or not spec["bindings"]:
            raise ValueError("missing bindings")
        self.events = events
        self.base = _index(events)
        self.rest = guides
        self.links = {}
        arcs = {}
        for item in spec["bindings"]:
            if not isinstance(item, dict) or not {"guide", "strokes"} <= item.keys() <= {
                "guide",
                "strokes",
                "anchor",
                "weight",
                "weights",
            }:
                raise ValueError("invalid binding attributes")
            name = item["guide"]
            if not isinstance(name, str) or name not in guides:
                raise ValueError(f"unrecognised guide {name}")
            if name not in arcs:
                arcs[name] = Arc(guides[name])
            rail = arcs[name]
            if not isinstance(item["strokes"], list) or not item["strokes"]:
                raise ValueError(f"{name}: expected nonempty stroke IDs")
            if "weight" in item and "weights" in item:
                raise ValueError("choose one weight or per-control weights")
            for uid in item["strokes"]:
                if not isinstance(uid, str):
                    raise ValueError("expected a stroke ID")
                if uid in self.links:
                    raise ValueError(f"{uid}: one guide per stroke")
                if self.base.get(uid, {}).get("op") != "stroke":
                    raise ValueError(f"{uid}: unknown stroke")
                xy = _xy(self.base[uid])
                weights = item.get("weights", [item.get("weight", 1)] * len(xy))
                if not isinstance(weights, list) or len(weights) != len(xy):
                    raise ValueError(f"{uid}: expected one weight per control")
                at = None
                if "anchor" in item:
                    pos = item["anchor"]
                    if type(pos) is not int or not -len(xy) <= pos < len(xy):
                        raise ValueError(f"{uid}: invalid anchor index")
                    if "weights" in item or item.get("weight", 1) != 1:
                        raise ValueError(f"{uid}: rigid attachments require full weight")
                    at = rail.nearest(xy[pos])
                self.links[uid] = (
                    name,
                    [(rail.attach(p, at), _weight(w)) for p, w in zip(xy, weights)],
                )
        if set(arcs) != set(guides):
            raise ValueError("each guide must have a binding")

    def positions(self, target):
        """Always recompute from rest. Never project a previously rounded edit."""
        check_correspondence(self.rest, target)
        arcs = {name: Arc(g) for name, g in target.items() if g != self.rest[name]}
        result = {}
        for uid, (name, controls) in self.links.items():
            pts = _xy(self.base[uid])
            if name not in arcs:
                result[uid] = pts
                continue
            points = []
            for p, (local, weight) in zip(pts, controls):
                q = arcs[name].point(*local)
                points.append(
                    [
                        a if weight == 0 else round(float(a + weight * (b - a)), 3)
                        for a, b in zip(p, q)
                    ]
                )
            result[uid] = points
        return result

    def transfer(self, target, *, onto=None, previous=None):
        """Three-way merge of XY pairs, preserving independent local edits."""
        current = self.events if onto is None else onto
        desired = self.positions(target)
        expected = self.positions(self.rest if previous is None else previous)
        return merge_positions(current, expected, desired)


def stroke_positions(events, *, pressure_ids=()):
    return {
        e["id"]: ([p[:3] for p in e["control_points"]] if e["id"] in pressure_ids else _xy(e))
        for e in events
        if e["op"] == "stroke"
    }


def merge_positions(current, expected, desired):
    """Merge XY, plus pressure only when requested by a paired boundary."""
    if expected.keys() != desired.keys():
        raise ValueError("binding conflict, different stroke IDs")
    lookup = _index(current)
    updates = {}
    for uid, pts in desired.items():
        # A different guide may own strokes the artist already moved,
        # deleted or assigned to another layer. Leave them alone.
        prior = expected[uid]
        if len(prior) != len(pts):
            raise ValueError(f"{uid}: binding conflict, different source control count")
        if pts == prior:
            continue
        e = lookup.get(uid)
        if not e or e["op"] != "stroke":
            raise ValueError(f"{uid}: binding conflict, stroke removed or replaced")
        n = len(pts[0])
        before = [p[:n] for p in e["control_points"]]
        if before == pts:
            continue
        if len(before) != len(pts):
            raise ValueError(f"{uid}: binding conflict, different control count")
        controls = []
        for i, (was, want, local) in enumerate(zip(prior, pts, e["control_points"])):
            control = local.copy()
            for start, end in [(0, 2), (2, 3)] if n == 3 else [(0, 2)]:
                a, b, c = was[start:end], want[start:end], local[start:end]
                if a == b or c == b:
                    continue
                if c != a:
                    raise ValueError(f"{uid}[{i}]: binding conflict, control edited independently")
                control[start:end] = b
            controls.append(control)
        updates[uid] = dict(e, control_points=controls)
    result = [updates.get(e["id"], e) for e in current]
    return result, series.patch_between(current, result)


def counts(before, after):
    plan = series.patch_between(before, after)
    table = _index(before)
    by_layer, by_stage = Counter(), Counter()
    for entry in plan:
        e = table[entry["id"]]
        by_layer[e["layer"]] += 1
        by_stage[e.get("stage", "paint")] += 1
    return dict(
        changed=len(plan),
        by_layer=dict(by_layer),
        by_stage=dict(by_stage),
        fields=dict(Counter(f for p in plan for f in p["values"])),
        strokes=sum(e["op"] == "stroke" for e in before),
    )


def apply(base, rest, links, target, destination, *, onto=None, previous=None):
    """Publish a new project only after all bindings and brush checks pass."""
    if destination.exists():
        raise FileExistsError(destination)
    size, events = project.load(base)
    parent = base if onto is None else onto
    if onto is None:
        current = events
    else:
        size2, current = project.load(onto)
        if size2 != size:
            raise ValueError("different canvas sizes")
    rig = Rig(events, svg.read(rest, size), json.loads(links.read_text(encoding="utf8")))
    prior = svg.read(previous, size) if previous is not None else None
    result, plan = rig.transfer(svg.read(target, size), onto=current, previous=prior)
    _, _, audit = project.compile_score(result, size)
    summary = counts(current, result)
    summary.update(
        bound=len(rig.links),
        controls=audit["controls"],
        inputs={
            name: project.digest(file)
            for name, file in (
                ("rest", rest),
                ("links", links),
                ("target", target),
                ("previous", previous),
            )
            if file is not None
        },
        rest_project=project.digest(base / "events.jsonl"),
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp) / "edit"
        project.save(folder, size, result)
        if plan:
            project.write_json(folder / "plan.json", plan)
        project.write_json(folder / "guide-report.json", summary)
        project.write_json(
            folder / "parent.json",
            {f: project.digest(parent / f) for f in ("canvas.json", "events.jsonl")},
        )
        folder.rename(destination)
    return summary
