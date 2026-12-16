import sys
from pathlib import Path
import unittest
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_analysis import Analyzer, STAGES, phase, compare, coherent, components, residual
from moon_progress import extends

class TestMoonAnalysis(unittest.TestCase):
    def test_stage_order(self):
        stages=[phase(k) for k in ['01构图','02骨架','03明度','04大色稿','06人体','08光效','10材质','14细线','16收笔','试画']]
        self.assertEqual(stages,[0,0,1,2,3,4,5,6,7,7])
        sizes=[STAGES[s][2] for s in stages]
        self.assertEqual(sizes,sorted(sizes,reverse=True))

    def test_zero_and_wrong_canvas(self):
        ref=Image.new('RGB',(80,100),'#dddddd')
        analyzer=Analyzer(ref)
        row=analyzer.analyze(ref,7)
        self.assertFalse(row['blocks'])
        self.assertFalse(row['issues'])
        self.assertEqual(row['rows']['全图']['detail'],0)
        with self.assertRaises(ValueError):
            analyzer.analyze(Image.new('RGB',(81,100)),2)

    def test_contiguous_cast(self):
        d=np.zeros((100,100,3),np.float32)
        d[26:63,32:68]=[-9,12,20]
        found=components(*coherent(d,9))
        self.assertEqual(len(found),1)
        self.assertLess(found[0]['delta'][0],0)
        self.assertGreater(found[0]['delta'][2],0)
        self.assertEqual(components(*coherent(np.full_like(d,32),9)),[])
        # Alternating errors are large at pixel level and cancel at large scales.
        d[::2]*=-1
        self.assertEqual(components(*coherent(d,9)),[])
        self.assertGreater(np.abs(residual(d,1)).mean(),np.abs(residual(d,33)).mean()*5)

    def test_change_uses_new_metric_on_both(self):
        prev=dict(primary='c65',rows={'全图':{'c65':1,'c33':8}})
        curr=dict(primary='c33',rows={'全图':{'c65':2,'c33':5}})
        ch=compare(prev,curr)
        self.assertEqual(ch['delta'],-3)
        self.assertEqual(ch['regions']['全图']['c65'],1)

    def test_branch(self):
        old=[dict(id='x',color='#ddd',parent_version='a')]
        trial=[dict(id='x',color='#ddd',parent_version='b'),dict(id='y')]
        self.assertTrue(extends(old,trial))
        trial[0]['color']='#eee'
        self.assertFalse(extends(old,trial))
