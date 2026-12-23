"""Encode two synchronous displays of the same native brush frames. No optical interpolation."""

import argparse
from pathlib import Path
from subprocess import PIPE, Popen

import numpy as np
from PIL import Image

from . import frames


def pair(a, b, labels, degrees):
    # The 958 by 960 region in each pane is shown 1:1.
    image = np.empty((1080, 1920, 4), dtype=np.uint8)
    image[:72] = labels[:72]
    image[72:1032, :958] = a[128:1088, 240:1198]
    image[72:1032, 958:962] = [14, 20, 32, 255]
    image[72:1032, 962:] = b[128:1088, 240:1198]
    image[1032:] = labels[72:]
    x = round(960 + 640 * degrees / 12)
    image[1055:1058, min(960, x) : max(960, x) + 1] = [255, 223, 99, 255]
    for y in range(-10, 11):
        radius = 10 - abs(y)
        image[1056 + y, x - radius : x + radius + 1] = [255, 223, 99, 255]
    return image


def portrait(image):
    # Right-edge padding only. The native painting has an odd width.
    return np.pad(image, ((0, 0), (0, 1), (0, 0)), mode="edge")


def encode(pictures, size, fps, target):
    w, h = size
    dest = target.with_suffix(".part.mp4")
    command = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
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
        "-an",
        "-filter_threads",
        "1",
        "-vf",
        "scale=in_range=pc:out_range=tv:out_color_matrix=bt709:flags=lanczos+accurate_rnd,"
        "format=yuv420p,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-threads",
        "2",
        # A fixed low quantizer reduces false differences between the two
        # matched panes. The lossless viewer remains authoritative for color.
        "-qp",
        "8",
        "-g",
        str(max(8, fps // 2)),
        "-x264-params",
        "rc-lookahead=12:ref=3",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-color_range",
        "tv",
        "-movflags",
        "+faststart+write_colr",
        str(dest),
    ]
    with Popen(command, stdin=PIPE) as process:
        for i, frame in enumerate(pictures):
            if frame.shape != (h, w, 4) or frame.dtype != np.uint8:
                raise ValueError("invalid RGBA frame")
            process.stdin.write(memoryview(np.ascontiguousarray(frame)))
            if (i + 1) % fps == 0:
                print(target.name, i + 1, flush=True)
        process.stdin.close()
        if process.wait():
            raise RuntimeError("ffmpeg failed")
    dest.replace(target)


def build(stored, folder, fps, view):
    folder.mkdir(exist_ok=True, parents=True)
    n = 2 * fps
    rest = frames.read_frame(stored, "volume", 0)
    if view in ("pair", "both"):
        with Image.open(folder / "titles.png") as f:
            labels = np.array(f.convert("RGBA"))
        if labels.shape != (120, 1920, 4):
            raise ValueError("expected 1920×120 title and indicator strip")

        def displays():
            for i in frames.cycle(n):
                a = frames.angle(i, n)
                flat, volume = (frames.read_frame(stored, m, a, rest) for m in frames.MODES)
                yield pair(flat, volume, labels, a)

        encode(displays(), (1920, 1080), fps, folder / "turn.mp4")
    if view in ("solo", "both"):

        def originals():
            for i in frames.cycle(n):
                a = frames.angle(i, n)
                yield portrait(frames.read_frame(stored, "volume", a, rest))

        encode(originals(), (rest.shape[1] + 1, rest.shape[0]), fps, folder / "portrait.mp4")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stored", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--fps", type=int, default=60)
    cli.add_argument("--view", choices=["pair", "solo", "both"], default="both")
    build(**vars(cli.parse_args()))
