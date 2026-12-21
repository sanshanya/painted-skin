"""Blank-canvas controls for the guide experiments. GPU optional for the eyes."""

import argparse
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
from PIL import Image

from painted_skin import guides, project, series, sketch, svg
from painted_skin.analysis import occlusion

from . import eyes, koi


def data(path):
    return json.loads(path.read_text(encoding="utf8"))


def image(path):
    with Image.open(path) as f:
        return np.asarray(f.convert("RGBA"))


def difference(before, after):
    delta = np.max(np.abs(before.astype(np.int16) - after), axis=2)
    y, x = np.nonzero(delta)
    box = [int(x.min()), int(y.min()), int(x.max() + 1), int(y.max() + 1)] if len(x) else None
    return dict(pixels=len(x), box=box, peak=int(delta.max()))


def collaborator(size, events, lines, changed):
    """Can a painter revise the glint and then accept a different turn?"""

    def touched(seq):
        return next(e for e in seq if e["id"] == "gold_096")

    edited = deepcopy(events)
    stroke = touched(edited)
    stroke["color"] = "#a0f5ff"
    stroke["control_points"][2][2] = 0.91
    source = koi.SOURCE
    with TemporaryDirectory() as temp:
        tmp = Path(temp)
        local, first, second, direct, back = (
            tmp / n for n in ("local", "first", "second", "direct", "back")
        )
        project.save(local, size, edited)
        early = tmp / "first.svg"
        early.write_bytes(koi.change(lines, 144))
        sketch.compile_file(source, first, guides=early, onto=local)
        sketch.compile_file(source, second, guides=changed, onto=first, previous=early)
        sketch.compile_file(source, direct, guides=changed, onto=local)
        sketch.compile_file(source, back, onto=second, previous=changed)
        project.revise(first, second / "plan.json", tmp / "again")
        if not project.load(second) == project.load(direct) == project.load(tmp / "again"):
            raise ValueError("geometric drift or inconsistent patch")
        if project.load(back) != (size, edited):
            raise ValueError("undo lost local work")
        _, merged = project.load(second)
        revised = touched(merged)
        if (
            revised["color"] != stroke["color"]
            or revised["control_points"][2][2] != 0.91
            or revised["control_points"][2][:2] == stroke["control_points"][2][:2]
        ):
            raise ValueError("independent artist edits lost")
        competing = deepcopy(edited)
        touched(competing)["control_points"][2][0] += 1
        project.save(tmp / "contest", size, competing)
        try:
            sketch.compile_file(source, tmp / "blocked", guides=changed, onto=tmp / "contest")
        except ValueError as exc:
            if "gold_096[2]: binding conflict" not in str(exc) or (tmp / "blocked").exists():
                raise
        else:
            raise ValueError("failed to detect competing coordinates")
        return dict(
            stroke=stroke["id"],
            color=revised["color"],
            pressure=revised["control_points"][2][2],
            control=2,
            steps=[252, 144, 360],
            direct_equals_two_steps=True,
            undo_kept_paint=True,
            plan_roundtrip=True,
            competing_xy_blocked=True,
        )


