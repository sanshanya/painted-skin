"""Change one coordinate of one Bézier handle. No scores authored in this file."""

import argparse
from pathlib import Path

from painted_skin import guides, project, series, sketch

SOURCE = Path(__file__).with_name("koi.svg")
HANDLES = (252, 144, 171, 198, 225, 279, 306, 333, 360)


def change(data, x):
    old = b"C252 306 315 139"
    if data.count(old) != 1:
        raise ValueError("gold handle not found")
    return data.replace(old, f"C{x} 306 315 139".encode("ascii"))


def variants(folder):
    data = SOURCE.read_bytes()
    size, base, origins = sketch.decode(data)
    gold = {uid for uid, name in origins.items() if name == "gold"}
    for i, x in enumerate(HANDLES):
        new = change(data, x)
        file = folder / f"{i:02}.svg"
        file.write_bytes(new)
        dims, events, links = sketch.decode(new)
        if size != dims or origins != links:
            raise ValueError("structure changed")
        plan = series.patch_between(base, events)
        if (i and {p["id"] for p in plan} != gold) or any(
            set(p["values"]) != {"control_points"} for p in plan
        ):
            raise ValueError("unintended brush change")
        if any(
            [p[2:] for p in a.get("control_points", [])]
            != [p[2:] for p in b.get("control_points", [])]
            for a, b in zip(base, events)
        ):
            raise ValueError("pressure changed")
        yield (
            dict(
                label="原稿" if not i else f"横坐标 {x}",
                x=x,
                note="只改丹鲤脊线的第一根手柄。胸鳍随鳍根转向，鳞纹沿脊线展开。",
                guide=file.name,
                source=project.digest(file),
                **guides.counts(base, events),
            ),
            events,
        )


def build(directory):
    directory.mkdir(parents=True, exist_ok=False)
    folder = directory / "guides"
    folder.mkdir()
    series.save(
        directory / "editions",
        (1080, 675),
        "洄 · 一笔定势",
        variants(folder),
        focus=[337, 279],
        groups=[
            ["丹鲤", ["gold_veil", "gold"]],
            ["银鲤", ["pearl_veil", "pearl"]],
            ["水月", ["pool", "disk", "goldleaf"]],
        ],
        landmarks=[["鳃盖", 337, 279], ["鳍根", 369, 239], ["鳞光", 482, 125], ["月轮", 540, 337]],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    build(p.parse_args().directory)
