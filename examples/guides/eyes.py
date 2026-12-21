"""Attach the upper lids and one forelock of an existing painting to paths."""

import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from painted_skin import guides, project, series, svg

FOLDER = Path(__file__).parent
BASE = FOLDER.parent / "moon"
REST = FOLDER / "eyes.svg"
LINKS = FOLDER / "eyes.json"
# Left and right refer to the screen. Positive Y lowers the upper eyelid.
VARIANTS = (
    ("原稿", 0, 0, 0, "三条线都放回绑定时的位置。"),
    ("轻抬", -5, -4, 0, "抬高上睑，让虹膜露出更多。观察下睑和瞳孔的位置。"),
    ("垂眸", 9, 8, 0, "上睑向下，睫尖绕根部转向。对照上睑冷光和虹膜的相接处。"),
    ("单侧", 9, 0, 0, "只改画面左眼，另一侧保持原样。"),
    ("发束", 0, 0, 14, "把压在眼前的发绺向右弯，保持发根与发尖。"),
    ("合并", 9, 8, 14, "同时调整眼睑和发绺，交叠仍由原笔序决定。"),
)


def edit(left=0, right=0, lock=0):
    root = ET.fromstring(REST.read_bytes())
    for el in root:
        name = el.get("id")
        delta = {"left": left, "right": right, "lock": lock}[name]
        if not delta:
            continue
        one, two = svg.path(el.get("d")).segments
        pts = [*one, *two[1:]]
        parts = []
        for i, ((x, y), w) in enumerate(zip(pts, (0, 0, 1, 1, 1, 0, 0))):
            if name == "lock":
                x += delta * w
            else:
                y += delta * w
            if i in (0, 1, 4):
                parts.append("M" if not i else "C")
            parts.append(f"{x:g} {y:g}")
        el.set("d", " ".join(parts))
    ET.register_namespace("", svg.NS[1:-1])
    return ET.tostring(root, encoding="utf8", xml_declaration=False) + b"\n"


def binding():
    size, events = project.load(BASE)
    rig = guides.Rig(events, svg.read(REST, size), json.loads(LINKS.read_text(encoding="utf8")))
    return size, rig


def views(directory, size, rig):
    for i, (label, left, right, lock, note) in enumerate(VARIANTS):
        path = directory / f"{i:02}.svg"
        path.write_bytes(edit(left, right, lock))
        variant, _ = rig.transfer(svg.read(path, size))
        yield (
            dict(label=label, note=note, left=left, right=right, lock=lock, guide=path.name),
            variant,
        )


def build(out):
    size, rig = binding()
    out.mkdir(parents=True, exist_ok=False)
    folder = out / "guides"
    folder.mkdir()
    (folder / "bindings.json").write_bytes(LINKS.read_bytes())
    series.save(out / "editions", size, "上睑与发绺", views(folder, size, rig), focus=[581, 555])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
