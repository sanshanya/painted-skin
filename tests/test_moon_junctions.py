import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_junctions import review

class TestJunctions(unittest.TestCase):
    def setUp(self):
        self.a=np.full((70,80,3),45,np.uint8)
        self.a[:,40:]=195
        self.region={'A':(10,10,70,60)}
    def check(self,b):
        return review(self.a,b,self.region)['areas']['A']
    def test_step(self):
        data=self.check(self.a)
        self.assertEqual(data['counts'],[50,0,0,0,0])
        self.assertEqual(data['shift'],0)
        self.assertEqual(data['gradient'],0)
        self.assertEqual(sum(v['pixels'] for v in data['bands'].values()),3000)
        self.assertEqual(self.check(np.roll(self.a,2,axis=1))['counts'][2],50)
        self.assertEqual(self.check(240-self.a)['counts'][1],50)
        self.assertEqual(self.check(self.a//2)['counts'][3],50)
    def test_paths(self):
        self.a[:,:40]=[255,0,0]
        self.a[:,40:]=[0,130,0]
        paths={'step':[(40,12),(40,54)],'crossing':[(11,28),(58,28)]}
        report=review(self.a,self.a,self.region,paths)['paths']
        self.assertGreater(report['step']['count'],40)
        self.assertEqual(report['crossing']['count'],0)
        self.a[:]=0
        self.assertIsNone(self.check(self.a)['bands']['edge']['rgb'])
        self.assertEqual(self.check(self.a)['count'],0)
        with self.assertRaises(ValueError):self.check(self.a[:20])

    def test_scan_without_guides(self):
        from moon_junctions import scan
        art=self.a.copy()
        art[:32]=45
        d=scan(self.a,art,32,6)
        self.assertEqual(d['by_total'][0],(32,0,64,32))
        self.assertGreater(d['ranked'][0]['clusters'][0]['count'],10)
        self.assertEqual(d['count'],sum(d['counts']))
