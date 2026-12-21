import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

from examples.pond import take
from examples.pond.ribbon import Sway
from examples.pond.studio import Editor, checked
from examples.pond.volume import sample_model
from painted_skin import project, series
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
