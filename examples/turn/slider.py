"""Single-file lossless comparison, independent of video and the review directory."""

import argparse
import base64
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin.analysis.page import write_slider

from . import frames


def inline(path, expected):
    out = io.BytesIO()
    with Image.open(path) as im:
        im.save(out, "WEBP", lossless=True, method=1, exact=True)
    with Image.open(out) as encoded:
        if frames.digest(np.asarray(encoded.convert("RGBA"))) != expected:
            raise ValueError(f"lossless encoding failed for {path}")
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def build(folder):
    info = json.loads((folder / "study.json").read_text("utf8"))
    pairs = []
    for degrees in (9, 12, 6, 3, 0, -3, -6, -9, -12):
        a, b = (frames.name(mode, degrees) for mode in frames.MODES)
        ra, rb = info[a]["retained"], info[b]["retained"]
        text = f"眼神光影响保留量　二维 {ra:.2%}　白模 {rb:.2%}。按撤掉四笔反光后的像素差总量计算。"
        pairs.append(
            dict(
                name=f"转头 {degrees:+}°" if degrees else "起始稿",
                left="纯二维",
                a=a,
                right="局部白模",
                b=b,
                note=text,
            )
        )
    for m, title in (("volume", "局部白模"), ("flat", "纯二维")):
        pairs.append(
            dict(
                name=f"左右转向 · {title}",
                left="向左 12°",
                a=frames.name(m, -12),
                right="向右 12°",
                b=frames.name(m, 12),
                note="对照同一方法的两个转向，角度以起始画稿为零点。",
            )
        )
    with Image.open(folder / "stills" / "rest.png") as image:
        size = image.size
    write_slider(
        folder / "slider.html",
        size=size,
        pairs=pairs,
        start="eye",
        title="画皮 · 守岸人转头对照",
        assets={k: inline(folder / "stills" / (k + ".png"), v["sha256"]) for k, v in info.items()},
        regions=[
            dict(key="eye", title="眼神光与发束", box=[413, 430, 742, 706]),
            dict(key="cheek", title="颊侧投影", box=[414, 592, 755, 867]),
            dict(key="head", title="整个头部", box=[248, 98, 1197, 1110]),
            dict(key="rim", title="帽沿与发际", box=[375, 185, 864, 578]),
            dict(key="chin", title="下颌与颈饰", box=[450, 680, 1038, 1085]),
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
