import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_glaze import rgb_solution


class GlazeTest(unittest.TestCase):
    def setUp(self):
        self.base=np.full((6,9,3),80.,np.float32)
        self.weight=np.ones((6,9),np.float32)
        self.prior=np.array([90.,90.,90.])
        self.a=np.linspace(.1,.8,9)[None,:]*self.weight

    def test_tinted_paint_on_top(self):
        through=self.weight*.68
        later=(1-through[:,:,None])*np.array([75.,18.,20.])
        ink=np.array([109.,76.,63.])
        target=later+through[:,:,None]*(self.base+(ink-self.base)*self.a[:,:,None])
        result=rgb_solution(self.base,through,later,self.a,target,self.weight,self.prior,40)
        np.testing.assert_allclose(result,ink,atol=1)
        self.assertEqual(result.shape,(3,))

    def test_unobservable(self):
        for through,alpha in [(self.weight,0*self.a),(0*self.weight,self.a)]:
            result=rgb_solution(self.base,through,0*self.base,alpha,self.base+30,self.weight,self.prior,60)
            np.testing.assert_array_equal(result,self.prior)

    def test_swatch_bound(self):
        result=rgb_solution(self.base,self.weight,0*self.base,self.a,self.base+130,self.weight,self.prior,7)
        np.testing.assert_array_equal(result,self.prior+7)
