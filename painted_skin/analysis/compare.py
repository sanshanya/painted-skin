"""Rescore a frozen batch.jsonl or focus.jsonl against two aligned paintings.

No renderer, stroke history, new detection or training required.
"""

import json
from pathlib import Path

import numpy as np

from .detector import SCALES, as_rgb, blur, luma
from .report import dump, fingerprint, rgb


def measured(q, plane):
    x, y = q["point"]
    dx, dy = q["axis"]
    v = plane[y, x]
    sign = 1 if q["polarity"] == "light" else -1
    return min(sign * (v - plane[y - dy, x - dx]), sign * (v - plane[y + dy, x + dx]))


def fixed(rows, reference, art):
    ref = as_rgb(reference)
    if as_rgb(art).shape != ref.shape:
        raise ValueError("registered images of the same size required")
    h, w = art.shape[:2]
    y = luma(art)
    planes = {r: blur(y, s) for r, s in SCALES if any(q["radius"] == r for q in rows)}
    delta = abs(ref.astype("f") - art.astype("f"))
    results = []
    for q in rows:
        x, z = q["point"]
        dx, dz = map(abs, q["axis"])
        if not (
            dx <= x < w - dx
            and dz <= z < h - dz
            and dx + dz > 0
            and q["polarity"] in ("light", "shadow")
        ):
            raise ValueError("invalid shoulders or polarity")
        contrast = float(measured(q, planes[q["radius"]]))
        item = dict(
            actual=round(contrast, 3), error=round(abs(contrast - q["profile"]["reference"]), 3)
        )
        for k in (7, 31):
            roi = delta[max(0, z - k) : z + k + 1, max(0, x - k) : x + k + 1]
            item[str(2 * k + 1)] = round(float(roi.mean()), 5)
        results.append(item)
    return results, float(delta.mean(dtype="d"))


def compare(rows, ref, old, new):
    if not rows:
        raise ValueError("empty queue")
    ref_check, _ = fixed(rows, ref, ref)
    if max(r["error"] for r in ref_check) > 0.011:
        raise ValueError("reference does not match frozen probes")
    before, ma = fixed(rows, ref, old)
    after, mb = fixed(rows, ref, new)
    if any(abs(a["actual"] - r["profile"]["painting"]) > 0.011 for a, r in zip(before, rows)):
        raise ValueError("baseline does not match frozen probes")
    records = [
        dict(
            id=r["id"],
            point=r["point"],
            polarity=r["polarity"],
            batch=r.get("batch"),
            before=a,
            after=b,
        )
        for r, a, b in zip(rows, before, after)
    ]

    def stats(group):
        result = dict(count=len(group))
        for k in ("error", "15", "63"):
            a, b = np.array([[r[v][k] for r in group] for v in ("before", "after")])
            result[k] = dict(
                before=float(a.mean()),
                after=float(b.mean()),
                better=int((b < a).sum()),
                unchanged=int((b == a).sum()),
                worse=int((b > a).sum()),
            )
        return result

    groups = {
        "all": records,
        "batch": [r for r in records if r["batch"]],
        "remaining": [r for r in records if not r["batch"]],
    }
    return dict(
        images={
            k: fingerprint(v)
            for k, v in [("reference", ref), ("baseline", old), ("candidate", new)]
        },
        mae=[ma, mb],
        summary={k: stats(v) for k, v in groups.items() if v},
        records=records,
    )


def rescore(queue, reference, baseline, candidate, output):
    queue, output = Path(queue), Path(output)
    if output.exists():
        raise FileExistsError(f"choose a new comparison file: {output}")
    rows = [json.loads(line) for line in queue.read_text().splitlines() if line.strip()]
    report = compare(rows, rgb(reference), rgb(baseline), rgb(candidate))
    dump(output, report)
    return report
