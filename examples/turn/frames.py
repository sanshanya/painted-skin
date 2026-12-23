"""Audit and replay an A/B turn. Each unique angle starts from the rest project."""

import argparse
import json
import os
import shutil
from functools import lru_cache
from hashlib import sha256
from math import pi, sin
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from painted_skin import project, series
from painted_skin.layer_preview import Preview
from src.sampling import SpatialCache

from . import head

MODES = ("flat", "volume")
KEYS = (-12, -9, -6, -3, 0, 3, 6, 9, 12)
# Nothing else may change in the full brush replay. Keep the rest only once.
WIDTH, HEIGHT = 1472, 1344


def angle(index, quarter):
    return round(head.RANGE * sin(index * pi / (2 * quarter)), 9)


def cycle(quarter):
    """0 → +limit → 0 → −limit → 0, without repeating the start or either tip."""
    return [*range(quarter), *range(quarter, -quarter, -1), *range(-quarter, 0)]


def name(mode, degrees):
    if not degrees:
        return "rest"
    side = "p" if degrees > 0 else "m"
    return f"{mode}-{side}{abs(degrees):012.9f}".rstrip("0").rstrip(".")


def views(quarter):
    # Render the review poses first, then successively refine the motion.
    steps = [angle(i, quarter) for i in range(1, quarter + 1)]
    seen = set()
    for a in [0, 12, -12, 6, -6, 9, -9, 3, -3] + [
        v for d in (16, 8, 4, 2, 1) for step in steps[d - 1 :: d] for v in (step, -step)
    ]:
        for mode in MODES:
            key = name(mode, a)
            if key not in seen:
                seen.add(key)
                yield mode, a


def digest(paint):
    return sha256(np.ascontiguousarray(paint)).hexdigest()


def control_digest(events):
    return sha256(
        json.dumps(events, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def delta_box(pixels, rest):
    d = np.max(np.abs(pixels.astype(np.int16) - rest), axis=2)

    def bounds(mask):
        y, x = np.nonzero(mask)
        return [int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1] if len(y) else None

    return bounds(d > 0), bounds(d > 8)


def pack(path, pixels, rest):
    """Lossless scratch storage. For opaque paintings, store RGB differences mod 256."""
    delta = rest is not None and np.array_equal(pixels[..., 3], rest[..., 3])
    raw = pixels[..., :3] - rest[..., :3] if delta else pixels
    Image.fromarray(raw).save(path, lossless=True, method=1, exact=True)
    with Image.open(path) as saved:
        direct = np.asarray(saved.convert("RGB" if delta else "RGBA"))
        if not np.array_equal(raw, direct):
            raise ValueError("lossless frame did not round-trip")
    return delta


def checkpoint(path, row):
    """A frame is resumable only once its complete audit has been published."""
    temporary = path.with_suffix(".tmp")
    project.write_json(temporary, row)
    temporary.replace(path)
    reserve = int(os.environ.get("TURN_RESERVE_MIB", 0))
    if reserve > 0 and shutil.disk_usage(path.parent).free < reserve * 1024**2:
        raise OSError(f"Paused at {path.name} to keep {reserve} MiB free. Resume the same command.")


@lru_cache(maxsize=1)
def session():
    p = head.Portrait()
    preview = Preview(p.size)
    cache = SpatialCache(400000)
    with cache.active():
        score, _, _ = project.compile_score(p.events, p.size)
    return p, preview, cache, preview.render(score)


def render(job):
    folder, mode, a = job
    key = name(mode, a)
    start = perf_counter()
    p, preview, cache, rest = session()
    events = p.pose(a, mode)
    edits = series.patch_between(p.events, events)
    if any(set(e["values"]) - {"control_points", "color", "opacity"} for e in edits):
        raise ValueError("unexpected edit")
    with cache.active():
        score, _, stats = project.compile_score(events, p.size)
    compiled = perf_counter()
    pixels = preview.render(score)
    rendered = perf_counter()
    bounds, strong = delta_box(pixels, rest)
    if bounds and (bounds[2] > WIDTH or bounds[3] > HEIGHT):
        raise ValueError(f"movement outside saved area: {bounds}")
    path = folder / (key + ".webp")
    raw = pixels[:HEIGHT, :WIDTH] if a else pixels
    delta = pack(path, raw, rest[:HEIGHT, :WIDTH] if a else None)
    meta = dict(
        mode=mode if a else "rest",
        degrees=a,
        strokes=stats["strokes"],
        controls=stats["controls"],
        edits=len(edits),
        peak_lift=stats["max_lift_speed_px_s"],
        bbox=bounds,
        over_8_bbox=strong,
        full_rgba=digest(pixels),
        events=control_digest(events),
        frame=project.digest(path),
        delta=delta,
        compile_s=round(compiled - start, 4),
        render_s=round(rendered - compiled, 4),
    )
    checkpoint(folder / (key + ".json"), meta)
    return key


def read_frame(folder, mode, a, rest=None):
    key = name(mode, a)
    info = json.loads((folder / (key + ".json")).read_text())
    with Image.open(folder / (key + ".webp")) as stored:
        frame = np.array(stored.convert("RGBA"))
    if a:
        im = rest.copy() if rest is not None else read_frame(folder, mode, 0)
        if info.get("delta"):
            im[:HEIGHT, :WIDTH, :3] += frame[..., :3]
        else:
            im[:HEIGHT, :WIDTH] = frame
    else:
        im = frame
    if digest(im) != info["full_rgba"]:
        raise ValueError(f"bad reconstructed frame {key}")
    return im


def build(folder, quarter=120, workers=1):
    if not 3 <= quarter <= 600 or workers < 1:
        raise ValueError("choose 3–600 samples per quarter and at least one worker")
    folder.mkdir(exist_ok=True, parents=True)
    p = head.Portrait()
    jobs = []
    for mode, a in views(quarter):
        key = name(mode, a)
        path = folder / (key + ".json")
        if path.exists():
            meta = json.loads(path.read_text())
            if meta["events"] != control_digest(p.pose(a, mode)) or meta["frame"] != project.digest(
                folder / (key + ".webp")
            ):
                raise ValueError(f"old or damaged {key}, choose a clean output directory")
        else:
            jobs.append((folder, mode, a))

    def report(results):
        for i, key in enumerate(results, 1):
            print(f"{i:03d}/{len(jobs)} {key}", flush=True)

    del p
    if workers == 1:
        report(map(render, jobs))
    elif jobs:
        with get_context("spawn").Pool(workers) as pool:
            report(pool.imap_unordered(render, jobs))
    project.write_json(
        folder / "cycle.json",
        dict(
            quarter=quarter,
            degrees=[angle(i, quarter) for i in cycle(quarter)],
            modes=MODES,
            stills=KEYS,
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--quarter", type=int, default=120)
    cli.add_argument("--workers", type=int, default=1)
    build(**vars(cli.parse_args()))
