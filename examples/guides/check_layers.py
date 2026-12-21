"""Compare editor pixels with independent, full libmypaint replays."""

import argparse
import base64
import io
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project, sketch
from painted_skin.curve_studio import Editor

from . import eyes, koi
from .verify import difference, image


def compare(editor, folder, indices, inline):
    measurements = []
    for index in indices:
        raw = (folder / f"guides/{index:02}.svg").read_bytes()
        target = editor.read_guides(sketch.geometry_only(raw) if inline else raw)
        frame = editor.frame(target)
        blob = base64.b64decode(frame["picture"].split(",", 1)[1])
        with Image.open(io.BytesIO(blob)) as f:
            actual = np.asarray(f.convert("RGBA"))
        expected = image(folder / ("webgpu" if inline else "") / f"stills/{index:02}.png")
        diff = difference(actual, expected)
        info = dict(
            index=index,
            ms=frame["ms"],
            strokes=frame["strokes"],
            edits=len(frame["plan"]),
            layers=frame["layers"],
            difference=diff,
        )
        print(folder.name, info, flush=True)
        if diff["pixels"]:
            raise ValueError("preview mismatch")
        measurements.append(info)
    return measurements


def check(root):
    fish = Editor(koi.SOURCE)
    portrait = Editor(eyes.REST, base=root / "eyes/depth", links=eyes.LINKS)
    benchmark = dict(
        koi=compare(fish, root / "koi", [*range(9), 0], True),
        eyes=compare(portrait, root / "eyes", [*range(6), 0], False),
    )
    project.write_json(root / "layers.json", benchmark)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    check(parser.parse_args().folder)
