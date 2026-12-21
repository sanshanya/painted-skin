"""Compile related, individually audited brush projects for an offline exhibition."""

import argparse
import gzip
import json
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from painted_skin import project, series
from src.engine import Canvas

from .capture import ROOT, record
from .studio import encode, ordered_events, write_page
from .trace import coordinates


def spans(raw, score):
    """Expose one contiguous, little endian block of 12 words per brush dab."""
    dabs = np.frombuffer(raw, dtype="<u4").reshape(-1, 12)
    first = 0
    result = []
    for _, _, n in score["strokes"]:
        result.append(dabs[first : first + n])
        first += n
    if max(first, 1) != len(dabs):
        raise ValueError("inconsistent recorded brush spans")
    return result


def delta(original, revised):
    """Lossless storage, including state changes caused by retiming.

    A changed gesture with the exact same shape and a single new swatch
    costs only four integers. Otherwise keep that gesture's new dabs.
    """
    if len(original) != len(revised):
        raise ValueError("mismatched stroke counts")
    changes = []
    extra = bytearray()
    for i, (a, b) in enumerate(zip(original, revised)):
        if np.array_equal(a, b):
            continue
        if (
            a.shape == b.shape
            and len(b)
            and np.array_equal(a[:, :4], b[:, :4])
            and np.array_equal(a[:, 7:], b[:, 7:])
            and np.all(b[:, 4:7] == b[0, 4:7])
        ):
            changes.append([i, *b[0, 4:7].tolist()])
        else:
            changes.append([i, len(b)])
            extra.extend(b.tobytes())
    return dict(
        changes=changes, extra=encode(gzip.compress(bytes(extra), compresslevel=2, mtime=0))
    )


def render_view(size, events, scratch, png):
    """Rebuild one state from a blank canvas on both independent players."""
    score, _, _ = project.compile_score(events, size)
    with (scratch / "dabs.bin").open("wb") as stream:
        captured = record(size, score, stream)
    project.write_json(scratch / "score.json", captured)
    project.write_json(scratch / "inspect.json", dict(points=[], pack=True))
    result = json.loads(
        subprocess.check_output([ROOT / "target/release/painted-skin-gpu", scratch])
    )
    raw = (scratch / "brushes.bin").read_bytes()
    with Canvas(*size) as canvas:
        canvas.apply_events(score)
        cpu = canvas.composite()
    frame = (scratch / "preview.rgba").read_bytes()
    gpu = np.frombuffer(frame, np.uint8).reshape(cpu.shape)
    # Compare the renderers only after both finished. No proof raster is
    # available to the stroke generator, recorder, or GPU shader.
    errors = np.abs(cpu.astype(np.int16) - gpu).max(axis=2)
    hist = np.bincount(errors.ravel())
    result.update(
        cpu_sha256=sha256(cpu.tobytes()).hexdigest(),
        gpu_sha256=sha256(frame).hexdigest(),
        brush_sha256=sha256(raw).hexdigest(),
        peak_error=len(hist) - 1,
        pixel_error_histogram={int(i): int(hist[i]) for i in np.flatnonzero(hist)},
    )
    Image.fromarray(cpu).save(png, compress_level=3)
    return captured, raw, result


def compile_views(source, output):
    info, size, events = series.read(source)
    inputs = info["base"]
    if size[0] * size[1] > 12_000_000 or not 2 <= len(info["views"]) <= 64:
        raise ValueError("offline exhibition supports 2–64 versions, up to 12 MP each")
    if info.get("reflection"):
        spec = info["reflection"]
        layer_ids = {e["layer"] for e in events if e["op"] == "layer.create"}
        if any(spec[k] not in layer_ids for k in ("layer", "light_layer")):
            raise ValueError("unknown reflection or light source layer")
        if type(spec["from_y"]) is not int or not 0 <= spec["from_y"] < size[1]:
            raise ValueError("invalid reflection measurement bounds")
        for v in info["views"]:
            if len(v.get("sun", [])) != 2 or not all(isinstance(p, (int, float)) for p in v["sun"]):
                raise ValueError("missing source position")
    if info.get("groups"):
        layers = [layer for _, members in info["groups"] for layer in members]
        expected = [e["layer"] for e in events if e["op"] == "layer.create"]
        if sorted(layers) != sorted(expected):
            raise ValueError("each layer must belong to exactly one group")
    focus = info.get("focus") or [size[0] // 2, size[1] // 2]
    coordinates(
        [dict(point=focus)] + [dict(point=[x, y]) for _, x, y in info.get("landmarks", [])], size
    )
    out = output / "stills"
    out.mkdir(parents=True)
    stats = dict(size=size, base=inputs, views=[])
    manifest = dict(info, views=[], size=size, focus=focus)
    with tempfile.TemporaryDirectory() as tmp:
        for i, (plan, version, plan_digest) in enumerate(series.branches(source, info, events)):
            view = info["views"][i]
            started = perf_counter()
            shot = out / f"{i:02}.png"
            captured, raw, data = render_view(size, version, Path(tmp), shot)
            current = spans(raw, captured)
            if i == 0:
                original, brushes = current, raw
                manifest["events"] = ordered_events(events, captured)
            diff = delta(original, current) if i else dict(changes=[], extra="")
            data.update(
                label=view["label"],
                index=i,
                patches=len(plan),
                plan_sha256=plan_digest,
                revised_spans=len(diff["changes"]),
                seconds=perf_counter() - started,
            )
            stats["views"].append(data)
            print(
                f"{i:02} {view['label']}   {data['patches']} edits, {data['dabs']} dabs, "
                f"max Δ={data['peak_error']}   {data['seconds']:.2f}s",
                flush=True,
            )
            if data["peak_error"] > 1:
                raise ValueError("GPU exceeded the 1-level fidelity tolerance")
            manifest["views"].append(
                dict(
                    view,
                    plan=plan,
                    plan_sha256=plan_digest,
                    **diff,
                    sha256=data["brush_sha256"],
                    dabs=data["dabs"],
                    frame=data["gpu_sha256"],
                )
            )
    project.write_json(output / "metrics.json", stats)
    return manifest, brushes


def build(source, output):
    if output.exists():
        raise FileExistsError(f"choose a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        ready = Path(tmp) / "series"
        manifest, brushes = compile_views(source, ready)
        write_page(
            ready / "index.html",
            "series",
            manifest,
            brushes,
            (ready / "stills/00.png").read_bytes(),
        )
        ready.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source, args.output)
