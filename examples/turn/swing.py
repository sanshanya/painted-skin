"""A separate, faster four-second take. Only one painted lock has inertia."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project, series
from painted_skin.layer_preview import Preview
from src.sampling import SpatialCache

from . import frames, head, study

RATE = 60
QUARTER = 60
TIP_ID = "s0194"
LAYERS = ("lock", "shade")
MOTION = np.s_[300:760, 360:675]
VIEW = np.s_[56:1136, 178:1258]


def track(p, natural_hz=0.96, damping=0.78, air=2.55):
    """Periodic steady-state spring response to tip acceleration and drag.

    For a locked tip at x in the across-head direction, solve the linearized
    equation d'' + 2*zeta*w*d' + w^2*d = -x'' - air*x' for the deflection d.
    The loop has no simulation warm-up, including when accessed backwards.
    """
    if not all(np.isfinite([natural_hz, damping, air])) or min(natural_hz, damping) <= 0 or air < 0:
        raise ValueError("expected positive frequency and damping, nonnegative drag")
    yaw = np.array([frames.angle(i, QUARTER) for i in frames.cycle(QUARTER)])
    xy = p.points["lock"][p.ranges[TIP_ID]][-1:]
    point = head.lift("lock", xy)
    x = np.array([(head.rotate(point, a)[0] - head.PIVOT) @ head.ACROSS for a in yaw])
    freq = 2 * np.pi * np.fft.rfftfreq(len(x), d=1 / RATE)
    w = 2 * np.pi * natural_hz
    response = (freq**2 - 1j * air * freq) / (w * w - freq**2 + 2j * damping * w * freq)
    offset = np.fft.irfft(np.fft.rfft(x) * response, n=len(x))
    if np.abs(offset).max() > 12:
        raise ValueError("outside the small-deflection rig")
    return list(zip(yaw.tolist(), offset.tolist()))


def bent(points, root, tip, offset):
    """A clamped root, smooth bend and inextensible circular tip travel."""
    u = points[:, :2] - root
    t = np.clip(u[:, 1] / (tip[1] - root[1]), 0, 1)
    angle = offset / (tip[1] - root[1]) * t
    v = u * np.cos(angle[:, None]) + np.column_stack((u[:, 1], -u[:, 0])) * np.sin(angle[:, None])
    return np.column_stack((root + v, points[:, 2]))


def pose(p, yaw, offset):
    if not np.isfinite(offset) or abs(offset) > 12:
        raise ValueError("invalid hair deflection")
    baseline = p.pose(yaw)
    if not offset:
        return baseline
    center = p.points["lock"][p.ranges[TIP_ID]]
    root, tip = center[0], center[-1]
    shadow = None
    replacements = {}
    for role in ("lock", "sheen"):
        whole = head.lift(role, p.points[role])
        shaped = bent(whole, root, tip, offset)
        if np.min(shaped[:, 2] - head.face(*shaped[:, :2].T)) <= 0:
            raise ValueError("the lock runs into the face")
        changes = (head.rotate(shaped, yaw) - head.rotate(whole, yaw))[:, :2]
        result = head.project_points(role, p.points[role], yaw, "volume") + changes
        for uid in p.parts[role]:
            replacements[uid] = result[p.ranges[uid]]
        if role == "lock":
            shadow = head.intersect(shaped[p.ranges[TIP_ID]][-7:], yaw)
    replacements["lock_cast"] = head.rotate(shadow, yaw)[:, :2]
    result = []
    for e in baseline:
        uid = e["id"]
        if uid in replacements:
            pts = replacements[uid].round(3).tolist()
            cp = [[*q, *b[2:]] for q, b in zip(pts, e["control_points"])]
            e = dict(e, control_points=cp)
        result.append(e)
    return result


def build(stored, folder):
    """Render entire poses. Consecutive twins can reuse all but two layers."""
    p = head.Portrait()
    path = track(p)
    preview = Preview(p.size)
    cache = SpatialCache(400000)
    rest = frames.read_frame(stored, "volume", 0)
    rows = {}
    folder.mkdir(parents=True, exist_ok=True)
    indices = frames.cycle(QUARTER)
    for step in range(-QUARTER, QUARTER + 1):
        a = frames.angle(step, QUARTER)
        base = p.pose(a)
        static = frames.read_frame(stored, "volume", a, rest)
        for j, i in enumerate(indices):
            if i != step:
                continue
            key = f"{j:03d}"
            meta = folder / (key + ".json")
            png = folder / (key + ".webp")
            yaw, offset = path[j]
            events = pose(p, yaw, offset)
            source_hash = frames.control_digest(events)
            if meta.exists():
                row = json.loads(meta.read_text("utf8"))
                if (
                    row.get("patch")
                    and row["events"] == source_hash
                    and row["frame"] == project.digest(png)
                ):
                    rows[j] = row
                    continue
            edited = series.patch_between(base, events)
            if any(p.by_id[e["id"]]["layer"] not in LAYERS for e in edited):
                raise ValueError("unexpected change outside the lock")
            with cache.active():
                score, _, audit = project.compile_score(events, p.size)
            image = preview.render(score)
            changed, strong = frames.delta_box(image, static)
            if changed and (
                changed[0] < 360 or changed[1] < 300 or changed[2] > 675 or changed[3] > 760
            ):
                raise ValueError(f"change beyond the lock: {changed}")
            # Keep only the changed region. Verify against the *entire* replay at encode time.
            delta = frames.pack(png, image[MOTION], static[MOTION])
            row = dict(
                yaw=yaw,
                offset=offset,
                events=source_hash,
                frame=project.digest(png),
                strokes=audit["strokes"],
                edited=len(edited),
                full=frames.digest(image),
                viewport=frames.digest(image[VIEW]),
                patch=True,
                delta=delta,
                bbox=changed,
                over_8=strong,
            )
            frames.checkpoint(meta, row)
            rows[j] = row
            print(j, round(yaw, 3), round(offset, 2), flush=True)
    project.write_json(folder / "swing.json", [rows[j] for j in range(len(rows))])


def crossings(folder, target):
    """Two neutral poses with different velocities. Rerender without the glint for each."""
    p = head.Portrait()
    preview = Preview(p.size)
    glints = set(p.parts["catchL"])
    results = {}
    background = None
    for i in (0, 2 * QUARTER):
        info = json.loads((folder / f"{i:03d}.json").read_text("utf8"))
        events = pose(p, info["yaw"], info["offset"])
        if info["yaw"] != 0 or frames.control_digest(events) != info["events"]:
            raise ValueError("unexpected neutral pose")
        tip = next(e for e in events if e["id"] == TIP_ID)["control_points"][-1][:2]
        score = project.compile_score(events, p.size)[0]
        paint = preview.render(score)
        if frames.digest(paint) != info["full"]:
            raise ValueError("neutral pose did not replay")
        Image.fromarray(study.box(paint)).save(target / f"swing-{i}.png")
        omitted = preview.render([e for e in score if e["id"] not in glints])
        back = [e for e in score if e["layer"] not in LAYERS]
        bare = preview.render(back)
        base = preview.render([e for e in back if e["id"] not in glints])
        hashes = [frames.digest(bare), frames.digest(base)]
        if background is not None and hashes != background:
            raise ValueError("tracking the lock changed the background")
        background = hashes
        visible = study.strength(study.effect(paint, omitted))
        unblocked = study.strength(study.effect(bare, base))
        results[i] = dict(
            tip=tip,
            glint=visible,
            uncovered=unblocked,
            retained=round(visible["total"] / unblocked["total"], 6),
        )
    project.write_json(target / "crossings.json", dict(poses=results, background=background))


def encode(stored, folder, target):
    from .movie import encode as run

    rows = json.loads((folder / "swing.json").read_text("utf8"))
    rest = frames.read_frame(stored, "volume", 0)

    def sequence():
        for i, row in enumerate(rows):
            path = folder / f"{i:03d}.webp"
            if project.digest(path) != row["frame"]:
                raise ValueError(f"damaged frame {i}")
            full = frames.read_frame(stored, "volume", row["yaw"], rest)
            with Image.open(path) as f:
                piece = np.array(f.convert("RGBA"))
            if row.get("delta"):
                full[MOTION][..., :3] += piece[..., :3]
            else:
                full[MOTION] = piece
            if frames.digest(full) != row["full"] or frames.digest(full[VIEW]) != row["viewport"]:
                raise ValueError(f"invalid full reconstruction at {i}")
            yield full[VIEW]

    run(sequence(), (1080, 1080), RATE, target / "swing.mp4")
    project.write_json(target / "swing.json", rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stored", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.stored, args.folder)
    crossings(args.folder, args.output)
    encode(args.stored, args.folder, args.output)
