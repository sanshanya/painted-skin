from pathlib import Path
import sys
import unittest
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_loupe import line_rgb
from moon_metal_report import changes


class LoupeTest(unittest.TestCase):
    def test_directed_color_section(self):
        im=Image.new('RGB',(3,2))
        im.putpixel((2,1),(100,200,255))
        forward=line_rgb(im,[0,1,2,1])
        rev=line_rgb(im,[2,1,0,1])
        self.assertEqual(len(forward['luma']),5)
        self.assertEqual(forward['rgb'],rev['rgb'][::-1])
        self.assertEqual(forward['rgb'][-1],[100,200,255])
        self.assertEqual(forward['contrast'],forward['luma'][-1])

    def test_off_image_and_empty(self):
        im=Image.new('RGB',(3,2))
        for line in [[1,1,1,1],[1,1,3,1],[0,-1,1,1],[1,1,1,2]]:
            with self.assertRaises(ValueError):
                line_rgb(im,line)

    def test_spill_outside_both_windows(self):
        im=np.zeros((10,9,3),dtype='uint8')
        new=im.copy()
        new[[1,4,7],[1,4,7],0]=1
        self.assertEqual(changes(im,new,[(0,0,4,4),(6,6,8,8)]),
            dict(changed=3,bounds=[1,1,8,8],outside=1))
        self.assertFalse(changes(im,im,[])['bounds'])
