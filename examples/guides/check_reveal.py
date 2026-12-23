"""Replay the portrait and measure disocclusion by omitting real brush events."""

import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import guides, project, series, svg
from painted_skin.analysis import occlusion, page
from painted_skin.layer_preview import Preview
from src.engine import Canvas

from . import eyes, reveal
from .verify import difference

EYE = [480, 534, 658, 621]
FRONT = {"lock", "shade"}


def artist(rig):
    """Add a rooted lash, trade one glint for another, then adjust ink and stacking."""
    spec = json.loads(reveal.LINKS.read_text(encoding="utf8"))
    lash = dict(
        op="stroke",
        id="extra_lash",
        layer="lash",
        preset="taper",
        color="#211d3d",
        diameter_px=4.5,
        hardness=0.91,
        stage="05人物焦点",
        intent="在睫毛根部添一根短睫",
        control_points=[[601, 562, 0.15], [606, 556, 0.84], [608, 547, 0.46], [606, 541, 0.012]],
    )
    spark = dict(
        op="stroke",
        id="second_spark",
        layer="iris",
        preset="taper",
        color="#fff8ec",
        diameter_px=3.7,
        hardness=0.9,
        stage="05人物焦点",
        intent="眼神光旁边的次亮点",
        control_points=[[566, 582, 0.09], [568, 581, 1], [570, 580, 0.14]],
    )
    edits = [
        dict(op="insert", after="eye_Lash2", event=lash),
        dict(op="insert", after="moth_spark_l", event=spark),
        dict(op="delete", id="moth_spark_l"),
    ]
    # This new stroke has a root. Unregistered paint remains independent.
    spec["bindings"].append(dict(guide="left", strokes=[lash["id"]], anchor=0))
    for group in spec["bindings"]:
        if group["strokes"] == ["moth_spark_l"]:
            group.update(strokes=[spark["id"]], weight=0.95)
    linked = guides.Rig(project.apply_plan(rig.events, edits), rig.rest, spec)
    points = deepcopy(rig.base["eye_Lash1"]["control_points"])
    points[1][2] = 0.88
    local = [
        dict(op="move", id="eye_Lash1", after="eye_Lash2"),
        dict(op="patch", id="eye_Lash1", values=dict(color="#371945", control_points=points)),
    ]
    return linked, spec, edits + local, project.apply_plan(linked.events, local)


def measure_edit(before, after):
    """Count actual control pairs, not UI clicks or artist minutes."""
    plan = series.patch_between(before, after)
    table = {e["id"]: e for e in before}
    moved = 0
    for op in plan:
        old = table[op["id"]]["control_points"]
        new = op["values"]["control_points"]
        if set(op["values"]) != {"control_points"} or [p[2:] for p in old] != [p[2:] for p in new]:
            raise ValueError("the relation changed more than XY")
        moved += sum(a[:2] != b[:2] for a, b in zip(old, new))
    return dict(strokes=len(plan), xy=moved, ids=[op["id"] for op in plan])


