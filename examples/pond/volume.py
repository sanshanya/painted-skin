"""Geometric rehearsal. Transmit centre lines and brush cross-sections, no texture."""

import argparse
import json
from pathlib import Path

import numpy as np

from painted_skin.motion import smooth, xy

from .study import metrics
from .swim import Pond
from .water import sheet

HERE = Path(__file__).parent


def sample_model(scene, step=1):
    """A small solid for inspection. No occlusion buffers feed brush replay."""
    if step not in (1, 2) or scene.count % step:
        raise ValueError("unsupported rehearsal interval")
    stations = np.linspace(0.044, 0.765, 68)
    # The crown follows the depth used for highlights. A rounded nose and
    # belly close the hidden side for orbiting the camera.
    cap = np.sqrt(1 - np.clip((0.093 - stations) / 0.049, 0, 1) ** 2)
    taper = cap * (1 - smooth(0.62, 0.765, stations))
    cross = []
    for body in scene.bodies.values():
        width = body.half_width(stations) * body.width
        width = np.convolve(np.pad(width, 3, mode="edge"), np.ones(7) / 7, mode="valid")
        width *= cap * (1 - smooth(0.67, 0.765, stations))
        cross.append(np.stack((width, 14 * taper), -1).round(3).tolist())
    rigs = []
    for body in scene.bodies.values():
        fins = [f"{body.name}_veil_{n:03}" for n in (3, 13, 23, 33, 31, 41)]
        whiskers = [uid for uid, role in zip(body.ids, body.role) if role == "barbel"]
        dorsal = next(uid for uid, role in zip(body.ids, body.role) if role == "dorsal")
        lines = fins + whiskers + [dorsal]
        sizes = [body.spans[uid].stop - body.spans[uid].start for uid in lines]
        width = []
        for uid in lines:
            e = scene.by_id[uid]
            width.extend(
                [
                    max(0.3, pt[2] * body.width * e["diameter_px"] * 0.71)
                    for pt in e["control_points"]
                ]
            )
        select = np.concatenate(
            [np.arange(body.spans[uid].start, body.spans[uid].stop) for uid in lines]
        )
        # Sink the root inside the body. Cant the outer fin as it sweeps.
        station = body.u[select]
        weights = np.concatenate([np.linspace(0, 1, n) for n in sizes])
        parts = np.repeat(np.arange(len(lines)), sizes)
        side = np.where(parts % 2, 1, -1)
        rigs.append((body, select, sizes, width, station, weights, parts, side))
    frames = []
    limits = {}
    for i in range(0, scene.count, step):
        q = i / scene.count
        model = []
        for body, select, _, _, u, f, part, side in rigs:
            spine, sway = body.pose(q)
            z = body.anatomy(spine, sway)
            row = metrics(body, z, scene.size, scene.center)
            for key in ("edge", "moon", "turn"):
                prior = limits.get(key)
                if prior is None or (
                    row[key] > prior["value"] if key == "turn" else row[key] < prior["value"]
                ):
                    limits[key] = dict(frame=i, fish=body.name, value=row[key])
                    if key == "turn":
                        limits[key]["stroke"] = row["stroke"]
            center, axis = spine.frame(stations)
            depth = (
                body.opts["depth"]
                + 9 * smooth(0.55, 1, stations)
                + 2.8 * np.sin(sway - 2 * np.pi * stations)
            )
            section = np.column_stack((xy(center), -depth - 14, np.angle(axis)))
            # Use the same fin and eye attachments as the actual painting.
            center_z = (
                -body.opts["depth"]
                - 14
                - 9 * smooth(0.55, 1, u)
                - 2.8 * np.sin(sway - 2 * np.pi * u)
            )
            phase = sway - body.spring[1] - f * 1.7
            relief = np.select(
                [part < 2, part < 6, part < 8],
                [
                    f * (5 + 9 * side * np.sin(phase)),
                    -9 + f * (-6 + 9 * side * np.sin(phase)),
                    -2 - 5 * f,
                ],
                default=11 + np.sin(f * np.pi) * 6,
            )
            rays = np.column_stack((xy(z[select]), center_z + relief))
            depths = body.depth + 2.8 * np.sin(sway - 2 * np.pi * body.u)
            eyes = []
            for pupil, _ in body.sparks:
                p = z[pupil].mean()
                eyes.extend([p.real, p.imag, -depths[pupil].mean() + 1])
            model.append(
                np.concatenate([section.flatten(), rays.flatten(), eyes]).round(3).tolist()
            )
        _, history = sheet(scene, q)
        surface = []
        for trail in history.values():
            for f in trail:
                p = f.ring
                surface.extend(
                    [p.center.real, p.center.imag, p.radius, p.spread, p.height, p.winding]
                )
        frames.append([*model, np.round(surface, 3).tolist()])
    return dict(
        size=list(scene.size),
        fps=scene.config["fps"],
        step=step,
        limits=limits,
        light=scene.config["light"],
        water=scene.config["water"],
        shape=[
            dict(section=c, counts=r[2], width=np.round(r[3], 3).tolist())
            for c, r in zip(cross, rigs)
        ],
        frames=frames,
    )


def standalone(output):
    record = sample_model(Pond())
    css = (HERE / "volume.css").read_text(encoding="utf8")
    js = (HERE / "volume.js").read_text(encoding="utf8")
    payload = json.dumps(record, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    with output.open("x", encoding="utf8") as out:
        out.write(
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>洄 · 空间预演 / 画皮</title><style>body{margin:0;background:#09121b}"
        )
        out.write(css)
        out.write(
            '</style></head><body><main id="model"></main><script id="data" type="application/json">'
        )
        out.write(payload)
        out.write("</script><script>" + js + "</script><script>")
        out.write(
            'new Rehearsal(document.querySelector("#model"),JSON.parse(document.querySelector("#data").textContent),0);'
        )
        out.write("</script></body></html>")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    standalone(parser.parse_args().out)
