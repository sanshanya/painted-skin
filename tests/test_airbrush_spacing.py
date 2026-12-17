import unittest

from src.presets import PresetStore


class SpraySpacing(unittest.TestCase):
    def test_spacing_is_local_to_one_stroke(self):
        store = PresetStore()
        original = store.build_brush("airbrush", {})
        event = {"dabs_per_actual_radius": 9}
        dense = store.build_brush("airbrush", event)
        self.assertEqual(dense["settings"]["dabs_per_actual_radius"]["base_value"], 9)
        self.assertEqual(original["settings"]["dabs_per_actual_radius"]["base_value"], 1.6)
        self.assertEqual(store.build_brush("airbrush", {}), original)
        self.assertEqual(store.build_brush("taper", event), store.build_brush("taper", {}))

    def test_spacing_guard(self):
        for n in (0, 13, float("nan"), float("inf")):
            with self.subTest(density=n), self.assertRaises(ValueError):
                PresetStore().build_brush("airbrush", {"dabs_per_actual_radius": n})
