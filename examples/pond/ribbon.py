"""Second subject. Drive any one open SVG brush guide with a traveling bend."""

import argparse
from math import tau
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project, sketch
from painted_skin.motion import Ribbon, Spine, smooth
from src.engine import Canvas

EXAMPLE = Path(__file__).parents[1] / "guides/nib.svg"


class Sway:
    def __init__(self, source=EXAMPLE, guide="spine", amplitude=0.35):
        self.size, self.original, _, arcs, profiles = sketch.structure(Path(source).read_bytes())
        self.binding = Ribbon(guide, profiles)
        arc = arcs[guide]
        if arc.guide.closed:
            raise ValueError("this example bends an open path")
        self.u = (np.arange(256) + 0.5) / 256
        self.rest = np.unwrap(np.angle([complex(*arc.frame(s)[1][:, 0]) for s in self.u]))
        self.origin = complex(*arc.point(0))
        self.length = arc.length
        self.amplitude = amplitude

    def pose(self, phase):
        wave = np.sin(tau * ((phase % 1) - 0.83 * self.u))
        angle = self.rest + self.amplitude * smooth(0, 0.75, self.u) * wave
        curve = Spine(self.origin, 0, self.length, angle)
        return self.binding.write(self.original, self.binding.place(curve))


def animation(path, sway, pad=24):
    if path.exists():
        raise FileExistsError(path)
    size = tuple(v + 2 * pad for v in sway.size)
    frames = []
    for i in range(75):
        draft = sway.pose(i / 75)
        padded = [
            dict(
                e, control_points=[[x + pad, y + pad, *tail] for x, y, *tail in e["control_points"]]
            )
            if e["op"] == "stroke"
            else e
            for e in draft
        ]
        score, _, _ = project.compile_score(padded, size)
        with Canvas(*size) as canvas:
            canvas.apply_events(score)
            frames.append(Image.fromarray(canvas.composite()).copy())
    path.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        path,
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        loop=0,
        duration=40,
        lossless=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--svg", type=Path, default=EXAMPLE)
    parser.add_argument("--guide", default="spine")
    parser.add_argument("--angle", type=float, default=0.35, help="wave amplitude in radians")
    parser.add_argument("--padding", type=int, default=24)
    args = parser.parse_args()
    animation(args.out, Sway(args.svg, args.guide, args.angle), args.padding)
