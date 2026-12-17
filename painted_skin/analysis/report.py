"""Generate repeatable, read-only queues for an artist or a language model."""

import hashlib
import json
import math
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from .detector import POLARITY, SCALES, TYPES, as_rgb, blur, luma, scan
from .groups import group
from .match import organise, reclassify
from .support import additional

FAMILIES = {
    "spot": "点状",
    "ridge": "窄带",
    "soft": "柔光和软影",
    "contact": "贴近轮廓",
    "shift": "偏位",
    "surplus": "多出或过强",
    "border": "交界与明度",
    "uncertain": "微弱待核",
    "signal": "邻域复查",
}
QUEUES = {
    "absent": "漏画或形状不符",
    "offset": "偏位",
    "extra": "成画多出或偏强",
    "edge": "交界待核",
}
LEVELS = {
    "primary": "局部反差明确",
    "attached": "贴近强边",
    "boundary": "底色或交界干扰",
    "faint": "微弱证据",
    "signal": "仅明暗差有起伏",
}
COURSES = {"faded": "曾有反差，后来减弱", "unformed": "四次取样都很弱", "partial": "其余反差变化"}
CHECKPOINTS = ("early", "middle", "late", "painting")


def dump(path, obj, lines=False):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(path.suffix + ".tmp")

    def compact(o):
        return json.dumps(o, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    with tmp.open("w") as stream:
        for item in obj if lines else (obj,):
            stream.write(compact(item) + "\n")
    tmp.replace(path)


def rgb(path):
    with Image.open(path) as im:
        if ("A" in im.getbands() or "transparency" in im.info) and im.convert("RGBA").getextrema()[
            3
        ][0] != 255:
            raise ValueError("fully composited RGB images required")
        return np.array(im.convert("RGB"))


def fingerprint(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def counts(rows):
    return dict(
        total=len(rows),
        **{
            k: dict(Counter(q[k] for q in rows))
            for k in ("kind", "polarity", "band", "family", "evidence", "queue")
        },
    )


def select_batch(rows, n=36, separation=66):
    """First-pass set, never the source of the total count or the validation."""
    if n < 0 or separation < 0:
        raise ValueError("bad batch limits")
    if not n:
        return []
    batch = []
    for q in rows:
        if not q["focus"]:
            continue
        if any(math.dist(q["point"], v["point"]) < separation for v in batch):
            continue
        batch.append(q)
        if len(batch) >= n:
            break
    return batch


def annotate(rows, areas, size):
    w, h = size
    for name, box in areas.items():
        if len(box) != 4 or not all(type(v) is int for v in box):
            raise ValueError(name)
        x, y, r, b = box
        if not (0 <= x < r <= w and 0 <= y < b <= h):
            raise ValueError(name)
    names = sorted(areas, key=lambda v: (areas[v][2] - areas[v][0]) * (areas[v][3] - areas[v][1]))
    for q in rows:
        x, y = q["point"]
        q["areas"] = [
            v
            for v in names
            if areas[v][0] <= x < areas[v][2]
            and areas[v][1] <= y < areas[v][3]
            and list(areas[v]) != [0, 0, w, h]
        ]


def detect(reference, image, areas=None, stage="finish", progress=None):
    """Return grouped candidates and the independent ungrouped measurement table.

    Region names enter only after the scan, classification and ranking finish.
    """
    a, b = as_rgb(reference), as_rgb(image)
    evidence = scan(a, b, stage, progress)
    rows, index = group(a, b, evidence)
    reclassify(a, b, rows)
    organise(rows)
    supplement = additional(a, b, rows, stage)
    for q in evidence["candidates"]:
        q["group"] = index[q["id"]]
    annotate(rows + supplement, areas or {}, evidence["size"])
    for q in rows:
        x, y = q["point"]
        q["reference"] = a[y, x].tolist()
        q["painting"] = b[y, x].tolist()
    batch = select_batch(rows)
    for i, q in enumerate(batch, 1):
        q["batch"] = i
    doc = dict(
        format=2,
        size=evidence["size"],
        stage=stage,
        scales=evidence["scales"],
        images=dict(reference=fingerprint(a), painting=fingerprint(b)),
        areas=areas or {},
        sites=evidence["total"],
        groups=counts(rows),
        signals=counts(supplement),
        supplement=supplement,
        focus=counts([q for q in rows if q["focus"]]),
        batch=counts(batch),
        findings=rows,
    )
    return doc, evidence


def timeline(q):
    """Describe only the sampled values. Never infer object identity or cause."""
    samples = q.get("profiles", {})
    if q["queue"] != "absent" or not {"reference", *CHECKPOINTS} <= samples.keys():
        return None
    ref = samples["reference"][3]
    if ref <= 0:
        return None
    trace = [samples[k][3] for k in CHECKPOINTS]
    peak = max(trace[:-1])
    if peak >= 0.67 * ref and trace[-1] < 0.55 * ref and peak - trace[-1] >= max(5.0, 0.25 * ref):
        # Report an observed interval, not the stage at which an object was painted.
        start = trace.index(peak)
        j = max(range(start, len(trace) - 1), key=lambda i: trace[i] - trace[i + 1])
        return dict(
            kind="faded",
            from_stage=CHECKPOINTS[j],
            to_stage=CHECKPOINTS[j + 1],
            before=trace[j],
            after=trace[j + 1],
        )
    return dict(kind="unformed" if max(trace) < max(2.0, 0.25 * ref) else "partial")


def compare_sites(doc, images):
    """Fixed positions, signed direction and fixed shoulders for each version.

    Also store centre vs two shoulders as a signed, continuous number. This
    does not lose negative evidence by clamping an opposite ridge to zero.
    """
    w, h = doc["size"]
    rows = doc["findings"] + doc.get("supplement", [])
    doc["frames"] = list(images)
    doc["frame_sha256"] = {}
    doc.pop("courses", None)
    x, y = np.int32([q["point"] for q in rows]).reshape(-1, 2).T
    dx, dy = np.int32([q["axis"] for q in rows]).reshape(-1, 2).T
    signs = np.float32([1 if q["polarity"] == "light" else -1 for q in rows])
    scales = np.int32([q["radius"] for q in rows])
    for q in rows:
        q["profiles"] = {}
        for k in ("change", "course", "profile_error"):
            q.pop(k, None)
    for key, im in images.items():
        a = as_rgb(rgb(im) if isinstance(im, (str, Path)) else im)
        if a.shape[:2] != (h, w):
            raise ValueError("images must have identical dimensions")
        doc["frame_sha256"][key] = fingerprint(a)
        if key in doc["images"] and doc["frame_sha256"][key] != doc["images"][key]:
            raise ValueError("scan and comparison input differ")
        if not rows:
            continue
        full = luma(a)
        for r, s in SCALES:
            j = np.flatnonzero(scales == r)
            if not len(j):
                continue
            z = blur(full, s)
            center = z[y[j], x[j]]
            u = z[y[j] - dy[j], x[j] - dx[j]]
            v = z[y[j] + dy[j], x[j] + dx[j]]
            signed = np.minimum((center - u) * signs[j], (center - v) * signs[j])
            for i, vals in zip(j, np.stack([u, center, v, signed], 1)):
                rows[i]["profiles"][key] = [round(float(t), 2) for t in vals]
    for q in rows:
        table = q["profiles"]
        if not {"reference", "painting"} <= table.keys():
            continue
        base = table["reference"][3]
        error = abs(base - table["painting"][3])
        q["profile_error"] = round(error, 2)
        if "previous" in table:
            q["change"] = round(error - abs(base - table["previous"][3]), 2)
        course = timeline(q)
        if course:
            q["course"] = course
    if {"reference", *CHECKPOINTS} <= images.keys():
        doc["courses"] = dict(
            Counter(q["course"]["kind"] for q in rows if q["focus"] and "course" in q)
        )


def model_record(q):
    """Compact signed evidence; no image or pixel field can become a stroke."""
    out = {
        k: q[k]
        for k in (
            "id",
            "rank",
            "point",
            "box",
            "radius",
            "axis",
            "family",
            "polarity",
            "kind",
            "evidence",
            "source",
            "observed",
            "match",
            "width",
            "deficit",
            "difference",
            "reference",
            "painting",
            "areas",
            "core",
            "coarse",
            "context",
            "change",
            "influence",
            "course",
            "focus",
            "batch",
            "signals",
            "support",
            "variation",
            "floor",
            "correction",
            "codec",
            "recheck",
        )
        if k in q
    }
    if q["kind"] == "signal":
        out["diagnosis"] = (
            "成画局部偏暗" if q["correction"] == 1 else "成画局部偏亮"
        ) + " · 仅邻域证据"
    else:
        out["diagnosis"] = POLARITY[q["polarity"]] + " · " + TYPES[q["kind"]]
    out["profile"] = {k: v[3] for k, v in q.get("profiles", {}).items()}
    return out


def generate(ref, art, out, version=None, previous=None, stage="finish", areas=None, stages=None):
    out = Path(out)
    a, b = rgb(ref), rgb(art)
    start = time.monotonic()

    def progress(row):
        print(
            "radius",
            row["radius"],
            row["before_suppression"],
            round(time.monotonic() - start, 2),
            flush=True,
        )

    doc, raw = detect(a, b, areas, stage, progress)
    doc["version"] = version
    images = {"reference": a}
    if previous:
        images.update(previous=previous)
    images.update(stages or {})
    images.update(painting=b)
    compare_sites(doc, images)
    from .jpeg import inspect

    inspect(doc, ref, art, a, b)
    dump(out / "sites.jsonl", raw.pop("candidates"), True)
    del raw
    dump(out / "analysis.json", doc)
    save_queues(out, doc)
    print(
        "groups", doc["groups"]["total"], "focus", doc["focus"], "batch", doc["batch"], flush=True
    )
    return doc


def save_queues(out, doc):
    rows = doc["findings"]
    for key in ("batch", "focus"):
        dump(out / (key + ".jsonl"), [model_record(q) for q in rows if q.get(key)], True)
    dump(out / "signals.jsonl", [model_record(q) for q in doc.get("supplement", [])], True)
    if "courses" in doc or (out / "faded.jsonl").exists():
        marked = [q for q in rows if q.get("focus") and q.get("course", {}).get("kind") == "faded"]
        dump(out / "faded.jsonl", [model_record(q) for q in marked], True)


def build_report(
    reference,
    candidate,
    out,
    baseline=None,
    stage="finish",
    areas=None,
    checkpoints=None,
    project=None,
    probes=None,
):
    """Analyse aligned frames without requiring a project, engine or native library."""
    from .page import package

    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"choose a fresh report directory: {out}")
    stages = {}
    if checkpoints:
        if len(checkpoints) != 3:
            raise ValueError("expected three earlier frames in chronological order")
        stages = dict(zip(CHECKPOINTS[:-1], checkpoints))
    doc = generate(
        reference, candidate, out, previous=baseline, stage=stage, areas=areas, stages=stages
    )
    if project:
        from .probe import link

        link(doc, project, probes)
        dump(out / "analysis.json", doc)
        save_queues(out, doc)
    package(out, reference, candidate, baseline, stages=stages)
    return doc
