"""Repeat a single directing intervention, keeping frames in exact lockstep."""

import argparse
import json
import subprocess
from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from gpu.frames import capture_frame, painter
from painted_skin import project

from .evidence import bounds, digest, score_hash
from .render import probe, profile, reference
from .study import DRAFT, SOFT
from .swim import PIN, Pond

CHANGE = Path(__file__).with_name("direction.json")
BEGIN = 150
END = 600


def setup(options):
    global original, altered
    original = Pond()
    altered = Pond(options=options)


def delta(scene, base, edited):
    a, pa, za = base
    b, pb, zb = edited
    if [e["id"] for e in a] != [e["id"] for e in b]:
        raise ValueError("inconsistent stroke IDs")
    count = Counter(e["layer"] for e, f in zip(a, b) if e != f)
    details = dict(changed=sum(count.values()), layers=dict(count))
    for name, fish in scene.bodies.items():
        raw, projected, _, _ = za[name]
        raw2, projected2, _, _ = zb[name]
        original_pin = pa[name][0].frame(PIN)[0]
        pin = pb[name][0].frame(PIN)[0]
        details[name] = dict(
            pull=[
                round(float(v), 4) for v in [(pin - original_pin).real, (pin - original_pin).imag]
            ],
            axis_px=round(float(abs(pa[name][0].center - pb[name][0].center).max()), 4),
            host_px=round(float(abs(raw - raw2).max()), 4),
            tail_px=round(float(abs((raw - raw2)[fish.lobes]).max()), 4),
            screen_px=round(float(abs(projected - projected2).max()), 4),
        )
    return details


def pair(i):
    a = original.frame(i / original.count)
    b = altered.frame(i / altered.count)
    row = delta(original, a, b)
    row.update(frame=i, base_sha256=score_hash(a[0]), edit_sha256=score_hash(b[0]))
    captures = []
    for scene, events in [(original, a[0]), (altered, b[0])]:
        score, _, _ = project.compile_score(events, scene.size)
        meta, raw = capture_frame(scene.size, score)
        captures.append((meta, raw))
    row["edit_bounds"] = bounds(altered, *captures[1])
    return row, captures


def work(options, workers):
    if workers == 1:
        setup(options)
        for index in range(BEGIN, END):
            yield pair(index)
        return
    with ProcessPoolExecutor(max_workers=workers, initializer=setup, initargs=(options,)) as pool:
        queue = deque()
        for index in range(BEGIN, END):
            queue.append(pool.submit(pair, index))
            if len(queue) >= workers + 1:
                yield queue.popleft().result()
        while queue:
            yield queue.popleft().result()


def draw_pair(directory, jobs, hashes):
    command = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        "2560x720",
        "-framerate",
        "60",
        "-i",
        "pipe:0",
        "-filter_threads",
        "1",
        *profile(2560, 720, 13, 2),
        "-x264-params",
        "rc-lookahead=6:ref=2",
        str(directory / "paired.mp4"),
    ]
    log = []
    with painter() as draw, subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
        try:
            for row, captures in jobs:
                i = row["frame"]
                if hashes[i] != row["base_sha256"]:
                    raise ValueError(f"frame {i} does not match master score")
                old, new = (draw(meta, raw)[0] for meta, raw in captures)
                d = abs(new[:, :, :3].astype(np.int16) - old[:, :, :3]).max(axis=2)
                row.update(
                    peak=int(d.max()),
                    pixels=int(np.count_nonzero(d)),
                    above_8=int(np.count_nonzero(d > 8)),
                )
                if row["changed"] == 0 and row["peak"] != 0:
                    raise RuntimeError("replay changed a matching frame")
                log.append(row)
                proc.stdin.write(np.concatenate((old, new), axis=1).data)
                if i in (260, 350, 470, 595):
                    Image.fromarray(new).save(directory / f"edit-{i}.png")
                    Image.fromarray(old).save(directory / f"base-{i}.png")
                if (i + 1 - BEGIN) % 50 == 0:
                    print(f"{i + 1 - BEGIN}/{END - BEGIN}", flush=True)
                del captures, old, new, d
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            raise
        else:
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("compare encode failed")
    return log


def stills(out):
    # Pairs differ in only the named control family. No image filters.
    experiments = {
        "tail": (290, DRAFT, SOFT),
        "light": (412, dict(light=dict(power=0)), {}),
        "wake": (0, dict(water=dict(wake=0)), {}),
        "bend": (720, dict(water=dict(refraction=0)), {}),
    }
    result = {}
    for key, (index, opt_a, opt_b) in experiments.items():
        images = []
        scores = []
        for tag, options in [("a", opt_a), ("b", opt_b)]:
            scene = Pond(options=options)
            events, _, _ = scene.frame(index / scene.count)
            score, _, _ = project.compile_score(events, scene.size)
            cpu = reference(scene, score)
            Image.fromarray(cpu).save(out / f"{key}-{tag}.png")
            images.append(cpu)
            scores.append(score_hash(events))
        d = abs(images[0][:, :, :3].astype(np.int16) - images[1][:, :, :3]).max(axis=2)
        result[key] = dict(
            frame=index,
            options=[opt_a, opt_b],
            hashes=scores,
            pixels=int(np.count_nonzero(d)),
            above_8=int(np.count_nonzero(d > 8)),
            peak=int(d.max()),
        )
    project.write_json(out / "stills.json", result)


def compare(folder, workers):
    info = json.loads((folder / "render.json").read_text(encoding="utf8"))
    config = json.loads((folder / "settings.json").read_text(encoding="utf8"))
    scene = Pond()
    if (
        config != scene.config
        or not info["full_loop"]
        or info["frames"] != 960
        or info["original_sha256"] != digest(scene.source.read_bytes())
    ):
        raise ValueError("this intervention is for the complete default shot")
    out = folder / "test"
    out.mkdir(exist_ok=False)
    hashes = {
        v["frame"]: v["drawing_sha256"]
        for v in map(json.loads, (folder / "frames.jsonl").read_text(encoding="utf8").splitlines())
    }
    options = json.loads(CHANGE.read_text(encoding="utf8"))
    log = draw_pair(out, work(options, workers), hashes)
    video = probe(out / "paired.mp4", len(log), 60, [2560, 720])
    if len(log) != END - BEGIN or log[0]["changed"] or log[-1]["changed"]:
        raise ValueError("the experiment must begin and end outside the edit")
    if max(r["pearl"]["axis_px"] for r in log) > 0:
        raise ValueError("an unrelated spine moved")
    changed = [v["frame"] for v in log if v["changed"]]
    visible = [v["frame"] for v in log if v["above_8"]]
    report = dict(
        options=options,
        start=BEGIN,
        stop_exclusive=END,
        changed=[min(changed), max(changed)],
        visible_over_8=[min(visible), max(visible)],
        video=video,
        frames=log,
    )
    project.write_json(out / "direction.json", report)
    stills(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    compare(args.movie, args.workers)
