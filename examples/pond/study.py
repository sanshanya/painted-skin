"""Relate a visible fold to a named control and test earlier rig changes.

Search positions in the initial drawing; the final render independently checks
all projected gestures and the actual recorded brush bounds before encoding.
"""

import argparse
import itertools
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from painted_skin import project

from .swim import Pond

DRAFT_TRACK = dict(rx=376, ry=172, round_x=0.048, round_y=0.033, start=0.485)
DRAFT = dict(
    track=DRAFT_TRACK,
    motion=dict(tail_radius=0, tuck=0.37, fold_start=0.4, amplitude=0.35, tail_span=0.93),
)
SOFT = dict(
    track=DRAFT_TRACK,
    motion=dict(tail_radius=145, tuck=0.31, fold_start=0.16, amplitude=0.35, tail_span=0.93),
)


def metrics(body, points, size, center):
    """Projected or world coordinates. Ignore pen lifts when measuring bends."""
    w, h = size
    z = points[body.lobes]
    d = np.diff(z)
    # Compute along a single, ordered ray. Adjacency alone isn't sufficient.
    unique = body.rays
    within = unique[1:] == unique[:-1]
    joints = within[1:] & within[:-1]
    angles = abs(np.angle(d[1:] * np.conj(d[:-1]), deg=True))
    index = int(np.argmax(np.where(joints, angles, -1)))
    return {
        "edge": float(
            np.minimum.reduce([points.real, w - points.real, points.imag, h - points.imag]).min()
        ),
        "moon": float(abs(points - center).min()),
        "turn": float(angles[index]),
        "stroke": body.ids[int(unique[index + 1])],
        "spacing": float(abs(d[within]).min()),
    }


def evaluate(job):
    options, stride = job
    a = Pond(options=options)
    rows = []
    for i in range(0, a.count, stride):
        for b in a.bodies.values():
            points = b.anatomy(*b.pose(i / a.count))
            rows.append(dict(metrics(b, points, a.size, a.center), frame=i, fish=b.name))
    record = dict(options=options, stride=stride)
    for key in ("edge", "moon", "turn", "spacing"):
        row = (max if key == "turn" else min)(rows, key=lambda x: x[key])
        record[key] = dict(value=round(row[key], 4), frame=row["frame"], fish=row["fish"])
        if key == "turn":
            record[key]["stroke"] = row["stroke"]
    return record


def cost(row):
    """Art direction for this shot only. Keep the two crescents legible."""

    def v(key):
        return row[key]["value"]

    t = row["options"]["track"]
    change = abs(t["start"] - 0.485) * 25 + abs(t["rx"] - 376) / 48 + abs(t["ry"] - 172) / 18
    penalty = sum(
        max(0, target - v(key)) ** 2 * weight
        for key, target, weight in (("edge", 44, 1), ("moon", 48, 1), ("spacing", 11, 4))
    )
    m = row["options"]["motion"]
    change += abs(m.get("amplitude", 0.35) - 0.35) * 44 + abs(m.get("tail_span", 0.93) - 0.93) * 36
    return round(penalty + max(0, v("turn") - 56) ** 2 * 3 + change + 0.06 * v("turn"), 4)


def search(workers=4):
    jobs = [DRAFT, SOFT]
    for rx, ry, start, y in itertools.product(
        (368, 384, 400, 416), (166, 172, 178), (0.435, 0.465, 0.485, 0.505, 0.535), (0.033, 0.066)
    ):
        opts = dict(
            track=dict(DRAFT_TRACK, rx=rx, ry=ry, start=start, round_y=y), motion=SOFT["motion"]
        )
        jobs.append(opts)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rough = list(pool.map(evaluate, [(opt, 10) for opt in jobs]))
        # Also test a shorter tail sweep and a smaller spread. Neither may
        # disappear entirely just to satisfy the clearance measurements.
        refined = []
        for row in sorted(rough[2:], key=cost)[:14]:
            for amplitude, spread in itertools.product((0.30, 0.325, 0.35), (0.83, 0.88, 0.93)):
                if amplitude == 0.35 and spread == 0.93:
                    continue
                opt = row["options"]
                refined.append(
                    dict(
                        track=opt["track"],
                        motion=dict(opt["motion"], amplitude=amplitude, tail_span=spread),
                    )
                )
        rough.extend(pool.map(evaluate, [(opts, 10) for opts in refined]))
        base = min(rough, key=cost)["options"]
        neighbors = []
        for delta, dy, amp, span in itertools.product(
            (-0.012, 0, 0.012), (-3, 0, 3), (0.30, 0.315, 0.33), (0.865, 0.89, 0.915)
        ):
            t = base["track"]
            neighbor = dict(t, start=round(t["start"] + delta, 4), ry=t["ry"] + dy)
            neighbors.append(
                dict(track=neighbor, motion=dict(SOFT["motion"], amplitude=amp, tail_span=span))
            )
        rough.extend(pool.map(evaluate, [(opts, 5) for opts in neighbors]))
        selected = sorted(rough[2:], key=cost)[:10]
        finalists = list(pool.map(evaluate, [(row["options"], 1) for row in rough[:2] + selected]))
    for row in rough + finalists:
        row["cost"] = cost(row)
    return dict(
        definition="Fish control points before water projection, degrees and canvas px",
        first=finalists[0],
        soft=finalists[1],
        winner=min(finalists, key=cost),
        finalists=finalists,
        coarse=rough,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new report path")
    result = search(args.workers)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    project.write_json(args.out, result)
    for key in ("first", "soft", "winner"):
        print(key, result[key])
