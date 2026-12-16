import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_profiles import classify,measure,sections

class Profiles(unittest.TestCase):
    @staticmethod
    def trace(pos=0.,width=1.,height=55.,sign=1.):
        x=np.arange(-12,12.1,.5)
        y=135+sign*height*np.exp(-.5*((x-pos)/width)**2)
        return measure(y[None,:],np.array([sign]),8)[0]

    def test_dimensions(self):
        pos,contrast,width,peak=self.trace()
        self.assertEqual(pos,0)
        self.assertAlmostEqual(contrast,55,places=3)
        self.assertAlmostEqual(width,2.355,delta=.04)
        self.assertEqual(peak,190)
        self.assertAlmostEqual(self.trace(sign=-1)[3],80)
    def test_cases(self):
        for sign in (-1.,1.):
            ref=self.trace(sign=sign)
            for key,change in [('偏弱',dict(height=27)),('偏强',dict(height=89)),('过宽',dict(width=2.)),
                               ('未匹配',dict(height=0)),('接近',{}),('偏位',dict(pos=2.5)),('过窄',dict(width=.5))]:
                self.assertEqual(classify(ref,self.trace(sign=sign,**change)),key)
    def test_normal(self):
        arr=np.indices((90,90))[1].astype('f')
        one=np.array([1.])
        vertical=sections(arr,45*one,45*one,one,one*0)
        horizontal=sections(arr.T,45*one,45*one,one*0,one)
        np.testing.assert_allclose(horizontal,vertical,atol=.001)
        np.testing.assert_allclose(vertical[0],np.arange(33,57.1,.5),atol=.001)
