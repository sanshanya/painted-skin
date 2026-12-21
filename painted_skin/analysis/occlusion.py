"""Counterfactual test for brush marks that show through a foreground.

The caller decides which strokes belong behind which foreground paint. The
measurement never guesses an object's semantics from a color or a pixel.
"""

import json

import numpy as np
from PIL import Image

from src.engine import Canvas

from .. import project


def _ids(v):
    return (
        isinstance(v, list)
        and bool(v)
        and all(isinstance(i, str) and i for i in v)
        and len(v) == len(set(v))
    )


def measure(with_paint, omitted, transmission, box):
    """Difference on the same grid. Both inputs are straight RGBA8."""
    x, y, r, b = box
    a, z = with_paint[y:b, x:r], omitted[y:b, x:r]
    change = np.max(np.abs(a.astype(np.int16) - z), axis=2)
    t = transmission[y:b, x:r]
    if not np.any(t < 1):
        raise ValueError("no foreground in box")
    # An unmasked source-over stack passes at most the product of (1-alpha)
    # of ANY change behind it. For straight output the weight of background
    # color is t*A/(1-t+t*A) <= t. Allow one extra level for quantization.
    allowed = np.ceil(255 * t).astype(np.int16) + 1
    excess = np.maximum(change - allowed, 0)
    leaked = excess > 0
    dense = t <= 0.1
    loc = None
    if np.any(leaked):
        iy, ix = np.unravel_index(np.argmax(excess), t.shape)
        loc = [x + int(ix), y + int(iy)]
    return dict(
        box=box,
        covered=int((t < 1).sum()),
        changed=int((change > 0).sum()),
        exceeded=int(leaked.sum()),
        peak_excess=int(excess.max()),
        strongest=loc,
        at_least_90pct=dict(
            pixels=int(dense.sum()),
            exceeded=int((leaked & dense).sum()),
            peak_change=int(change[dense].max()) if dense.any() else None,
        ),
    )


def foreground(canvas, layers):
    transmission = np.ones((canvas.height, canvas.width), dtype=np.float64)
    by_id = {layer.id: layer for layer in canvas.layers}
    if any(
        layer.clip_to_below or layer.mask_layer or layer.blend_mode != "normal"
        for layer in canvas.layers
    ):
        raise ValueError("occlusion measurement needs independent normal paint layers")
    for name in layers:
        layer = by_id.get(name)
        if not layer or not layer.visible or layer.role != "paint":
            raise ValueError(f"{name}: expected visible foreground")
        transmission *= 1.0 - canvas.export_layer(name)[..., 3] * (float(layer.opacity) / 255)
    return transmission


def replay(size, score, omit=(), front=()):
    with Canvas(*size) as canvas:
        canvas.apply_events(e for e in score if e["id"] not in omit)
        painted = canvas.composite()
        return painted, foreground(canvas, front) if front else None


def check(size, score, spec):
    if set(spec) != {"rear", "front_layers", "box"}:
        raise ValueError("expected rear, front_layers and box")
    rear, front, box = spec["rear"], spec["front_layers"], spec["box"]
    if not _ids(rear) or not _ids(front):
        raise ValueError("expected unique background stroke IDs and foreground layer IDs")
    if not isinstance(box, list) or len(box) != 4 or any(type(i) is not int for i in box):
        raise ValueError("expected [left, top, right, bottom] box")
    x, y, r, b = box
    if not (0 <= x < r <= size[0] and 0 <= y < b <= size[1]):
        raise ValueError("box outside canvas")
    table = {e["id"]: e["layer"] for e in score if e["op"] == "stroke"}
    if set(rear) - table.keys() or {table[uid] for uid in rear}.intersection(front):
        raise ValueError("expected known strokes distinct from foreground layers")


def study(size, events, spec):
    score, _, _ = project.compile_score(events, size)
    check(size, score, spec)
    full, transmission = replay(size, score, front=spec["front_layers"])
    without, other = replay(size, score, omit=set(spec["rear"]), front=spec["front_layers"])
    if not np.array_equal(transmission, other):
        raise ValueError("foreground changed when rear strokes were omitted")
    return measure(full, without, transmission, spec["box"]), full, without


def run(a):
    if a.output.exists():
        raise FileExistsError(a.output)
    size, events = project.load(a.project)
    spec = json.loads(a.spec.read_text(encoding="utf8"))
    summary, full, omitted = study(size, events, spec)
    a.output.mkdir(parents=True)
    Image.fromarray(full).save(a.output / "full.png")
    Image.fromarray(omitted).save(a.output / "omitted.png")
    project.write_json(
        a.output / "report.json",
        {
            "test": spec,
            "result": summary,
            "events_sha256": project.digest(a.project / "events.jsonl"),
        },
    )
    print(json.dumps(summary))
