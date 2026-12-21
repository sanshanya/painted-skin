"""Render every pose from the brush score. Pipe bounded work to wgpu and FFmpeg."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from gpu.frames import capture_frame, painter
from painted_skin import project
from src.engine import Canvas

from .evidence import Continuity, bounds, digest, measures, outline, score_hash
from .swim import SCENE, Pond


def reference(scene, score):
    with Canvas(*scene.size) as canvas:
        canvas.apply_events(score)
        return canvas.composite().copy()


def single(scene, index, out):
    """A standalone, CPU-only pose. No video toolchain required."""
    if not 0 <= index < scene.count:
        raise ValueError("frame outside cycle")
    events, poses, places = scene.frame(index / scene.count)
    score, _, stats = project.compile_score(events, scene.size)
    project.save(out, scene.size, events)
    pic = reference(scene, score)
    Image.fromarray(pic).save(out / "still.png")
    project.write_json(
        out / "pose.json",
        dict(
            frame=index,
            scene=scene.config,
            drawing_sha256=score_hash(events),
            pixels_sha256=digest(pic),
            stats=stats,
            rig=outline(scene, index, poses, places, events),
            metrics=measures(scene, poses, places),
        ),
    )


def start_pool(file, options):
    global local
    local = Pond(file, options)


def prepare(i):
    scene = local
    events, poses, places = scene.frame(i / scene.count)
    try:
        score, _, stats = project.compile_score(events, scene.size)
        meta, data = capture_frame(scene.size, score)
        metrics = measures(scene, poses, places)
        track = outline(scene, i, poses, places, events)
        info = dict(
            frame=i,
            drawing_sha256=score_hash(events),
            dabs_sha256=digest(data),
            strokes=stats["strokes"],
            controls=stats["controls"],
            dabs=len(data) // 48,
            geometry=metrics,
            bounds=bounds(scene, meta, data),
        )
        info["minimum_sample_ms"] = min(
            b[3] - a[3]
            for e in score
            if e["op"] == "stroke"
            for a, b in zip(e["samples"], e["samples"][1:])
        )
        if info["minimum_sample_ms"] <= 0:
            raise ValueError("non-increasing brush time")
    except Exception as e:
        raise RuntimeError(f"frame {i}: {e}") from e
    return events, meta, data, info, track


def ordered_frames(scene, options, workers, frames):
    # map eagerly retains the whole movie on older Python versions.
    if workers == 1:
        start_pool(scene.file, options)
        for i in frames:
            yield prepare(i)
        return
    pending = deque()
    inputs = iter(frames)
    with ProcessPoolExecutor(
        max_workers=workers, initializer=start_pool, initargs=(scene.file, options)
    ) as pool:
        try:
            for i in inputs:
                pending.append(pool.submit(prepare, i))
                if len(pending) >= workers + 3:
                    yield pending.popleft().result()
            while pending:
                yield pending.popleft().result()
        finally:
            for job in pending:
                job.cancel()


def profile(w, h, crf, threads):
    scale = (
        f"scale={w}:{h}:flags=lanczos+accurate_rnd:in_range=pc:out_range=tv:out_color_matrix=bt709"
    )
    return [
        "-an",
        "-vf",
        scale + ",format=yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-threads",
        str(threads),
        "-crf",
        str(crf),
        "-movflags",
        "+faststart",
    ]


@contextmanager
def encoder(folder, fps, scale):
    w, h = 1280 * scale, 720 * scale
    command = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        f"{w}x{h}",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
        "-filter_threads",
        "2",
    ]
    if scale == 3:
        command += profile(w, h, 13, 6) + [str(folder / "film-4k.mp4")]
        command += profile(1920, 1080, 14, 3) + [str(folder / "film-1080p.mp4")]
    else:
        command += profile(w, h, 15, 4) + [str(folder / "draft.mp4")]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as job:
        try:
            yield job.stdin
        except BaseException:
            if job.poll() is None:
                job.kill()
            raise
        else:
            job.stdin.close()
            if job.wait():
                raise RuntimeError("video encoder failed")


def proof(scene, draw, events, meta, data, out, i):
    score, _, _ = project.compile_score(events, scene.size)
    cpu = reference(scene, score)
    gpu, _ = draw(meta, data)
    diff = abs(cpu.astype(np.int16) - gpu)
    project.save(out, scene.size, events)
    Image.fromarray(cpu).save(out / "still.png")
    return dict(
        frame=i,
        rgba_sha256=digest(cpu),
        gpu_sha256=digest(gpu),
        max=int(diff.max()),
        mean=float(diff.mean()),
        unequal_channels=int(np.count_nonzero(diff)),
        above_one=int(np.count_nonzero(diff > 1)),
    )


def probe(path, n, fps, size):
    result = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-threads",
            "2",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames,width,height,avg_frame_rate,duration,pix_fmt,color_space,codec_name",
            "-of",
            "json",
            str(path),
        ]
    )
    data = json.loads(result)["streams"][0]
    if (
        int(data["nb_read_frames"]) != n
        or Fraction(data["avg_frame_rate"]) != fps
        or [data["width"], data["height"]] != size
        or abs(float(data["duration"]) - n / fps) > 0.001
    ):
        raise RuntimeError(f"video check failed for {path}")
    return dict(data, bytes=path.stat().st_size)


def summary(rows):
    out = {}
    for key in (
        "edge",
        "moon",
        "turn",
        "spacing",
        "inner_factor",
        "length_error",
        "max_refraction",
    ):
        values = [(v[key], r["frame"], name) for r in rows for name, v in r["geometry"].items()]
        val, i, name = (max if key in {"turn", "length_error", "max_refraction"} else min)(values)
        out[key] = dict(value=val, frame=i, fish=name)
    val, i, name = min((v, r["frame"], n) for r in rows for n, v in r["bounds"]["edge"].items())
    out["ink_edge"] = dict(value=val, frame=i, fish=name)
    val, i = min((r["bounds"]["separation"], r["frame"]) for r in rows)
    out["ink_separation"] = dict(value=val, frame=i)
    out["dabs"] = sum(r["dabs"] for r in rows)
    out["unique_scores"] = len({r["drawing_sha256"] for r in rows})
    out["unique_images"] = len({r["rgba_sha256"] for r in rows})
    out["work_ms_median"] = float(np.median([r["gpu_ms"] for r in rows]))
    out["ink_per_frame"] = [min(r["dabs"] for r in rows), max(r["dabs"] for r in rows)]
    return out


def film(scene, options, folder, workers, draft=False, limit=None):
    if scene.size != (1280, 720):
        raise ValueError("the film templates expect a 1280x720 stage")
    if limit and not draft:
        raise ValueError("use --draft to render only part of a loop")
    n = scene.count if limit is None else limit
    if not (2 <= n <= scene.count and 1 <= workers <= 16):
        raise ValueError("invalid frame or worker count")
    scale = 1 if draft else 3
    events0 = scene.frame(0)[0]
    if events0 != scene.frame(1)[0]:
        raise ValueError("loop closure failed")
    folder.mkdir(parents=True, exist_ok=False)
    project.write_json(folder / "settings.json", scene.config)
    rows = []
    track = []
    checks = []
    motion = Continuity()
    tests = {0, n // 4, n // 2, 3 * n // 4, n - 1}
    stills = {0, n // 4, n // 2, 3 * n // 4}
    last = None
    first = None
    start = time.perf_counter()
    with (
        painter() as draw,
        encoder(folder, scene.config["fps"], scale) as stream,
        (folder / "frames.jsonl").open("w", encoding="utf8") as log,
    ):
        for events, meta, raw, r, rig in ordered_frames(scene, options, workers, range(n)):
            i = r["frame"]
            if i != len(rows) or (i == 0 and events != events0):
                raise RuntimeError("out of order frame or different scene in worker")
            motion.add(events, i)
            if i in tests:
                checks.append(
                    proof(scene, draw, events, meta, raw, folder / "poses" / f"{i:04d}", i)
                )
            picture, info = draw(meta, raw, scale=scale)
            if picture[:, :, 3].min() != 255:
                raise RuntimeError(f"frame {i} contains transparent borders")
            r.update(rgba_sha256=digest(picture), gpu_ms=round(info["full_ms"], 4))
            if i in stills:
                dest = folder / "stills"
                dest.mkdir(exist_ok=True)
                Image.fromarray(picture).save(dest / f"{i:04d}.png", compress_level=3)
            sample = picture[:: 3 * scale, :: 3 * scale, :3].astype(np.int16)
            if last is None:
                first = sample
            else:
                r["step_mae"] = float(abs(last - sample).mean())
            last = sample
            stream.write(picture.data)
            rows.append(r)
            track.append(rig)
            print(json.dumps(r, separators=(",", ":"), allow_nan=False), file=log)
            if i == 0 or (i + 1) % 60 == 0 or i == n - 1:
                log.flush()
                print(
                    f"{i + 1}/{n}  elapsed {time.perf_counter() - start:.1f}s  {info['adapter']}",
                    flush=True,
                )
    if len(rows) != n:
        raise RuntimeError("missing frames")
    complete = n == scene.count
    if complete:
        motion.add(events0, 0)
    detail = summary(rows)
    steps = [r["step_mae"] for r in rows[1:]]
    detail["sample_steps"] = dict(
        median=float(np.median(steps)),
        maximum=max(steps),
        wrap=float(abs(last - first).mean()) if complete else None,
    )
    release = dict(
        frames=n,
        full_loop=complete,
        fps=scene.config["fps"],
        scale=scale,
        work_size=scene.size,
        seconds=n / scene.config["fps"],
        adapter=info["adapter"],
        original_sha256=digest(scene.source.read_bytes()),
        strokes=rows[0]["strokes"],
        controls=rows[0]["controls"],
        cpu=checks,
        summary=detail,
        elapsed_before_decode=round(time.perf_counter() - start, 3),
        continuity=motion.report,
    )
    project.write_json(folder / "render.json", release)
    (folder / "rig.json").write_text(
        json.dumps(track, separators=(",", ":"), allow_nan=False), encoding="utf8"
    )
    movies = (
        {"draft.mp4": [1280, 720]}
        if draft
        else {"film-4k.mp4": [3840, 2160], "film-1080p.mp4": [1920, 1080]}
    )
    release["videos"] = {
        name: probe(folder / name, n, release["fps"], dims) for name, dims in movies.items()
    }
    project.write_json(folder / "render.json", release)
    print(json.dumps(detail, indent=2))
    return release


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--scene", type=Path, default=SCENE)
    parser.add_argument("--changes", type=Path, help="JSON changes relative to the original scene")
    parser.add_argument("--pose", type=int, help="render one independent CPU project instead")
    parser.add_argument("--draft", action="store_true", help="single 720p output")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    opts = json.loads(args.changes.read_text(encoding="utf8")) if args.changes else {}
    scene = Pond(args.scene, opts)
    if args.pose is not None:
        single(scene, args.pose, args.out)
    else:
        film(scene, opts, args.out, args.workers, args.draft, args.limit)


if __name__ == "__main__":
    main()
