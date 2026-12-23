"""Test explicit part and visibility expectations by replaying original strokes."""

from collections import Counter
from html import escape

import numpy as np
from PIL import Image

from .. import project
from .occlusion import replay


def validate(spec, size):
    if not isinstance(spec, dict) or set(spec) != {"target", "required", "regions"}:
        raise ValueError("expected target, required and regions")
    target = project.owner_path(spec["target"])
    required = spec["required"]
    if (
        not isinstance(required, list)
        or any(not project.owner_path(p).startswith(target + "/") for p in required)
        or len(set(required)) != len(required)
    ):
        raise ValueError("expected distinct parts under target")
    regions = spec["regions"]
    if not isinstance(regions, dict) or not regions:
        raise ValueError("supply at least one named region")
    for name, rule in regions.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(rule, dict):
            raise ValueError("expected named region")
        box = rule.get("box")
        if not isinstance(box, list) or len(box) != 4 or any(type(i) is not int for i in box):
            raise ValueError(f"{name}: expected integer box")
        x, y, r, b = box
        if not (0 <= x < r <= size[0] and 0 <= y < b <= size[1]):
            raise ValueError(f"{name}: box outside canvas")
        area = (r - x) * (b - y)
        limits = rule.keys() - {"box", "cover"}
        if not limits or limits - {"min_solo", "min_changed", "max_changed", "min_revealed"}:
            raise ValueError(f"{name}: invalid region checks")
        for k in limits:
            if type(rule[k]) is not int or not int(k != "max_changed") <= rule[k] <= area:
                raise ValueError(f"{name}: invalid pixel count for {k}")
        if rule.get("min_changed", 0) > rule.get("max_changed", area):
            raise ValueError(f"{name}: conflicting bounds")
        if ("cover" in rule) != ("min_revealed" in rule):
            raise ValueError(f"{name}: use cover with min_revealed")
        if "cover" in rule:
            cover = project.owner_path(rule["cover"])
            if any((a + "/").startswith(b + "/") for a, b in [(target, cover), (cover, target)]):
                raise ValueError(f"{name}: cover must be separate from target")
    if not any("min_changed" in r or "min_revealed" in r for r in regions.values()):
        raise ValueError("require visible or revealed paint in at least one region")


