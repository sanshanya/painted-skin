import unittest
from copy import deepcopy

import numpy as np

from painted_skin import project
from painted_skin.layer_preview import Preview
from src.engine import Canvas
from src.sampling import SpatialCache, freeze_samples

SIZE = (283, 173)


def fixture():
    return [
        dict(op="layer.create", layer="paper", id="a", opacity=0.7),
        dict(op="layer.create", layer="ink", id="b"),
        dict(op="layer.create", layer="empty", id="c"),
        dict(
            op="stroke",
            layer="paper",
            id="background",
            preset="flat",
            color="#189A6E",
            diameter_px=114,
            control_points=[[0, 98, 0.4], [285, 90, 0.9]],
        ),
        dict(
            op="stroke",
            layer="ink",
            id="foreground",
            preset="taper",
            color="#eff3f9",
            diameter_px=38,
            control_points=[[25, 12, 0.95], [72, 145, 0.75]],
        ),
        dict(
            op="stroke",
            layer="ink",
            id="blur",
            preset="blur",
            diameter_px=18,
            strength=0.67,
            blur_radius_px=3,
            control_points=[[18, 50, 0.8], [80, 60, 0.91]],
        ),
        dict(op="layer.update", id="lock", layer="ink", alpha_lock=True, opacity=0.58),
        dict(
            op="stroke",
            layer="ink",
            id="stroke",
            preset="flat",
            color="#F17420",
            diameter_px=20,
            control_points=[[11, 70, 0.9], [72, 80, 0.9]],
        ),
    ]


class LayerTests(unittest.TestCase):
    def test_sample_cache_never_freezes_time_or_exposes_mutable_points(self):
        a = [[11, 7, 0.43, 0], [19, 8, 0.69, 370], [30, 26, 0.4, 620]]
        b = [[11, 7, 0.43, 0], [19, 8, 0.69, 120], [30, 26, 0.4, 443]]
        expected = [freeze_samples(pts) for pts in [a, b]]
        for limit in (0, 22, 250000):
            use = SpatialCache(limit)
            with use.active():
                out = freeze_samples(a)
                out["samples"][0][0] = 100
                self.assertEqual(freeze_samples(b), expected[1])
                with SpatialCache().active():
                    self.assertEqual(freeze_samples(a), expected[0])
                for x in range(5):
                    freeze_samples([[x + 4, 7, 0.6], [24, 28, 0.6]])
                self.assertLessEqual(use._cost, limit)
                self.assertEqual(freeze_samples(a), expected[0])
        self.assertNotEqual(expected[0]["samples"], expected[1]["samples"])

    def compare(self, preview, score):
        with Canvas(*SIZE) as canvas:
            canvas.apply_events(score)
            full = canvas.composite()
        pixels = preview.render(score)
        np.testing.assert_array_equal(full, pixels)
        return pixels

    def test_cache_ignores_lift_but_never_stale_under_moves_or_reorder(self):
        preview = Preview(SIZE)
        score = project.compile_score(fixture(), SIZE)[0]
        out = self.compare(preview, score)
        out[:] = 0
        self.assertEqual(preview.stats["reused"], 0)
        changed = deepcopy(score)
        changed[-1]["t0_ms"] += 500
        self.assertTrue(self.compare(preview, changed).any())
        self.assertEqual(preview.stats["reused"], 3)
        self.assertEqual(preview.stats["mixed_tiles"], 0)
        changed[0], changed[1] = changed[1], changed[0]
        self.compare(preview, changed)
        self.assertEqual(preview.stats["reused"], 3)
        self.assertGreater(preview.stats["mixed_tiles"], 0)
        moved = fixture()
        moved[4]["control_points"] = [[257, 20, 0.89], [281, 172, 0.44]]
        self.compare(preview, project.compile_score(moved, SIZE)[0])
        self.assertEqual(preview.stats["replayed"], 1)
        moved[0]["visible"] = False
        self.compare(preview, project.compile_score(moved, SIZE)[0])
        self.assertEqual(preview.stats["replayed"], 1)
        self.compare(preview, score)
        self.assertEqual(preview.stats["replayed"], 2)

    def test_feedback_and_alpha_dependencies(self):
        preview = Preview(SIZE)
        for clipped in [False, True, False]:
            events = fixture()
            events[1]["clip_to_below"] = clipped
            events[5].pop("blur_radius_px")
            events[5].update(preset="smudge", drag_px=6)
            events[-1].update(preset="eraser")
            score = project.compile_score(events, SIZE)[0]
            self.compare(preview, score)
            self.assertEqual(preview.stats["reused"], 0)
            if clipped:
                self.assertEqual(preview.stats["bytes"], 0)

    def test_budget_and_alpha_change(self):
        score = project.compile_score(fixture(), SIZE)[0]
        for budget in (0, 6000, 200000, 320000):
            preview = Preview(SIZE, budget=budget)
            self.compare(preview, score)
            self.assertLessEqual(preview.stats["bytes"], budget)
            other = deepcopy(score)
            other[-2]["opacity"] = 0.7
            self.compare(preview, other)
            self.assertLessEqual(preview.stats["bytes"], budget)
