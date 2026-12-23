"""Private IPC from the audited event player to the experimental GPU preview."""

import ctypes as ct
import sys
from pathlib import Path

import numpy as np

from painted_skin import project
from src.adapter import PaintAdapter
from src.engine import Canvas
from src.mixing import MIX_TOOLS

ROOT = Path(__file__).resolve().parent


class Recorder(PaintAdapter):
    def __init__(self):
        super().__init__()
        tap = ct.CDLL(str(ROOT / "target/tap.so"))
        tap.tap_new.argtypes = []
        tap.tap_new.restype = ct.c_void_p
        tap.tap_free.argtypes = [ct.c_void_p]
        tap.tap_free.restype = None
        tap.tap_take.argtypes = [ct.c_void_p, ct.POINTER(ct.c_size_t)]
        tap.tap_take.restype = ct.c_void_p
        tap.tap_submit.argtypes = [ct.c_void_p] * 3 + [
            np.ctypeslib.ndpointer(dtype=np.float64, ndim=2, flags="C_CONTIGUOUS"),
            ct.c_size_t,
        ]
        tap.tap_submit.restype = None
        self.tap = tap

    def surface_new(self, width, height):
        ptr = self.tap.tap_new()
        if not ptr:
            raise MemoryError("cannot allocate brush recorder")
        return ptr

    def surface_free(self, handle):
        self.tap.tap_free(handle)

    def begin_atomic(self, handle):
        pass

    def end_atomic(self, handle):
        pass

    def take(self, handle, stream):
        n = ct.c_size_t()
        data = self.tap.tap_take(handle, ct.byref(n))
        if not data:
            raise ValueError("unsupported dab, color pickup or recorder allocation failure")
        stream.write(ct.string_at(data, n.value * 48))
        return n.value


class RecordingCanvas(Canvas):
    """Submit validated strokes in batches, with the stock stroke lifecycle."""

    def draw_stroke(self, event):
        if "edge_profile" in event:
            return super().draw_stroke(event)
        samples = np.ascontiguousarray(event["samples"], dtype=np.float64)
        if samples.ndim != 2 or samples.shape[1] != 4:
            raise ValueError("expected four coordinates per sample")
        brush = self.stroke_begin(event)
        try:
            surface = self._get_layer(event["layer"]).surface
            self.adapter.tap.tap_submit(
                surface, brush, self.adapter.lib.adapter_brush_stroke_to, samples, len(samples)
            )
        finally:
            self.stroke_end(event)


def capture(source, stream, until=None):
    size, events = project.load(source)
    if until is not None and not any(e["id"] == until for e in events):
        raise ValueError(f"unknown event {until}")
    score, _, _ = project.compile_score(events, size)
    return record(size, score, stream, until)


def record(size, score, stream, until=None):
    """Use the already compiled score also sent to the CPU proof renderer."""
    if sys.byteorder != "little":
        raise RuntimeError("GPU preview requires little-endian floats")
    recorder = Recorder()
    strokes = []
    with RecordingCanvas(*size, adapter=recorder) as canvas:
        for e in score:
            if e.get("preset") in MIX_TOOLS:
                raise ValueError(f"{e['id']}: {e['preset']} needs pixel feedback, use CPU replay")
            canvas.apply_event(e)
            if e["op"] == "stroke":
                count = recorder.take(canvas._get_layer(e["layer"]).surface, stream)
                strokes.append([e["id"], e["layer"], count])
            if e["id"] == until:
                break
        layers = [[x.id, x.visible, x.opacity, x.clip_to_below] for x in canvas.layers]
    return dict(size=size, layers=layers, strokes=strokes)