def fish(directory):
    """Check a geometry-only edit against nine independent inline sources."""
    template = directory / "template"
    modified = directory / "modified"
    changed = directory / "changed.svg"
    if not template.exists():
        sketch.compile_file(koi.SOURCE, template)
    lines = (template / "guides.svg").read_bytes()
    if lines != sketch.geometry_only(koi.SOURCE.read_bytes()):
        raise ValueError("stale template geometry")
    if not changed.exists():
        changed.write_bytes(koi.change(lines, 360))
    if changed.read_bytes() != koi.change(lines, 360):
        raise ValueError("unexpected external geometry change")
    if not modified.exists():
        sketch.compile_file(koi.SOURCE, modified, guides=changed)
    base = project.load(template)
    target = project.load(modified)
    if target != sketch.decode((modified / "drawing.svg").read_bytes())[:2]:
        raise ValueError("external lines failed to round trip")
    folder = directory / "editions"
    meta, size, events = series.read(folder)
    metrics = data(directory / "webgpu/metrics.json")
    if base != (size, events) or metrics["base"] != meta["base"]:
        raise ValueError("stale base")
    rows = []
    for i, (plan, expected, digest) in enumerate(series.branches(folder, meta, events)):
        view = meta["views"][i]
        stamp = metrics["views"][i]
        full = image(directory / f"webgpu/stills/{i:02}.png")
        inline = (directory / "guides" / view["guide"]).read_bytes()
        external = sketch.with_guides(koi.SOURCE.read_bytes(), koi.change(lines, view["x"]))
        if (
            stamp["plan_sha256"] != digest
            or stamp["peak_error"] > 1
            or sha256(full.tobytes()).hexdigest() != stamp["cpu_sha256"]
            or sha256(inline).hexdigest() != view["source"]
        ):
            raise ValueError("stale or inconsistent render")
        if sketch.decode(inline) != sketch.decode(external) or sketch.decode(external)[:2] != (
            size,
            expected,
        ):
            raise ValueError("external geometry changed unrelated data")
        rows.append(dict(x=view["x"], changed=len(plan), pixel_sha256=stamp["cpu_sha256"]))
    if target != (size, expected):
        raise ValueError("wrong hand-off from external guide")
    audit = directory / "audit"
    if not audit.exists():
        project.render(modified, audit)
    rendered = image(audit / "final.png")
    delta = difference(rendered, full)
    if delta["pixels"]:
        raise ValueError("external edit gave different pixels")
    moved = sum(
        p[:2] != q[:2]
        for a, b in zip(events, target[1])
        for p, q in zip(a.get("control_points", ()), b.get("control_points", ()))
    )
    summary = dict(
        views=rows,
        source_bytes=koi.SOURCE.stat().st_size,
        guides_bytes=len(lines),
        events_bytes=(template / "events.jsonl").stat().st_size,
        final_edit=dict(
            **guides.counts(events, target[1]), changed_controls=moved, compared_to_inline=delta
        ),
    )
    summary["merge"] = collaborator(size, events, lines, changed)
    project.write_json(directory / "proof.json", summary)
    print(summary["final_edit"])


def prepare(directory):
    eyes.build(directory)
    editions = directory / "editions"
    project.revise(editions / "base", editions / "plans/05.json", directory / "xy-only")
    project.revise(editions / "base", eyes.FOLDER / "iris-layers.json", directory / "depth")
    guides.apply(
        directory / "depth",
        eyes.REST,
        eyes.LINKS,
        directory / "guides/05.svg",
        directory / "finished",
    )
    for name in ("xy-only", "finished"):
        occlusion.run(
            SimpleNamespace(
                project=directory / name,
                spec=eyes.FOLDER / "iris-check.json",
                output=directory / ("check-" + name),
            )
        )


def portrait(directory):
    test, repaired = (directory / ("check-" + n) for n in ("xy-only", "finished"))
    if not np.array_equal(image(test / "omitted.png"), image(repaired / "omitted.png")):
        raise ValueError("unrelated edits in the depth control")
    old, fixed = data(test / "report.json"), data(repaired / "report.json")
    if old["test"] != fixed["test"] or not old["result"]["exceeded"] or fixed["result"]["exceeded"]:
        raise ValueError("unexpected result for occlusion control")
    for name, record in [("xy-only", old), ("finished", fixed)]:
        if record["events_sha256"] != project.digest(directory / name / "events.jsonl"):
            raise ValueError("stale omission")
    met = data(directory / "editions/series.json")["views"]
    size, rest = project.load(directory / "depth")
    rig = guides.Rig(rest, svg.read(eyes.REST, size), data(eyes.LINKS))
    out = directory / "stills"
    out.mkdir()
    rows = []
    for i, view in enumerate(met):
        guide = directory / "guides" / view["guide"]
        events, plan = rig.transfer(svg.read(guide, size))
        if i == 5:
            if events != project.load(directory / "finished")[1]:
                raise ValueError("final revision cannot be reproduced")
            pic = image(repaired / "full.png")
        else:
            score, _, _ = project.compile_score(events, size)
            pic, _ = occlusion.replay(size, score)
        if not i:
            base = pic
        if i == 3 and not np.array_equal(pic[:, 730:], base[:, 730:]):
            raise ValueError("single eye edit affected opposite side")
        if any(
            a["id"] != b["id"]
            or [q[2:] for q in a.get("control_points", [])]
            != [q[2:] for q in b.get("control_points", [])]
            for a, b in zip(rest, events)
        ):
            raise ValueError("pressure or order changed")
        row = dict(
            **view,
            **guides.counts(rest, events),
            effect=difference(base, pic),
            pixels_sha256=sha256(pic.tobytes()).hexdigest(),
        )
        rows.append(row)
        print(i, view["label"], len(plan), row["effect"], flush=True)
        if plan:
            project.write_json(out / f"{i:02}.json", plan)
        Image.fromarray(pic).save(out / f"{i:02}.png", compress_level=3)
    # The original artist's layer assignment, with and without deformation.
    raw_size, raw = project.load(directory / "editions/base")
    score, _, _ = project.compile_score(raw, raw_size)
    original, _ = occlusion.replay(raw_size, score)
    no_depth = image(test / "full.png")
    if not np.array_equal(original, image(eyes.BASE / "preview.png")):
        raise ValueError("original shot no longer matches the project")
    Image.fromarray(original).save(out / "original.png", compress_level=3)
    # Re-apply one plan against the original project, including reassignments.
    combined = data(eyes.FOLDER / "iris-layers.json") + data(directory / "finished/plan.json")
    project.write_json(directory / "combined.json", combined)
    project.revise(
        directory / "editions/base", directory / "combined.json", directory / "roundtrip"
    )
    if project.load(directory / "roundtrip")[1] != events:
        raise ValueError("combined plan mismatch")
    info = dict(
        views=rows,
        omission=dict(
            before=old["result"],
            after=fixed["result"],
            omitted_png_identical=project.digest(test / "omitted.png")
            == project.digest(repaired / "omitted.png"),
        ),
        correction=difference(no_depth, pic),
        original_effect=difference(original, pic),
        unique_strokes=len(set(p["id"] for p in combined)),
        original_matches_preview=True,
        plan_roundtrip=True,
    )
    project.write_json(directory / "proof.json", info)


