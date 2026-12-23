"""Command line interface. Image-only commands never import the native adapter."""

import argparse
import json
import sys
from pathlib import Path

from PIL import Image


def parser():
    root = argparse.ArgumentParser(
        prog="python3 -m painted_skin",
        description="Editable paintings and local light/shadow inspection",
    )
    commands = root.add_subparsers(dest="command", required=True)
    regions = commands.add_parser(
        "regions", help="measure named areas and locate local regressions"
    )
    for key in ("reference", "baseline", "candidate", "areas", "output"):
        regions.add_argument(key, type=Path)
    regions.add_argument("--window", type=int, default=16)
    strokes = commands.add_parser("strokes", help="inspect stroke geometry and same-layer travel")
    strokes.add_argument("project", type=Path)
    strokes.add_argument("out", type=Path)
    film = commands.add_parser("film", help="render a captioned painting replay")
    film.add_argument("project", type=Path)
    film.add_argument("output", type=Path)
    film.add_argument("--script", type=Path)
    film.add_argument(
        "--uhd", action="store_true", help="export 4K and 1080p portrait MP4s to a new directory"
    )
    film.add_argument("--music", type=Path)
    film.add_argument("--tempo", type=Path, help="optional source and film time pairs for --music")
    studio = commands.add_parser("studio", help="open the local painting studio")
    studio.add_argument("project", type=Path, nargs="?")
    studio.add_argument("--port", type=int, default=8765)
    studio.add_argument("--no-open", action="store_true")
    init = commands.add_parser("init", help="start a blank project")
    init.add_argument("project", type=Path)
    size = init.add_mutually_exclusive_group(required=True)
    size.add_argument("--size", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"))
    size.add_argument("--reference", type=Path, help="read dimensions only")
    edit = commands.add_parser("revise", help="apply a JSON edit list to a new project")
    edit.add_argument("project", type=Path)
    edit.add_argument("plan", type=Path)
    edit.add_argument("destination", type=Path)
    sketch = commands.add_parser("sketch", help="compile an SVG containing a pressure brush score")
    sketch.add_argument("file", type=Path)
    sketch.add_argument("destination", type=Path)
    sketch.add_argument("--guides", type=Path, help="apply edited plain geometry to the original score")
    sketch.add_argument("--onto", type=Path, help="preserve independent work in this project")
    sketch.add_argument("--previous", type=Path, help="previously applied lines for a re-edit")
    curves = commands.add_parser("curves", help="edit SVG handles and replay native brush strokes")
    curves.add_argument("file", type=Path)
    curves.add_argument("--base", type=Path, help="existing project for a plain SVG")
    curves.add_argument("--links", type=Path, help="stroke bindings for an existing project")
    curves.add_argument("--port", type=int, default=8767)
    curves.add_argument("--no-open", action="store_true")
    guide = commands.add_parser("guide", help="bend selected brush strokes along an edited SVG")
    for name in ("base", "rest", "links", "target", "destination"):
        guide.add_argument(name, type=Path)
    guide.add_argument("--onto", type=Path, help="preserve independent work in this project")
    guide.add_argument("--previous", type=Path, help="previously applied guide for a re-edit")
    draw = commands.add_parser(
        "render", help="replay a painting and write an audit and stroke ledger"
    )
    draw.add_argument("project", type=Path)
    draw.add_argument("out", type=Path)
    draw.add_argument("--until", metavar="EVENT_ID")
    draw.add_argument("--omit", action="append", default=[], metavar="STROKE_ID")
    obj = draw.add_mutually_exclusive_group()
    obj.add_argument("--only-object", metavar="PATH", help="replay only this owner and its parts")
    obj.add_argument("--omit-object", metavar="PATH", help="skip this owner and its parts")
    draw.add_argument("--stages", action="store_true", help="export at each stage transition")
    draw.add_argument("--expect", metavar="SHA256", help="verify the final PNG bytes")

    check = commands.add_parser("check-object", help="inspect an object and its occlusions")
    check.add_argument("project", type=Path)
    check.add_argument("spec", type=Path)
    check.add_argument("out", type=Path)
    check.add_argument("--strict", action="store_true", help="fail after writing evidence on mismatch")
    scan = commands.add_parser("analyze", help="find local light/shadow errors in aligned images")
    scan.add_argument("reference", type=Path)
    scan.add_argument("candidate", type=Path)
    scan.add_argument("out", type=Path)
    scan.add_argument("--stage", choices=["form", "light", "refine", "finish"], default="finish")
    scan.add_argument("--baseline", type=Path)
    scan.add_argument(
        "--areas", type=Path, help="JSON object mapping names to [left,top,right,bottom]"
    )
    scan.add_argument("--checkpoints", type=Path, nargs=3, metavar=("EARLY", "MIDDLE", "LATE"))
    scan.add_argument(
        "--project", type=Path, help="source project of the candidate for omission replays"
    )
    scan.add_argument(
        "--probe", action="append", metavar="STROKE_ID", help="omit one selected stroke per replay"
    )
    compare = commands.add_parser("compare", help="rescore unchanged points from an earlier scan")
    for key in ("queue", "reference", "baseline", "candidate", "output"):
        compare.add_argument(key, type=Path)
    impact = commands.add_parser("impact", help="measure every changed pixel after an edit")
    for key in ("reference", "baseline", "candidate", "output"):
        impact.add_argument(key, type=Path)
    impact.add_argument("--points", type=Path, help="reuse detector locations, remeasure both editions")
    cover = commands.add_parser("occlusion", help="test whether rear marks exceed foreground transmission")
    for key in ("project", "spec", "output"):
        cover.add_argument(key, type=Path)
    seek = commands.add_parser("seek", help="compare editable brush variants at two chosen regions")
    for key in ("series", "request", "output"):
        seek.add_argument(key, type=Path)
    return root


def run(a):
    if a.command == "curves":
        from .curve_studio import serve

        return serve(a.file, a.base, a.links, a.port, not a.no_open)
    if a.command == "sketch":
        from .sketch import compile_file

        summary = compile_file(a.file, a.destination, guides=a.guides,
                               onto=a.onto, previous=a.previous)
        print(json.dumps(summary, indent=2))
        return
    if a.command == "occlusion":
        from .analysis.occlusion import run as occlusion

        return occlusion(a)
    if a.command == "guide":
        from .guides import apply

        summary = apply(a.base, a.rest, a.links, a.target, a.destination,
                        onto=a.onto, previous=a.previous)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    if a.command == "seek":
        from .analysis.seek import run as seek

        return seek(a)
    if a.command == "regions":
        from .analysis.regions import run as compare_regions

        return compare_regions(a)
    if a.command == "strokes":
        from .analysis.strokes import analyze

        analyze(a.project, a.out)
        return
    if a.command == "film":
        if a.uhd:
            from .delivery import export

            return export(a.project, a.output, a.script, a.music, a.tempo)
        if a.music or a.tempo:
            raise ValueError("--music and --tempo require --uhd")
        from .film import render

        render(a.project, a.output, a.script)
        return
    if a.command == "studio":
        from .studio import serve

        serve(a.project, a.port, not a.no_open)
        return
    if a.command == "analyze":
        from .analysis.report import build_report

        if bool(a.project) != bool(a.probe):
            raise ValueError("use --project and --probe together")
        areas = json.loads(a.areas.read_text(encoding="utf8")) if a.areas else None
        if a.areas and not isinstance(areas, dict):
            raise ValueError("--areas requires a JSON object")
        build_report(
            a.reference,
            a.candidate,
            a.out,
            a.baseline,
            a.stage,
            areas,
            a.checkpoints,
            a.project,
            a.probe,
        )
        print(a.out / "index.html")
        return
    if a.command == "impact":
        from .analysis.impact import run as impact

        return impact(a)
    if a.command == "compare":
        from .analysis.compare import rescore

        report = rescore(a.queue, a.reference, a.baseline, a.candidate, a.output)
        print(json.dumps(report["summary"], indent=2))
        return
    from . import project

    if a.command == "init":
        size = a.size
        if a.reference:
            with Image.open(a.reference) as image:
                size = image.size
        project.save(a.project, size, [dict(op="layer.create", id="base", layer="paint")])
        print(a.project / "events.jsonl")
    elif a.command == "revise":
        project.revise(a.project, a.plan, a.destination)
        print(a.destination / "events.jsonl")
    elif a.command == "check-object":
        from .analysis.objects import inspect_object

        report = inspect_object(a.project, json.loads(a.spec.read_text(encoding="utf8")), a.out)
        print("PASS" if report["passed"] else "FAIL", a.out / "index.html", flush=True)
        if a.strict and not report["passed"]:
            raise ValueError("object checks failed")
    elif a.command == "render":
        info = project.render(
            a.project, a.out, a.until, a.omit, a.stages,
            only_object=a.only_object, omit_object=a.omit_object,
        )
        print(info["rendered"], "strokes", info["final_sha256"], a.out / "final.png")
        if a.expect and info["final_sha256"] != a.expect.lower():
            raise ValueError("PNG digest mismatch")


def main():
    args = parser().parse_args()
    try:
        run(args)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, IndexError) as exc:
        sys.exit(f"painted_skin: {exc}")


if __name__ == "__main__":
    main()
