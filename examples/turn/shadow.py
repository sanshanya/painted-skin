"""Hold the face and hair still. Vary only the cast brush on the cheek."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project
from painted_skin.layer_preview import Preview
from src.sampling import SpatialCache

from . import frames, head, study

# A fixed strip below the lashes in the eye inset. The same screen rectangle
# contains the tip and adjacent skin at both extremes of this small turn.
STRIP = (424, 620, 700, 701)
LUMA = np.array([0.2126, 0.7152, 0.0722])


def compare(paint, alternate):
    x, y, r, b = STRIP
    d = alternate[y:b, x:r, :3].astype(np.int16) - paint[y:b, x:r, :3]
    level = d @ LUMA
    return dict(
        darker=round(float(level.max()), 3),
        lighter=round(max(0.0, float(-level.min())), 3),
        **study.strength(np.abs(d).max(axis=2)),
    )


def fixed_distance(events):
    """Restore the flat model's shadow offset at the current hair position."""
    by_id = {e["id"]: e for e in events}
    caster = by_id["s0194"]["control_points"][-7:]
    cast = by_id["lock_cast"]
    controls = [
        [round(p[0] + 12, 3), round(p[1] + 11, 3), *q[2:]]
        for p, q in zip(caster, cast["control_points"])
    ]
    return dict(cast, control_points=controls)


def profile(stills, key):
    """Weight the visible shadow by its measured darkening, independently of the rig."""

    def light(name):
        with Image.open(stills / f"{key}-{name}.png") as image:
            strip = np.asarray(image)[637 - study.EYE[1] : 642 - study.EYE[1], :, :3]
            return strip.mean(axis=0) @ LUMA

    bare = light("unlit")
    curves, centers = {}, {}
    for name in ("covered", "fixed", "pigment"):
        loss = np.maximum(0, bare - light(name))
        if loss.sum() <= 0:
            raise ValueError(f"no visible cast shadow in {key}")
        centers[name] = study.EYE[0] + float(np.average(np.arange(len(loss)), weights=loss))
        curves[name] = loss
    x0 = round(centers["fixed"]) - 24
    i = x0 - study.EYE[0]
    return dict(
        x0=x0,
        y=[637, 641],
        center={k: round(v, 4) for k, v in centers.items()},
        curves={k: v[i : i + 49].round(3).tolist() for k, v in curves.items()},
    )


def report(folder, rows):
    profiles = {
        key: profile(folder / "stills", key)
        for key in rows
        if key == "rest" or key.startswith("volume-")
    }
    project.write_json(folder / "shadow.json", dict(strip=STRIP, poses=rows, profiles=profiles))


def build(folder):
    study_rows = json.loads((folder / "study.json").read_text("utf8"))
    p = head.Portrait()
    preview = Preview(p.size)
    cache = SpatialCache(400000)
    rows = {}
    for key, row in study_rows.items():
        mode, a = row["mode"], row["degrees"]
        events = p.pose(a, "volume" if not a else mode)
        with cache.active():
            score = project.compile_score(events, p.size)[0]
        paint = preview.render(score)
        if frames.digest(paint) != row["sha256"]:
            raise ValueError(f"painting mismatch for {key}")
        rest = p.by_id["lock_cast"]
        shadow = next(e for e in events if e["id"] == rest["id"])
        fixed = fixed_distance(events)
        static_ink = dict(shadow, color=rest["color"], opacity=rest["opacity"])
        analysis = {}
        for label, alt in (("unlit", None), ("fixed", fixed), ("pigment", static_ink)):
            # Compile the new stroke on its independent layer. No other brush
            # sees a changed path, start time, color, pressure or position.
            if alt is None:
                changed = preview.render([e for e in score if e["id"] != rest["id"]])
            elif alt == shadow:
                changed = paint
            else:
                layer = [p.by_id["new_shade"], alt]
                replacement = project.compile_score(layer, p.size)[0][-1]
                changed = preview.render(
                    [replacement if e["id"] == rest["id"] else e for e in score]
                )
            analysis[label] = compare(paint, changed)
            path = folder / "stills" / f"{key}-{label}.png"
            Image.fromarray(study.box(changed)).save(path)
        if (mode == "flat" or not a) and analysis["fixed"]["total"]:
            raise ValueError("flat shadow moved")
        rows[key] = analysis
        print(key, {k: v["peak"] for k, v in analysis.items()}, flush=True)
    report(folder, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
