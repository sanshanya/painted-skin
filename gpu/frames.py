"""Batched native brush replay. Private pipe shared by renderers, no input images."""

from __future__ import annotations

import io
import json
import struct
import subprocess
from contextlib import contextmanager

import numpy as np

from gpu.capture import ROOT, record

WORKER = ROOT / "target/release/painted-skin-gpu"
LENGTHS = struct.Struct("<II")


def capture_frame(size, score):
    """Record a score that has been audited by project.compile_score."""
    buf = io.BytesIO()
    meta = record(size, score, buf)
    return meta, buf.getvalue()


def magnify(meta, data, scale):
    """Increase the spatial resolution of each footprint, before rasterization."""
    if not isinstance(scale, (int, float)) or not 0.125 <= scale <= 8:
        raise ValueError("invalid footprint scale")
    if len(data) % 48 or len(data) > 128 * 1024 * 1024:
        raise ValueError("invalid footprint data")
    size = [int(x * scale) for x in meta["size"]]
    if (
        len(size) != 2
        or min(size) < 1
        or max(size) > 65535
        or size[0] * size[1] > 100_000_000
        or any(x * scale != y for x, y in zip(meta["size"], size))
    ):
        raise ValueError("expected an exact, supported scaled canvas size")
    if scale == 1:
        return meta, data
    dabs = np.frombuffer(data, dtype="<f4").reshape(-1, 12).copy()
    dabs[:, :3] *= scale
    return dict(meta, size=size), memoryview(dabs).cast("B")


def _read(pipe, length):
    data = pipe.read(length)
    if len(data) != length:
        raise RuntimeError("GPU worker stopped during a frame")
    return data


@contextmanager
def painter(worker=WORKER):
    """Yield draw(metadata, footprints, scale) -> (RGBA uint8 array, metrics)."""
    if not worker.is_file():
        raise FileNotFoundError("build the worker with bash gpu/build.sh --release")
    with subprocess.Popen(
        [str(worker), "--stream"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as process:

        def draw(meta, data, scale=1):
            desc, raw = magnify(meta, data, scale)
            w, h = desc["size"]
            header = json.dumps(desc, separators=(",", ":"), allow_nan=False).encode()
            if len(header) > 8 * 1024 * 1024:
                raise ValueError("frame header too large")
            process.stdin.write(LENGTHS.pack(len(header), len(raw)))
            process.stdin.write(header)
            process.stdin.write(raw)
            process.stdin.flush()
            n, size = LENGTHS.unpack(_read(process.stdout, 8))
            if n > 65536 or size != w * h * 4:
                raise RuntimeError("invalid GPU frame size")
            info = json.loads(_read(process.stdout, n))
            if info["size"] != [w, h] or info["dabs"] * 48 != len(raw):
                raise RuntimeError("GPU result did not match the frame request")
            return np.frombuffer(_read(process.stdout, size), np.uint8).reshape(h, w, 4), info

        try:
            yield draw
        except BaseException:
            if process.poll() is None:
                process.kill()
            raise
        else:
            process.stdin.close()
            if process.wait():
                raise RuntimeError("GPU session failed")
