import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_patch_review import stroke_changes, near


class PatchReviewTest(unittest.TestCase):
    def setUp(self):
        self.a = dict(op='stroke', id='a', color='#ffffff', seq=1, t0_ms=30)
        self.b = dict(self.a, id='b', seq=2, t0_ms=60)

    def test_equal_total_does_not_hide_replacement(self):
        stats = stroke_changes([self.a, self.b], [
            dict(op='layer.create', id='layer'),
            dict(self.b, seq=1, t0_ms=20), dict(self.a, id='c')])
        self.assertEqual((stats['before'], stats['after']), (2, 2))
        self.assertEqual(stats['inserted'], ['c'])
        self.assertEqual(stats['deleted'], ['a'])
        self.assertEqual(stats['changed_fields'], {})
        self.assertFalse(stats['reordered'])

    def test_separate_order_and_color(self):
        stats = stroke_changes([self.a, self.b], [self.b, dict(self.a, color='#ff0000')])
        self.assertTrue(stats['reordered'])
        self.assertEqual(stats['changed_fields'], {'a':['color']})

    def test_keep_crossing_strokes_and_layer_events(self):
        box = (100, 100, 150, 150)
        stroke = dict(self.a, diameter_px=2, samples=[[0,125,1,0],[200,125,1,1]])
        self.assertTrue(near(stroke, box))
        self.assertFalse(near(stroke, (300,100,350,150)))
        self.assertTrue(near(dict(op='layer.update'), box))
