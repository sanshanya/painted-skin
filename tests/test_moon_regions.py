import sys
from pathlib import Path
import unittest
from PIL import Image, ImageDraw
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_regions import features, difference, summarize


class RegionalTest(unittest.TestCase):
    def setUp(self):
        self.blank = Image.new('RGB', (128,128), '#808080')
        self.flat = features(self.blank)
        self.box = (40,40,88,88)

    def mark(self, value):
        im = self.blank.copy()
        ImageDraw.Draw(im).ellipse((57,57,71,71), fill=(value,)*3)
        return features(im)

    def test_constant_image(self):
        d = summarize(difference(self.flat,self.flat), self.box)
        self.assertIsNone(d['miss_pct'])
        self.assertIsNone(d['extra_pct'])
        for k in ('tone','rgb','miss','extra','noisy','detail'):
            self.assertEqual(d[k],0)

    def test_missing_or_extra(self):
        bright = self.mark(253)
        missing = summarize(difference(bright,self.flat), self.box)
        extra = summarize(difference(self.flat,bright), self.box)
        self.assertEqual(missing['miss_pct'],100.)
        self.assertEqual(extra['extra_pct'],100.)
        self.assertEqual(missing['miss'],extra['extra'])
        self.assertGreater(extra['noisy'],0)

    def test_faint_local_detail(self):
        d = difference(self.mark(133),self.flat)
        small = summarize(d,self.box)
        self.assertEqual(small['ref_edges'],0)
        self.assertGreater(small['detail'],0)
        self.assertGreater(small['rgb'],summarize(d,(0,0,128,128))['rgb'])
        with self.assertRaises(ValueError):
            summarize(d,(-1,0,40,40))

    def test_edge_match_across_crop(self):
        def boundary(x):
            im=self.blank.copy()
            ImageDraw.Draw(im).rectangle((x,0,127,127),fill='white')
            return features(im)
        d=difference(boundary(64), boundary(66))
        row=summarize(d,(45,0,65,128))
        self.assertGreater(row['ref_edges'],0)
        self.assertEqual(row['miss'],0)