def orbit(directory):
    folder = directory / "editions"
    meta, size, base = series.read(folder)
    results = data(directory / "webgpu/metrics.json")
    if results["base"] != meta["base"]:
        raise ValueError("stale series")
    frames, rows, variants = [], [], []
    ys, xs = np.ogrid[: size[1], : size[0]]
    disk = (xs - 643) ** 2 + (ys - 321) ** 2 <= 64**2
    for i, (plan, events, checksum) in enumerate(series.branches(folder, meta, base)):
        view = meta["views"][i]
        stamp = results["views"][i]
        full = image(directory / f"webgpu/stills/{i:02}.png")
        if (
            checksum != stamp["plan_sha256"]
            or stamp["peak_error"] > 1
            or sha256(full.tobytes()).hexdigest() != stamp["cpu_sha256"]
        ):
            raise ValueError("stale or inconsistent render")
        frames.append(full)
        variants.append(events)
        row = dict(
            **view,
            **guides.counts(base, events),
            effect=difference(frames[0], full),
            gpu_peak=stamp["peak_error"],
            guide_sha256=project.digest(directory / "guides" / view["guide"]),
        )
        if i in (1, 2):
            score, _, _ = project.compile_score(events, size)
            changed = {p["id"] for p in plan}
            for side in ("far", "near"):
                ids = {e["id"] for e in score if e["layer"] == side and e["id"] in changed}
                omitted, t = occlusion.replay(size, score, omit=ids, front=["sphere"])
                delta = np.abs(omitted.astype(np.int16) - full).max(axis=2)
                affected = (delta > 0) & disk
                exceeded = (delta > np.ceil(t * 255) + 1) & disk
                row[side] = dict(
                    strokes=len(ids),
                    in_disk=int(affected.sum()),
                    exceeded=int(exceeded.sum()),
                    peak=int(delta[disk].max()),
                    above=int((exceeded & (ys < 321)).sum()),
                    below=int((exceeded & (ys >= 321)).sum()),
                )
            if row["far"]["exceeded"] or not row["near"]["exceeded"]:
                raise ValueError("unexpected overlap at moon")
        print(i, view["label"], row.get("far"), row.get("near"), flush=True)
        rows.append(row)
    if (
        rows[1]["guide_sha256"] != rows[2]["guide_sha256"]
        or rows[1]["guide_sha256"] != rows[3]["guide_sha256"]
    ):
        raise ValueError("depth or relighting control changed geometry")
    light = guides.counts(variants[3], variants[1])
    if set(light["fields"]) != {"color"}:
        raise ValueError("expected only color changes for relighting control")
    project.write_json(
        directory / "proof.json",
        dict(
            views=rows,
            disk=[643, 321, 64],
            relight=dict(**light, effect=difference(frames[3], frames[1])),
            reverse=difference(frames[1], frames[2]),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=["koi", "eyes", "orbit"])
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--prepared", action="store_true", help="reuse existing portrait omission tests"
    )
    args = parser.parse_args()
    if args.experiment == "koi":
        fish(args.directory)
    elif args.experiment == "eyes":
        if not args.prepared:
            prepare(args.directory)
        portrait(args.directory)
    else:
        orbit(args.directory)
