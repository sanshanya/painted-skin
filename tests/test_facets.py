import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from painted_skin import project, sketch
from painted_skin.curve_studio import Editor
from painted_skin.relief import Ellipsoid, Material, lighting

SAMPLE = Path(__file__).resolve().parents[1] / "examples/guides/facet.svg"


class FacetTests(unittest.TestCase):
    def test_both_edges_drive_native_controls_and_share_removal(self):
        editor = Editor(SAMPLE)
        pts = deepcopy(editor.points)
        pts["turn"][1][1] += 8
        _, events, plan = editor.edited(pts)
        self.assertEqual({e["id"] for e in plan}, {"window-veil", "window-sun"})
        self.assertEqual(events[1], editor.events[1])
        before = editor.events[-1]["control_points"][2]
        after = events[-1]["control_points"][2]
        self.assertGreater(after[1], before[1])
        self.assertGreater(after[2], before[2])
        self.assertEqual(editor.without(pts, "turn"), editor.without(pts, "crest"))
        self.assertNotEqual(editor.without(pts, "turn")["picture"], editor.frame(pts)["picture"])
        self.assertNotIn("opposite", events[-1])

    def test_edge_profile_survives_guide_edit_and_reopen(self):
        editor = Editor(SAMPLE)
        initial = editor.initial()["frame"]
        self.assertEqual(initial["strokes"], 3)
        sun = initial["detail"][-1]
        self.assertEqual(sun["id"], "window-sun")
        self.assertGreater(sun["edge"][2][1], sun["edge"][0][1])
        points = deepcopy(editor.points)
        points["turn"][1][1] += 8
        updated = editor.frame(points)
        self.assertNotEqual(updated["picture"], initial["picture"])
        with TemporaryDirectory() as folder:
            saved = Path(folder) / "edited.svg"
            saved.write_text(updated["source"], encoding="utf8")
            reopened = Editor(saved).initial()["frame"]
        self.assertEqual(reopened["strokes"], 3)
        self.assertEqual(reopened["detail"][-1]["edge"], sun["edge"])
        self.assertEqual(reopened["picture"], updated["picture"])

    def test_merge_pressure_with_local_paint_and_detect_conflicts(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            base = root / "base"
            self.assertEqual(sketch.compile_file(SAMPLE, base)["guides"], 3)
            size, events = project.load(base)
            events[-1]["color"] = "#FFDDBB"
            project.save(root / "local", size, events)
            edit = root / "edit.svg"
            edit.write_bytes(
                sketch.geometry_only(SAMPLE.read_bytes()).replace(b"Q120 53", b"Q120 61")
            )
            sketch.compile_file(SAMPLE, root / "new", guides=edit, onto=root / "local")
            updated = project.load(root / "new")[1]
            self.assertEqual(updated[-1]["color"], "#FFDDBB")
            self.assertGreater(
                updated[-1]["control_points"][2][2], events[-1]["control_points"][2][2]
            )
            events[-1]["control_points"][2][2] = 0.41
            project.save(root / "conflict", size, events)
            with self.assertRaisesRegex(ValueError, "binding conflict"):
                sketch.compile_file(SAMPLE, root / "blocked", guides=edit, onto=root / "conflict")

    def test_crossed_or_repeated_edges_rejected(self):
        for original, replacement in [
            (b"Q120 53", b"Q120 10"),
            (b'"opposite":"turn"', b'"opposite":"crest"'),
            (b'"opposite":"turn"', b'"opposite":"none"'),
        ]:
            with self.subTest(value=replacement), self.assertRaises(ValueError):
                sketch.decode(SAMPLE.read_bytes().replace(original, replacement))


class LightingTests(unittest.TestCase):
    def test_normal_and_forward_occlusion(self):
        shape = Ellipsoid((0, 0, 0), (3, 2, 1))
        points = np.array([[0, 0], [3, 0], [4, 0]])
        p, n, valid = shape.surface(points)
        np.testing.assert_allclose(p[0], [0, 0, 1])
        np.testing.assert_allclose(n[:2], [[0, 0, 1], [1, 0, 0]])
        np.testing.assert_array_equal(valid, [True, True, False])
        mat = Material(0.5, 0.1, 0.2)
        above = Ellipsoid((0, 0, 4), (1, 1, 1))
        below = Ellipsoid((0, 0, -4), (1, 1, 1))
        for blocker, want in [(above, 0), (below, 1)]:
            q = lighting(shape, points, (0, 0, 1), mat, [blocker])
            self.assertEqual(q["diffuse"][0], want)
            self.assertAlmostEqual(q["specular"][0], want * 0.2)
            self.assertFalse(q["visible"][-1])

    def test_light_direction_and_roughness(self):
        shape = Ellipsoid((0, 0, 0), (3, 2, 1), np.pi / 2)
        probes = np.array([[-1, 0], [1, 0]])
        rough = lighting(shape, probes, (1, 0, 1), Material(0.72, 0.2, 0.4))
        sharp = lighting(shape, probes, (1, 0, 1), Material(0.2, 0.2, 0.4))
        self.assertLess(rough["diffuse"][0], rough["diffuse"][1])
        self.assertLess(sharp["specular"][0], rough["specular"][0])
        with self.assertRaises(ValueError):
            lighting(shape, probes, (0, 0, 0), Material(0.5, 0.1, 0.2))
