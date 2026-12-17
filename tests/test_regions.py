import unittest

import numpy as np
from painted_skin.analysis.regions import measure


class RegionTest(unittest.TestCase):
    def test_local_regression_despite_average_gain(self):
        ref = np.zeros((30, 40, 3), np.uint8)
        old = ref + 10
        new = ref.copy()
        new[17:21, 26:30] = 20
        result = measure(ref, old, new, {"wing": [10, 5, 30, 21]}, 4)["wing"]["rgb"]
        self.assertLess(result["after"], result["before"])
        self.assertEqual(result["worst"], dict(box=[26, 17, 30, 21], increase=10))

    def test_small_region(self):
        image = np.zeros((20, 20, 3), np.uint8)
        result = measure(image, image, image, {"a": [0, 0, 1, 2]})
        self.assertIsNone(result["a"]["edge"]["worst"])
        self.assertIsNone(result["a"]["rgb"]["worst"])

    def test_invalid_input(self):
        image = np.zeros((20, 20, 3), np.uint8)
        for box in ([1, 0, 3, 21], [0, 0, 0, 3], [1, 3]):
            with self.assertRaises(ValueError):
                measure(image, image, image, {"a": box})
        with self.assertRaises(ValueError):
            measure(image, image, image[1:], {"a": [0, 0, 2, 2]})
