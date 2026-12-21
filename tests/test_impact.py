import unittest

import numpy as np

from painted_skin.analysis.compare import fixed
from painted_skin.analysis.impact import assess


class ImpactTests(unittest.TestCase):
    def setUp(self):
        self.base = np.full((143, 156, 3), 125, np.uint8)
        self.ref = self.base.copy()
        self.ref[65, 70] = 240
        self.q = dict(
            id="1",
            point=[70, 65],
            axis=[2, 0],
            radius=2,
            polarity="light",
            profile=dict(painting=999),
        )

    def test_counts_damage_outside_the_probe(self):
        new = self.ref.copy()
        new[142, 155] = 0
        a = assess([self.q], self.ref, self.base, new)
        f = a["footprint"]
        self.assertEqual([f[k] for k in ("changed", "better", "worse", "tied")], [2, 1, 1, 0])
        self.assertEqual(f["bounds"], [70, 65, 156, 143])
        self.assertGreater(f["rgb_mae_after"], f["rgb_mae_before"])
        self.assertEqual(a["probes"]["error"]["better"], 1)
        self.assertEqual(a["records"][0]["after"]["63"], 0)

    def test_no_change_or_wrong_reference(self):
        f = assess([], self.ref, self.base, self.base)["footprint"]
        self.assertIsNone(f["bounds"])
        self.assertIsNone(f["rgb_mae_after"])
        with self.assertRaises(ValueError):
            assess([dict(self.q, profile=dict(reference=0))], self.ref, self.base, self.base)
        with self.assertRaises(ValueError):
            assess([], self.ref, self.base, self.base[1:])

    def test_local_patches_use_the_analyzer_scales_even_at_a_border(self):
        ref = np.random.default_rng(66).integers(0, 256, self.base.shape, dtype=np.uint8)
        rows = [
            dict(self.q, point=[r, r], axis=[r, 0], radius=r, profile=dict(reference=0))
            for r in (2, 4, 7, 12, 20)
        ]
        target, _ = fixed(rows, ref, ref)
        for q, t in zip(rows, target):
            q["profile"]["reference"] = round(t["actual"], 2)
        results = assess(rows, ref, self.base, ref)
        for item, expected in zip(results["records"], target):
            self.assertAlmostEqual(item["target"], expected["actual"], delta=0.001)
