"""Compare ellipse arc positions with independent numerical quadrature."""

import argparse
from pathlib import Path

import numpy as np

from painted_skin import project, sketch, svg
from painted_skin.arc import Arc

from . import koi, orbit

STEPS = 150_000
PROBES = 1025


def check(name, e):
    t = np.linspace(0, 2 * np.pi, STEPS + 1)
    speed = np.hypot(e.rx * np.sin(t), e.ry * np.cos(t))
    length = np.r_[0.0, np.cumsum((speed[:-1] + speed[1:]) * np.pi / STEPS)]
    fraction = np.linspace(0.0, 1.0, PROBES)
    theta = np.interp(fraction * length[-1], length, t)
    z = complex(e.cx, e.cy) + (e.rx * np.cos(theta) + 1j * e.ry * np.sin(theta)) * np.exp(
        1j * e.angle
    )
    arc = Arc(e)
    authored = np.array([complex(*arc.point(u)) for u in fraction])
    peak = float(np.max(np.abs(z - authored)))
    if peak > 0.0021:
        raise ValueError(f"{name}: unexpected position difference {peak}")
    return dict(
        name=name,
        rx=e.rx,
        ry=e.ry,
        max_point_error=peak,
        length_error=abs(arc.length - float(length[-1])),
    )


def run(folder):
    cases = list(orbit.read_rings().items())
    plain = sketch.geometry_only(koi.SOURCE.read_bytes())
    cases.extend(
        (n, e) for n, e in svg.parse(plain, (1080, 675)).items() if isinstance(e, svg.Ellipse)
    )
    cases.append(("orbit", svg.parse(orbit.orbit_svg(38), orbit.SIZE)["orbit"]))
    rows = [check(name, e) for name, e in cases]
    project.write_json(folder / "geometry.json", dict(ellipses=rows, steps=STEPS, probes=PROBES))
    print(
        len(rows), "ellipses,", max(e["max_point_error"] for e in rows), "px max at sampled points"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    run(p.parse_args().folder)
