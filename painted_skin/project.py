"""Small, portable painting projects. No image input to the stroke compiler."""

import csv
import hashlib
import json
import math
from copy import deepcopy

from PIL import Image

from src.brush_limits import audit
from src.engine import Canvas
from src.mixing import MIX_TOOLS
from src.sampling import normalize_control_points, quantize_controls

from .pacing import pace


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )


def dimensions(size):
    if len(size) != 2 or any(type(n) is not int or not 1 <= n <= 65535 for n in size):
        raise ValueError("expected positive integral width and height up to 65535")
    return tuple(size)


def save(folder, size, events):
    width, height = dimensions(size)
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / "canvas.json", dict(format=1, width=width, height=height))
    with (folder / "events.jsonl").open("w", encoding="utf8") as out:
        for event in events:
            print(
                json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                file=out,
            )


def load(folder):
    data = json.loads((folder / "canvas.json").read_text(encoding="utf8"))
    if data.get("format") != 1 or set(data) != {"format", "width", "height"}:
        raise ValueError("expected canvas format 1 with width and height")
    size = dimensions((data["width"], data["height"]))
    events = []
    for n, line in enumerate((folder / "events.jsonl").read_text(encoding="utf8").splitlines(), 1):
        if not line.strip():
            continue
        e = json.loads(line)
        if not isinstance(e, dict):
            raise ValueError(f"line {n}: expected event object")
        events.append(e)
    return size, events


def owner_path(value):
    """Object paths are labels, never filesystem paths or rendering commands."""
    if (
        not isinstance(value, str)
        or not value.isprintable()
        or any(p.strip() != p or p in ("", ".", "..") for p in value.split("/"))
    ):
        raise ValueError("expected owner path like fan/handle")
    return value


def object_ids(events, path):
    owner_path(path)
    return {
        e["id"]
        for e in events
        if e["op"] == "stroke"
        and "owner" in e
        and (e["owner"] == path or e["owner"].startswith(path + "/"))
    }


def compile_score(events, size):
    """Only compact, whitelisted controls reach the player. Recompute all lifts."""
    controls, notes = [], {}
    for raw in events:
        e = dict(raw)
        uid = e["id"]
        stage, intent = e.pop("stage", "paint"), e.pop("intent", "")
        if "owner" in e:
            if e["op"] != "stroke":
                raise ValueError(f"{uid}: only strokes have an owner")
            owner_path(e.pop("owner"))
        if not isinstance(stage, str) or not stage or not isinstance(intent, str):
            raise ValueError(f"{uid}: invalid stage or intent")
        notes[uid] = (stage, intent)
        if "t0_ms" in e:
            raise ValueError("absolute time is derived from the event order")
        e["t0_ms"] = 0
        if e["op"] == "stroke":
            tool = e["preset"]
            if tool not in MIX_TOOLS:
                e.setdefault("opacity", 1)
                e.setdefault("flow", 1)
            pts = e["control_points"]
            if not isinstance(pts, list) or not 2 <= len(pts) <= 24:
                raise ValueError(f"{uid}: expected 2 to 24 controls")
            if all(isinstance(p, list) and len(p) == 3 for p in pts):
                for x, y, pressure in pts:
                    if not (
                        -1024 <= x <= size[0] + 1024
                        and -1024 <= y <= size[1] + 1024
                        and 0.001 <= pressure <= 1
                    ):
                        raise ValueError(f"{uid}: control bounds")
                e["control_points"] = quantize_controls(normalize_control_points(pts, tool))
            e.setdefault("sample_step_px", 2)
        controls.append(e)
    if not any(e["op"] == "stroke" for e in controls):
        raise ValueError("no strokes yet: add a stroke to events.jsonl")
    score, stats = audit(pace(controls, size), compact=True, size=size, keep_samples=True)
    return score, notes, stats


