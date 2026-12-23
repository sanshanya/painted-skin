import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from examples.guides import check_reveal, reveal
from examples.guides.reveal import Pose
from painted_skin import project, series, svg
from src.engine import Canvas


class RevealTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.size, cls.rig = reveal.binding()

    def target(self, pose):
        return svg.parse(reveal.drawing(self.size, pose), self.size)

    def test_strict_pose_range(self):
        for args in [(-15,), (41,), (False,), (0, 1.1), (0, 0, float("nan")), (0, 0, "1")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                Pose(*args)

    def test_scopes_are_explicit_and_composable(self):
        rig = self.rig
        self.assertEqual(rig.transfer(self.target(Pose()))[1], [])
        expected = set()
        current, last = rig.events, rig.rest
        for pose, groups in [
            (Pose(24), {"lock", "cast", "rim"}),
            (Pose(blink=1), {"left", "opening"}),
            (Pose(light=1), {"cast", "rim", "catch"}),
        ]:
            target = self.target(pose)
            result, plan = rig.transfer(target)
            ids = {uid for uid, (name, _) in rig.links.items() if name in groups}
            self.assertEqual({e["id"] for e in plan}, ids)
            self.assertEqual(series.verify_branch(rig.events, plan), result)
            self.assertEqual(check_reveal.measure_edit(rig.events, result)["strokes"], len(ids))
            if pose.hair:
                self.assertEqual({rig.base[u]["layer"] for u in ids}, {"lock", "shade"})
            if pose.blink:
                self.assertEqual({u for u in ids if rig.base[u]["layer"] == "iris"}, {"lid_sweep"})
            expected |= ids
            self.assertEqual(rig.transfer(last, onto=result, previous=target)[0], current)
            current, last = result, target
        target = self.target(Pose(24, 1, 1))
        direct, plan = rig.transfer(target)
        self.assertEqual({e["id"] for e in plan}, expected)
        self.assertEqual(rig.transfer(target, onto=current, previous=last)[0], direct)
        self.assertEqual(rig.transfer(rig.rest, onto=direct, previous=target)[0], rig.events)

    def test_pigment_disappears_continuously_while_iris_geometry_stays_put(self):
        rig = self.rig
        before = [e for e in rig.events if e["layer"] == "iris"]
        self.assertEqual(before[-1]["preset"], "eraser")
        for light in (0, 1):
            ink = []
            for i in range(11):
                target = self.target(Pose(-12, i / 10, light))
                events = [e for e in rig.transfer(target)[0] if e["layer"] == "iris"]
                if not i:
                    static = events[:-1]
                self.assertEqual(static, events[:-1])
                score = project.compile_score(events, self.size)[0]
                with Canvas(316, 235, origin=(404, 431)) as canvas:
                    canvas.apply_events(score)
                    ink.append(int(np.count_nonzero(canvas.export_layer("iris")[:, :, 3])))
            self.assertGreater(ink[0], 4500)
            self.assertTrue(all(a > b for a, b in zip(ink, ink[1:])), ink)
            self.assertEqual(ink[-1], 0)

    def test_artist_keeps_pressure_order_and_new_strokes_after_rollback(self):
        linked, _, edits, local = check_reveal.artist(self.rig)
        self.assertEqual(project.apply_plan(self.rig.events, edits), local)
        target = self.target(Pose(29, 0.7, 1))
        changed, plan = linked.transfer(target, onto=local)
        self.assertEqual([e["id"] for e in local], [e["id"] for e in changed])
        touched = {op["id"] for op in plan}
        self.assertTrue({"extra_lash", "second_spark", "eye_Lash1"} <= touched)
        self.assertFalse(any(e["id"] == "moth_spark_l" for e in changed))
        self.assertEqual(linked.transfer(linked.rest, onto=changed, previous=target)[0], local)
        conflicting = deepcopy(local)
        next(e for e in conflicting if e["id"] == "extra_lash")["control_points"][1][0] += 1
        with self.assertRaisesRegex(ValueError, "extra_lash.*conflict"):
            linked.transfer(target, onto=conflicting)

    def test_all_exported_guides_rebuild_the_saved_editions(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "study"
            reveal.build(folder)
            info, size, base = series.read(folder / "editions")
            self.assertEqual(base, self.rig.events)
            self.assertEqual(len(info["views"]), len(reveal.VIEWS))
            for i, (patch, events, _) in enumerate(
                series.branches(folder / "editions", info, base)
            ):
                target = svg.read(folder / "guides" / info["views"][i]["guide"], size)
                self.assertEqual(self.rig.transfer(target), (events, patch))
            pose = Pose(17, 0.37, 0.8)
            reveal.build(Path(tmp) / "custom", pose)
            self.assertEqual(
                project.load(Path(tmp) / "custom"), (size, self.rig.transfer(self.target(pose))[0])
            )
            self.assertEqual(
                json.loads((Path(tmp) / "custom" / "pose.json").read_text())["hair"], 17
            )
