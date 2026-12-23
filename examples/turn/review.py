"""Package the full-resolution inspection page for offline file:// playback."""

import argparse
import json
from pathlib import Path


def build(folder, fps=60):
    here = Path(__file__).parent
    data = {
        k: json.loads((folder / (k + ".json")).read_text("utf8"))
        for k in ("study", "ablation", "mesh", "keys")
    }
    data["fps"] = fps
    data["files"] = {
        name: caption
        for name, caption in {
            "three-keys.zip": "独立三稿复画包",
            "research.zip": "完整实验源码",
            "shadow.json": "投影单笔",
            "continuity.json": "连续转角",
            "crossings.json": "回摆两次经过",
            "crossings.png": "回摆对照图",
            "native.json": "画布核对",
            "frame-check.json": "逐帧核对",
            "encoded.json": "视频解码",
            "cost.json": "控制点耗时",
            "depth.json": "眼球深度",
            "sensitivity.json": "替代脸形与光位",
            "验收记录.md": "验收记录",
        }.items()
        if (folder / name).is_file()
    }
    for name in ("swing", "continuity", "depth", "shadow", "crossings", "sensitivity"):
        path = folder / (name + ".json")
        if path.exists():
            obj = json.loads(path.read_text("utf8"))
            if name == "swing":
                obj = [row["offset"] for row in obj]
            data[name] = obj
    page = (here / "review.html").read_text("utf8")
    for name, body in {
        "__STUDY_DATA__": json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
        "__MESH_JS__": (here / "relief.js").read_text("utf8"),
        "__CONTROLS_JS__": (here / "controls.js").read_text("utf8"),
    }.items():
        if page.count(name) != 1:
            raise ValueError("unexpected review template")
        page = page.replace(name, body)
    (folder / "index.html").write_text(page, encoding="utf8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--fps", type=int, default=60)
    build(**vars(cli.parse_args()))
