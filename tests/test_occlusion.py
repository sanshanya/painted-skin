import unittest

import numpy as np

from painted_skin.analysis import occlusion


def sample(rear):
    return [
        dict(op="layer.create", id="a", layer="back"),
        dict(op="layer.create", id="b", layer="front"),
        dict(op="layer.create", id="c", layer="top"),
        dict(
            op="stroke",
            layer="back",
            id="paper",
            preset="flat",
            diameter_px=78,
            hardness=1,
            color="#24282c",
            control_points=[[-37, 25, 1], [130, 25, 1]],
        ),
        dict(
            op="stroke",
            layer="front",
            id="edge",
            preset="flat",
            diameter_px=32,
            hardness=1,
            color="#102030",
            control_points=[[28, 9, 1], [28, 55, 1]],
        ),
        dict(
            op="stroke",
            layer=rear,
            id="light",
            preset="flat",
            diameter_px=16,
            hardness=1,
            color="#fff5f1",
            control_points=[[0, 24, 1], [77, 24, 1]],
        ),
    ]


class OcclusionTests(unittest.TestCase):
    def test_front_to_back(self):
        spec = dict(rear=["light"], front_layers=["front"], box=[0, 0, 72, 48])
        bad, a, x = occlusion.study((72, 48), sample("top"), spec)
        good, b, y = occlusion.study((72, 48), sample("back"), spec)
        np.testing.assert_array_equal(x, y)
        self.assertGreater(bad["exceeded"], 0)
        self.assertEqual(good["exceeded"], 0)
        self.assertGreater(good["changed"], 0)
        self.assertGreater(bad["peak_excess"], 50)
        self.assertTrue(np.any(a != b))

    def test_fractional_transmission_and_rounding_allowance(self):
        a = np.array([[[120, 0, 0, 255], [131, 0, 0, 255], [4, 0, 0, 255]]], dtype="u1")
        b = np.zeros_like(a)
        b[..., 3] = 255
        t = np.array([[0.5, 0.5, 0.01]])
        got = occlusion.measure(a, b, t, [0, 0, 3, 1])
        self.assertEqual(got["exceeded"], 1)
        self.assertEqual(got["peak_excess"], 2)
        self.assertEqual(got["strongest"], [1, 0])
        with self.assertRaises(ValueError):
            occlusion.measure(a, b, np.ones_like(t), [0, 0, 3, 1])

    def test_bad_test_or_dependent_layer(self):
        spec = dict(rear=["light"], front_layers=["front"], box=[0, 0, 72, 48])
        for override in (
            dict(front_layers=["none"]),
            dict(rear=["edge"]),
            dict(rear=["light", "light"]),
            dict(box=[7, 10, 50, 8]),
            dict(box=[1, 2, 50, 100]),
            dict(front_layers=[]),
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                occlusion.study((72, 48), sample("back"), dict(spec, **override))
        events = sample("back")
        events[1]["clip_to_below"] = True
        with self.assertRaisesRegex(ValueError, "independent"):
            occlusion.study((72, 48), events, spec)
