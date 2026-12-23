import unittest
import io
from pathlib import Path

import numpy as np

from painted_skin import project
from painted_skin.relief import Ellipsoid, skin_transport
from src.engine import Canvas, edge_samples

SIZE = (180, 80)
INK = dict(
    op="stroke",
    layer="ink",
    id="contour",
    preset="taper",
    diameter_px=22,
    control_points=[[10, 40, 0.68], [160, 40, 0.68]],
    color="#D37958",
    hardness=0.85,
    sample_step_px=1,
)
PROFILE = [[0, 0.95, 1], [0.25, 0.95, 1], [0.6, 0.19, 0.18], [1, 0.19, 0.18]]


def score(**kwargs):
    return project.compile_score(
        [dict(op="layer.create", layer="ink", id="base"), dict(INK, **kwargs)], SIZE
    )[0]


def paint(events):
    with Canvas(*SIZE) as canvas:
        canvas.apply_events(events)
        return canvas.composite()


class EdgeTests(unittest.TestCase):
    def test_edge_controls_use_distance_not_time_or_index(self):
        e = dict(
            samples=[[1, 0, 0.5, 0], [2, 0, 0.5, 100], [5, 0, 0.5, 120]],
            edge_profile=[[0, 1, 1], [1, 0, 0]],
        )
        np.testing.assert_allclose(list(edge_samples(e, 0.8)), [[1, 0.8], [0.75, 0.6], [0, 0]])

    def test_continuous_application_and_streaming(self):
        events = score(edge_profile=PROFILE)
        img = paint(events)
        with Canvas(*SIZE) as canvas:
            canvas.apply_event(events[0])
            e = events[1]
            canvas.stroke_begin(e)
            previous = None
            for sample in e["samples"]:
                canvas.stroke_sample(e, sample, previous)
                previous = sample[-1]
            canvas.stroke_end(e)
            self.assertEqual(canvas.stroke_ops, 1)
            np.testing.assert_array_equal(img, canvas.composite())
        self.assertGreater(int(img[45, 35, 3]), int(img[45, 135, 3]) + 70)
        self.assertTrue((img[40, 25:145, 3] > 0).all())

    def test_constant_profile_matches_old_render(self):
        np.testing.assert_array_equal(
            paint(score()), paint(score(edge_profile=[[0, 0.85, 1], [1, 0.85, 1]]))
        )
        hard = paint(score(edge_profile=[[0, 1, 1], [0.35, 1, 1], [0.6, 0.1, 1], [1, 0.1, 1]]))
        self.assertGreater(int(hard[50, 35, 3]), int(hard[50, 135, 3]))

    def test_reject_invalid_profile(self):
        for bad in [
            [],
            [[0, 0.3, 1]],
            [[0, 1, 1], [1, 0.4, 2]],
            [[0, 0, 0], [0, 1, 1], [1, 1, 1]],
            [[0.2, 1, 1], [1, 0.5, 1]],
            [[0, 0, 0], [1, False, 0.5]],
            PROFILE * 4,
        ]:
            with self.subTest(profile=bad), self.assertRaises(ValueError):
                score(edge_profile=bad)
        with self.assertRaises(ValueError):
            score(edge_profile=PROFILE, preset="blur")

    @unittest.skipUnless(
        (Path(__file__).resolve().parents[1] / "gpu/target/tap.so").exists(),
        "no GPU capture helper",
    )
    def test_capture_sees_variable_opacity(self):
        from gpu.capture import record

        data = []
        for s in [score(), score(edge_profile=PROFILE)]:
            stream = io.BytesIO()
            stats = record(SIZE, s, stream)
            self.assertEqual(len(stats["strokes"]), 1)
            data.append(stream.getvalue())
        self.assertNotEqual(data[0], data[1])


class TransportTests(unittest.TestCase):
    def test_backlight_thickness_and_extinction(self):
        body = Ellipsoid((0, 0, 0), (4, 3, 2))
        q = skin_transport(body, [[0, 0], [3, 0], [5, 0]], (0, 0, -1), (0.1, 0.3, 0.6))
        self.assertAlmostEqual(q["thickness"][0], 4)
        np.testing.assert_allclose(q["transmission"][0], np.exp([-0.4, -1.2, -2.4]))
        self.assertLess(q["thickness"][1], 4)
        self.assertFalse(q["transmission"][2].any())
        self.assertFalse(
            skin_transport(body, [0, 0], (0, 0, 1), (0.1, 0.3, 0.6))["transmission"].any()
        )

    def test_blockers_and_environment(self):
        body = Ellipsoid((0, 0, 0), (1, 1, 1))
        front = Ellipsoid((0, 0, 3), (1, 1, 1))
        back = Ellipsoid((0, 0, -3), (1, 1, 1))

        def sample(blockers):
            return skin_transport(
                body, [0, 0], (0, 0, -1), (0.2, 0.2, 0.3), [((0, 0, 1), (0.2, 0.3, 0.4))], blockers
            )

        clear = sample([body])
        self.assertGreater(clear["environment"][2], clear["environment"][0])
        self.assertTrue(clear["transmission"].any())
        self.assertFalse(sample([front])["environment"].any())
        self.assertFalse(sample([back])["transmission"].any())
        with self.assertRaises(ValueError):
            skin_transport(body, [0, 0], (0, 0, 0), (0.2, 0.3, 0.4))
        with self.assertRaises(ValueError):
            skin_transport(body, [0, 0], (0, 0, 1), (-0.1, 0.2, 0.3))
