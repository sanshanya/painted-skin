"""Measure visible glints by rerendering with individual brush groups omitted."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project, series
from painted_skin.analysis import occlusion
from painted_skin.layer_preview import Preview
from src.engine import Canvas

from . import frames, head

EYE = (424, 510, 700, 701)
FRONT = ("shade", "lock")
CHEEKS = np.array([[612.0, 647.0], [867.0, 649.0]])
MODES = {"flat": "二维", "volume": "局部白模"}


def geometry(events):
    by_id = {e["id"]: e for e in events}

    def points(uid):
        return np.asarray(by_id[uid]["control_points"])[:, :2]

    def width(uid):
        v = points(uid)
        return round(float(np.linalg.norm(v[0] - v[-1])), 3)

    lock = points("s0194")[-7:]
    offset = points("lock_cast") - lock
    return dict(
        left_lid=width("eye_Lroot"),
        right_lid=width("eye_Rroot"),
        nose=points("s0960")[2].tolist(),
        gap=round(float((points("eye_Lshine").mean(axis=0) - lock[3]) @ head.ACROSS[:2]), 3),
        shadow=offset.mean(axis=0).round(4).tolist(),
        contact=offset.round(4).tolist(),
    )


def box(image):
    x, y, r, b = EYE
    return image[y:b, x:r]


def effect(image, omitted):
    return np.max(np.abs(box(image).astype(np.int16) - box(omitted)), axis=-1)


def strength(diff):
    return dict(
        over_8=int((diff > 8).sum()),
        over_20=int((diff > 20).sum()),
        total=int(diff.sum()),
        peak=int(diff.max()),
    )


def swatches(image, points):
    """Average display luma at two moving 17px squares. No physical luminance claim."""
    samples = []
    for x, y in np.rint(points).astype(int):
        rgb = image[y - 8 : y + 9, x - 8 : x + 9, :3].mean(axis=(0, 1))
        samples.append(
            dict(
                x=int(x),
                y=int(y),
                rgb=rgb.round(3).tolist(),
                y_prime=round(float(rgb @ [0.2126, 0.7152, 0.0722]), 3),
            )
        )
    return samples


def investigate(p, preview, mode, degrees, stored, stills):
    key = frames.name(mode, degrees)
    events = p.pose(degrees, mode)
    score, _, info = project.compile_score(events, p.size)
    rear = set(p.parts["catchL"])
    paint = preview.render(score)
    if stored is not None and not np.array_equal(paint, frames.read_frame(stored, mode, degrees)):
        raise ValueError(f"{key} still and animation disagree")
    Image.fromarray(paint).save(stills / (key + ".png"), compress_level=2)
    blank = preview.render([e for e in score if e["id"] not in rear])
    # Same pose, remove only the occluder and the shadow, never the eyelid.
    back = [e for e in score if e["layer"] not in FRONT]
    under = preview.render(back)
    under_blank = preview.render([e for e in back if e["id"] not in rear])
    a, b = effect(paint, blank), effect(under, under_blank)
    with Canvas(*p.size) as canvas:
        canvas.apply_events(e for e in score if e["layer"] in FRONT)
        trans = occlusion.foreground(canvas, FRONT)
    proof = occlusion.measure(paint, blank, trans, EYE)
    if proof["exceeded"] or not b.sum():
        raise ValueError(f"{key} failed foreground test")
    for suffix, pixels in (
        ("covered", paint),
        ("omitted", blank),
        ("revealed", under),
        ("source", under_blank),
    ):
        Image.fromarray(box(pixels)).save(stills / (key + "-" + suffix + ".png"))
    # Isolate the lighting pass. All coordinates and ordering are identical.
    samples = head.project_points("skin", CHEEKS, degrees, mode)
    original_ink = []
    for e in score:
        if e["id"] in p.lighting:
            source = p.by_id[e["id"]]
            e = dict(e, color=source["color"], opacity=source.get("opacity", 1))
        original_ink.append(e)
    raw = preview.render(original_ink)
    x, y, r, b2 = 425, 530, 1025, 790
    d = np.abs(paint[y:b2, x:r, :3].astype(np.int16) - raw[y:b2, x:r, :3])
    light = dict(
        region=[x, y, r, b2],
        final=swatches(paint, samples),
        fixed=swatches(raw, samples),
        mean_abs=round(float(d.mean()), 4),
        over_4=int((d.max(axis=2) > 4).sum()),
    )
    return dict(
        key=key,
        mode=mode,
        degrees=degrees,
        sha256=frames.digest(paint),
        strokes=info["strokes"],
        edited=len(series.patch_between(p.events, events)),
        geometry=geometry(events),
        glint=strength(a),
        uncovered=strength(b),
        retained=round(float(a.sum() / b.sum()), 6),
        transmission=proof,
        light=light,
    )


def ablation(p, degrees):
    """Swap ONLY the indicated guide positions against the flat reference.

    This isolated pass checks mechanism. The final measurements above are on
    all layers. Keeping the rest planar separates glint from hair displacement.
    """
    flat = p.pose(degrees, "flat")
    volume = {e["id"]: e for e in p.pose(degrees, "volume")}
    g = set(p.parts["catchL"])
    eye = Preview(p.size)
    items = {}
    for name, hair, spark in [("flat", 0, 0), ("lock", 1, 0), ("catch", 0, 1), ("both", 1, 1)]:
        seq = []
        for e in flat:
            if e["layer"] not in ("iris", "lash", *FRONT):
                continue
            if e["op"] == "stroke" and ((hair and e["layer"] in FRONT) or (spark and e["id"] in g)):
                e = dict(e, control_points=volume[e["id"]]["control_points"])
            seq.append(e)
        score = project.compile_score(seq, p.size)[0]
        original = eye.render(score)
        omitted = eye.render([e for e in score if e["id"] not in g])
        items[name] = strength(effect(original, omitted))
    return items


def save_editions(p, folder):
    def variants():
        yield dict(label="起始画稿", degrees=0, mode="rest"), p.events
        for a in frames.KEYS:
            if not a:
                continue
            for mode, label in MODES.items():
                yield dict(label=f"{label} {a:+}°", mode=mode, degrees=a), p.pose(a, mode)

    series.save(folder, p.size, "守岸人 · 转头", variants(), focus=[562, 581])


def build(folder, stored=None):
    p = head.Portrait()
    stills = folder / "stills"
    stills.mkdir(parents=True, exist_ok=False)
    save_editions(p, folder / "editions")
    cases = {}
    for a in (0, 6, 9, 12, 3, -12, -9, -6, -3):
        if a > 0:
            cases[a] = ablation(p, a)
    project.write_json(folder / "ablation.json", cases)
    preview = Preview(p.size)
    result = {}
    for a in (0, 6, 9, 12, 3, -12, -9, -6, -3):
        for mode in MODES:
            key = frames.name(mode, a)
            if key in result:
                continue
            row = investigate(p, preview, mode, a, stored, stills)
            result[key] = row
            print(key, row["glint"]["over_8"], row["retained"], flush=True)
    project.write_json(folder / "study.json", result)


def independent(folder):
    """Check the existing review against the uncached ordinary Canvas path."""
    from painted_skin.analysis.occlusion import replay

    report = json.loads((folder / "study.json").read_text())
    info, size, base = series.read(folder / "editions")
    verified = {}
    for (_, events, _), view in zip(
        series.branches(folder / "editions", info, base), info["views"]
    ):
        key = frames.name(view["mode"], view["degrees"])
        score, _, _ = project.compile_score(events, size)
        image, _ = replay(size, score)
        value = frames.digest(image)
        if value != report[key]["sha256"]:
            raise ValueError(f"native replay disagrees for {key}")
        verified[key] = value
        print("verified", key, flush=True)
    project.write_json(folder / "native.json", verified)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    action = cli.add_mutually_exclusive_group()
    action.add_argument("--frames", type=Path)
    action.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if args.verify:
        independent(args.folder)
    else:
        build(args.folder, args.frames)
