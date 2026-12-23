"""Does the same cast still make sense for other cheeks and lights fitting the rest drawing?"""

import argparse
from pathlib import Path

import numpy as np

from painted_skin import project

from . import head, inbetween, mesh


def pair(events):
    pen = {e["id"]: e for e in events if e["id"] in ("s0194", "lock_cast")}
    lock = np.array(pen["s0194"]["control_points"])[-7:, :2]
    shadow = np.array(pen["lock_cast"]["control_points"])[:, :2]
    return lock, shadow - lock


def setup(rest, relief, gap):
    """Change surface relief and Z gap. Re-fit one light to the *same* seven rest offsets."""
    if min(relief, gap) <= 0 or not np.isfinite([relief, gap]).all():
        raise ValueError("expected a positive relief and gap")
    lock, offset = rest
    if not np.allclose(offset, offset[:1], rtol=0, atol=0.001):
        raise ValueError("this test needs parallel rest offsets")
    vertices = mesh.grid()
    vertices[..., 2] *= relief
    tris = mesh.triangles(vertices)
    # Find the surface under the painted contacts without using the analytic solver.
    top = np.full(len(lock), vertices[..., 2].max() + gap)
    front = np.array([0.0, 0.0, -1.0])
    shadow = mesh.hit(tris, np.c_[lock + offset, top], front)
    ray = np.r_[offset[0] / gap, -1]
    origin = shadow - ray * gap
    below = mesh.hit(tris, np.c_[lock, top], front)
    if not np.all(origin[:, 2] > below[:, 2]):
        raise ValueError("caster touches the cheek")
    return tris, origin, ray


def contact(rig, degrees):
    tris, origin, ray = rig
    hit = mesh.hit(tris, origin, ray @ head.rotation(degrees))
    return hit, ((hit - origin) @ head.rotation(degrees).T)[:, :2]


def build(folder):
    p = head.Portrait()
    _, keys = inbetween.read(folder / "editions")
    rest = pair(p.events)
    angles = [a for a in range(-12, 13) if a != 0]
    drawn = {
        "flat": np.array([pair(p.pose(a, "flat"))[1] for a in angles]),
        "volume": np.array([pair(p.pose(a))[1] for a in angles]),
        "three": np.array([pair(keys.pose(a / 12))[1] for a in angles]),
    }
    designs = []
    for relief in (0.75, 1.0, 1.25):
        for gap in (45, 60, 75):
            rig = setup(rest, relief, gap)
            probe = {a: contact(rig, a) for a in range(-12, 13)}
            if not np.allclose(probe[0][1], rest[1], rtol=0, atol=1e-6):
                raise ValueError("did not preserve original shadow")
            ref = np.array([probe[a][1] for a in angles])
            d = {name: np.linalg.norm(uv - ref, axis=-1) for name, uv in drawn.items()}
            designs.append(
                dict(
                    relief=relief,
                    gap=gap,
                    nominal=relief == 1.0 and gap == 60,
                    ray=rig[-1].tolist(),
                    origin=rig[1].round(5).tolist(),
                    contacts={a: h.round(5).tolist() for a, (h, _) in probe.items() if a % 3 == 0},
                    mean={k: round(float(v.mean()), 5) for k, v in d.items()},
                    maximum={k: round(float(v.max()), 5) for k, v in d.items()},
                    mean_by_angle={k: v.mean(axis=1).round(5).tolist() for k, v in d.items()},
                    volume_closer=int((d["volume"] < d["flat"]).sum()),
                )
            )
    tested = [r for r in designs if not r["nominal"]]
    result = dict(
        angles=angles,
        points=7,
        designs=designs,
        other_means={
            key: round(float(np.mean([c["mean"][key] for c in tested])), 5) for key in drawn
        },
    )
    project.write_json(folder / "sensitivity.json", result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    build(cli.parse_args().folder)
