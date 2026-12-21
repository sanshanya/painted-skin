"""Choose between authored brush variants by measuring a layer in the final painting.

Each question names a disk to brighten or darken. A second disk can limit
the same effect. Only existing editions are ranked. No edit is applied.
"""

import json
import math

import numpy as np

from painted_skin import project, series
from src.engine import Canvas


def request(q, size, layers):
    def check(p):
        if (
            not isinstance(p, list)
            or len(p) != 2
            or not all(type(n) is int and 0 <= n < bound for n, bound in zip(p, size))
        ):
            raise ValueError("expected an in-bounds integer pixel pair")
        return p

    if not isinstance(q, dict) or set(q) - {
        "layer",
        "polarity",
        "radius",
        "target",
        "guard",
        "ceiling",
    }:
        raise ValueError("invalid seek request")
    if q.get("layer") not in layers or q.get("polarity") not in ("light", "shadow"):
        raise ValueError("unknown layer or polarity")
    if type(q.get("radius")) is not int or not 1 <= q["radius"] <= 256:
        raise ValueError("expected a radius of 1–256 pixels")
    result = dict(
        layer=q["layer"], polarity=q["polarity"], radius=q["radius"], target=check(q.get("target"))
    )
    if q.get("guard") is not None:
        limit = q.get("ceiling")
        if type(limit) not in (int, float) or not math.isfinite(limit) or not 0 <= limit <= 255:
            raise ValueError("a guard needs a ceiling in [0,255]")
        result.update(guard=check(q["guard"]), ceiling=limit)
    elif q.get("ceiling") is not None:
        raise ValueError("a ceiling needs a guard")
    return result


def disk(size, point, r):
    x, y = point
    u = np.arange(max(0, x - r), min(size[0], x + r + 1))
    v = np.arange(max(0, y - r), min(size[1], y + r + 1))
    j, i = np.nonzero((v[:, None] - y) ** 2 + (u - x) ** 2 <= r * r)
    return v[j], u[i]


def encoded(im):
    # RGBA8 over white, relative to white. The common offset cancels in
    # differences. Use integer units until the final reduction.
    rgb = im[..., :3].astype(np.int32)
    return (rgb @ np.array([299, 587, 114], np.int32) - 255000) * im[..., 3]


def layer_effects(canvas, layer_id):
    """Compare the visible composite with and without one layer, twice.

    Second pair excludes all layers above the chosen one but retains final
    state, including later changes to the layers below. Restore even on error.
    """
    visible = {layer.id: layer.visible for layer in canvas.layers}

    def effect():
        a = encoded(canvas.composite())
        canvas.update_layer(layer_id, visible=False)
        a -= encoded(canvas.composite())
        canvas.update_layer(layer_id, visible=visible[layer_id])
        return a

    try:
        full = effect()
        upper = False
        for layer in canvas.layers:
            if upper and layer.visible:
                canvas.update_layer(layer.id, visible=False)
            upper |= layer.id == layer_id
        return full, effect()
    finally:
        for layer in canvas.layers:
            if layer.visible != visible[layer.id]:
                canvas.update_layer(layer.id, visible=visible[layer.id])


def readings(q, regions, full, exposed):
    def value(im, indices):
        sign = 1 if q["polarity"] == "light" else -1
        return float(np.maximum(sign * im[indices], 0).sum(dtype=np.int64)) / (
            255000 * len(indices[0])
        )

    return dict(
        target=value(full, regions[0]),
        exposed=value(exposed, regions[0]),
        guard=value(full, regions[1]) if len(regions) > 1 else None,
    )


def choose(q, rows):
    possible = [r for r in rows if "guard" not in q or r["guard"] <= q["ceiling"]]
    peak = max(r["target"] for r in rows)
    free = [r["index"] for r in rows if r["target"] == peak] if peak > 0 else []
    best = max((r["target"] for r in possible), default=0)
    choices = [r["index"] for r in possible if r["target"] == best] if best > 0 else []
    if choices:
        reason = "ok"
    elif peak == 0:
        reason = "covered" if any(r["exposed"] > 0 for r in rows) else "no_effect"
    else:
        reason = "constraint"
    return dict(reason=reason, choices=choices, unconstrained=free, eligible=len(possible))


def advice(q, rows, selection):
    """One encoded level is a reporting convention, not a perception threshold.

    Always keep the exact order and complete raw results in the report.
    """
    if not selection["choices"]:
        return dict(kind=selection["reason"], candidates=[])
    best = max(r["target"] for r in rows if r["index"] in selection["choices"])
    if best < 1:
        return dict(kind="weak", candidates=[])
    close = [
        r["index"]
        for r in rows
        if best - r["target"] < 1 and ("guard" not in q or r["guard"] <= q["ceiling"])
    ]
    return dict(kind="close" if len(close) > 1 else "clear", candidates=close)


def evaluate(folder, questions):
    """Batch questions so the CPU player still needs only one replay per edition."""
    info, size, events = series.read(folder)
    layers = [e["layer"] for e in events if e["op"] == "layer.create"]
    inputs = dict(base=info["base"], plans=[])
    reports = []
    groups = {}
    for question in questions:
        q = request(question, size, layers)
        disks = [disk(size, q[k], q["radius"]) for k in ("target", "guard") if k in q]
        report = dict(format=1, inputs=inputs, request=q, views=[])
        reports.append(report)
        groups.setdefault(q["layer"], []).append((report, disks))
    if not reports:
        raise ValueError("expected at least one question")
    for i, (_, version, digest) in enumerate(series.branches(folder, info, events)):
        inputs["plans"].append(digest)
        score = project.compile_score(version, size)[0]
        with Canvas(*size) as canvas:
            canvas.apply_events(score)
            for layer, items in groups.items():
                full, exposed = layer_effects(canvas, layer)
                for report, disks in items:
                    measure = readings(report["request"], disks, full, exposed)
                    report["views"].append(
                        dict(index=i, label=info["views"][i]["label"], **measure)
                    )
                del full, exposed
    for report in reports:
        report["selection"] = choose(report["request"], report["views"])
        report["advice"] = advice(report["request"], report["views"], report["selection"])
    return reports


def crosscheck(report, other):
    if (
        other.get("format") != 1
        or other["inputs"] != report["inputs"]
        or other["request"] != report["request"]
    ):
        raise ValueError("different series, plans or question")
    rows = other["views"]
    if len(rows) != len(report["views"]):
        raise ValueError("different number of versions")
    peak = 0
    for a, b in zip(report["views"], rows):
        if (a["index"], a["label"]) != (b["index"], b["label"]):
            raise ValueError("version order changed")
        for k in ("target", "guard", "exposed"):
            if a[k] is None and b[k] is None:
                continue
            if (
                type(b[k]) not in (int, float)
                or not math.isfinite(b[k])
                or not 0 <= b[k] <= 255
                or a[k] is None
            ):
                raise ValueError("invalid reading")
            peak = max(peak, abs(a[k] - b[k]))
    result = dict(max_abs_difference=peak, same_selection=report["selection"] == other["selection"])
    if "advice" in other:
        result["same_advice"] = report["advice"] == other["advice"]
    return result


def run(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    supplied = json.loads(args.request.read_text(encoding="utf8"))
    if not isinstance(supplied, dict):
        raise ValueError("expected a question or a browser report")
    report = evaluate(args.series, [supplied.get("request", supplied)])[0]
    if "request" in supplied:
        report["crosscheck"] = crosscheck(report, supplied)
    project.write_json(args.output, report)
    print(json.dumps({k: report[k] for k in ("selection", "crosscheck") if k in report}, indent=2))
