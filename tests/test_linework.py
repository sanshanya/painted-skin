import io
import json
import unittest
import zipfile
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from painted_skin import linework, project, sketch, studio, svg
from painted_skin.arc import Arc
from painted_skin.curve_studio import Editor

SAMPLE = Path(__file__).resolve().parents[1] / "examples/guides/light-material.svg"


class LineworkTests(unittest.TestCase):
    def test_edit_and_remove_just_one_light(self):
        editor = Editor(SAMPLE)
        start = editor.initial()
        self.assertEqual({i["kind"] for i in start["lines"].values()}, set(linework.KINDS))
        self.assertEqual(start["lines"]["grain"]["material"], "木")
        pts = deepcopy(editor.points)
        pts["crest"][1][1] += 12
        data, edits, plan = editor.edited(pts)
        self.assertEqual(len(plan), 2)
        self.assertEqual(
            [a["id"] for a, b in zip(editor.events, edits) if a != b], ["sun-veil", "sun-facet"]
        )
        self.assertEqual(sketch.decode(data)[1], edits)
        before = start["frame"]["picture"]
        moved = editor.frame(pts)["picture"]
        self.assertNotEqual(moved, before)
        without = editor.without(pts, "crest")["picture"]
        self.assertNotEqual(without, moved)
        self.assertEqual(editor.without(editor.points, "crest")["picture"], without)
        self.assertEqual(editor.frame(editor.points)["picture"], before)
        with self.assertRaises(ValueError):
            editor.without(pts, "missing")

    def test_replay_and_keep_editable_source(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "wood"
            self.assertEqual(sketch.compile_file(SAMPLE, out)["strokes"], 6)
            size, events = project.load(out)
            links = json.loads((out / "sketch.json").read_text())
            self.assertEqual(links["origins"]["fiber-bright"], "grain")
            self.assertEqual(links["lines"]["turn"]["kind"], "shadow")
            self.assertEqual(sketch.decode((out / "drawing.svg").read_bytes())[:2], (size, events))
            self.assertFalse(
                any({"guide", "kind", "material", "style", "passes"} & e.keys() for e in events)
            )
            blob = studio.archive(dict(size=size, events=events), drawing=SAMPLE.read_bytes())
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                self.assertEqual(sketch.decode(z.read("drawing.svg"))[1], events)
            self.assertEqual(studio.unpack(blob)["events"], events)

    def test_existing_tip_overhang_and_freehand(self):
        root = svg.tree(SAMPLE.read_bytes())
        score = json.loads(root[-1][0].text)
        arc = Arc(svg.path(root[0].get("d")))
        tip = [[25, 109, 0.2, 0], [163, 70, 0.7, 180], [338, 87, 0.2, 370]]
        stroke = dict(
            op="stroke",
            id="prior",
            layer="ink",
            color="#227799",
            preset="taper",
            diameter_px=3,
            control_points=tip,
        )
        bound = sketch.attach_stroke(stroke, "body", arc)
        self.assertGreater(abs(bound["along_px"][0]), 1)
        score["events"].extend([bound, dict(stroke, op="freehand", id="fixed")])
        root[-1][0].text = json.dumps(score)
        data = ET.tostring(root)
        size, events, links = sketch.decode(data)
        self.assertEqual(events[-2], stroke)
        self.assertNotIn("fixed", links)
        project.compile_score(events, size)
        changed = sketch.decode(data.replace(b"Q172 40", b"Q172 50"))[1]
        self.assertEqual(changed[-1], events[-1])
        self.assertNotEqual(changed[-2], events[-2])

    def test_pressure_span_offset_and_style_reuse(self):
        sample = dict(
            op="line",
            kind="light",
            id="lit",
            guide="crest",
            profile=[[0, 0, 0.1], [1, 1, 0.7]],
            style="warm",
        )
        styles = {"warm": [dict(suffix="edge", span=[0.75, 0.25], offset_px=-3)]}
        events, _ = linework.expand([sample, dict(sample, id="lit2", guide="other")], styles)
        self.assertEqual(events[0]["profile"], [[0.75, -3, 0.1], [0.25, -2, 0.7]])
        self.assertEqual(events[1]["id"], "lit2-edge")
        self.assertNotIn("offset_px", events[0])
        self.assertNotIn("span", events[0])

    def test_reject_ambiguous_or_unbounded_lines(self):
        row = dict(
            op="line",
            kind="light",
            id="lit",
            guide="crest",
            profile=[[0, 0, 0.1], [1, 0, 0.7]],
            passes=[dict(suffix="edge")],
        )
        for invalid in [
            dict(kind="material"),
            dict(style="also"),
            dict(kind="other"),
            dict(passes=[]),
            dict(passes=[dict(suffix="x", image="file")]),
            dict(passes=[dict(suffix="x", span=[0, 2])]),
            dict(passes=[{}]),
            dict(profile=[[0, 0, 0.1], [1.2, 0, 0.9]]),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                linework.expand([dict(row, **invalid)], {})
        with self.assertRaises(ValueError):
            linework.expand([row, dict(row, kind="shadow")], {})
