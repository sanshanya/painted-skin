"""Attach measured effects from one fresh blank-canvas replay per selected ID."""

from pathlib import Path
from tempfile import TemporaryDirectory

from ..project import load, render
from .detector import luma
from .report import fingerprint, rgb


def link(doc, project, ids):
    strokes = {e["id"]: e for e in load(project)[1] if e["op"] == "stroke"}
    if len(set(ids)) != len(ids) or set(ids) - strokes.keys():
        raise ValueError("probes must be distinct stroke IDs from this project")
    rows = doc["findings"] + doc["supplement"]
    for q in rows:
        q["influence"] = []
    with TemporaryDirectory() as folder:
        root = Path(folder)
        render(project, root / "full")
        pixels = rgb(root / "full/final.png")
        if (
            list(pixels.shape[1::-1]) != list(doc["size"])
            or fingerprint(pixels) != doc["images"]["painting"]
        ):
            raise ValueError("candidate must match the complete project replay")
        base = luma(pixels)
        for i, uid in enumerate(ids):
            out = root / str(i)
            render(project, out, omit=[uid])
            trial = luma(rgb(out / "final.png"))
            for q in rows:
                x, y = q["point"]
                dx, dy = q["axis"]
                sign = 1 if q["polarity"] == "light" else -1

                def relief(frame):
                    z = sign * float(frame[y, x])
                    return z - max(
                        sign * float(frame[y - dy, x - dx]), sign * float(frame[y + dy, x + dx])
                    )

                center = float(base[y, x] - trial[y, x])
                contrast = relief(base) - relief(trial)
                if abs(center) + abs(contrast) > 0.001:
                    e = strokes[uid]
                    q["influence"].append(
                        dict(
                            id=uid,
                            stage=e.get("stage", "paint"),
                            layer=e["layer"],
                            intent=e.get("intent", ""),
                            center=round(center, 3),
                            contrast=round(contrast, 3),
                        )
                    )
    for q in rows:
        q["contributor_count"] = len(q["influence"])
    doc["witness"] = dict(tested=ids)
