import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_relief import relief,review

class TestRelief(unittest.TestCase):
    def test_flat_step_and_identity(self):
        a=np.full((84,96),100,np.float32)
        a[:,48:]=180
        for arr in relief(a,3,.8):self.assertLess(float(arr.max()),.001)
        self.assertTrue(all(not z['candidates'] and z['error']==0 for z in review(a,a,{'all':(0,0,96,84)})['all']))

    def test_separate_queues(self):
        art=np.full((80,100),160,np.float32)
        ref=art.copy()
        ref[28:52,19:22]+=8
        ref[30:45,63:65]-=48
        data=review(ref,art,{'left':(8,14,45,64),'right':(55,15,83,68)},1)
        self.assertTrue(19<=data['left'][0]['candidates'][0]['point'][0]<=21)
        self.assertTrue(63<=data['right'][1]['candidates'][0]['point'][0]<=64)
        self.assertFalse(data['left'][1]['candidates'])
        with self.assertRaises(ValueError):review(ref,art[:40],{})
        with self.assertRaises(ValueError):review(ref,art,{'bad':(-1,0,5,3)})

    def test_nearby_feature(self):
        a=np.full((64,64),120,np.float32)
        a[:,28:31]+=30
        z=review(a,np.roll(a,1,axis=1),{'a':(10,12,50,40)})['a'][0]
        self.assertGreater(z['error'],0)
        self.assertFalse(z['candidates'])
