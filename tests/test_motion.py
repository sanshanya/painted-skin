"""Numerical constraints and interventions, independent of the GPU or FFmpeg."""

import json
import math
import unittest

import numpy as np

from examples.pond.compare import CHANGE, delta
from examples.pond.evidence import Continuity, bounds, measures
from examples.pond.study import DRAFT, SOFT, metrics
from examples.pond.swim import PIN, Pond, skin
from painted_skin import project
from painted_skin.motion import Cue, Loop, Packet, Spine, Surface, soften_bend, spring


class MotionTests(unittest.TestCase):
    def test_distance_and_heading_across_the_origin(self):
        path = Loop(np.exp(1j * np.linspace(0, math.tau, 257)))
        s = np.linspace(-path.length * 5, path.length * 4, 129)
        np.testing.assert_allclose(path.at(s + path.length), path.at(s), atol=1e-12)
        np.testing.assert_allclose(
            path.heading(s + path.length) - path.heading(s), math.tau, atol=1e-12
        )
        for bad in ([0, 1, 1j, 2j, 3j], [0, 1, 1, 1j, 0], [0, 1, 2, 1, 0]):
            with self.assertRaises(ValueError):
                Loop(bad)

    def test_links_and_bind_point(self):
        angles = np.linspace(-0.4, 0.5, 100)
        curve = Spine(12 + 8j, 0.235, 480, angles)
        np.testing.assert_allclose(abs(np.diff(curve.center)), 4.8, atol=1e-12)
        self.assertAlmostEqual(curve.frame(0.235)[0], 12 + 8j)
        self.assertAlmostEqual(abs(curve.place(0.6, 3, 4) - curve.frame(0.6)[0]), 5)
        limit = soften_bend(angles, 10, 60, np.ones(99))
        self.assertLessEqual(abs(np.diff(limit)).max(), 0.1 / 60 + 1e-13)
        self.assertAlmostEqual(limit[0], angles[0])
        np.testing.assert_allclose(soften_bend(angles, 10, 60, np.zeros(99)), angles)
        with self.assertRaises(ValueError):
            soften_bend(angles, 10, 60, np.zeros(98))

    def test_hinge_and_time_local_cue(self):
        self.assertEqual(spring(0, 1, 0.5), (1.0, 0.0))
        gain, lag = spring(2, 2, 0.4)
        self.assertAlmostEqual(lag, math.pi / 2)
        self.assertAlmostEqual(gain, 1.25)
        with self.assertRaises(ValueError):
            spring(1, 1, 0)
        cue = Cue(0.98, 0.11, 5 + 10j)
        self.assertAlmostEqual(cue.sample(-0.02)[0], 5 + 10j)
        self.assertEqual(cue.sample(0.5), (0j, 0j))
        s = np.array([-0.02, 0.95, 0.02, 1.03])
        d = (cue.sample(s + 1e-6)[0] - cue.sample(s - 1e-6)[0]) / 2e-6
        np.testing.assert_allclose(cue.sample(s)[1], d, atol=1e-6)

    def test_surface_slope_is_the_derivative_of_the_height(self):
        terms = [(25, 80, 1.8, 4, 0.25), (-41, 59, 0.54, 2, 1)]
        wave = Packet(110 + 90j, 44, 11, 0.83, 1.3)
        surface = Surface(terms, 0.12, [wave])
        pts = np.array([110 + 90j, 152 + 97j, 180 + 4j, 0j])
        h, slope = surface.sample(pts)
        eps = 1e-5
        for unit, expected in ((1, slope.real), (1j, slope.imag)):
            d = (surface.sample(pts + unit * eps)[0] - surface.sample(pts - unit * eps)[0]) / (
                eps * 2
            )
            np.testing.assert_allclose(d, expected, atol=1e-8)
        np.testing.assert_allclose(h, Surface(terms, 1.12, [wave]).sample(pts)[0])
        with self.assertRaises(ValueError):
            Surface([(25, 30, 4, 1.5, 0.5)], 0.4)

    def test_refraction_is_depth_dependent(self):
        g = np.array([0j, 0.11j, 0.21 + 0j])
        np.testing.assert_allclose(Surface.apparent_offset(g, 25, 1), 0, atol=1e-12)
        shift = Surface.apparent_offset(g, 15)
        self.assertLess(shift[2].real, 0)
        self.assertEqual(shift[0], 0j)
        np.testing.assert_allclose(shift * 2, Surface.apparent_offset(g, 30))
        flat = Surface([], 0)
        np.testing.assert_allclose(flat.project(g, [1, 2, 3])[0], g)
        with self.assertRaises(ValueError):
            flat.project(g, 1, 0.9)


class PondTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = Pond()

    def test_binding_covers_original_and_retains_pressure(self):
        a = self.scene
        self.assertEqual(len(a.roles), 471)
        self.assertEqual([len(b.ids) for b in a.bodies.values()], [140, 142])
        events, poses, places = a.frame(290 / a.count)
        _, _, stats = project.compile_score(events, a.size)
        self.assertEqual(stats["strokes"], 519)
        self.assertEqual(stats["controls"], 2526)
        self.assertEqual(len({e["id"] for e in events}), len(events))
        for e in events:
            if e["id"] in a.roles:
                self.assertEqual(
                    [p[2] for p in e["control_points"]],
                    [p[2] for p in a.by_id[e["id"]]["control_points"]],
                )
        measures(a, poses, places)
        for owners in ({"a": [[1, 1, "bad"]]}, {"a": [[1, 1, "depth"], [1, 1, "mote"]]}, {}):
            with self.assertRaises(ValueError):
                skin({"a_001": "a"}, owners)

    def test_seeking_has_no_history_and_the_closing_step_is_smooth(self):
        a = self.scene
        pre = a.frame(-1 / a.count)[0]
        zero = a.frame(0)[0]
        self.assertEqual(a.frame(1)[0], zero)
        a.frame(0.56)
        self.assertEqual(a.frame((a.count - 1) / a.count)[0], pre)
        self.assertEqual(zero, a.frame(0)[0])
        c = Continuity()
        for f in [958, 959, 0]:
            c.add(a.frame(f / a.count)[0], f)
        self.assertLess(c.report["speed"]["wrap"], 9)
        self.assertLess(c.report["acceleration"]["wrap"], 0.8)
        self.assertNotEqual(zero, pre)

    def test_intervention_changes_wake_without_moving_other_spine(self):
        a = self.scene
        b = Pond(options=json.loads(CHANGE.read_text(encoding="utf8")))

        def compare(i):
            return delta(a, a.frame(i / a.count), b.frame(i / b.count))

        moment = compare(260)
        self.assertEqual(moment["gold"]["pull"], [-32.0, 20.0])
        self.assertEqual(moment["pearl"]["axis_px"], 0)
        self.assertGreater(moment["pearl"]["screen_px"], 0)
        late = compare(350)
        self.assertEqual(late["gold"]["pull"], [0, 0])
        self.assertGreater(late["gold"]["tail_px"], 1)
        self.assertGreater(late["layers"]["wake"], 0)
        self.assertEqual(compare(595)["changed"], 0)
        self.assertEqual(compare(0)["changed"], 0)

    def test_light_does_not_steer_and_refraction_does_not_bend_links(self):
        a = self.scene
        events, poses, places = a.frame(0.42)
        dark = Pond(options={"light": {"power": 0}})
        off = Pond(options={"water": {"refraction": 0}})
        draw, other, _ = dark.frame(0.42)
        _, straight, unbent = off.frame(0.42)
        for name in a.bodies:
            np.testing.assert_array_equal(poses[name][0].center, other[name][0].center)
            np.testing.assert_array_equal(poses[name][0].center, straight[name][0].center)
            np.testing.assert_array_equal(places[name][0], unbent[name][1])
            self.assertGreater(abs(places[name][0] - places[name][1]).max(), 0.1)
            np.testing.assert_allclose(
                poses[name][0].frame(PIN)[0], straight[name][0].frame(PIN)[0]
            )
        self.assertNotEqual(events, draw)

    def test_turn_fix_on_original_track(self):
        def read(opt):
            a = Pond(options=opt)
            b = a.bodies["pearl"]
            return metrics(b, b.anatomy(*b.pose(290 / a.count)), a.size, a.center)

        before, after = read(DRAFT), read(SOFT)
        self.assertEqual(before["stroke"], "pearl_veil_014")
        self.assertGreater(before["turn"], 70)
        self.assertLess(after["turn"], 53)
        self.assertGreater(after["spacing"], 10)

    def test_bounds_include_the_whole_brush(self):
        a = self.scene
        meta = {"strokes": [["gold_001", "gold", 2], ["pearl_001", "pearl", 1]]}
        raw = np.zeros((3, 12), "<f4")
        raw[:, :3] = [[10, 24, 2], [16, 24, 2], [29, 24, 3]]
        result = bounds(a, meta, raw.tobytes())
        self.assertEqual(result["edge"], {"gold": 7.0, "pearl": 20.0})
        self.assertEqual(result["separation"], 6.0)

    def test_invalid_animation_options(self):
        for opt in (
            {"source": "x"},
            {"motion": {"typo": 1}},
            {"motion": {"damping": -1}},
            {"light": {"elevation": float("nan")}},
            {"water": {"index": 0.2}},
            {"cues": [{}]},
        ):
            with self.assertRaises(ValueError):
                Pond(options=opt)
        with self.assertRaises(ValueError):
            self.scene.frame(float("inf"))
