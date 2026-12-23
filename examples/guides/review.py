"""Package the three inspected experiments as a local, static comparison."""

import argparse
import base64
import json
from pathlib import Path

from painted_skin import sketch, svg

from . import eyes

HERE = Path(__file__).parent


def diagram(file, keys):
    root = svg.tree(file.read_bytes())
    return [
        {k: v for k, v in el.attrib.items() if k in {"cx", "cy", "rx", "ry", "transform", "d"}}
        for el in root
        if el.get("id") in keys
    ]


def embed(folder, meta, doc, *, portable=False):
    def payload(name):
        return base64.b64encode((folder / name).read_bytes()).decode("ascii")

    assets = {}
    for name in ("koi", "eyes", "orbit"):
        for i, view in enumerate(meta[name]["views"]):
            key = f"{name}/guides/{view['guide']}"
            assets[key] = payload(key)
            if name == "koi":
                key = f"koi/lines/{view['guide']}"
                assets[key] = payload(key)
            if i:
                directory = "stills" if name == "eyes" else "editions/plans"
                key = f"{name}/{directory}/{i:02}.json"
                assets[key] = payload(key)
            if portable:
                directory = "stills" if name == "eyes" else "webgpu/stills"
                key = f"{name}/{directory}/{i:02}.png"
                assets[key] = payload(key)
    for key in ("eyes/combined.json", "eyes/iris-layers.json"):
        assets[key] = payload(key)
    if portable:
        for key in ("eyes/stills/original.png", "eyes/check-xy-only/full.png"):
            assets[key] = payload(key)
        doc = doc.replace(
            "所有画稿、基准文件和复现命令见同目录的 README.md。",
            "这份单文件内含重放图、线稿和修改计划。逐笔检查器见完整研究包。",
        )
    data = json.dumps(
        dict(**meta, portable=portable, assets=assets),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    return doc.replace("<!--DATA-->", data)


def build(folder, portable=None):
    meta = {}
    for name, keys in [
        ("koi", {"gold"}),
        ("orbit", {"orbit"}),
        ("eyes", {"left", "right", "lock"}),
    ]:
        root = folder / name
        source = root / ("editions/series.json" if name == "koi" else "proof.json")
        info = json.loads(source.read_text(encoding="utf8"))
        info["geometry"] = [diagram(root / "guides" / v["guide"], keys) for v in info["views"]]
        meta[name] = info
    doc = (HERE / "review.html").read_text(encoding="utf8")
    doc = doc.replace("/*STYLE*/", (HERE / "review.css").read_text(encoding="utf8"))
    doc = doc.replace("/*SCRIPT*/", (HERE / "review.js").read_text(encoding="utf8"))
    for name in ("iris-layers.json", "iris-check.json"):
        (folder / "eyes" / name).write_bytes((eyes.FOLDER / name).read_bytes())
    lines = folder / "koi/lines"
    lines.mkdir(exist_ok=True)
    for view in meta["koi"]["views"]:
        source = folder / "koi/guides" / view["guide"]
        (lines / source.name).write_bytes(sketch.geometry_only(source.read_bytes()))
    (folder / "README.md").write_bytes((HERE / "delivery.md.in").read_bytes())
    (folder / "index.html").write_text(embed(folder, meta, doc), encoding="utf8")
    if portable:
        if portable.resolve() == (folder / "index.html").resolve() or portable.suffix != ".html":
            raise ValueError("use a distinct .html file for the portable page")
        portable.write_text(embed(folder, meta, doc, portable=True), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--portable", type=Path, help="also export a self-contained comparison HTML"
    )
    args = parser.parse_args()
    build(args.folder, args.portable)
