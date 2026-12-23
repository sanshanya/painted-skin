"""Package the two movies, exact geometry and independent CPU pairs into one page."""

import argparse
import base64
import json
from pathlib import Path

from .swim import Pond, read_scene
from .volume import sample_model

WEB = Path(__file__).parent


def package(folder, out):
    def load(path):
        return json.loads((folder / path).read_text(encoding="utf8"))

    report = load("render.json")
    tests = load("test/stills.json")
    edit = load("test/direction.json")
    rig = load("rig.json")
    frames = []
    for line in (folder / "frames.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        if row["frame"] != len(frames):
            raise ValueError("unordered frame records")
        frames.append(
            [row["dabs"], round(max(v["max_refraction"] for v in row["geometry"].values()), 2)]
        )
    if (
        not report["full_loop"]
        or len(rig) != report["frames"]
        or len(frames) != len(rig)
        or len(edit["frames"]) != edit["stop_exclusive"] - edit["start"]
    ):
        raise ValueError("incomplete render or comparison")
    data = dict(rig=rig, stats=report, edit=edit, tests=tests, frames=frames)
    for tag in ("parity", "reverse"):
        path = folder / (tag + ".json")
        if path.is_file():
            result = load(tag + ".json")
            if tag == "parity":
                result["frames"] = len(result["frames"])
            data[tag] = result
    scene = Pond()
    if scene.config != read_scene(folder / "settings.json"):
        raise ValueError("review needs the same settings as the spatial preview")
    # Older reports stored the selected geometry but omitted its label.
    for pose in rig:
        for name, body in scene.bodies.items():
            pose[name]["selected"].setdefault("id", body.probe)
    template = (WEB / "review.html").read_text(encoding="utf8")
    for marker, extension in (("STYLE", "css"), ("SCRIPT", "js")):
        source = "\n".join(
            (WEB / f"{name}.{extension}").read_text(encoding="utf8")
            for name in ("volume", "review")
        )
        template = template.replace(f"/*{marker}*/", source)
    lead, end = template.split("<!--RESOURCES-->")
    files = {"full": folder / "film-1080p.mp4", "pair": folder / "test/paired.mp4"}
    for tag in ("tail", "light", "wake", "bend"):
        for side in "ab":
            files[tag + side] = folder / f"test/{tag}-{side}.png"
    with out.open("x", encoding="utf8") as dest:
        dest.write(lead)
        dest.write('<script id="volumeRecord" type="application/json">')
        dest.write(
            json.dumps(sample_model(scene), allow_nan=False, separators=(",", ":")).replace(
                "<", r"\u003c"
            )
        )
        dest.write("</script>\n")
        dest.write('<script id="record" type="application/json">')
        dest.write(json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c"))
        dest.write("</script>\n")
        for name, file in files.items():
            dest.write(f'<script id="asset-{name}" type="application/octet-stream">')
            with file.open("rb") as src:
                for chunk in iter(lambda: src.read(3 * 65536), b""):
                    dest.write(base64.b64encode(chunk).decode("ascii"))
            dest.write("</script>\n")
        dest.write(end)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    package(args.movie, args.out or args.movie / "index.html")
