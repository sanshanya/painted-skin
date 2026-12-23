"""Replay the shot backwards in a new worker and compare pre-encode digests."""

import argparse
import json
import subprocess
from pathlib import Path

from gpu.frames import painter
from painted_skin import project

from .evidence import digest
from .render import ordered_frames
from .swim import Pond, read_scene


def timing(path, n):
    packets = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "packet=pts,dts,duration",
                "-of",
                "json",
                str(path),
            ]
        )
    )["packets"]
    pts = sorted(int(item["pts"]) for item in packets)
    dts = [int(item["dts"]) for item in packets]
    durations = {int(p["duration"]) for p in packets}
    if len(packets) != n or not pts or pts[0] != 0 or len(durations) != 1 or min(durations) <= 0:
        raise ValueError(f"unexpected packets in {path.name}")
    for seq in (pts, dts):
        if {b - a for a, b in zip(seq, seq[1:])} != durations:
            raise ValueError(f"timestamp discontinuity in {path.name}")
    return dict(frames=len(pts), ticks=durations.pop(), uniform=True)


def verify(folder, workers=2, options=None):
    def load(name):
        return json.loads((folder / name).read_text(encoding="utf8"))

    scene = Pond(options=options)
    release = load("render.json")
    events = list(
        map(json.loads, (folder / "frames.jsonl").read_text(encoding="utf8").splitlines())
    )
    count = release["frames"]
    if (
        not release["full_loop"]
        or scene.config != read_scene(folder / "settings.json")
        or len(events) != count
        or release["original_sha256"] != digest(scene.source.read_bytes())
    ):
        raise ValueError("need the same complete shot and source")
    movies = {key: timing(folder / key, count) for key in release["videos"]}
    if (folder / "test/paired.mp4").exists():
        movies["paired.mp4"] = timing(
            folder / "test/paired.mp4", len(load("test/direction.json")["frames"])
        )
    minimum = 1e6
    seen = 0
    with painter() as draw:
        for _, meta, data, report, _ in ordered_frames(
            scene, options, workers, reversed(range(count))
        ):
            i = report["frame"]
            if i != count - 1 - seen:
                raise RuntimeError("incorrect reverse order")
            for key in ("drawing_sha256", "dabs_sha256", "dabs", "strokes", "controls"):
                if events[i][key] != report[key]:
                    raise RuntimeError(f"frame {i}: {key} differs")
            minimum = min(minimum, report["minimum_sample_ms"])
            pic, _ = draw(meta, data, scale=release["scale"])
            if digest(pic) != events[i]["rgba_sha256"]:
                raise RuntimeError(f"frame {i}: GPU differs from original device")
            seen += 1
            if seen % 120 == 0:
                print(f"{seen}/{count} match", flush=True)
    if minimum <= 0 or seen != count:
        raise ValueError("incomplete or invalid replay")
    results = dict(
        frames=seen,
        order="reverse",
        matching=["events", "dabs", "RGBA"],
        min_sample_time_step_ms=minimum,
        movies=movies,
    )
    project.write_json(folder / "reverse.json", results)
    print(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--changes", type=Path)
    args = parser.parse_args()
    changes = json.loads(args.changes.read_text(encoding="utf8")) if args.changes else None
    verify(args.movie, args.workers, changes)
