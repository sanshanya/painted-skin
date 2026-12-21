"""Make a set of independent brush variations against one immutable project."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import project


def read(folder):
    """Load the common ancestor and check it against the series metadata."""
    folder = Path(folder)
    base = folder / "base"
    info = json.loads((folder / "series.json").read_text(encoding="utf8"))
    digests = {name: project.digest(base / name) for name in ("canvas.json", "events.jsonl")}
    if info.get("format") != 1 or info.get("base") != digests:
        raise ValueError("unexpected series format or base project has changed")
    if not isinstance(info.get("views"), list) or len(info["views"]) < 2:
        raise ValueError("expected a base view and at least one variation")
    size, events = project.load(base)
    return info, size, events


def branches(folder, info, base):
    """Read each plan once, fingerprint exactly what is used to make the edition."""
    yield [], base, None
    for i in range(1, len(info["views"])):
        data = (Path(folder) / "plans" / f"{i:02}.json").read_bytes()
        plan = json.loads(data)
        yield plan, verify_branch(base, plan), sha256(data).hexdigest()


def patch_between(base, variant):
    """Keep identity, stacking order, layer state and gesture count comparable."""
    if len(base) != len(variant):
        raise ValueError("a series needs the same events in the same order")
    plan = []
    for a, b in zip(base, variant):
        if a == b:
            continue
        if (
            a["op"] != "stroke"
            or set(a) != set(b)
            or any(a[k] != b[k] for k in ("op", "id", "layer"))
        ):
            raise ValueError(f"{a['id']}: a series may only vary stroke properties")
        values = {k: v for k, v in b.items() if v != a[k]}
        plan.append(dict(op="patch", id=a["id"], values=values))
    return plan


def verify_branch(events, plan):
    """Read one variation, rejecting ambiguous IDs or changes to structure."""
    if not isinstance(plan, list) or not plan:
        raise ValueError("expected a non-empty series plan")
    if len({e["id"] for e in events}) != len(events):
        raise ValueError("duplicate base ID")
    edits = {}
    for op in plan:
        if not isinstance(op, dict) or op.get("op") != "patch" or set(op) != {"op", "id", "values"}:
            raise ValueError("a series can only contain stroke patches")
        if op["id"] in edits or not isinstance(op["values"], dict):
            raise ValueError("expected one patch per edited stroke")
        edits[op["id"]] = op["values"]
    version = [{**e, **edits.get(e["id"], {})} for e in events]
    canonical = patch_between(events, version)
    if not canonical or {p["id"]: p["values"] for p in canonical} != edits:
        raise ValueError("unknown, redundant or invalid series patch")
    return version


def save(folder, size, title, views, *, focus=None, landmarks=(), groups=(), reflection=None):
    """Write an ordinary base project and one direct revision per variation.

    Pass (info, events) pairs. The first view is the common ancestor. The
    complete brush audit runs for each view at render time, as for any project.
    """
    folder = Path(folder)
    if folder.exists():
        raise FileExistsError(folder)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        staging = Path(tmp) / "series"
        staging.mkdir()
        _write(staging, size, title, views, focus, landmarks, groups, reflection)
        staging.rename(folder)


def _write(folder, size, title, views, focus, landmarks, groups, reflection):
    (folder / "plans").mkdir()
    entries = []
    for i, (info, events) in enumerate(views):
        if (
            not isinstance(info, dict)
            or not isinstance(info.get("label"), str)
            or not info["label"]
        ):
            raise ValueError("each view needs a label")
        if i == 0:
            if len({e["id"] for e in events}) != len(events):
                raise ValueError("duplicate base ID")
            base = events
            project.save(folder / "base", size, events)
        else:
            plan = patch_between(base, events)
            if not plan:
                raise ValueError(f"variation {i} matches the base")
            project.write_json(folder / "plans" / f"{i:02}.json", plan)
        entries.append(info)
    if len(entries) < 2:
        raise ValueError("expected a base view and at least one variation")
    project.write_json(
        folder / "series.json",
        dict(
            format=1,
            title=title,
            views=entries,
            focus=focus,
            landmarks=list(landmarks),
            groups=list(groups),
            reflection=reflection,
            base={f: project.digest(folder / "base" / f) for f in ("canvas.json", "events.jsonl")},
        ),
    )
