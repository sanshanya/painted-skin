"""Render audited strokes and optionally inspect one stroke in an offline page."""

import argparse
import base64
import io
import json
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project

from .capture import ROOT, capture


def b64(data):
    return base64.b64encode(data).decode("ascii")


def changes(before, after):
    """Count edited pixels at full resolution without a second full-size diff."""
    height, width = before.shape[:2]
    left, top, right, bottom = width, height, 0, 0
    count = 0
    for y in range(0, height, 128):
        delta = (before[y : y + 128] != after[y : y + 128]).any(axis=2)
        rows = np.flatnonzero(delta.any(axis=1))
        if len(rows):
            cols = np.flatnonzero(delta.any(axis=0))
            left, right = min(left, int(cols[0])), max(right, int(cols[-1]) + 1)
            top, bottom = min(top, y + int(rows[0])), max(bottom, y + int(rows[-1]) + 1)
            count += int(delta.sum())
    return count, [left, top, right, bottom] if count else None


def review(folder, scratch, stats, before, after, event):
    probe = stats["probe"]
    w, h = stats["size"]
    x0, y0, x1, y1 = probe["bounds"] or [0, 0, w, h]
    extent = max(208, int(max(x1 - x0, y1 - y0) * 1.35))
    width, height = min(w, extent), min(h, extent)
    x = max(0, min(w - width, (x0 + x1 - width) // 2))
    y = max(0, min(h - height, (y0 + y1 - height) // 2))
    image = Image.fromarray(before)
    image.thumbnail((1920, 1200), Image.Resampling.LANCZOS)
    thumb = io.BytesIO()
    image.save(thumb, "PNG")
    data = dict(stats=stats, image=b64(thumb.getvalue()), event=event, crop=[x, y, width, height])
    for name, source in [("on", before), ("off", after)]:
        detail = Image.fromarray(source[y : y + height, x : x + width])
        if max(width, height) > 1024:
            detail.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        data["resolution"] = detail.size
        data[name] = b64(detail.tobytes())
    if (scratch / "local").exists() and max(width, height) <= 1024:
        data["gpu"] = {
            k: b64((scratch / k).read_bytes()) for k in ("local", "ids", "table", "layers", "brush")
        }
        notice = (ROOT / "NOTICE").read_text()
        data["shader"] = "/*" + notice + "*/\n" + (ROOT / "src/paint.wgsl").read_text()
    template = (ROOT / "review.html").read_text(encoding="utf8")
    payload = json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")
    (folder / "review.html").write_text(template.replace("/*DATA*/", payload), encoding="utf8")


def export(source, folder, scratch, stats):
    w, h = stats["size"]

    def frame(name):
        pixels = np.memmap(scratch / (name + ".rgba"), dtype="u1", mode="r", shape=(h, w, 4))
        Image.fromarray(pixels).save(folder / (name + ".png"), compress_level=2)
        return pixels

    before = frame("preview")
    if "probe" in stats:
        p = stats["probe"]
        after = frame("omit")
        p["changed_pixels"], p["bounds"] = changes(before, after)
        strokes = (e for e in project.load(source)[1] if e["op"] == "stroke")
        for number, event in enumerate(strokes, 1):
            if event["id"] == p["id"]:
                p["number"] = number
                review(folder, scratch, stats, before, after, event)
                break
    (folder / "metrics.json").write_text(json.dumps(stats, indent=2) + "\n")


def render(source, folder, probe=None, until=None):
    binary = ROOT / "target/release/painted-skin-gpu"
    if not binary.exists():
        raise RuntimeError("run bash gpu/build.sh --release first")
    if folder.exists():
        raise FileExistsError(f"choose a new output directory: {folder}")
    inputs = {name: project.digest(source / name) for name in ("canvas.json", "events.jsonl")}
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp)
        start = time.perf_counter()
        with (scratch / "dabs.bin").open("wb") as stream:
            score = capture(source, stream, until)
        (scratch / "score.json").write_text(json.dumps(score))
        elapsed = time.perf_counter() - start
        result = subprocess.check_output([binary, scratch] + ([probe] if probe is not None else []))
        stats = dict(json.loads(result), capture_s=elapsed, inputs=inputs, until=until)
        if any(project.digest(source / name) != digest for name, digest in inputs.items()):
            raise ValueError("source changed during capture")
        folder.mkdir(parents=True)
        export(source, folder, scratch, stats)
        return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--probe", help="repaint with this stroke ID omitted and verify against a full replay"
    )
    parser.add_argument("--until", help="stop after this event ID, inclusive")
    args = parser.parse_args()
    print(json.dumps(render(args.source, args.output, args.probe, args.until), indent=2))
