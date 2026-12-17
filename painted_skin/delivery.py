"""Render a portrait once, then encode both 16:9 deliverables from the same frames."""

import json
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from . import film, portrait_film

RATE = 48000


def soundtrack(music, mapping, duration, output):
    """Pitch-preserving tempo changes with overlapping joins, in stereo sample time."""
    raw = ["-f", "f32le", "-ar", str(RATE), "-ac", "2"]

    def decode(args, data=None):
        buf = subprocess.check_output(["ffmpeg", "-v", "error", *args, *raw, "-"], input=data)
        return np.frombuffer(buf, dtype="<f4").reshape(-1, 2)

    source = decode(["-i", str(music.resolve()), "-vn"])
    points = mapping.get("points", [[0, 0], [len(source) / RATE, duration]])
    if (
        len(points) < 2
        or points[0] != [0, 0]
        or abs(points[-1][1] - duration) > 0.0001
        or points[-1][0] > len(source) / RATE + 0.01
    ):
        raise ValueError("tempo points must start at zero and cover the video within the source")
    out = np.zeros((round(duration * RATE), 2), dtype="<f4")
    for i, ((a, s), (b, t)) in enumerate(zip(points, points[1:])):
        if (
            not all(map(math.isfinite, (a, s, b, t)))
            or t - s < 0.2
            or not 0.5 <= (b - a) / (t - s) <= 2
        ):
            raise ValueError("tempo intervals require at least 0.2s and 0.5–2x speed")
        speed = (b - a) / (t - s)
        pre = 0.08 if i else 0
        post = 0.08 if i < len(points) - 2 else 0
        start, end = round((s - pre) * RATE), round((t + post) * RATE)
        clip = source[
            max(0, round((a - speed * pre) * RATE)) : round((b + speed * (post + 0.07)) * RATE)
        ]
        if abs(speed - 1) > 0.0001:
            clip = decode([*raw, "-i", "-", "-af", f"atempo={speed:.10f}"], clip.tobytes())
        part = clip[: end - start].copy()
        if len(part) < end - start:
            part = np.pad(part, ((0, end - start - len(part)), (0, 0)))
        ramp = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, round(0.16 * RATE))))[:, None]
        if pre:
            part[: len(ramp)] *= ramp
        if post:
            part[-len(ramp) :] *= 1 - ramp
        out[start:end] += part
    fade = min(0.6, duration)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            *raw,
            "-i",
            "-",
            "-af",
            f"afade=t=out:st={duration - fade}:d={fade}",
            "-c:a",
            "aac",
            "-b:a",
            "320k",
            str(output),
        ],
        input=out.tobytes(),
        check=True,
    )


def encode(tmp, title, rows, audio):
    filters = (
        "[0:v]settb=1/30,setpts=N,format=yuv444p[a];"
        "[1:v]settb=1/30,setpts=N,scale=3840:304:out_color_matrix=bt709:out_range=tv,format=yuv444p[b];"
        "[a][b]vstack=inputs=2:shortest=1,setsar=1,split=2[u][d];"
        "[u]scale=3840:2160:flags=lanczos+accurate_rnd,format=yuv420p[master];"
        "[d]scale=1920:1080:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p[web]"
    )
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(tmp / "canvas.mp4"),
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "3840x304",
        "-r",
        "30",
        "-i",
        "pipe:0",
    ]
    if audio:
        cmd += ["-i", str(tmp / "music.m4a")]
    cmd += ["-filter_complex", filters]
    for stream, name, preset, level in [
        ("master", "4K", "veryfast", "5.1"),
        ("web", "1080p", "medium", "4.2"),
    ]:
        cmd += ["-map", f"[{stream}]"]
        if audio:
            cmd += ["-map", "2:a", "-c:a", "copy"]
        cmd += [
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            "13",
            "-profile:v",
            "high",
            "-level:v",
            level,
            "-g",
            "60",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_range",
            "tv",
            "-movflags",
            "+faststart",
            "-metadata",
            "title=画皮 · " + title,
            str(tmp / (name + ".mp4")),
        ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
        for frame in film.footer_frames(rows, tmp, title, scale=2):
            ff.stdin.write(frame)
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("4K / 1080p encoding failed")


def export(folder, output, script=None, music=None, tempo=None):
    if output.exists():
        raise FileExistsError(output)
    if tempo and not music:
        raise ValueError("--tempo requires --music")
    script = script or folder / "film.json"
    doc = json.loads(script.read_text(encoding="utf8"))
    if not doc.get("shots"):
        raise ValueError("--uhd requires a portrait script with shots and closing")
    film.browser()
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as temp:
        tmp = Path(temp)
        tail = doc["closing"][-1]
        count = sum(round(c[1] * film.FPS) for c in doc["cues"]) + tail
        mapping = json.loads(tempo.read_text(encoding="utf8")) if tempo else {}
        if music:
            soundtrack(music, mapping, count / film.FPS, tmp / "music.m4a")
        title, rows = portrait_film.render(folder, tmp, script, uhd=True)
        rows[-1]["pressure"] = rows[-1]["pressure"][:-tail]
        credit = mapping.get("credit", music.stem if music else "")
        rows.append(
            dict(
                rows[-1],
                stage=f"完成 · {len(rows):,} 笔",
                why=title + ("　／　配乐  " + credit if credit else ""),
                pressure=[0] * tail,
                start=count - tail,
            )
        )
        encode(tmp, title, rows, bool(music))
        output.mkdir()
        for name in ("4K.mp4", "1080p.mp4"):
            (tmp / name).replace(output / name)
    print(output)
