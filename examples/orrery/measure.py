"""Check where reflected light actually ended up, after all later strokes.

For each light position, compare the authored version with a control in
which only the solar disk and corona move. Use the canonical CPU renderer.
No reference image is supplied.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from painted_skin import project, series
from src.engine import Canvas

from .compose import HORIZON


def measure(size, events, before_shore=False):
    score, _, _ = project.compile_score(events, size)
    with Canvas(*size) as canvas:
        canvas.apply_events(score)
        final = contribution(canvas)
        if not before_shore:
            return final
        # The painting places all foreground layers after the reflection.
        # Keep the same pigment and actual strokes below the shoreline.
        foreground = False
        for layer in canvas.layers:
            if foreground:
                canvas.update_layer(layer.id, visible=False)
            if layer.id == "shine":
                foreground = True
        return final, contribution(canvas)


def contribution(canvas):
    full = canvas.composite()
    canvas.update_layer("shine", visible=False)
    without = canvas.composite()
    canvas.update_layer("shine", visible=True)
    y0 = HORIZON + 1
    delta = full[y0:, :, :3].astype(np.float32) - without[y0:, :, :3]
    # An image-space paint cue in encoded RGB. No physical unit of energy.
    weight = np.maximum(0.0, delta @ np.array([0.299, 0.587, 0.114], np.float32))
    profile = weight.sum(axis=0, dtype=np.float64)
    gain = float(profile.sum())
    center = float(np.dot(profile, np.arange(full.shape[1]) + 0.5) / gain) if gain else None
    return dict(center_x=center, positive_gain=gain, affected_pixels=int((weight > 0).sum()))


def study(source):
    info = json.loads((source / "series.json").read_text(encoding="utf8"))
    if any(project.digest(source / "base" / f) != h for f, h in info["base"].items()):
        raise ValueError("base project was modified")
    size, events = project.load(source / "base")
    rows = []
    for i, v in enumerate(info["views"]):
        sx = v["sun"][0]
        edits = [] if not i else json.loads((source / "plans" / f"{i:02}.json").read_text())
        linked = series.verify_branch(events, edits) if i else events
        only_light = [new if e["layer"] == "corona" else e for e, new in zip(events, linked)]
        full, exposed = measure(size, linked, before_shore=True)
        fixed = measure(size, only_light) if i else full.copy()
        for measurement in (full, fixed, exposed):
            center = measurement["center_x"]
            measurement["offset_x"] = None if center is None else center - sx
        rows.append(
            dict(
                label=v["label"],
                sun_x=sx,
                visible=v["visible"],
                linked=full,
                only_sun=fixed,
                before_shore=exposed,
            )
        )
        print(v["label"], round(sx, 1), full, flush=True)
    summary = {}
    for key in ("linked", "only_sun", "before_shore"):
        distances = [
            abs(r[key]["offset_x"])
            for r in rows
            if r["visible"] > 0 and r[key]["offset_x"] is not None
        ]
        summary[key] = dict(
            measured_positions=len(distances),
            mean_abs_offset_px=sum(distances) / len(distances),
            max_abs_offset_px=max(distances),
            eclipse_gain_fraction=rows[len(rows) // 2][key]["positive_gain"]
            / rows[0][key]["positive_gain"],
        )
    return dict(base=info["base"], water_from_y=HORIZON + 1, summary=summary, views=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("series", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    result = study(args.series)
    project.write_json(args.output, result)
    print(result["summary"])
