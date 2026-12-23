"""Paint a standalone SVG with an optional brush score inside <metadata>.

SVG viewers draw the guides. Only this compiler evaluates ps:score, a bounded
array of ordinary layer instructions and short, directed pressure profiles.
"""

import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from . import linework, project, svg
from .arc import Arc, check_correspondence
from .guides import merge_positions, stroke_positions

SCORE = "{urn:painted-skin:1}score"


def _unique(items):
    out = dict(items)
    if len(out) != len(items):
        raise ValueError("duplicate JSON key in brush score")
    return out


def _literal(s):
    raise ValueError(f"invalid JSON literal {s}")


def attach_stroke(stroke, guide, arc):
    """Bind an existing stroke without shaving corners or clamping overhanging tips."""
    if stroke.get("op") != "stroke":
        raise ValueError("expected a stroke to attach")
    e = dict(stroke, guide=guide)
    rows = e.pop("control_points")
    local = [arc.attach(row[:2]) for row in rows]
    e["profile"] = [[t, normal, *row[2:]] for (t, _, normal), row in zip(local, rows)]
    e["along_px"] = [along for _, along, _ in local]
    return e


def _control(arc, values, anchor, along=0):
    if (
        not isinstance(values, list)
        or len(values) not in (3, 4)
        or not all(type(v) in (float, int) and -1e7 <= v <= 1e7 for v in values)
    ):
        raise ValueError("expected [fraction,normal_px,pressure] with optional ms")
    position, offset, pressure, *time = values
    if abs(offset) > 1024 or abs(position) > 1024 or not 0.001 <= pressure <= 1:
        raise ValueError("invalid offset or pressure")
    if anchor == "center":
        shape = arc.guide
        c, s = math.cos(shape.angle), math.sin(shape.angle)
        x = shape.cx + c * position - s * offset
        y = shape.cy + s * position + c * offset
    elif anchor is None:
        x, y = arc.point(position, along=along, offset=offset)
    else:
        x, y = arc.point(anchor, along=position, offset=offset)
    return [round(float(x), 3), round(float(y), 3), pressure, *time]


def decode(data):
    return unpack(data)[:3]


def structure(data):
    """Return the same checked drawing, plus its rest arcs and local profiles."""
    return unpack(data)[:5]


