"""Create a self-contained viewer and contact sheet of the automatic queue."""

import base64
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .detector import BANDS, POLARITY, TYPES
from .jpeg import LABELS
from .report import (
    COURSES,
    FAMILIES,
    LEVELS,
    QUEUES,
    fingerprint,
    rgb,
)


def font(size):
    for p in (
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def asset(path):
    # Embed the original JPEG/PNG bytes, never a scaled preview.
    path = Path(path)
    with Image.open(path) as im:
        fmt = im.format
        if fmt not in ("JPEG", "PNG") or im.getexif().get(274, 1) != 1:
            f = io.BytesIO()
            im.convert("RGB").save(f, format="PNG", exif=b"")
            raw = f.getvalue()
            fmt = "PNG"
        else:
            raw = path.read_bytes()
    return "data:image/" + fmt.lower() + ";base64," + base64.b64encode(raw).decode("ascii")


def sheet(doc, images, file, skip=0):
    batch = [q for q in doc["findings"] if q.get("batch")][skip : skip + 12]
    stride, step = 430, 234
    canvas = Image.new("RGB", (3 * stride + 52, 125 + step * ((len(batch) + 2) // 3)), "#111824")
    d = ImageDraw.Draw(canvas)
    d.text((30, 18), "细部光影    /    自动筛查", font=font(26), fill="#f4f8fc")
    d.text(
        (31, 63),
        "每组左侧为原画，右侧为成画。短线指向测量中心，数值为相对两侧的局部反差。",
        font=font(16),
        fill="#aab9ce",
    )
    if not batch:
        d.text((750, 35), "没有符合优先条件的候选", font=font(18), fill="#e8b657")
    for i, q in enumerate(batch):
        x, y = q["point"]
        col = "#ffcf7a" if q["polarity"] == "light" else "#8fd6ff"
        left, top = 30 + (i % 3) * stride, 102 + (i // 3) * step
        title = f"{q['batch']:02d}   {POLARITY[q['polarity']]}  ·  {TYPES[q['kind']]}"
        d.text((left, top), title, font=font(17), fill=col)
        d.text((left + 404, top + 1), f"({x}, {y})", anchor="ra", font=font(15), fill="#afbfcb")
        for j, frame in enumerate(images):
            X, Y = left + 204 * j, top + 33
            crop = frame.crop((x - 37, y - 28, x + 38, y + 29))
            patch = crop.resize((200, 152), Image.Resampling.BICUBIC)
            canvas.paste(patch, (X, Y))
            for sign in [-1, 1]:
                for width, color in [(3, "#192333"), (1, col)]:
                    d.line(
                        (X + 100 + sign * 13, Y + 76, X + 100 + sign * 23, Y + 76),
                        fill=color,
                        width=width,
                    )
                    d.line(
                        (X + 100, Y + 76 + sign * 13, X + 100, Y + 76 + sign * 23),
                        fill=color,
                        width=width,
                    )
        d.text(
            (left, top + 193),
            f"{FAMILIES[q['family']]}    {BANDS[q['band']]}反差",
            font=font(14),
            fill="#9eb0c5",
        )
        d.text(
            (left + 403, top + 193),
            f"{q['source']:.1f}  →  {q['observed']:.1f}",
            font=font(15),
            fill="#edf3f6",
            anchor="ra",
        )
    canvas.save(file)


def stage_sheet(doc, files, file):
    """First qualifying example by course and sign, with no named areas."""
    keys = ["reference", "early", "middle", "late", "painting"]
    if not all(k in files for k in keys):
        return
    eligible = [
        q
        for q in doc["findings"]
        if q.get("focus")
        and q.get("course")
        and q.get("codec", {}).get("kind", "stable") == "stable"
    ]
    rows = []
    for tag, label in [
        ("unformed", "四次取样都很弱"),
        ("partial", "已有反差，仍偏弱"),
        ("faded", "曾有反差，后来减弱"),
    ]:
        for sign in ("light", "shadow"):
            subset = [q for q in eligible if q["polarity"] == sign and q["course"]["kind"] == tag]
            if tag == "partial":
                subset = [q for q in subset if q["kind"] == "weak"]
            if tag == "unformed":
                subset = [q for q in subset if q["kind"] == "missing"]
                subset.sort(key=lambda q: (q["family"] != "spot", q["band"] != "medium"))
            if tag == "faded":
                subset.sort(key=lambda q: q["course"]["to_stage"] != "painting")
            if subset:
                rows.append((label, subset[0]))
    if not rows:
        return
    start, step = 246, 229
    size = (219, 145)
    width, height = start + step * 5 + 23, 160 + len(rows) * 198 + 38
    canvas = Image.new("RGB", (width, height), "#101824")
    d = ImageDraw.Draw(canvas)
    white, muted = "#f4f8fc", "#acbed2"
    d.text((29, 20), "细部光影    /    同一位置的反差变化", font=font(27), fill=white)
    d.text(
        (31, 67),
        "每类按规则自动选一处亮部和一处暗部。短线指向中心，数字表示中心相对两侧的亮度反差。",
        font=font(17),
        fill=muted,
    )
    d.text((31, 119), "判断与坐标", font=font(18), fill=muted)
    for i, (label, q) in enumerate(rows):
        col = "#ffcf85" if q["polarity"] == "light" else "#93d6ff"
        y = 154 + i * 198
        d.line((29, y - 7, width - 30, y - 7), fill="#324258", width=1)
        d.text((31, y + 27), POLARITY[q["polarity"]], font=font(23), fill=col)
        d.text((31, y + 68), label, font=font(17), fill=white)
        d.text((31, y + 103), "(%d, %d)" % tuple(q["point"]), font=font(16), fill=muted)
        d.text((31, y + 134), "检测半径  %d px" % q["radius"], font=font(15), fill=muted)
    for j, key in enumerate(keys):
        x = start + j * step
        name = {
            "reference": "原画",
            "early": "早期",
            "middle": "中期",
            "late": "后期",
            "painting": doc.get("version") or "成画",
        }.get(key, "阶段 " + key)
        ink = "#ffdfa6" if j == 0 else "#a2eedc" if key == "painting" else white
        d.text((x + 109, 116), name, font=font(20), anchor="ma", fill=ink)
        with Image.open(files[key]) as frame:
            for i, (_, q) in enumerate(rows):
                y = 154 + i * 198
                cx, cy = q["point"]
                w = max(32, q["radius"] * 3)
                h = round(w * size[1] / size[0])
                crop = frame.crop((cx - w, cy - h, cx + w + 1, cy + h + 1)).convert("RGB")
                canvas.paste(crop.resize(size, Image.Resampling.BICUBIC), (x, y + 6))
                cx, cy = x + 109, y + 78
                col = "#ffcf85" if q["polarity"] == "light" else "#93d6ff"
                for a in (-1, 1):
                    for stroke, tone in ((3, "#172331"), (1, col)):
                        d.line((cx + 14 * a, cy, cx + 24 * a, cy), width=stroke, fill=tone)
                        d.line((cx, cy + 14 * a, cx, cy + 24 * a), width=stroke, fill=tone)
                d.text(
                    (cx, y + 157),
                    f"{q['profiles'][key][3]:.1f}",
                    font=font(19),
                    anchor="ma",
                    fill=ink,
                )
    d.text(
        (31, height - 38),
        "正数越大，所选明暗越明显。负数表示该位置未满足双侧条件。轮廓偏移和覆盖也会改变读数。",
        font=font(16),
        fill=muted,
    )
    canvas.save(file)


def compact(doc):
    keys = (
        "id",
        "rank",
        "batch",
        "point",
        "box",
        "polarity",
        "correction",
        "kind",
        "family",
        "evidence",
        "band",
        "focus",
        "radius",
        "axis",
        "source",
        "observed",
        "width",
        "width_test",
        "coarse",
        "match",
        "distance",
        "deficit",
        "difference",
        "bias",
        "floor",
        "samples",
        "core",
        "areas",
        "change",
        "profiles",
        "reference",
        "painting",
        "context",
        "contributor_count",
        "influence",
        "scales",
        "course",
        "signals",
        "support",
        "variation",
        "codec",
        "recheck",
    )
    rows = doc["findings"] + doc.get("supplement", [])
    result = {
        k: doc[k]
        for k in (
            "version",
            "size",
            "scales",
            "areas",
            "stage",
            "sites",
            "groups",
            "focus",
            "batch",
            "frames",
            "witness",
            "courses",
            "signals",
            "codec",
        )
        if k in doc
    }
    result.update(
        fields=keys,
        rows=[[r.get(key) for key in keys] for r in rows],
        types=dict(TYPES, signal="邻域复查"),
        families=FAMILIES,
        polarities=POLARITY,
        bands=BANDS,
        levels=LEVELS,
        queues=QUEUES,
        courseLabels=COURSES,
        codecLabels=LABELS,
    )
    return result


def write_slider(path, *, size, pairs, regions, assets, start=None, title=None):
    """Use the same portable viewer for a reference or two native replays."""
    slider = Path(__file__).with_name("slider.html").read_text(encoding="utf8")
    payload = dict(pairs=pairs, regions=regions, size=size, assets=assets, start=start, title=title)
    js = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    path.write_text(slider.replace("@DATA@", js.replace("<", r"\u003c")), encoding="utf8")


def package(folder, reference, painting, previous=None, stages=None):
    folder = Path(folder)
    doc = json.loads((folder / "analysis.json").read_text())
    files = {"reference": reference, "painting": painting}
    if previous:
        files["previous"] = previous
    files.update(stages or {})
    images = []
    for key, file in files.items():
        pixels = rgb(file)
        if fingerprint(pixels) != doc["frame_sha256"][key]:
            raise ValueError("the report describes a different frame: " + key)
        if key in ("reference", "painting"):
            images.append(Image.fromarray(pixels))
    for i in range(3):
        if i and i * 12 >= doc["batch"]["total"]:
            break
        file = "first.png" if i == 0 else "batch_" + str(i + 1) + ".png"
        sheet(doc, images, folder / file, i * 12)
    stage_sheet(doc, files, folder / "stages.png")
    data = compact(doc)
    data["imageKeys"] = list(files)
    data["images"] = [asset(f) for f in files.values()]
    pairs = [dict(name="原画", a=0, b=1, right="成画")]
    if previous:
        pairs.append(dict(name="上版", a=2, b=1, right="成画"))
    regions = []
    for q in doc["findings"]:
        if q.get("batch"):
            x, y = q["point"]
            regions.append(
                dict(
                    key=q["id"],
                    title=f"{q['batch']:02d}  {q['id']}",
                    box=[x - 90, y - 80, x + 90, y + 80],
                )
            )
    write_slider(
        folder / "full.html",
        pairs=pairs,
        regions=regions,
        size=doc["size"],
        assets=data["images"][: 2 + bool(previous)],
    )
    template = Path(__file__).with_name("viewer.html").read_text()
    assert template.count("@DATA@") == 1
    js = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False).replace(
        "</", "<\\/"
    )
    tmp = folder / "index.html.tmp"
    tmp.write_text(template.replace("@DATA@", js))
    tmp.replace(folder / "index.html")
    print("viewer", folder, len(js), flush=True)
