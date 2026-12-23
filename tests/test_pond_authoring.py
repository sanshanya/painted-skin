import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from examples.pond import evidence, take
from examples.pond.ribbon import Sway
from examples.pond.studio import Editor, checked
from examples.pond.swim import SCENE, Pond
from examples.pond.volume import sample_model
from painted_skin import project, series, sketch
from painted_skin.motion import Ribbon


class RibbonTests(unittest.TestCase):
    def test_other_subject_with_rigid_and_distributed_marks(self):
        scene = Sway()
        a, b = scene.pose(0), scene.pose(0.4)
        self.assertEqual(a, scene.pose(1.0))
        self.assertNotEqual(a, b)
        self.assertEqual(a[0], b[0])
        for left, right in zip(a[1:], b[1:]):
            self.assertEqual(left["id"], right["id"])
            self.assertEqual(
                [p[2] for p in left["control_points"]], [p[2] for p in right["control_points"]]
            )
        self.assertEqual(a[1]["control_points"][0][:2], b[1]["control_points"][0][:2])

        def length(e):
            p = np.array(e["control_points"])[:, :2]
            return np.linalg.norm(p[-1] - p[0])

        self.assertAlmostEqual(length(a[-1]), length(b[-1]), delta=0.002)
        self.assertEqual(project.compile_score(b, scene.size)[2]["strokes"], 3)

    def test_attachment_does_not_erase_authored_time(self):
        profile = dict(guide="ribbon", profile=[[0, 0, 0.1, 0], [1, 0, 0.4, 80]])
        b = Ribbon("ribbon", {"one": profile})
        original = [dict(op="stroke", id="one", control_points=[[0, 0, 0.1, 0], [10, 0, 0.4, 80]])]
        moved = b.write(original, [1 + 3j, 16 + 8j])
        self.assertEqual(moved[0]["control_points"], [[1.0, 3.0, 0.1, 0], [16.0, 8.0, 0.4, 80]])
        for events, points in [
            ([], [1, 2]),
            (original, [3]),
            (original, [3, float("inf")]),
            (original * 2, [1, 2]),
        ]:
            with self.assertRaises(ValueError):
                b.write(events, points)
        with self.assertRaises(ValueError):
            Ribbon("ribbon", {"one": dict(profile, anchor="center")})


class AnchorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "scene.json"
        self.config = json.loads(SCENE.read_text(encoding="utf8"))
        self.tree = ET.parse(SCENE.parent / self.config["source"])
        self.config["source"] = "fish.svg"
        self.score = self.tree.find(".//" + sketch.SCORE)
        self.data = json.loads(self.score.text)

    def scene(self):
        self.score.text = json.dumps(self.data)
        self.tree.write(self.file.with_name("fish.svg"), encoding="utf-8", xml_declaration=False)
        project.write_json(self.file, self.config)
        return Pond(self.file)

    def test_glint_independent_of_eye_size_and_stacking(self):
        q = 260 / 960
        before = Pond().frame(q)[0]
        strokes = self.data["events"]
        by_id = {e["id"]: e for e in strokes}
        lid = by_id["gold_019"]
        strokes.remove(lid)
        glint = by_id["gold_023"]
        strokes.insert(strokes.index(glint) + 1, lid)
        reordered = self.scene().frame(q)[0]
        self.assertNotEqual(before, reordered)
        self.assertEqual({e["id"]: e for e in before}, {e["id"]: e for e in reordered})
        extra = dict(
            glint,
            id="gold_099",
            diameter_px=1.35,
            profile=[[0.1265, -35.15, 1], [0.1271, -35.125, 1]],
        )
        strokes.insert(strokes.index(lid) + 1, extra)
        self.config["owners"]["gold"].append([99, 99, "eye_left"])
        scene = self.scene()
        edited = scene.frame(q)[0]
        self.assertEqual([e for e in edited if e["id"] != "gold_099"], reordered)
        self.assertEqual(project.compile_score(edited, scene.size)[2]["strokes"], 520)

    def test_deleting_a_glint_leaves_all_other_strokes_unchanged(self):
        key = self.config["anchors"]["gold"]["eye_left"].pop("glint")
        self.data["events"] = [e for e in self.data["events"] if e["id"] != key]
        eye = next(row for row in self.config["owners"]["gold"] if row[2] == "eye_left")
        eye[1] -= 1
        original, edited = Pond(), self.scene()
        for q in (0, 260 / 960, 959 / 960):
            expected = [e for e in original.frame(q)[0] if e["id"] != key]
            self.assertEqual(edited.frame(q)[0], expected)
        self.assertEqual(project.compile_score(edited.frame(0)[0], edited.size)[2]["strokes"], 518)

    def test_invalid_or_ambiguous_references_fail_before_drawing(self):
        anchors = self.config["anchors"]["gold"]
        for glint in ("gold_022", "gold_031", "pearl_025", "gold_999", None):
            anchors["eye_left"]["glint"] = glint
            with self.subTest(glint=glint), self.assertRaisesRegex(ValueError, "gold"):
                self.scene()
        del anchors["eye_left"]["glint"]
        self.assertEqual(len(self.scene().bodies["gold"].sparks), 1)
        del anchors["eye_left"]["pupil"]
        with self.assertRaisesRegex(ValueError, "pupil"):
            self.scene()

    def test_preview_and_model_follow_the_same_new_ray(self):
        self.config.update(seconds=1, fps=2)
        a = self.config["anchors"]["gold"]
        a["tail_left"] = a["probe"] = "gold_veil_004"
        del a["eye_left"]["glint"]
        scene = self.scene()
        events, poses, places = scene.frame(0)
        view = evidence.outline(scene, 0, poses, places, events)["gold"]
        self.assertEqual(view["selected"]["id"], a["probe"])
        self.assertTrue(
            np.allclose(view["rays"][0], np.array(view["selected"]["points"])[:, :2], atol=0.006)
        )
        model = sample_model(scene)
        body = scene.bodies["gold"]
        ray = body.anatomy(*poses["gold"])[body.spans[a["tail_left"]]]
        row = model["frames"][0][0]
        start = len(model["shape"][0]["section"]) * 4
        self.assertEqual(len(row), start + 3 * sum(model["shape"][0]["counts"]) + 6)
        self.assertTrue(np.allclose(row[start : start + 3 * len(ray) : 3], ray.real, atol=0.00051))

    def test_original_unlabelled_release_is_readable(self):
        del self.config["anchors"]
        self.assertEqual(self.scene().frame(0)[0], Pond().frame(0)[0])


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.editor = Editor()

    def test_input_does_not_accept_source_paths_or_bad_knobs(self):
        for options in (
            {"source": "/tmp/foo"},
            {"water": {"index": 0.8}},
            {"motion": {"amplitude": False}},
            {"light": {"azimuth": float("nan")}},
            {"cues": [{"width": 0}]},
        ):
            with self.assertRaises(ValueError):
                checked(dict(frame=10, options=options), 960)
        with self.assertRaises(ValueError):
            checked(dict(frame=960, options={}), 960)

    def test_preview_is_anchored_even_across_the_loop_seam(self):
        scene = self.editor.rest
        for fps in (10, 20):
            for frame in (0, 1, 260, 957, 959):
                ids = take.window(scene, frame, fps)
                self.assertEqual(len(ids), 6 * fps)
                self.assertEqual(ids[3 * fps // 2], frame)
                self.assertEqual(ids[0], (frame - 90) % 960)
                self.assertEqual({(j - i) % 960 for i, j in zip(ids, ids[1:])}, {60 // fps})
        for rate in (0, 7, 15, 24):
            with self.assertRaises(ValueError):
                take.window(scene, 0, rate)

    def test_preview_does_not_import_asset_paths(self):
        with self.assertRaises(ValueError):
            self.editor.resolve(dict(frame=0, options={"source": "other.svg"}))
        with self.assertRaises(ValueError):
            self.editor.resolve(
                dict(
                    frame=0,
                    options={
                        "cues": [dict(fish="gold", width=1, frame=0, dx=50, dy=20, script="a")]
                    },
                )
            )
        with self.assertRaises(ValueError):
            take.render(self.editor.rest, {}, 0, None, self.fail)

    def test_edit_bundle_round_trip(self):
        options = self.editor.initial()["example"]
        request = dict(frame=260, options=options)
        raw = self.editor.result(request, "archive")
        with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(io.BytesIO(raw)) as z:
            root = Path(temp)
            z.extractall(root)
            _, base = project.load(root / "base")
            size, altered = project.load(root)
            plan = json.loads((root / "plan.json").read_text(encoding="utf8"))
            self.assertEqual(series.verify_branch(base, plan), altered)
            self.assertEqual(size, (1280, 720))
            self.assertEqual(json.loads(z.read("changes.json")), options)
            self.assertEqual(len(plan), 256)
        other = self.editor.result(dict(frame=595, options=options), "rig")
        self.assertEqual(other["delta"]["changed"], 0)
        raw = self.editor.result(dict(frame=595, options=options), "archive")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertNotIn("plan.json", z.namelist())
            self.assertEqual(json.loads(z.read("pose.json"))["changed"], 0)
            self.assertEqual(z.read("events.jsonl"), z.read("base/events.jsonl"))
            self.assertEqual(json.loads(z.read("changes.json")), options)

    def test_rehearsal_uses_the_real_rays_and_drives_the_named_frame(self):
        a = self.editor.rest
        # For speed only sample a few phases using the lower-level protocol.
        simulation = sample_model(a, step=2)
        self.assertEqual(len(simulation["frames"]), 480)
        self.assertEqual(simulation["limits"]["edge"]["fish"], "gold")
        self.assertAlmostEqual(simulation["limits"]["edge"]["value"], 43.5, delta=1)
        b = a.bodies["gold"]
        actual = b.anatomy(*b.pose(260 / a.count))
        index = b.spans["gold_veil_003"].start
        offset = len(simulation["shape"][0]["section"]) * 4
        record = simulation["frames"][130][0]
        self.assertAlmostEqual(actual[index].real, record[offset], delta=0.00051)
        self.assertAlmostEqual(actual[index].imag, record[offset + 1], delta=0.00051)
        self.assertEqual(len(simulation["frames"][130][2]), 72)
