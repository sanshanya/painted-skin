"""ctypes binding for the compiled libmypaint adapter.

The adapter exposes only: create/clear/free a transparent surface, export
premultiplied RGBA16 as straight RGBA8, create/free a brush, load a
MyPaint-compatible JSON preset, submit samples, and mix existing layer paint.  No API accepts a file
path to an image or reads reference pixels.
"""

from __future__ import annotations

import ctypes
import json
import sys
from pathlib import Path
from typing import Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIB = (
    ROOT
    / "src"
    / "native"
    / "build"
    / ("libpaint_adapter.dylib" if sys.platform == "darwin" else "libpaint_adapter.so")
)


class AdapterError(RuntimeError):
    pass


class PaintAdapter:
    def __init__(self, lib_path: Optional[Path] = None):
        path = Path(lib_path) if lib_path else DEFAULT_LIB
        if not path.exists():
            raise AdapterError(
                f"Native adapter not found at {path}. Run scripts/build_adapter.sh first."
            )
        self.lib_path = path
        lib = ctypes.CDLL(str(path))
        self.lib = lib

        lib.adapter_surface_new.argtypes = [ctypes.c_int, ctypes.c_int]
        lib.adapter_surface_new.restype = ctypes.c_void_p
        lib.adapter_surface_free.argtypes = [ctypes.c_void_p]
        lib.adapter_surface_free.restype = None
        lib.adapter_surface_clear.argtypes = [ctypes.c_void_p]
        lib.adapter_surface_clear.restype = None
        lib.adapter_surface_width.argtypes = [ctypes.c_void_p]
        lib.adapter_surface_width.restype = ctypes.c_int
        lib.adapter_surface_height.argtypes = [ctypes.c_void_p]
        lib.adapter_surface_height.restype = ctypes.c_int
        lib.adapter_surface_export_rgba8.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.adapter_surface_export_rgba8.restype = None
        lib.adapter_surface_sample_raw.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_uint16),
        ]
        lib.adapter_surface_sample_raw.restype = None

        lib.adapter_brush_new.argtypes = []
        lib.adapter_brush_new.restype = ctypes.c_void_p
        lib.adapter_brush_free.argtypes = [ctypes.c_void_p]
        lib.adapter_brush_free.restype = None
        lib.adapter_brush_load_json.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.adapter_brush_load_json.restype = ctypes.c_int
        lib.adapter_brush_begin_stroke.argtypes = [ctypes.c_void_p]
        lib.adapter_brush_begin_stroke.restype = None
        lib.adapter_brush_stroke_to.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_double,
        ]
        lib.adapter_brush_stroke_to.restype = ctypes.c_int
        if hasattr(lib, "adapter_brush_edge"):
            lib.adapter_brush_edge.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_float]
            lib.adapter_brush_edge.restype = None
        lib.adapter_brush_stroke_time.argtypes = [ctypes.c_void_p]
        lib.adapter_brush_stroke_time.restype = ctypes.c_double
        lib.adapter_surface_begin_atomic.argtypes = [ctypes.c_void_p]
        lib.adapter_surface_begin_atomic.restype = None
        lib.adapter_surface_end_atomic.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        lib.adapter_surface_end_atomic.restype = None

        lib.adapter_mix_dab.argtypes = [ctypes.c_void_p] + [ctypes.c_double] * 8 + [ctypes.c_int]
        lib.adapter_mix_dab.restype = ctypes.c_int

    def mix_dab(self, surface, x, y, radius, opacity, hardness, sigma, dx, dy, lock):
        if not self.lib.adapter_mix_dab(
            surface, x, y, radius, opacity, hardness, sigma, dx, dy, int(lock)
        ):
            raise AdapterError("invalid mixing dab or allocation failure")

    # -- surfaces ---------------------------------------------------------
    def surface_new(self, width: int, height: int) -> int:
        if width <= 0 or height <= 0:
            raise AdapterError("surface dimensions must be positive")
        handle = self.lib.adapter_surface_new(int(width), int(height))
        if not handle:
            raise AdapterError("libmypaint failed to create surface")
        return int(handle)

    def surface_free(self, handle: int) -> None:
        if handle:
            self.lib.adapter_surface_free(ctypes.c_void_p(handle))

    def surface_clear(self, handle: int) -> None:
        self.lib.adapter_surface_clear(ctypes.c_void_p(handle))

    def surface_export(self, handle: int, width: int, height: int) -> np.ndarray:
        out = np.zeros((height, width, 4), dtype=np.uint8)
        self.lib.adapter_surface_export_rgba8(ctypes.c_void_p(handle), out.ctypes.data)
        return out

    def surface_sample_raw(self, handle: int, x: int, y: int) -> tuple:
        out = (ctypes.c_uint16 * 4)()
        self.lib.adapter_surface_sample_raw(ctypes.c_void_p(handle), int(x), int(y), out)
        return tuple(int(v) for v in out)

    # -- brushes ----------------------------------------------------------
    def brush_new(self) -> int:
        h = self.lib.adapter_brush_new()
        if not h:
            raise AdapterError("libmypaint failed to create brush")
        return int(h)

    def brush_free(self, handle: int) -> None:
        if handle:
            self.lib.adapter_brush_free(ctypes.c_void_p(handle))

    def brush_load(self, brush_handle: int, brush_doc: dict) -> None:
        payload = json.dumps(brush_doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ok = self.lib.adapter_brush_load_json(ctypes.c_void_p(brush_handle), payload)
        if not ok:
            raise AdapterError("libmypaint rejected brush preset JSON")

    def begin_stroke(self, brush_handle: int) -> None:
        self.lib.adapter_brush_begin_stroke(ctypes.c_void_p(brush_handle))

    def brush_edge(self, brush_handle, hardness, opacity):
        if not hasattr(self.lib, "adapter_brush_edge"):
            raise AdapterError("Variable edges require rebuilding with scripts/build_adapter.sh")
        self.lib.adapter_brush_edge(brush_handle, hardness, opacity)

    def stroke_sample(
        self,
        brush_handle: int,
        surface_handle: int,
        x: float,
        y: float,
        pressure: float,
        xtilt: float = 0.0,
        ytilt: float = 0.0,
        dtime: float = 0.016,
    ) -> int:
        return int(
            self.lib.adapter_brush_stroke_to(
                ctypes.c_void_p(brush_handle),
                ctypes.c_void_p(surface_handle),
                float(x),
                float(y),
                float(pressure),
                float(xtilt),
                float(ytilt),
                float(dtime),
            )
        )

    def stroke_time(self, brush_handle: int) -> float:
        return float(self.lib.adapter_brush_stroke_time(ctypes.c_void_p(brush_handle)))

    def begin_atomic(self, surface_handle: int) -> None:
        self.lib.adapter_surface_begin_atomic(ctypes.c_void_p(surface_handle))

    def end_atomic(self, surface_handle: int) -> None:
        self.lib.adapter_surface_end_atomic(ctypes.c_void_p(surface_handle), None, None, None, None)