def apply_plan(events, edits):
    """Edit compact events in memory. As with load(), compile before replay."""
    if not isinstance(edits, list) or not edits:
        raise ValueError("a plan is a non-empty JSON array")
    events = deepcopy(events)
    ids = {e["id"] for e in events}
    if len(ids) != len(events):
        raise ValueError("duplicate event id")

    def index(uid):
        for i, e in enumerate(events):
            if e["id"] == uid:
                return i
        raise ValueError(f"unknown event {uid}")

    fields = {
        "patch": {"op", "id", "values"},
        "insert": {"op", "after", "event"},
        "delete": {"op", "id"},
        "move": {"op", "id", "after"},
    }
    for op in edits:
        kind = op["op"]
        if fields.get(kind) != set(op):
            raise ValueError(f"invalid edit {kind}")
        if kind == "insert":
            event = deepcopy(op["event"])
            if event["id"] in ids:
                raise ValueError("use a new ID for insert")
            ids.add(event["id"])
        else:
            i = index(op["id"])
            if kind == "patch":
                if not isinstance(op["values"], dict) or {"id", "op"} & op["values"].keys():
                    raise ValueError("patch preserves id and op")
                events[i].update(deepcopy(op["values"]))
                continue
            event = events.pop(i)
            if kind == "delete":
                continue
        at = 0 if op["after"] is None else index(op["after"]) + 1
        events.insert(at, event)
    return events


def revise(source, plan, destination):
    """Apply ordered edits to stable IDs without changing the parent project."""
    size, parent = load(source)
    edits = json.loads(plan.read_text(encoding="utf8"))
    events = apply_plan(parent, edits)
    compile_score(events, size)
    save(destination, size, events)
    write_json(destination / "plan.json", edits)
    write_json(
        destination / "parent.json",
        {f: digest(source / f) for f in ("canvas.json", "events.jsonl")},
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(
    source, destination, until=None, omit=(), snapshots=False, *, only_object=None, omit_object=None
):
    size, events = load(source)
    score, notes, stats = compile_score(events, size)
    strokes = {e["id"] for e in score if e["op"] == "stroke"}
    if set(omit) - strokes:
        raise ValueError("omit expects known stroke IDs")
    if until is not None:
        if until not in notes:
            raise ValueError(f"unknown checkpoint {until}")
        score = score[: next(i for i, e in enumerate(score) if e["id"] == until) + 1]
    if only_object is not None and omit_object is not None:
        raise ValueError("choose only one object filter")
    target = only_object if only_object is not None else omit_object
    owners = {e["id"]: e["owner"] for e in events if "owner" in e}
    if target is not None:
        active = {e["id"] for e in score if e["op"] == "stroke"}
        selected = object_ids(events, target) & active
        if not selected:
            raise ValueError(f"no strokes for object {target} at this checkpoint")
        omit = sorted(set(omit) | (active - selected if only_object is not None else selected))
    skipped = set(omit)
    destination.mkdir(parents=True, exist_ok=False)
    rows, previous, stages = [], {}, []
    with Canvas(*size) as canvas:
        for i, e in enumerate(score):
            uid = e["id"]
            stage, intent = notes[uid]
            if uid not in skipped:
                canvas.apply_event(e)
                if e["op"] == "stroke":
                    points = e["samples"]
                    key = stage, e["layer"]
                    gap = math.dist(previous[key], points[0][:2]) if key in previous else None
                    previous[key] = points[-1][:2]
                    rows.append(
                        [
                            len(rows) + 1,
                            uid,
                            stage,
                            e["layer"],
                            e["preset"],
                            e.get("color", ""),
                            e["diameter_px"],
                            e["t0_ms"],
                            points[-1][3],
                            "" if gap is None else round(gap, 3),
                            intent,
                            owners.get(uid, ""),
                        ]
                    )
            if i + 1 == len(score) or notes[score[i + 1]["id"]][0] != stage:
                stages.append(dict(stage=stage, after=uid, total_strokes=len(rows)))
                if snapshots:
                    file = f"stage-{len(stages):02d}.png"
                    Image.fromarray(canvas.composite()).save(destination / file)
                    stages[-1]["image"] = file
        Image.fromarray(canvas.composite()).save(destination / "final.png")
    with (destination / "order.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "number",
                "id",
                "stage",
                "layer",
                "brush",
                "color",
                "diameter_px",
                "start_ms",
                "duration_ms",
                "lift_in_stage_layer_px",
                "intent",
                "owner",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    "'" + v
                    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in row
                ]
            )
    report = dict(
        size=size,
        rendered=len(rows),
        until=until,
        omitted=omit,
        stages=stages,
        full_score=stats,
        final_sha256=digest(destination / "final.png"),
    )
    write_json(destination / "audit.json", report)
    return report
