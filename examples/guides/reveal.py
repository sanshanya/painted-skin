"""One painted eye under a movable lock. Output ordinary SVG guides and brush projects."""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from painted_skin import guides, project, series, svg

from . import eyes

PLAN = eyes.FOLDER / "reveal-plan.json"
LINKS = eyes.FOLDER / "reveal-links.json"


@dataclass(frozen=True)
class Pose:
    hair: float = 0  # horizontal bend in painting pixels
    blink: float = 0  # upper lid travel toward the lower rim
    light: float = 0  # local key from screen left to screen right

    def __post_init__(self):
        for name, lo, hi in (("hair", -14, 40), ("blink", 0, 1), ("light", 0, 1)):
            x = getattr(self, name)
            if type(x) not in (int, float) or not lo <= x <= hi:
                raise ValueError(f"{name} must be in [{lo}, {hi}]")


VIEWS = (
    ("起稿", Pose()),
    ("遮住眼神光", Pose(24)),
    ("拨开发束", Pose(-12)),
    ("半合", Pose(-12, 0.5)),
    ("闭眼", Pose(-12, 1)),
    ("光从右来", Pose(24, 0, 1)),
    ("发束压过闭眼", Pose(24, 1, 1)),
)


def drawing(size, pose):
    """A few authored relationships for this view, resolved before binding."""
    rest = svg.read(eyes.REST, size)

    def knots(curve):
        a, b = curve.segments
        return np.array([*a, *b[1:]])

    lid = knots(rest["left"])
    shut = knots(svg.path("M460 587 C502 621 542 601 582 593 C620 585 640 584 667 582"))
    lid += (shut - lid) * pose.blink
    lock = knots(rest["lock"])
    lock[2:5, 0] += pose.hair

    # The eraser follows the lid. Ease past the lower rim at the end to clear
    # the bloom. On reopening we always replay the intact iris before erasing.
    aperture = lid + [0, 25 * pose.blink**5]
    cast = lock + [12 - 24 * pose.light, 11]
    rim = lock.copy()
    rim[2:5, 0] += 11 * pose.light
    catch = np.array([[552, 581], [562, 576]]) + np.array([59, -8]) * pose.light

    # Plain paths also work with the standard guide command, with no pose file.
    rows = [f'<svg xmlns="{svg.NS[1:-1]}" viewBox="0 0 {size[0]} {size[1]}" fill="none">']
    for name, color, path in (
        ("left", "#d64444", lid),
        ("opening", "#e59365", aperture),
        ("lock", "#098667", lock),
        ("cast", "#674a89", cast),
        ("rim", "#3f80bb", rim),
        ("catch", "#ec70ad", catch),
    ):
        commands = "ML" if len(path) == 2 else "MC  C  "
        d = " ".join(f"{cmd}{x:.6f} {y:.6f}" for cmd, (x, y) in zip(commands, path))
        rows.append(f'  <path id="{name}" stroke="{color}" d="{d}"/>')
    return ("\n".join(rows) + "\n</svg>\n").encode()


def binding():
    size, original = project.load(eyes.BASE)
    base = project.apply_plan(original, json.loads(PLAN.read_text(encoding="utf8")))
    spec = json.loads(LINKS.read_text(encoding="utf8"))
    return size, guides.Rig(base, svg.parse(drawing(size, Pose()), size), spec)


def build(folder, pose=None):
    """Save a study series, or one self-contained painting at a requested pose."""
    size, rig = binding()
    if pose is not None:
        target = drawing(size, pose)
        result, edits = rig.transfer(svg.parse(target, size))
        project.compile_score(result, size)
        project.save(folder, size, result)
        (folder / "pose.svg").write_bytes(target)
        project.write_json(folder / "pose.json", asdict(pose))
        if edits:
            project.write_json(folder / "plan.json", edits)
        return

    def views():
        for i, (label, state) in enumerate(VIEWS):
            data = drawing(size, state)
            guide = folder / "guides" / f"{i:02}.svg"
            guide.write_bytes(data)
            events, _ = rig.transfer(svg.parse(data, size))
            yield dict(label=label, guide=guide.name, **asdict(state)), events

    folder.mkdir(parents=True, exist_ok=False)
    (folder / "guides").mkdir()
    (folder / "guides/bindings.json").write_bytes(LINKS.read_bytes())
    series.save(folder / "editions", size, "发束与眼睑", views(), focus=[552, 570])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pose", nargs=3, type=float, metavar=("HAIR", "BLINK", "LIGHT"))
    args = parser.parse_args()
    build(args.folder, Pose(*args.pose) if args.pose else None)