def changed(a, b):
    # Ignore hidden RGB and downweight straight RGB in nearly transparent pixels.
    def visible(im):
        rgb = im[..., :3].astype(np.uint16)
        return ((rgb * im[..., 3:] + 127) // 255).astype(np.uint8)

    return (a[..., 3] != b[..., 3]) | (visible(a) != visible(b)).any(axis=2)


def inspect_object(source, spec, out):
    size, events = project.load(source)
    validate(spec, size)
    score, _, _ = project.compile_score(events, size)
    target = spec["target"]
    selected = project.object_ids(events, target)
    strokes = [e for e in events if e["op"] == "stroke"]
    rest = {e["id"] for e in strokes} - selected
    missing = [p for p in [target, *spec["required"]] if not project.object_ids(events, p)]
    out.mkdir(parents=True, exist_ok=False)
    project.write_json(out / "spec.json", spec)

    def draw(name, skip):
        rgba, _ = replay(size, score, omit=skip)
        Image.fromarray(rgba).save(out / (name + ".png"))
        return rgba

    full = draw("full", set())
    delta = changed(full, draw("without", selected))
    del full
    ink = draw("solo", rest)[..., 3] > 0
    results = {}
    for name, rule in spec["regions"].items():
        x, y, r, b = rule["box"]
        area = np.s_[y:b, x:r]
        results[name] = dict(solo=int(ink[area].sum()), changed=int(delta[area].sum()))

    covers = dict.fromkeys(rule["cover"] for rule in spec["regions"].values() if "cover" in rule)
    for i, cover in enumerate(covers):
        ids = project.object_ids(events, cover)
        if not ids:
            missing.append(cover)
        # Same pixel must be invisible in context and appear with this cover lifted.
        base = f"lift-{i}"
        lifted = draw(base, ids)
        reveal = changed(lifted, draw(base + "-without", ids | selected)) & ~delta
        del lifted
        for name, rule in spec["regions"].items():
            if rule.get("cover") == cover:
                x, y, r, b = rule["box"]
                results[name].update(revealed=int(reveal[y:b, x:r].sum()), lift=base)

    for name, result in results.items():
        rule = spec["regions"][name]
        result["failed"] = [
            k
            for k in ("min_solo", "min_changed", "min_revealed", "max_changed")
            if k in rule
            and (result[k[4:]] < rule[k] if k.startswith("min_") else result[k[4:]] > rule[k])
        ]
    owned = [e for e in strokes if e["id"] in selected]
    report = dict(
        passed=not missing and not any(r["failed"] for r in results.values()),
        target=target,
        total=len(strokes),
        unassigned=sum("owner" not in e for e in strokes),
        selected=len(owned),
        missing=missing,
        regions=results,
        parts=Counter(e["owner"] for e in owned),
        layers=Counter(e["layer"] for e in owned),
        stages=Counter(e.get("stage", "paint") for e in owned),
        ids=[e["id"] for e in owned],
        source={f: project.digest(source / f) for f in ("canvas.json", "events.jsonl")},
    )
    project.write_json(out / "report.json", report)
    (out / "index.html").write_text(page(size, spec, report), encoding="utf8")
    return report


def page(size, spec, report):
    def grid(box, lift=None):
        x, y, r, b = box
        w, h = r - x, b - y
        files = [("full", "合成"), ("solo", "单独画出"), ("without", "撤掉物件")]
        if lift:
            files += [(lift, "移开遮挡"), (lift + "-without", "同时撤掉两者")]
        return (
            '<div class="grid">'
            + "".join(
                f'<a href="{file}.png">{label}<svg viewBox="{x} {y} {w} {h}">'
                f'<image href="{file}.png" width="{size[0]}" height="{size[1]}"/></svg></a>'
                for file, label in files
            )
            + "</div>"
        )

    def status(ok):
        return "<b>通过</b>" if ok else "<strong>未通过</strong>"

    title = escape(spec["target"])
    html = [
        f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>画皮 · {title}</title>
<style>
body{{max-width:1120px;margin:auto;padding:3vw;background:#151821;color:#f1ece2;font:16px/1.6 system-ui;overflow-wrap:anywhere}}
a{{color:#a4ccff;text-decoration:none}} b{{color:#74e1bf}} strong{{color:#ff927f}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}
svg{{display:block;width:100%;max-height:46vh;overflow:hidden;background:#434657;margin-top:6px}}
h2{{border-top:1px solid #404451;padding-top:16px;font-size:20px}}small{{color:#b8bed0}}
</style><h1>画皮 / {title}　{status(report["passed"])}</h1>
<p>归属本物件 {report["selected"]} 笔，跨 {len(report["layers"])} 层。全稿 {report["total"]} 笔，其中 {report["unassigned"]} 笔未标注。
<a href="report.json">笔画 ID 与结果</a> · <a href="spec.json">检查条件</a></p>"""
    ]
    if report["missing"]:
        html.append("<strong>缺少归属　" + escape("、".join(report["missing"])) + "</strong>")
    html.append(
        "<p>单独画出统计有墨像素，撤掉物件统计合成变化像素。移开遮挡后新增可见的像素单独计数。点击图片查看全幅。</p>"
    )
    labels = {
        "min_solo": "单独有墨 ≥ ",
        "min_changed": "撤掉变化 ≥ ",
        "max_changed": "撤掉变化 ≤ ",
        "min_revealed": "新露出 ≥ ",
    }
    for name, result in report["regions"].items():
        rule = spec["regions"][name]
        html.append(f"<h2>{escape(name)}　{status(not result['failed'])}</h2>")
        for k, label in labels.items():
            if k in rule:
                html.append(f"{label}{rule[k]}，实测 {result[k[4:]]}　")
        html.append(f"<small>{rule['box']}</small>")
        html.append(grid(rule["box"], result.get("lift")))
    html.append("<h2>全幅重放</h2>" + grid([0, 0, *size]) + "</html>")
    return "\n".join(html)
