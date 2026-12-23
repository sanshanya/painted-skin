"""Motion belongs to this example. The painting format stays unchanged."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from examples.turn import (
    check_keys,
    frames,
    head,
    inbetween,
    mesh,
    sensitivity,
    shadow,
    study,
    swing,
)
from painted_skin import project, series


class TurnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = head.Portrait()

    def test_parent_is_a_fixed_point_and_evaluation_order_does_not_matter(self):
        p = self.p
        digest = frames.control_digest(p.events)
        v = p.pose(8.5)
        for a in (0, -12, 6, 12, -7.77, 0):
            for mode in frames.MODES:
                current = p.pose(a, mode)
                edits = series.patch_between(p.events, current)
                if not a:
                    self.assertEqual(edits, [])
                    continue
                self.assertEqual(series.verify_branch(p.events, edits), current)
                for e in edits:
                    uid = e["id"]
                    self.assertIn(uid, p.roles)
                    changes = e["values"]
                    self.assertFalse(set(changes) - {"control_points", "opacity", "color"})
                    if "control_points" in changes:
                        before = p.by_id[uid]["control_points"]
                        self.assertEqual(
                            [q[2:] for q in before], [q[2:] for q in changes["control_points"]]
                        )
                    if {"opacity", "color"} & set(changes):
                        self.assertIn(uid, p.lighting)
        self.assertEqual(v, p.pose(8.5))
        self.assertEqual(frames.control_digest(p.events), digest)

    def test_angles_calibration_and_bad_inputs(self):
        for a in (-12.001, 12.1, None, True, "0", float("nan"), float("inf")):
            with self.subTest(a=a), self.assertRaises(ValueError):
                self.p.pose(a)
        with self.assertRaises(ValueError):
            self.p.pose(0, "unknown")
        with self.assertRaises(ValueError):
            head.intersect(np.array([[579.0, 536.0, -8.0]]), 0)
        self.assertTrue(set(self.p.lighting) <= set(self.p.roles))
        for a in (-12.0, 0.0, 4.5, 12.0):
            r = head.rotation(a)
            np.testing.assert_allclose(r @ r.T, np.eye(3), atol=1e-12)
            np.testing.assert_allclose(r @ head.DOWN, head.DOWN, atol=1e-12)

    def test_flat_baseline_needs_neither_surface_nor_ray_casting(self):
        with patch.object(head, "face", side_effect=AssertionError("unexpected depth query")):
            p = head.Portrait()
            for a in (-12, 4.5, 12):
                g = study.geometry(p.pose(a, "flat"))
                np.testing.assert_allclose(g["contact"], np.tile([12.0, 11.0], (7, 1)), atol=0.0011)

    def test_parallax_and_lid_compression(self):
        for mode in frames.MODES:
            left, base, right = (study.geometry(self.p.pose(a, mode)) for a in (-12, 0, 12))
            self.assertLess(left["left_lid"], base["left_lid"])
            self.assertGreater(right["left_lid"], base["left_lid"])
            for k in ("right_lid", "gap"):
                self.assertGreater(left[k], base[k])
                self.assertLess(right[k], base[k])
            self.assertGreater(right["nose"][0] - left["nose"][0], 92)

    def test_receiver_and_millipixel_guide_rounding(self):
        p = self.p
        caster = p.points["lock"][p.ranges["s0194"]][-7:]
        lifted = head.lift("lock", caster)
        np.testing.assert_allclose(lifted, head.lift("cast", p.points["cast"]), atol=1e-8)
        for a in (-12, -4, 0, 6.3, 12):
            hit = head.intersect(lifted, a)
            np.testing.assert_allclose(hit[:, 2], head.face(*hit[:, :2].T), atol=3e-5)
            delta = head.rotate(hit, a) - head.rotate(lifted, a)
            self.assertTrue(np.all(delta[:, 2] < 0))
            np.testing.assert_allclose(delta, -delta[:, 2, None] * head.RAY, atol=1e-8)
            actual = study.geometry(p.pose(a))["contact"]
            np.testing.assert_allclose(delta[:, :2], actual, atol=0.0011)

    def test_shadow_comparison_changes_only_cast_positions(self):
        for mode in frames.MODES:
            for a in (-12, 0, 12):
                events = self.p.pose(a, mode)
                drawn = next(e for e in events if e["id"] == "lock_cast")
                fixed = shadow.fixed_distance(events)
                self.assertEqual(fixed == drawn, mode == "flat" or a == 0)
                self.assertEqual(drawn, dict(fixed, control_points=drawn["control_points"]))
                self.assertEqual(
                    [q[2:] for q in fixed["control_points"]],
                    [q[2:] for q in drawn["control_points"]],
                )

    def test_finite_mesh_agrees_with_analytic_projection(self):
        model = mesh.geometry(self.p)
        hits = mesh.validate(self.p, model, (-12, -6, 0, 6, 12))
        for row in hits.values():
            self.assertLess(row["volume"]["maximum"], 0.04)
        self.assertGreater(hits[-12]["flat"]["mean"], 1)
        self.assertLess(hits[0]["flat"]["mean"], 0.04)
        with self.assertRaises(ValueError):
            mesh.hit(mesh.triangles(mesh.grid()), [[10000, 0, 0]], head.RAY)
        with TemporaryDirectory() as d:
            f = Path(d) / "turn.obj"
            model["hits"] = hits
            mesh.obj(model, f)
            self.assertEqual(f.read_text().count("\nf "), len(mesh.triangles(mesh.grid())))

    def test_other_cheeks_and_lights_can_fit_the_same_rest_shadow(self):
        rest = sensitivity.pair(self.p.events)
        at_left = []
        for scale in (0.75, 1, 1.25):
            for gap in (45, 60, 75):
                rig = sensitivity.setup(rest, scale, gap)
                points, offset = sensitivity.contact(rig, 0)
                np.testing.assert_allclose(offset, rest[1], atol=1e-7, rtol=0)
                np.testing.assert_allclose(points[:, :2], rest[0] + rest[1], atol=1e-7, rtol=0)
                np.testing.assert_allclose(rig[1][:, 2] - points[:, 2], gap)
                at_left.append(sensitivity.contact(rig, -12)[1])
        self.assertGreater(np.abs(at_left[0] - at_left[-1]).max(), 1)
        with self.assertRaises(ValueError):
            sensitivity.setup(rest, 1, 0)

    def test_active_glint_is_covered_without_changing_its_ink(self):
        for a in (-12, 0, 12):
            for mode in frames.MODES:
                e = self.p.pose(a, mode)
                after = {b["id"]: b for b in e}
                for uid in self.p.parts["catchL"]:
                    b = self.p.by_id[uid]
                    self.assertEqual(b, dict(after[uid], control_points=b["control_points"]))
        counts = study.ablation(self.p, 6)
        self.assertGreater(counts["flat"]["over_8"], counts["catch"]["over_8"])
        self.assertGreater(counts["catch"]["over_8"], counts["both"]["over_8"])
        self.assertGreater(counts["flat"]["over_8"], counts["lock"]["over_8"])

    def test_loop_matches_the_enumerated_drawings(self):
        for q in (3, 12, 60, 120, 121):
            cycle = frames.cycle(q)
            self.assertEqual(cycle[::q], [0, q, 0, -q])
            self.assertTrue(all(abs(u - v) == 1 for u, v in zip(cycle, cycle[1:] + [0])))
            names = [frames.name(m, a) for m, a in frames.views(q)]
            self.assertEqual(len(names), len(set(names)))
            required = {frames.name(m, frames.angle(i, q)) for m in frames.MODES for i in cycle}
            self.assertTrue(required <= set(names))

    def test_three_authored_keys_recover_held_out_positions(self):
        p = self.p
        with TemporaryDirectory() as d:
            f = Path(d) / "editions"
            study.save_editions(p, f)
            _, keys = inbetween.read(f)
            for a in (-12, 0, 12):
                self.assertEqual(keys.pose(a / 12), p.pose(a))
            for a in (-9, -6, -3, 3, 6, 9):
                actual = check_keys.coordinates(p, p.pose(a))
                with patch.object(
                    head, "face", side_effect=AssertionError("unexpected depth query")
                ):
                    estimate = check_keys.coordinates(p, keys.pose(a / 12))
                self.assertLess(check_keys.deviation(actual, estimate)[1], 0.17)
            with self.assertRaises(ValueError):
                keys.pose(-1.01)

    def test_interpolation_rejects_changed_pressure(self):
        p = self.p
        end = p.pose(12)
        uid = p.parts["catchL"][0]
        index = next(i for i, e in enumerate(end) if e["id"] == uid)
        points = [list(q) for q in end[index]["control_points"]]
        points[0][2] = 1 - points[0][2] if points[0][2] != 0.5 else 0.25
        end[index] = dict(end[index], control_points=points)
        with self.assertRaisesRegex(ValueError, "pressure"):
            inbetween.Keys(p.pose(-12), p.events, end)

    def test_frame_cache_handles_modular_rgb_and_changed_alpha(self):
        base = np.array([[[245, 0, 21, 255], [95, 75, 0, 255]]], dtype=np.uint8)
        source = np.array([[[14, 0, 55, 255], [0, 84, 127, 255]]], dtype=np.uint8)
        with TemporaryDirectory() as d:
            folder = Path(d)
            file = folder / frames.name("volume", 6)
            for alpha in (255, 155):
                source[0, 0, 3] = alpha
                delta = frames.pack(file.with_suffix(".webp"), source, base)
                self.assertEqual(delta, alpha == 255)
                meta = dict(delta=delta, full_rgba=frames.digest(source))
                project.write_json(file.with_suffix(".json"), meta)
                np.testing.assert_array_equal(frames.read_frame(folder, "volume", 6, base), source)
                meta["full_rgba"] = "invalid"
                project.write_json(file.with_suffix(".json"), meta)
                with self.assertRaisesRegex(ValueError, "bad reconstructed frame"):
                    frames.read_frame(folder, "volume", 6, base)

    def test_follow_has_history_without_paint_feedback(self):
        p = self.p
        path = swing.track(p)
        self.assertEqual(len(path), swing.RATE * 4)
        self.assertLess(path[0][1], 0)
        self.assertGreater(path[len(path) // 2][1], 0)
        self.assertEqual(swing.pose(p, 9, 0), p.pose(9))
        changes = np.diff([x[1] for x in path + path[:1]])
        self.assertLess(np.abs(changes).max(), 0.2)
        for a, d in path[::30]:
            got = swing.pose(p, a, d)
            plan = series.patch_between(p.pose(a), got)
            self.assertEqual(len(plan), 9)
            self.assertTrue(all(p.by_id[e["id"]]["layer"] in swing.LAYERS for e in plan))
            delta = np.array(study.geometry(got)["contact"])
            np.testing.assert_allclose(delta[:, 0] / 12, delta[:, 1] / 11, atol=0.0002)
        for kw in [dict(damping=0), dict(air=-1), dict(natural_hz=float("nan"))]:
            with self.assertRaises(ValueError):
                swing.track(p, **kw)

    def test_ordinary_editable_project_export(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "test"
            self.p.save(f, 6.25, "volume")
            size, actual = project.load(f)
            self.assertEqual(size, self.p.size)
            plan = json.loads((f / "plan.json").read_text())
            self.assertEqual(series.verify_branch(self.p.events, plan), actual)
            self.assertEqual(actual, self.p.pose(6.25))


if __name__ == "__main__":
    unittest.main()
