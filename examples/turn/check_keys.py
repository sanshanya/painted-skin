"""Hold out intermediate paintings and test what the three 2D keys missed."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project
from painted_skin.layer_preview import Preview

from . import frames, head, inbetween, study


def coordinates(p, events):
    return np.asarray([q[:2] for e in events if e["id"] in p.roles for q in e["control_points"]])


def deviation(a, b):
    distance = np.linalg.norm(a - b, axis=1)
    return [float(distance.mean()), float(distance.max())]


def render_test(folder, p, keys):
    out = folder / "inbetween"
    out.mkdir(parents=True, exist_ok=True)
    preview = Preview(p.size)
    result = {}
    rear = set(p.parts["catchL"])
    for a in [-9, -6, -3, 3, 6, 9]:
        name = frames.name("volume", a)
        score = project.compile_score(keys.pose(a / 12), p.size)[0]
        image = preview.render(score)
        omitted = preview.render([e for e in score if e["id"] not in rear])
        glint = study.strength(study.effect(image, omitted))
        # Measure on the moving face and hair at native resolution.
        x, y, r, b = 410, 400, 1050, 915
        with Image.open(folder / "stills" / (name + ".png")) as source:
            original = np.asarray(source)[y:b, x:r, :3].astype(np.int16)
        diff = np.abs(original - image[y:b, x:r, :3])
        Image.fromarray(image[y:b, x:r]).save(out / (name + ".png"))
        result[a] = dict(
            region=[x, y, r, b],
            glint=glint,
            sha256=frames.digest(image),
            mean_abs=round(float(diff.mean()), 4),
            peak=int(diff.max()),
            over_8=int((diff.max(2) > 8).sum()),
            n=int(diff.shape[0] * diff.shape[1]),
        )
        print(a, result[a]["mean_abs"], glint["over_8"], flush=True)
    return result


def evaluate(folder, quarter):
    p = head.Portrait()
    _, keys = inbetween.read(folder / "editions")
    poses = {}
    for i in range(-quarter, quarter + 1):
        a = frames.angle(i, quarter)
        volume = coordinates(p, p.pose(a))
        row = {}
        for k, other in (("flat", p.pose(a, "flat")), ("baked", keys.pose(a / head.RANGE))):
            mean, maximum = deviation(volume, coordinates(p, other))
            row[k] = dict(mean=round(mean, 7), maximum=round(maximum, 7))
        poses[a] = row
    n = sum(len(q) for q in p.points.values())
    pixels = render_test(folder, p, keys)
    result = dict(points=n, angles=len(poses), geometry=poses, paintings=pixels)
    project.write_json(folder / "keys.json", result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--quarter", type=int, default=120)
    evaluate(**vars(cli.parse_args()))
