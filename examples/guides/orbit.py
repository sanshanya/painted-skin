"""Geometry, depth and light as independent variables in the brass orbit."""

import argparse
from pathlib import Path
from xml.etree import ElementTree as ET

from examples.orrery.compose import GUIDES, SIZE, Drawing, read_rings
from painted_skin import series, svg

# Same sun and same palette. A depth flip deliberately keeps the same SVG.
VARIANTS = (
    ("初升", None, False, False, "保留原作的斜环，观察它与月缘之间的空隙。"),
    ("穿月", 38, False, False, "只改短半轴。远弧在月背消失，近弧经过月面下半部。"),
    ("翻面", 38, True, False, "沿用穿月的 SVG，反过来指定前后关系。观察月面上半部。"),
    ("锁色", 38, False, True, "保留穿月的路径和旧版颜色。用它和穿月对照，单独检验受光。"),
    ("掠月", 68, False, False, "让内沿擦过月缘。看圆环厚度怎样影响交叠。"),
    ("舒展", 158, False, False, "短半轴加大，铆钉和金属亮边跟随轮廓。"),
)


def orbit_svg(ry):
    if ry is None:
        return GUIDES.read_bytes()
    root = ET.fromstring(GUIDES.read_bytes())
    root.find(f"{svg.NS}ellipse[@id='orbit']").set("ry", str(ry))
    ET.register_namespace("", svg.NS[1:-1])
    return ET.tostring(root, encoding="utf8", xml_declaration=False) + b"\n"


def views(directory):
    base = None
    for i, (name, ry, reverse, freeze, note) in enumerate(VARIANTS):
        path = directory / f"{i:02}.svg"
        path.write_bytes(orbit_svg(ry))
        guides = read_rings(path)
        events = Drawing(-1, rings=guides, reverse_orbit=reverse).paint()
        if base is None:
            base = events
        if freeze:
            for e, original in zip(events, base):
                if "color" in e:
                    e["color"] = original["color"]
        yield (
            dict(
                label=name,
                note=note,
                ry=guides["orbit"].ry,
                reverse=reverse,
                freeze=freeze,
                guide=path.name,
            ),
            events,
        )


def build(out):
    out.mkdir(parents=True, exist_ok=False)
    folder = out / "guides"
    folder.mkdir()
    series.save(
        out / "editions",
        SIZE,
        "潮汐仪 · 一条椭圆",
        views(folder),
        focus=[662, 354],
        landmarks=[["月前", 662, 354], ["月后", 624, 288], ["铆钉", 872, 213]],
        groups=[
            ["远弧", ["far"]],
            ["近弧", ["near"]],
            ["月体", ["sphere"]],
            [
                "环境与铅垂",
                [
                    "sky",
                    "cloud",
                    "land",
                    "corona",
                    "filaments",
                    "sea",
                    "waves",
                    "shine",
                    "cliff",
                    "traveler",
                    "reed",
                    "birds",
                ],
            ],
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