def unpack(data):
    """Include authoring labels without passing them to the brush adapter."""
    root = svg.tree(data)
    metadata = root.findall(svg.NS + "metadata")
    if len(metadata) != 1:
        raise ValueError("expected one metadata block")
    meta = metadata[0]
    if (
        meta.attrib
        or len(meta) != 1
        or meta[0].tag != SCORE
        or len(meta[0])
        or meta[0].attrib
        or any(v and v.strip() for v in [meta.text, meta.tail, meta[0].tail])
    ):
        raise ValueError("expected ps:score text as the only metadata")
    try:
        score = json.loads(meta[0].text or "", object_pairs_hook=_unique, parse_constant=_literal)
    except RecursionError as exc:
        raise ValueError("brush score nested too deeply") from exc
    root.remove(meta)
    if not isinstance(score, dict) or set(score) - {"styles"} != {"size", "events"}:
        raise ValueError("expected size and events in ps:score")
    size = project.dimensions(score["size"])
    shapes = svg.geometry(root, size)
    raw = score["events"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 2048:
        raise ValueError("expected 1 to 2048 events")
    raw, lines = linework.expand(raw, score.get("styles", {}))
    events, arcs, origins = [], {}, {}
    ids = set()
    for index, entry in enumerate(raw):
        e = dict(entry)
        if e["id"] in ids:
            raise ValueError(f"duplicate event ID {e['id']}")
        ids.add(e["id"])
        if e["op"] == "freehand":
            if "control_points" not in e or {"guide", "anchor", "profile", "along_px"} & e.keys():
                raise ValueError("freehand requires independent brush controls")
            controls = e["control_points"]
            if not isinstance(controls, list) or not 2 <= len(controls) <= 24:
                raise ValueError("freehand requires 2 to 24 controls")
            for point in controls:
                if (
                    not isinstance(point, list)
                    or len(point) not in (3, 4)
                    or not all(type(n) in (int, float) and -1e7 <= n <= 1e7 for n in point)
                    or not 0.001 <= point[2] <= 1
                ):
                    raise ValueError("invalid freehand control")
            e["op"] = "stroke"
        elif e["op"] == "stroke":
            if "control_points" in e or "guide" not in e or "profile" not in e:
                raise ValueError("strokes need guide and profile only for geometry")
            uid, name, profile = e["id"], e.pop("guide"), e.pop("profile")
            if not isinstance(name, str) or name not in shapes:
                raise ValueError(f"{uid}: unknown guide")
            if not isinstance(profile, list) or not 2 <= len(profile) <= 24:
                raise ValueError(f"{uid}: expected 2 to 24 pressure controls")
            if name not in arcs:
                arcs[name] = Arc(shapes[name])
            pair = lines.get(name, {}).get("peer")
            if pair:
                if (
                    pair not in shapes
                    or lines[name]["primary"] != name
                    or "anchor" in e
                    or "along_px" in e
                ):
                    raise ValueError("invalid paired boundary or conflicting stroke")
                if pair not in arcs:
                    arcs[pair] = Arc(shapes[pair])
                resolved = linework.band_profile(arcs[name], arcs[pair], entry)
                raw[index] = resolved
                profile = resolved["profile"]
                e["along_px"] = resolved["along_px"]
            anchor = e.pop("anchor", None)
            if anchor == "center":
                if not isinstance(shapes[name], svg.Ellipse):
                    raise ValueError("a center anchor needs an ellipse")
            elif anchor is not None and (type(anchor) not in (float, int) or not 0 <= anchor <= 1):
                raise ValueError("invalid anchor fraction")
            if anchor is not None and "along_px" in e:
                raise ValueError("along_px is only valid for unanchored controls")
            along = e.pop("along_px", [0] * len(profile))
            if (
                not isinstance(along, list)
                or len(along) != len(profile)
                or any(type(n) not in (int, float) or not -1024 <= n <= 1024 for n in along)
            ):
                raise ValueError(f"{uid}: expected one bounded tangent offset per control")
            controls = [_control(arcs[name], row, anchor, dx) for row, dx in zip(profile, along)]
            e["control_points"] = controls
            origins[uid] = name
        if e["op"] == "stroke":
            if any(len(row) != len(controls[0]) for row in controls):
                raise ValueError("mixed implicit and explicit times")
            if sum(math.dist(a[:2], b[:2]) for a, b in zip(controls, controls[1:])) > 180000:
                raise ValueError("gesture too long")
        events.append(e)
    if arcs.keys() != shapes.keys():
        raise ValueError("unpainted guide in sketch")
    profiles = {entry["id"]: entry for entry in raw if entry["op"] == "stroke"}
    return size, events, origins, arcs, profiles, lines


def _read(file):
    with file.open("rb") as stream:
        return stream.read(svg.MAX_BYTES + 1)


def _write(root):
    ET.register_namespace("", svg.NS[1:-1])
    ET.register_namespace("ps", "urn:painted-skin:1")
    return ET.tostring(root, encoding="utf-8") + b"\n"


def geometry_only(data):
    """Export the editable lines without exposing the brush score to another tool."""
    root = svg.tree(data)
    metadata = root.find(svg.NS + "metadata")
    if metadata is None:
        raise ValueError("missing brush score")
    root.remove(metadata)
    return _write(root)


def with_guides(data, external):
    """Graft only validated geometry. All brush decisions come from the template."""
    size, _, _ = decode(data)
    old = svg.parse(geometry_only(data), size)
    root = svg.tree(external)
    shapes = svg.geometry(root, size)
    check_correspondence(old, shapes)
    root.append(svg.tree(data).find(svg.NS + "metadata"))
    return _write(root)


def compile_file(file, destination, *, guides=None, onto=None, previous=None):
    if destination.exists():
        raise FileExistsError(destination)
    if previous is not None and onto is None:
        raise ValueError("--previous requires --onto")
    source = _read(file)
    data = source if guides is None else with_guides(source, _read(guides))
    size, events, origins, _, _, lines = unpack(data)
    plan = []
    if onto is not None:
        # Compare both placements against the same pressure profiles. Reprojecting
        # the result onto the curve would lose tangential offsets at fin roots.
        prior = source if previous is None else with_guides(source, _read(previous))
        _, expected, _ = decode(prior)
        current_size, current = project.load(onto)
        if current_size != size:
            raise ValueError("different canvas sizes")
        coupled = {uid for uid, name in origins.items() if "peer" in lines.get(name, {})}
        events, plan = merge_positions(
            current,
            stroke_positions(expected, pressure_ids=coupled),
            stroke_positions(events, pressure_ids=coupled),
        )
        origins = {
            e["id"]: origins[e["id"]] for e in events if e["op"] == "stroke" and e["id"] in origins
        }
    _, _, stats = project.compile_score(events, size)
    summary = dict(
        guides=len(
            set(origins.values())
            | {lines[n]["peer"] for n in origins.values() if "peer" in lines.get(n, {})}
        ),
        strokes=stats["strokes"],
        controls=stats["controls"],
        source_sha256=hashlib.sha256(data).hexdigest(),
    )
    if onto is not None:
        summary.update(changed=len(plan), previous_sha256=hashlib.sha256(prior).hexdigest())
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        directory = Path(tmp) / "result"
        project.save(directory, size, events)
        project.write_json(directory / "sketch.json", dict(**summary, origins=origins, lines=lines))
        (directory / "guides.svg").write_bytes(geometry_only(data))
        if onto is not None:
            project.write_json(
                directory / "parent.json",
                {f: project.digest(onto / f) for f in ("canvas.json", "events.jsonl")},
            )
            if plan:
                project.write_json(directory / "plan.json", plan)
        elif guides is not None or lines:
            (directory / "drawing.svg").write_bytes(data)
        directory.rename(destination)
    return summary