def verify(folder):
    info, size, base = series.read(folder / "editions")
    guides_dir = folder / "guides"
    rest = svg.read(guides_dir / "00.svg", size)
    rig = guides.Rig(base, rest, json.loads((guides_dir / "bindings.json").read_text("utf8")))
    stills = folder / "stills"
    stills.mkdir()
    renderer = Preview(size)
    cuts = {uid for uid, (g, _) in rig.links.items() if g == "catch" and uid != "moth_spark_l"}

    def replay(name, events):
        score, _, _ = project.compile_score(events, size)
        rgba = renderer.render(score)
        if name:
            Image.fromarray(rgba).save(stills / f"{name}.png")
            print(f"replayed {name}", flush=True)
        return score, rgba

    _, old = replay("old", project.load(eyes.BASE)[1])
    rows, reports, glints = [], {}, []
    for i, ((plan, events, _), view) in enumerate(
        zip(series.branches(folder / "editions", info, base), info["views"])
    ):
        target = svg.read(guides_dir / view["guide"], size)
        if rig.transfer(target) != (events, plan):
            raise ValueError(f"{i}: SVG and saved plan disagree")
        if rig.transfer(rest, onto=events, previous=target)[0] != base:
            raise ValueError(f"{i}: round trip failed")
        score, rgba = replay(f"{i:02}", events)
        rows.append(events)
        outside = difference(old, rgba)
        x, y, right, bottom = outside["box"]
        if x < 420 or y < 360 or right > 690 or bottom > 700:
            raise ValueError(f"{i}: paint changed beyond the study area")
        with Canvas(*size) as canvas:
            canvas.apply_events(e for e in score if e["layer"] == "iris")
            visible = int(np.count_nonzero(canvas.export_layer("iris")[:, :, 3]))
        if view["blink"] == 1 and visible:
            raise ValueError("iris or glint left on the closed lid")
        reports[view["label"]] = dict(iris_alpha_pixels=visible, delta_from_original=outside)
        if i not in (1, 2):
            continue
        # Independent native replay checks the cache, and measures transmission
        # through the lock AND its shadow on the exact same full-canvas grid.
        complete, transmission = occlusion.replay(size, score, front=FRONT)
        if not np.array_equal(rgba, complete):
            raise ValueError("cache and independent replay disagree")
        _, without = replay(None, [e for e in events if e["id"] not in cuts])
        report = occlusion.measure(complete, without, transmission, EYE)
        if report["exceeded"]:
            raise ValueError("pigment leaks through foreground")
        reports[view["label"]]["glint"] = report
        glints.append((transmission, np.abs(complete.astype(np.int16) - without).max(axis=2)))

    def under(events):
        return [e for e in events if e["layer"] not in FRONT]

    if under(rows[1]) != under(rows[2]):
        raise ValueError("moving hair touched the underdrawing")
    replay("eye", under(rows[1]))
    (t0, a), (t1, b) = glints
    revealed = int(np.count_nonzero((t0 <= 0.1) & (t1 >= 0.9) & (a <= 8) & (b > 8)))
    if not revealed or (a > 8).any():
        raise ValueError("no previously hidden highlight revealed")

    linked, links, edits, local = artist(rig)
    project.write_json(folder / "artist-plan.json", edits)
    project.write_json(folder / "artist-links.json", links)
    for i in (2, 4):
        target = svg.read(guides_dir / f"{i:02}.svg", size)
        result, plan = linked.transfer(target, onto=local)
        if linked.transfer(rest, onto=result, previous=target)[0] != local:
            raise ValueError("rollback lost the artist edits")
        if i == 4 and "extra_lash" not in {op["id"] for op in plan}:
            raise ValueError("new lash did not follow the eyelid")
        replay(f"artist-{i}", result)

    plan = json.loads(reveal.PLAN.read_text("utf8"))
    report = dict(
        setup=dict(
            operations=Counter(e["op"] for e in plan),
            bound=len(rig.links),
            strokes=sum(e["op"] == "stroke" for e in base),
        ),
        views=reports,
        identical_underdrawing=True,
        native_matches_cache=[1, 2],
        main_glint=dict(
            covered_over_8=int((a > 8).sum()),
            exposed_over_8=int((b > 8).sum()),
            revealed_over_8=revealed,
        ),
        edits={
            title: measure_edit(rows[i], rows[j])
            for title, i, j in (
                ("hair", 1, 2),
                ("blink", 2, 4),
                ("light", 1, 5),
                ("combined", 0, 6),
            )
        },
        artist_rollback_exact=True,
    )
    project.write_json(folder / "proof.json", report)
    return report


def review(folder):
    """Only full brush replays enter the two panes, including the omission test."""
    report = json.loads((folder / "proof.json").read_text("utf8"))
    _, size, _ = series.read(folder / "editions")
    revealed = report["main_glint"]["revealed_over_8"]
    comparisons = [
        (
            "拨开发束",
            "遮挡",
            "01",
            "拨开",
            "02",
            f"拖动白线 · 眼神光有 {revealed} 个像素从遮挡中露出，底笔没动。",
        ),
        ("下压眼睑", "睁眼", "02", "半合", "03", "看睫毛根部随眼睑移动，瞳孔留在原位。"),
        (
            "完全闭眼",
            "睁眼",
            "02",
            "闭眼",
            "04",
            "沿上睑在眼色层擦一笔，闭眼时虹膜和眼神光都被遮住。",
        ),
        ("局部换光", "左光", "01", "右光", "05", "光从右边来，发缘和眼神光向右移，投影向左移。"),
        (
            "查看底笔",
            "有发束",
            "01",
            "底笔",
            "eye",
            "撤下发束和投影两层，检查被遮住的眼角和眼神光。",
        ),
        (
            "加一根睫毛",
            "原有",
            "02",
            "增修",
            "artist-2",
            "加短睫，替换一个小光点，调整原有睫毛的笔压、颜色和笔序。",
        ),
        (
            "新睫毛跟随",
            "增修",
            "artist-2",
            "闭眼",
            "artist-4",
            "新睫毛以根部为支点随上睑转动，复位时保留局部修改。",
        ),
        (
            "合在一起",
            "起稿",
            "00",
            "联动",
            "06",
            "移动发束、闭眼并换光。选「整幅画面」检查另一侧。",
        ),
        (
            "整理前后",
            "旧画稿",
            "old",
            "起稿",
            "00",
            "先画眼色、眼睑，再叠投影和发束。两版都是 3,696 笔。",
        ),
    ]
    pairs = [
        dict(name=f"{i:02}  {title}", left=left, a=a, right=right, b=b, note=note)
        for i, (title, left, a, right, b, note) in enumerate(comparisons, 1)
    ]
    names = sorted({p[k] for p in pairs for k in ("a", "b")})
    page.write_slider(
        folder / "index.html",
        title="画皮 · 发束与眼睑",
        size=size,
        start="eye",
        pairs=pairs,
        assets={name: page.asset(folder / "stills" / f"{name}.png") for name in names},
        regions=[
            dict(key="eye", title="眼睑与发束", box=[403, 422, 727, 699]),
            dict(key="catch", title="眼神光", box=[467, 494, 657, 656]),
            dict(key="face", title="双眼", box=[294, 292, 1110, 844]),
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--page-only", action="store_true", help="reuse verified stills")
    args = parser.parse_args()
    if not args.page_only:
        verify(args.folder)
    review(args.folder)
