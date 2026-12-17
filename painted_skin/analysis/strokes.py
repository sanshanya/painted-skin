"""Read-only geometry and sequencing diagnostics for editable paintings."""

import csv
import math
from collections import Counter, defaultdict
from statistics import median

from .. import project


def point(p):
    return p[:2]


def angle(a, b):
    return abs(math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])))


def vector(a, b):
    return b[0] - a[0], b[1] - a[1]


def summarize(rows):
    gaps = sorted(r["lift"] for r in rows if r["lift"] is not None)
    return dict(
        strokes=len(rows),
        brushes=dict(Counter(r["brush"] for r in rows)),
        median_length=round(median(r["length"] for r in rows), 2),
        under_10px=sum(r["length"] < 10 for r in rows),
        flat_pressure=sum(r["pressure_span"] < 0.05 for r in rows),
        lifts=len(gaps),
        travel=round(sum(gaps), 2),
        median_lift=round(median(gaps), 2) if gaps else None,
        p90_lift=gaps[math.ceil(0.9 * len(gaps)) - 1] if gaps else None,
        over_300px=sum(g > 300 for g in gaps),
    )


def joins(group):
    """Keep both direction and layer. A geometric match still needs visual review."""
    for e in group:
        if e["preset"] != "taper":
            continue
        p = e["control_points"]
        for f in group:
            if f is e or f["preset"] != "taper":
                continue
            q = f["control_points"]
            if len(p) + len(q) > 24:
                continue
            gap = math.dist(point(p[-1]), point(q[0]))
            if gap > min(15, max(4, e["diameter_px"] * 0.85)):
                continue
            color_distance = math.dist(bytes.fromhex(e["color"][1:]), bytes.fromhex(f["color"][1:]))
            if (
                color_distance >= 50
                or abs(math.log(e["diameter_px"] / f["diameter_px"])) >= 0.75
                or abs(e["opacity"] - f["opacity"]) >= 0.32
            ):
                continue
            turn = angle(vector(p[-2], p[-1]), vector(q[0], q[1]))
            yield dict(
                first=e["id"],
                second=f["id"],
                gap=round(gap, 2),
                turn_deg=round(turn, 1),
                color_distance=round(color_distance, 2),
                pressure_jump=round(abs(p[-1][2] - q[0][2]), 3),
            )


def inspect(score, notes):
    rows = []
    groups = defaultdict(list)
    stages = defaultdict(list)
    for e in score:
        if e["op"] != "stroke":
            continue
        stage, intent = notes[e["id"]]
        group = groups[stage, e["layer"]]
        p = e["control_points"]
        pressures = [v[2] for v in p]
        prev = group[-1] if group else None
        length = sum(math.dist(point(a), point(b)) for a, b in zip(p, p[1:]))
        row = dict(
            index=len(rows) + 1,
            id=e["id"],
            stage=stage,
            layer=e["layer"],
            intent=intent,
            brush=e["preset"],
            color=e.get("color", ""),
            diameter=e["diameter_px"],
            length=round(length, 3),
            controls=len(p),
            pressure_span=round(max(pressures) - min(pressures), 5),
            start_pressure=pressures[0],
            end_pressure=pressures[-1],
            max_turn=round(
                max(
                    (angle(vector(a, b), vector(b, c)) for a, b, c in zip(p, p[1:], p[2:])),
                    default=0,
                ),
                1,
            ),
            previous=prev["id"] if prev else None,
            lift=round(math.dist(point(prev["control_points"][-1]), point(p[0])), 3)
            if prev
            else None,
        )
        rows.append(row)
        stages[stage].append(row)
        group.append(e)
    pairs = [pair for group in groups.values() for pair in joins(group)]
    report = dict(
        summary=summarize(rows),
        stages={k: summarize(v) for k, v in stages.items()},
        longest_lifts=sorted((r for r in rows if r["lift"] is not None), key=lambda r: -r["lift"])[
            :30
        ],
        join_candidates=sorted(pairs, key=lambda p: (p["turn_deg"], p["gap"])),
    )
    return report, rows


def analyze(folder, out):
    size, events = project.load(folder)
    score, notes, _ = project.compile_score(events, size)
    report, rows = inspect(score, notes)
    report["size"] = size
    out.mkdir(parents=True, exist_ok=False)
    project.write_json(out / "strokes.json", report)
    with (out / "strokes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(report["summary"], "candidates", len(report["join_candidates"]))
