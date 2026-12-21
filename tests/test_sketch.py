import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import numpy as np

from examples.guides import koi
from painted_skin import project, series, sketch, svg
from painted_skin.curve_studio import Editor
from src.engine import Canvas

SAMPLE = Path(__file__).resolve().parents[1] / "examples/guides/nib.svg"


def sample():
    tree = svg.tree(SAMPLE.read_bytes())
    return tree, json.loads(tree[-1][0].text)


def encoded(tree, score):
    tree[-1][0].text = json.dumps(score, ensure_ascii=False)
    return ET.tostring(tree, encoding="utf-8")


class SketchTests(unittest.TestCase):
    def test_preview_color_is_irrelevant_and_no_svg_in_player(self):
        raw = SAMPLE.read_bytes()
        size, events, links = sketch.decode(raw)
        self.assertEqual(size, (360, 160))
        self.assertEqual(len(links), 3)
        self.assertEqual(sketch.decode(raw.replace(b"#41698f", b"#ff8989"))[1], events)
        self.assertEqual(links["glint"], "spine")
        for e in events:
            self.assertFalse(set(e) & {"anchor", "guide", "profile", "image"})
        score, _, stats = project.compile_score(events, size)
        self.assertEqual(stats["strokes"], 3)
        with Canvas(*size) as canvas:
            self.assertFalse(canvas.composite().any())
            canvas.apply_events(score)
            self.assertTrue(canvas.composite().any())
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "draft"
            self.assertEqual(sketch.compile_file(SAMPLE, target)["guides"], 1)
            self.assertEqual(project.load(target), (size, events))
            with self.assertRaises(FileExistsError):
                sketch.compile_file(SAMPLE, target)

    def test_external_lines_return_without_a_score_or_changed_ink(self):
        data = SAMPLE.read_bytes()
        clean = sketch.geometry_only(data)
        self.assertNotIn(b"metadata", clean)
        self.assertNotIn(b"stroke_id", clean)
        self.assertEqual(sketch.decode(sketch.with_guides(data, clean)), sketch.decode(data))
        changed = clean.replace(b"C110", b"C90")
        editor = Editor(SAMPLE)
        points = editor.read_guides(changed)
        self.assertEqual(points["spine"][1][0], 90)
        self.assertEqual(editor.edited(points)[1], sketch.decode(data.replace(b"C110", b"C90"))[1])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "lines.svg"
            target = path.parent / "new"
            path.write_bytes(changed)
            sketch.compile_file(SAMPLE, target, guides=path)
            self.assertEqual(
                sketch.decode((target / "drawing.svg").read_bytes())[:2], project.load(target)
            )
            self.assertEqual(project.load(target)[1], editor.edited(points)[1])
            self.assertEqual((target / "guides.svg").read_bytes(), changed)
        for bad in (
            data,
            clean.replace(b"spine", b"other"),
            clean.replace(b"360", b"361"),
            clean.replace(b"M25 116", b"M340 55"),
            clean.replace(b"<path", b'<path onload="x"'),
        ):
            with self.subTest(bad=bad[:120]):
                with self.assertRaises(ValueError):
                    sketch.with_guides(data, bad)
                with self.assertRaises(ValueError):
                    editor.read_guides(bad)
        with self.assertRaisesRegex(ValueError, "same handles"):
            editor.read_guides(clean.replace(b"C110 136 203 4", b"Q110 136"))
        flip = deepcopy(editor.points)
        flip["spine"].reverse()
        with self.assertRaisesRegex(ValueError, "direction"):
            editor.edited(flip)

    def test_lines_rebase_roundtrip_with_local_paint_and_conflict(self):
        data = SAMPLE.read_bytes()
        size, original, _ = sketch.decode(data)
        local = deepcopy(original)
        local[1]["control_points"][2][2] = 0.76
        local[2]["color"] = "#fd0b1b"
        local.insert(1, dict(original[2], id="handedit"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            project.save(root / "local", size, local)
            lines = sketch.geometry_only(data)
            a, b = root / "a.svg", root / "b.svg"
            a.write_bytes(lines.replace(b"C110", b"C80"))
            b.write_bytes(lines.replace(b"C110", b"C141"))
            result = sketch.compile_file(SAMPLE, root / "first", guides=a, onto=root / "local")
            self.assertEqual(result["changed"], 3)
            self.assertFalse((root / "first/drawing.svg").exists())
            _, merged = project.load(root / "first")
            self.assertEqual(merged[1], local[1])
            self.assertEqual(merged[2]["control_points"][2][2], 0.76)
            self.assertEqual(merged[3]["color"], "#fd0b1b")
            self.assertNotEqual(merged[3]["control_points"], original[2]["control_points"])
            project.revise(root / "local", root / "first/plan.json", root / "via-plan")
            self.assertEqual(project.load(root / "via-plan"), (size, merged))
            sketch.compile_file(SAMPLE, root / "second", guides=b, onto=root / "first", previous=a)
            sketch.compile_file(SAMPLE, root / "direct", guides=b, onto=root / "local")
            self.assertEqual(project.load(root / "second"), project.load(root / "direct"))
            sketch.compile_file(SAMPLE, root / "back", onto=root / "second", previous=b)
            self.assertEqual(project.load(root / "back"), (size, local))
            merged[2]["control_points"][2][0] += 1
            project.save(root / "competing", size, merged)
            with self.assertRaisesRegex(ValueError, "conflict"):
                sketch.compile_file(
                    SAMPLE, root / "bad", guides=b, onto=root / "competing", previous=a
                )
            self.assertFalse((root / "bad").exists())
            with self.assertRaisesRegex(ValueError, "requires"):
                sketch.compile_file(SAMPLE, root / "bad", guides=a, previous=b)

    def test_center_anchor_and_explicit_times(self):
        root, score = sample()
        root.remove(root[0])
        root.insert(
            0,
            ET.Element(
                svg.NS + "ellipse",
                id="spine",
                cx="47",
                cy="30",
                rx="25",
                ry="21",
                transform="rotate(90 47 30)",
            ),
        )
        score["events"] = score["events"][:2]
        score["events"][1].update(anchor="center", profile=[[0, 0, 0.5, 0], [10, 2, 0.8, 220]])
        size, events, _ = sketch.decode(encoded(root, score))
        self.assertEqual(events[-1]["control_points"], [[47, 30, 0.5, 0], [45, 40, 0.8, 220]])
        project.compile_score(events, size)

    def test_fail_closed_on_corrupt_or_unacceptable_score(self):
        for change in (
            dict(guide="missing"),
            dict(anchor="center"),
            dict(profile=[[1, 2, 3]]),
            dict(anchor=2),
            dict(profile=[[0, 0, 0.3], [0.5, 0, 0.8, 89]]),
            dict(profile=[[0, 2000, 0.3], [0.9, 0, 0.8]]),
            dict(profile=[[0.2, 10, 0.2]] * 25),
            dict(control_points=[[1, 3, 4], [8, 4, 3]]),
            dict(profile=[[0, 1, True], [1, 2, 0.3]]),
        ):
            root, score = sample()
            score["events"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                sketch.decode(encoded(root, score))
        for raw in (
            SAMPLE.read_bytes().replace(b"<ps:score>", b"<ps:score><script/>"),
            SAMPLE.read_bytes().replace(b'"size":', b'"size":[1,1],"size":'),
            SAMPLE.read_bytes().replace(b'"size":[360,160]', b'"size":[362,160]'),
            SAMPLE.read_bytes().replace(b"0.95", b"NaN"),
        ):
            with self.assertRaises(ValueError):
                sketch.decode(raw)

    def test_editor_handles_roundtrip_and_reject_bad_values(self):
        editor = Editor(SAMPLE)
        self.assertEqual(editor.edited(editor.points)[0], SAMPLE.read_bytes())
        move = deepcopy(editor.points)
        move["spine"][1][0] += 13.6
        raw, events, plan = editor.edited(move)
        self.assertEqual(len(plan), 3)
        self.assertEqual(series.verify_branch(editor.events, plan), events)
        self.assertEqual(sketch.decode(raw)[1], events)
        self.assertTrue(editor.frame(move)["picture"].startswith("data:image/png"))
        self.assertEqual(editor.edited(editor.points)[2], [])
        for bad in (
            [],
            {},
            {"spine": [[1, 2]]},
            {"spine": [[1, np.inf]] * 4},
            {"spine": [[1, "1"]] * 4},
            {"spine": [[True, False]] * 4},
        ):
            with self.assertRaises(ValueError):
                editor.edited(bad)

    def test_one_handle_changes_one_fish(self):
        data = koi.SOURCE.read_bytes()
        size, base, links = sketch.decode(data)
        self.assertEqual((size, len(links), len(set(links.values()))), ((1080, 675), 471, 5))
        _, new, _ = sketch.decode(koi.change(data, 360))
        plan = series.patch_between(base, new)
        self.assertEqual(len(plan), 140)
        self.assertEqual({k for k, v in links.items() if v == "gold"}, {p["id"] for p in plan})
        self.assertTrue(all(set(p["values"]) == {"control_points"} for p in plan))
        self.assertEqual(project.compile_score(new, size)[2]["strokes"], 471)
