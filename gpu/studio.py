"""Portable painting inspection and machine-readable omission evidence."""

import argparse
import base64
import gzip
import io
import json
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from painted_skin import project

from .capture import ROOT, capture
from .trace import coordinates, kernel, read_points, report, target_score


def encode(blob):
    return base64.b64encode(blob).decode("ascii")


def ordered_events(events, score):
    # Keep original timeline order including later visibility and clipping changes.
    spans = iter(score["strokes"])
    timeline = []
    for e in events:
        if e["op"] == "stroke":
            uid, layer, count = next(spans)
            if (uid, layer) != (e["id"], e["layer"]):
                raise ValueError("brush order does not match project")
            timeline.append(dict(e, count=count))
        else:
            timeline.append(e)
    if next(spans, None) is not None:
        raise ValueError("extra recorded brush span")
    return timeline


def pack(scratch, events, stats, output, title, focus, sites=()):
    width, height = stats["size"]
    frame = np.memmap(scratch / "preview.rgba", mode="r", dtype="u1", shape=(height, width, 4))
    miniature = Image.fromarray(frame)
    miniature.thumbnail((1920, 1280), Image.Resampling.LANCZOS)
    image = io.BytesIO()
    miniature.save(image, "PNG")
    score = json.loads((scratch / "score.json").read_text())
    timeline = ordered_events(events, score)
    sites = [q for q in sites if "axis" in q][:512]
    manifest = dict(
        events=timeline,
        stats=stats,
        focus=focus,
        title=title,
        size=[width, height],
        sites=[
            {
                key: q[key]
                for key in ("point", "axis", "polarity", "label", "radius", "id")
                if key in q
            }
            for q in sites
        ],
    )
    for site, request in zip(manifest["sites"], sites):
        site["reference"] = target_score(request)
        if site.get("radius"):
            site["kernel"] = kernel(site["radius"])
    write_page(output, "studio", manifest, (scratch / "brushes.bin").read_bytes(), image.getvalue())


def write_page(output, name, manifest, brushes, thumbnail):
    shader = "/*" + (ROOT / "NOTICE").read_text() + "*/\n" + (ROOT / "src/paint.wgsl").read_text()
    page = (ROOT / f"{name}.html").read_text(encoding="utf8")
    if name == "series":
        page = page.replace("<!--SEEK-->", (ROOT / "seek.js").read_text(encoding="utf8"))
    data = json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    for key, value in [
        ("STYLE", (ROOT / f"{name}.css").read_text()),
        ("ENGINE", (ROOT / "engine.js").read_text()),
        ("UI", (ROOT / f"{name}.js").read_text()),
        ("SHADER", shader),
        ("NAV", encode(thumbnail)),
        ("META", encode(gzip.compress(data, compresslevel=3, mtime=0))),
        ("BRUSHES", encode(gzip.compress(brushes, compresslevel=2, mtime=0))),
    ]:
        page = page.replace("<!--" + key + "-->", value)
    output.write_text(page, encoding="utf8")


def build(source, folder, *, points=None, focus=None, title=None, page=True):
    binary = ROOT / "target/release/painted-skin-gpu"
    if not binary.exists():
        raise RuntimeError("run bash gpu/build.sh --release first")
    if folder.exists():
        raise FileExistsError(f"choose a new output directory: {folder}")
    inputs = {name: project.digest(source / name) for name in ("canvas.json", "events.jsonl")}
    size, events = project.load(source)
    strokes = [e for e in events if e["op"] == "stroke"]
    rows = read_points(points)
    if not rows and not page:
        raise ValueError("supply --points to generate evidence without the page")
    if focus is None:
        focus = [size[0] // 2, size[1] // 2]
    coordinates([dict(point=focus)], size)
    queries = coordinates(rows, size)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        start = perf_counter()
        with (scratch / "dabs.bin").open("wb") as stream:
            score = capture(source, stream)
        (scratch / "score.json").write_text(json.dumps(score))
        (scratch / "inspect.json").write_text(json.dumps(dict(points=queries, pack=page)))
        elapsed = perf_counter() - start
        out = subprocess.check_output([binary, scratch])
        stats = dict(json.loads(out), capture_s=elapsed, inputs=inputs)
        if any(project.digest(source / name) != digest for name, digest in inputs.items()):
            raise ValueError("source changed during capture")
        folder.mkdir(parents=True)
        if rows:
            stats["evidence"] = report(
                rows, strokes, scratch / "evidence.jsonl", folder / "evidence.jsonl", size
            )
        if page:
            pack(scratch, events, stats, folder / "index.html", title or source.name, focus, rows)
        stats["build_seconds"] = perf_counter() - start
        project.write_json(folder / "metrics.json", stats)
        return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--focus", nargs=2, type=int, metavar=("X", "Y"))
    parser.add_argument("--title")
    parser.add_argument("--points", type=Path, help="batch.jsonl or x,y CSV")
    parser.add_argument("--evidence-only", action="store_true")
    args = parser.parse_args()
    result = build(
        args.source,
        args.output,
        points=args.points,
        focus=args.focus,
        title=args.title,
        page=not args.evidence_only,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
