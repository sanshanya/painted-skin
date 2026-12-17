"""The same probe must be scored even if a nearby stronger feature appears."""

import unittest

import numpy as np

from painted_skin.analysis.compare import compare, fixed


class FrozenSites(unittest.TestCase):
    def setUp(self):
        self.grey = np.full((17, 25, 3), 128, np.uint8)
        self.ref = self.grey.copy()
        self.ref[8, 22] = 255
        self.ref[8, 2] = 1
        self.rows = [
            dict(
                id=p,
                point=[x, 8],
                axis=[2, 0],
                radius=2,
                polarity=p,
                profile=dict(reference=0, painting=0),
            )
            for x, p in [(22, "light"), (2, "shadow")]
        ]
        self.rows[0]["batch"] = 1
        for r, s in zip(self.rows, fixed(self.rows, self.ref, self.ref)[0]):
            r["profile"]["reference"] = round(s["actual"], 2)

    def test_two_signs_and_cropped_window(self):
        out = compare(self.rows, self.ref, self.grey, self.ref)
        self.assertEqual(out["summary"]["all"]["error"]["better"], 2)
        self.assertEqual(out["summary"]["remaining"]["count"], 1)
        self.assertAlmostEqual(out["records"][0]["before"]["15"], 127 / 150, 4)
        self.assertEqual(out["mae"][1], 0)
        self.assertTrue(all(r["after"]["actual"] > 0 for r in out["records"]))

    def test_never_relocate(self):
        shift = np.roll(self.ref, 2, axis=1)
        out = compare(self.rows, self.ref, self.grey, shift)
        self.assertTrue(all(r["after"]["actual"] < 0 for r in out["records"]))
        with self.assertRaises(ValueError):
            compare(self.rows, self.grey, self.grey, self.ref)
        with self.assertRaises(ValueError):
            compare(self.rows, self.ref, self.ref, self.grey)
        with self.assertRaises(ValueError):
            compare(self.rows, self.ref, self.grey, shift[:-1])
