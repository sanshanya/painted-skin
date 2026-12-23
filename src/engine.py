"""Deterministic layered painting canvas backed by libmypaint.

Only blank surfaces + registered generic presets + event records are used.
The engine never reads the reference image.  Layer buffers are libmypaint
premultiplied RGBA16 surfaces; compositing is done in float32 sRGB.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from .adapter import PaintAdapter
from .mixing import MIX_TOOLS, MixingStroke
from .presets import PresetStore

ROOT = Path(__file__).resolve().parents[1]

BLEND_MODES = ("normal", "multiply", "screen", "overlay", "soft_light", "add")


def _hex_to_rgb01(color: str) -> np.ndarray:
    s = color.lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    return np.array([int(s[i : i + 2], 16) / 255.0 for i in (0, 2, 4)], dtype=np.float32)


def _blend_rgb(mode: str, cb: np.ndarray, cs: np.ndarray) -> np.ndarray:
    """Separable blend B(Cb, Cs), inputs straight 0..1 float arrays."""
    if mode == "multiply":
        return cb * cs
    if mode == "screen":
        return 1.0 - (1.0 - cb) * (1.0 - cs)
    if mode == "overlay":
        return np.where(cb <= 0.5, 2.0 * cb * cs, 1.0 - 2.0 * (1.0 - cb) * (1.0 - cs))
    if mode == "soft_light":
        # W3C soft-light
        d = np.where(cb <= 0.25, ((16.0 * cb - 12.0) * cb + 4.0) * cb, np.sqrt(np.maximum(cb, 0.0)))
        return np.where(
            cs <= 0.5, cb - (1.0 - 2.0 * cs) * cb * (1.0 - cb), cb + (2.0 * cs - 1.0) * (d - cb)
        )
    if mode == "add":
        return np.clip(cb + cs, 0.0, 1.0)
    return cs


@dataclass
class Layer:
    id: str
    name: str
    surface: int
    width: int
    height: int
    opacity: float = 1.0
    blend_mode: str = "normal"
    visible: bool = True
    clip_to_below: bool = False
    alpha_lock: bool = False
    role: str = "paint"  # paint | mask
    mask_layer: Optional[str] = None
    _export_cache: Optional[np.ndarray] = field(default=None, repr=False)

    def invalidate(self):
        self._export_cache = None


def edge_samples(event, opacity):
    """Evaluate sparse edge controls by travelled distance, independent of replay time."""
    t, h, a = np.asarray(event["edge_profile"], dtype=float).T
    xy = np.asarray(event["samples"], dtype=float)[:, :2]
    lengths = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    if lengths[-1] > 0:
        lengths /= lengths[-1]
    return zip(np.interp(lengths, t, h), np.interp(lengths, t, a) * opacity)


class Canvas:
    def __init__(
        self,
        width: int,
        height: int,
        origin: Tuple[float, float] = (0.0, 0.0),
        preset_dir: Optional[Path] = None,
        adapter: Optional[PaintAdapter] = None,
    ):
        self.width = int(width)
        self.height = int(height)
        self.origin_x, self.origin_y = float(origin[0]), float(origin[1])
        self.adapter = adapter or PaintAdapter()
        self.store = PresetStore(Path(preset_dir)) if preset_dir else PresetStore()
        self.layers: List[Layer] = []
        self._by_id: Dict[str, Layer] = {}
        self.aux_ops = 0
        self.stroke_ops = 0
        self._closed = False
        # open stroke state used by the streaming replay
        self._mixing: Dict[str, MixingStroke] = {}
        self._active_brush: Dict[str, int] = {}
        self._edges = {}

    # -- layer management -------------------------------------------------
    def _check_layer_id(self, layer_id: str):
        if layer_id in self._by_id:
            raise ValueError(f"layer already exists: {layer_id}")

    def create_layer(
        self,
        layer_id: str,
        name: Optional[str] = None,
        opacity: float = 1.0,
        blend_mode: str = "normal",
        visible: bool = True,
        clip_to_below: bool = False,
        alpha_lock: bool = False,
        role: str = "paint",
        mask_layer: Optional[str] = None,
        index: Optional[int] = None,
    ) -> Layer:
        self._check_layer_id(layer_id)
        if blend_mode not in BLEND_MODES:
            raise ValueError(f"unsupported blend mode: {blend_mode}")
        surf = self.adapter.surface_new(self.width, self.height)
        layer = Layer(
            id=layer_id,
            name=name or layer_id,
            surface=surf,
            width=self.width,
            height=self.height,
            opacity=float(opacity),
            blend_mode=blend_mode,
            visible=bool(visible),
            clip_to_below=bool(clip_to_below),
            alpha_lock=bool(alpha_lock),
            role=role,
            mask_layer=mask_layer,
        )
        if index is None:
            self.layers.append(layer)
        else:
            self.layers.insert(int(index), layer)
        self._by_id[layer_id] = layer
        self.aux_ops += 1
        return layer

    def update_layer(self, layer_id: str, **props) -> Layer:
        layer = self._get_layer(layer_id)
        changed = False
        for k, v in props.items():
            if k in (
                "name",
                "opacity",
                "blend_mode",
                "visible",
                "clip_to_below",
                "alpha_lock",
                "role",
                "mask_layer",
            ):
                if k == "blend_mode" and v not in BLEND_MODES:
                    raise ValueError(f"unsupported blend mode: {v}")
                setattr(layer, k, v)
                changed = True
            elif k == "index":
                self.layers.remove(layer)
                self.layers.insert(int(v), layer)
                changed = True
            else:
                raise ValueError(f"unknown layer property: {k}")
        if changed:
            layer.invalidate()
        self.aux_ops += 1
        return layer

    def delete_layer(self, layer_id: str) -> None:
        layer = self._get_layer(layer_id)
        self.layers.remove(layer)
        del self._by_id[layer_id]
        self.adapter.surface_free(layer.surface)
        layer.surface = 0
        self.aux_ops += 1

    def reorder_layers(self, order: Sequence[str]) -> None:
        if set(order) != set(self._by_id) or len(order) != len(self._by_id):
            raise ValueError("reorder must list every existing layer exactly once")
        self.layers = [self._by_id[lid] for lid in order]
        self.aux_ops += 1

    def _get_layer(self, layer_id: str) -> Layer:
        if layer_id not in self._by_id:
            raise KeyError(f"unknown layer: {layer_id!r}")
        return self._by_id[layer_id]

    # -- drawing ----------------------------------------------------------
    def stroke_begin(self, event: dict) -> int:
        layer = self._get_layer(event["layer"])
        if layer.role == "mask":
            pass  # masks are painted on their own layer surface
        preset = event.get("preset")
        if preset in MIX_TOOLS:
            if not event.get("samples"):
                raise ValueError("colourless brush needs frozen samples")
            self._mixing[event["id"]] = MixingStroke(event)
            return 0
        if preset not in self.store.names():
            raise ValueError(f"unknown preset: {preset!r}")
        samples = event.get("samples")
        if not samples or len(samples) < 1:
            raise ValueError(f"stroke {event.get('id')} has no frozen samples")
        lock = bool(layer.alpha_lock) and preset != "eraser"
        brush_doc = self.store.build_brush(preset, event, alpha_lock=lock)
        if "edge_profile" in event:
            self._edges[event["id"]] = edge_samples(event, brush_doc["settings"]["opaque"]["base_value"])
        brush = self.adapter.brush_new()
        try:
            self.adapter.brush_load(brush, brush_doc)
        except Exception:
            self.adapter.brush_free(brush)
            raise
        self.adapter.begin_atomic(layer.surface)
        self.adapter.begin_stroke(brush)
        self._active_brush[event["id"]] = brush
        return brush

    def stroke_sample(self, event: dict, sample: Sequence[float], prev_t: Optional[float]) -> None:
        layer = self._get_layer(event["layer"])
        x = float(sample[0]) - self.origin_x
        y = float(sample[1]) - self.origin_y
        pressure = float(sample[2])
        if event["id"] in self._mixing:
            self._mixing[event["id"]].sample(self.adapter, layer, x, y, pressure)
            return
        brush = self._active_brush[event["id"]]
        if event["id"] in self._edges:
            self.adapter.brush_edge(brush, *next(self._edges[event["id"]]))
        t = float(sample[3])
        dtime = 0.016 if prev_t is None else max((t - prev_t) / 1000.0, 0.001)
        self.adapter.stroke_sample(brush, layer.surface, x, y, pressure, 0.0, 0.0, dtime)

    def stroke_end(self, event: dict) -> None:
        layer = self._get_layer(event["layer"])
        if self._mixing.pop(event["id"], None) is not None:
            self.stroke_ops += 1
            return
        brush = self._active_brush.pop(event["id"], None)
        self._edges.pop(event["id"], None)
        if brush is None:
            return
        try:
            self.adapter.end_atomic(layer.surface)
        finally:
            self.adapter.brush_free(brush)
            layer.invalidate()
        self.stroke_ops += 1

    def draw_stroke(self, event: dict) -> None:
        self.stroke_begin(event)
        prev_t = None
        for s in event["samples"]:
            self.stroke_sample(event, s, prev_t)
            prev_t = float(s[3])
        self.stroke_end(event)

    # -- event application -------------------------------------------------
    def apply_event(self, event: dict) -> None:
        op = event.get("op", "stroke")
        if op == "layer.create":
            self.create_layer(
                event["layer"],
                **{
                    k: v
                    for k, v in event.items()
                    if k
                    in (
                        "name",
                        "opacity",
                        "blend_mode",
                        "visible",
                        "clip_to_below",
                        "alpha_lock",
                        "role",
                        "mask_layer",
                        "index",
                    )
                },
            )
        elif op == "layer.update":
            props = {
                k: v
                for k, v in event.items()
                if k
                in (
                    "name",
                    "opacity",
                    "blend_mode",
                    "visible",
                    "clip_to_below",
                    "alpha_lock",
                    "role",
                    "mask_layer",
                    "index",
                )
            }
            self.update_layer(event["layer"], **props)
        elif op == "layer.delete":
            self.delete_layer(event["layer"])
        elif op == "layer.reorder":
            self.reorder_layers(event["order"])
        elif op == "stroke":
            self.draw_stroke(event)
        elif op in ("meta", "marker", "note"):
            return
        else:
            raise ValueError(f"unknown op: {op!r}")

    def apply_events(self, events: Iterable[dict]) -> None:
        for ev in events:
            try:
                self.apply_event(ev)
            except Exception as exc:
                raise RuntimeError(f"event {ev.get('id', '?')} failed: {exc}") from exc

    # -- export / compositing ---------------------------------------------
    def export_layer(self, layer_id: str) -> np.ndarray:
        layer = self._get_layer(layer_id)
        if layer._export_cache is None:
            layer._export_cache = self.adapter.surface_export(
                layer.surface, self.width, self.height
            )
        return layer._export_cache

    def composite(self, background: Optional[str] = None) -> np.ndarray:
        """Composite visible paint layers bottom-to-top. Returns straight RGBA8."""
        h, w = self.height, self.width
        out_premult = np.zeros((h, w, 3), dtype=np.float32)
        out_a = np.zeros((h, w), dtype=np.float32)
        for idx, layer in enumerate(self.layers):
            if not layer.visible or layer.role == "mask":
                continue
            rgba = self.export_layer(layer.id).astype(np.float32) / 255.0
            sa = rgba[..., 3]
            srgb = rgba[..., :3]
            if layer.clip_to_below:
                below = None
                for j in range(idx - 1, -1, -1):
                    if self.layers[j].visible and self.layers[j].role != "mask":
                        below = self.layers[j]
                        break
                if below is None:
                    continue
                clip_a = self.export_layer(below.id)[..., 3].astype(np.float32) / 255.0
                sa = sa * clip_a
            if layer.mask_layer:
                if layer.mask_layer not in self._by_id:
                    raise KeyError(f"mask layer not found: {layer.mask_layer}")
                ma = self.export_layer(layer.mask_layer)[..., 3].astype(np.float32) / 255.0
                sa = sa * ma
            ea = sa * float(layer.opacity)
            ea = np.clip(ea, 0.0, 1.0)
            src_premult = srgb * ea[..., None]
            mode = layer.blend_mode
            if mode == "normal":
                out_premult = src_premult + out_premult * (1.0 - ea)[..., None]
                out_a = ea + out_a * (1.0 - ea)
            else:
                # W3C compositing with non-separable-free blend modes.
                cb = np.where(
                    out_a[..., None] > 1e-8, out_premult / np.maximum(out_a[..., None], 1e-8), 0.0
                )
                cs = srgb
                b = _blend_rgb(mode, cb, cs)
                co = (
                    srgb * (1.0 - out_a)[..., None] * ea[..., None]
                    + out_premult * (1.0 - ea)[..., None]
                    + b * (ea * out_a)[..., None]
                )
                out_premult = co
                out_a = ea + out_a * (1.0 - ea)
            out_premult = np.clip(out_premult, 0.0, 1.0)
            out_a = np.clip(out_a, 0.0, 1.0)
        if background is not None:
            bg = _hex_to_rgb01(background)
            rgb = out_premult + bg[None, None, :] * (1.0 - out_a[..., None])
            rgba = np.concatenate(
                [np.clip(rgb, 0, 1), np.ones((h, w, 1), dtype=np.float32)], axis=2
            )
        else:
            rgb = np.where(
                out_a[..., None] > 1e-8, out_premult / np.maximum(out_a[..., None], 1e-8), 0.0
            )
            rgba = np.concatenate([np.clip(rgb, 0, 1), out_a[..., None]], axis=2)
        return np.clip(np.rint(rgba * 255.0), 0, 255).astype(np.uint8)

    def export_png(self, path: Path, background: Optional[str] = None) -> np.ndarray:
        rgba = self.composite(background=background)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(rgba, mode="RGBA").save(path)
        return rgba

    def close(self) -> None:
        if self._closed:
            return
        for brush in list(self._active_brush.values()):
            try:
                self.adapter.brush_free(brush)
            except Exception:
                pass
        self._active_brush.clear()
        self._edges.clear()
        self._mixing.clear()
        for layer in list(self.layers):
            if layer.surface:
                self.adapter.surface_free(layer.surface)
                layer.surface = 0
        self.layers.clear()
        self._by_id.clear()
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def read_events_jsonl(path: Path) -> List[dict]:
    import json

    events = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
            events.append(ev)
    return events


def write_events_jsonl(path: Path, events: Sequence[dict]) -> None:
    import json

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False, separators=(",", ":")) + "\n")


def replay_events(
    width: int,
    height: int,
    origin: Tuple[float, float],
    events: Sequence[dict],
    background: Optional[str] = None,
    preset_dir: Optional[Path] = None,
    return_canvas: bool = False,
):
    """Cold replay: start from blank surfaces and apply every event in order."""
    canvas = Canvas(width, height, origin=origin, preset_dir=preset_dir)
    try:
        canvas.apply_events(events)
        rgba = canvas.composite(background=background)
        if return_canvas:
            return rgba, canvas
        return rgba
    finally:
        if not return_canvas:
            canvas.close()
