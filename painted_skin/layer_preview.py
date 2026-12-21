"""Session-only cache for the curve editor. It accepts audited brush events only.

A complete layer is the smallest unit reused, so an eraser, a locked stroke,
a blur or a smudge always sees precisely the same earlier paint. No preview
state, bitmaps or brush samples go into the saved project.
"""

import json
from collections import defaultdict
from hashlib import sha256

import numpy as np
from PIL import Image

from src.engine import Canvas


def _groups(score):
    """Preserve creation order. Fall back for interdependent layer operations."""
    groups = {}
    for e in score:
        if e["op"] == "layer.create":
            groups[e["layer"]] = []
        if (
            e["op"] not in ("layer.create", "layer.update", "stroke")
            or e.get("index") is not None
            or e.get("clip_to_below")
            or e.get("mask_layer")
            or e.get("role", "paint") != "paint"
            or e.get("blend_mode", "normal") != "normal"
        ):
            return None
        groups[e["layer"]].append(e)
    return groups


def _signature(events):
    # Each gesture starts a fresh brush. Its absolute start has no effect
    # on pigment. Include its actual sample stream, including relative times.
    rows = [{k: v for k, v in e.items() if k != "t0_ms"} for e in events]
    return sha256(json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()).digest()


TILE = 128


def _layer(size, events):
    """Return tightly cropped, immutable pieces keyed by their canvas tile."""
    with Canvas(*size) as canvas:
        canvas.apply_events(events)
        layer = canvas.layers[0]
        if not layer.visible or layer.opacity == 0:
            return {}
        image = Image.fromarray(canvas.export_layer(layer.id))
        box = image.getbbox()
        if box is None:
            return {}
        x, y, right, bottom = box
        patches = {}
        for top in range(y // TILE * TILE, bottom, TILE):
            for left in range(x // TILE * TILE, right, TILE):
                part = image.crop((left, top, min(left + TILE, right), min(top + TILE, bottom)))
                local = part.getbbox()
                if local is None:
                    continue
                piece = part.crop(local)
                patches[left, top] = (
                    local[0],
                    local[1],
                    piece.width,
                    piece.height,
                    layer.opacity,
                    piece.tobytes(),
                )
        return patches


def _compose(size, layers):
    """Canvas.composite's normal branch, skipping only zero-alpha margins."""
    w, h = size
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    a = np.zeros((h, w), dtype=np.float32)
    for x, y, width, height, opacity, raw in layers:
        patch = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 4)
        region = np.s_[y : y + patch.shape[0], x : x + patch.shape[1]]
        src = patch.astype(np.float32) / 255.0
        alpha = np.clip(src[..., 3] * float(opacity), 0.0, 1.0)
        rgb[region] = np.clip(
            src[..., :3] * alpha[..., None] + rgb[region] * (1.0 - alpha)[..., None], 0.0, 1.0
        )
        a[region] = np.clip(alpha + a[region] * (1.0 - alpha), 0.0, 1.0)
    straight = np.where(a[..., None] > 1e-8, rgb / np.maximum(a[..., None], 1e-8), 0.0)
    return np.clip(np.rint(np.dstack((straight, a)) * 255.0), 0, 255).astype(np.uint8)


class Preview:
    """One revision per layer. The budget covers all retained pixel buffers."""

    def __init__(self, size, budget=192 * 1024**2):
        self.size = size
        self.budget = budget
        self._by_layer = {}
        self._stacks = {}
        self._previous = None
        self.stats = {}

    def render(self, score):
        groups = _groups(score)
        if groups is None:
            self._by_layer.clear()
            self._stacks.clear()
            self._previous = None
            with Canvas(*self.size) as canvas:
                canvas.apply_events(score)
                self.stats = dict(replayed=len(canvas.layers), reused=0, bytes=0)
                return canvas.composite()
        w, h = self.size
        saved = {}
        stacks = defaultdict(list)
        transient = set()
        frame_bytes = w * h * 4
        used = frame_bytes if frame_bytes <= self.budget else 0
        hits = 0
        for name, events in groups.items():
            key = _signature(events)
            entry = self._by_layer.get(name)
            if entry is not None and entry[0] == key:
                hits += 1
                patches = entry[1]
            else:
                patches = _layer(self.size, events)
            n = sum(len(p[-1]) for p in patches.values())
            if n + used <= self.budget:
                saved[name] = (key, patches)
                used += n
            else:
                transient.update(patches)
            for location, patch in patches.items():
                stacks[location].append(patch)

        # Start transparent, including any formerly painted tiles that disappeared.
        # Reuse requires exact ordered RGBA bytes, offsets and opacity at every layer.
        image = np.zeros((h, w, 4), dtype=np.uint8)
        unchanged = 0
        for (x, y), layers in stacks.items():
            region = np.s_[y : y + TILE, x : x + TILE]
            if self._previous is not None and self._stacks.get((x, y)) == layers:
                image[region] = self._previous[region]
                unchanged += 1
            else:
                image[region] = _compose((min(TILE, w - x), min(TILE, h - y)), layers)
        self._by_layer = saved
        self._previous = image.copy() if frame_bytes <= self.budget else None
        self._stacks = {
            k: v for k, v in stacks.items() if k not in transient and self._previous is not None
        }
        self.stats = dict(
            replayed=len(groups) - hits,
            reused=hits,
            bytes=used,
            mixed_tiles=len(stacks) - unchanged,
            reused_tiles=unchanged,
        )
        return image
