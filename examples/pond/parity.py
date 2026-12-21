"""Optional exhaustive native-vs-Metal comparison at the authored resolution."""

import argparse
import json
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from gpu.frames import capture_frame, painter
from painted_skin import project

from .evidence import digest, score_hash
from .render import reference
from .swim import Pond


def init():
    global scene
    scene = Pond()


def native(i):
    events, _, _ = scene.frame(i / scene.count)
    score, _, _ = project.compile_score(events, scene.size)
    meta, data = capture_frame(scene.size, score)
    cpu = reference(scene, score)
    return i, score_hash(events), meta, data, cpu


def poses(count, workers):
    with ProcessPoolExecutor(max_workers=workers, initializer=init) as pool:
        batch = deque()
        for i in range(count):
            batch.append(pool.submit(native, i))
            if len(batch) >= workers + 1:
                yield batch.popleft().result()
        while batch:
            yield batch.popleft().result()


def parity(folder, workers):
    scene = Pond()
    rows = list(map(json.loads, (folder / "frames.jsonl").read_text(encoding="utf8").splitlines()))
    if len(rows) != scene.count or not 1 <= workers <= 16:
        raise ValueError("expected the default full-length shot and 1 to 16 workers")
    results = []
    start = time.perf_counter()
    histogram = np.zeros(256, np.int64)
    with painter() as draw:
        for i, code, meta, data, cpu in poses(scene.count, workers):
            row = rows[i]
            if row["drawing_sha256"] != code or row["dabs_sha256"] != digest(data):
                raise ValueError(f"frame {i}: not the same drawing")
            gpu, info = draw(meta, data)
            err = abs(cpu.astype(np.int16) - gpu)
            hist = np.bincount(err.ravel(), minlength=256)
            histogram += hist
            results.append(
                dict(
                    frame=i,
                    cpu_sha256=digest(cpu),
                    gpu_sha256=digest(gpu),
                    max=int(err.max()),
                    above_one=int(hist[2:].sum()),
                    unequal=int(hist[1:].sum()),
                )
            )
            if len(results) % 60 == 0:
                print(
                    f"{len(results)}/{scene.count}  {time.perf_counter() - start:.1f}s", flush=True
                )
    if len(results) != len(rows):
        raise RuntimeError("missing reference frame")
    report = dict(
        size=scene.size,
        adapter=info["adapter"],
        compared_channels=int(histogram.sum()),
        max=int(np.flatnonzero(histogram)[-1]),
        above_one=int(histogram[2:].sum()),
        unequal=int(histogram[1:].sum()),
        histogram={str(i): int(v) for i, v in enumerate(histogram) if v},
        frames=results,
    )
    project.write_json(folder / "parity.json", report)
    print(report["histogram"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    parity(args.movie, args.workers)
