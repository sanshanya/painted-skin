"""Inspect the analytic receiver independently with a finite triangle mesh."""

import argparse
from pathlib import Path

import numpy as np

from src.sampling import freeze_samples

from . import head

# Trim the white inspection mesh to this portrait. The analytic support extends
# past this outline for the broad paint around the ears. It has no back side.
BORDER = np.array(
    [
        [274, 642, 821],
        [305, 563, 890],
        [369, 494, 931],
        [474, 455, 965],
        [585, 438, 977],
        [650, 447, 966],
        [711, 461, 944],
        [765, 484, 918],
        [808, 521, 882],
        [857, 600, 824],
        [893, 689, 781],
        [905, 741, 758],
    ]
)


def grid(columns=55, rows=69):
    y = np.linspace(*BORDER[[0, -1], 0], rows)
    left, right = (np.interp(y, BORDER[:, 0], edge) for edge in BORDER[:, 1:].T)
    x = np.linspace(left, right, columns, axis=1)
    y = np.broadcast_to(y[:, None], x.shape)
    return np.stack([x, y, head.face(x, y)], axis=-1)


def triangles(vertices):
    """Use two triangles per quad with a consistent positive-Z normal."""
    a = vertices[:-1, :-1]
    b = vertices[:-1, 1:]
    c = vertices[1:, 1:]
    d = vertices[1:, :-1]
    return np.stack([[a, b, c], [a, c, d]]).transpose(0, 2, 3, 1, 4).reshape(-1, 3, 3)


def hit(tris, origins, direction):
    """Direct ray/triangle intersections. No analytic root finder here."""
    a, b, c = tris.transpose(1, 0, 2)
    e = b - a
    f = c - a
    h = np.cross(direction, f)

    def dot(x, y):
        return np.einsum("ij,ij->i", x, y)

    det = dot(e, h)
    ok = np.abs(det) > 1e-10
    inv = np.divide(1.0, det, where=ok, out=np.zeros_like(det))
    out = []
    for origin in origins:
        s = origin - a
        u = dot(s, h) * inv
        q = np.cross(s, e)
        v = (q @ direction) * inv
        t = dot(f, q) * inv
        inside = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 0)
        if not inside.any():
            raise ValueError("ray misses the finite cheek")
        out.append(origin + t[inside].min() * direction)
    return np.asarray(out)


def geometry(p):
    def xy(uid):
        return np.asarray(p.by_id[uid]["control_points"])[:, :2]

    vertices = grid()
    lines = {}
    for uid in (
        "eye_Lroot",
        "eye_Rroot",
        "eye_LlowerInk",
        "eye_RlowerInk",
        "eye_Lcore",
        "eye_Rcore",
        "s0111",
        "s0960",
        "s0105",
    ):
        samples = freeze_samples(p.by_id[uid]["control_points"], sample_step_px=5.0)["samples"]
        lines[uid] = head.lift("skin", np.asarray(samples)[:, :2]).round(4).tolist()
    caster = head.lift("lock", xy("s0194")[-7:])
    return dict(
        vertices=vertices.round(4).tolist(),
        lines=lines,
        origin=caster.tolist(),
        down=head.DOWN.tolist(),
        pivot=head.PIVOT.tolist(),
        ray=head.RAY.tolist(),
        radius=[14, 15, 16, 14, 10, 6, 1.5],
    )


def validate(p, model, angles):
    tris = triangles(np.asarray(model["vertices"]))
    origins = np.asarray(model["origin"])
    result = {}
    for a in angles:
        direction = head.RAY @ head.rotation(a)
        target = hit(tris, origins, direction)
        offset = (head.rotate(target, a) - head.rotate(origins, a))[:, :2]
        case = dict(offset=offset.round(5).tolist(), contact=target.round(5).tolist())
        for mode in ("flat", "volume"):
            table = {e["id"]: e for e in p.pose(a, mode)}

            def xy(uid, table=table):
                return np.asarray(table[uid]["control_points"])[:, :2]

            drawn = xy("lock_cast") - xy("s0194")[-7:]
            err = np.linalg.norm(offset - drawn, axis=1)
            case[mode] = dict(mean=round(float(err.mean()), 5), maximum=round(float(err.max()), 5))
        result[a] = case
    return result


def obj(model, path):
    """Open face support in the rest view, Y up. Include the seven probe rays."""
    points = np.asarray(model["vertices"])
    h, w = points.shape[:2]
    data = ["# Painted Skin | 100 brush pixels per unit | +Y up, +Z toward camera", "o cheek"]

    def put(x, y, z):
        data.append(f"v {(x - 714) / 100:.6f} {(566 - y) / 100:.6f} {z / 100:.6f}")

    for p in points.reshape(-1, 3):
        put(*p)
    for y in range(h - 1):
        for x in range(w - 1):
            i = y * w + x + 1
            data.extend([f"f {i} {i + w + 1} {i + 1}", f"f {i} {i + w} {i + w + 1}"])
    data.append("o forelock")
    for p in model["origin"]:
        put(*p)
    idx = h * w + 1
    n = len(model["origin"])
    data.append("l " + " ".join(str(i) for i in range(idx, idx + n)))
    data.append("o light_rays")
    for j, p in enumerate(model["hits"][0]["contact"]):
        put(*p)
        data.append(f"l {idx + j} {idx + n + j}")
    path.write_text("\n".join(data) + "\n", encoding="ascii")


if __name__ == "__main__":
    import json

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    folder.mkdir(parents=True, exist_ok=True)
    p = head.Portrait()
    model = geometry(p)
    model["hits"] = validate(p, model, range(-12, 13))
    obj(model, folder / "cheek.obj")
    (folder / "mesh.json").write_text(json.dumps(model, separators=(",", ":")), encoding="utf8")
