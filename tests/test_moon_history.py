import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moon_timeline import compile_plan,move
from moon_history import History,targets
from src.paintlib import Painter
from src.engine import read_events_jsonl

class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path=Path(self.tmp.name)
        p=Painter('start',width=56,height=64,origin=(0,0))
        p.begin_chapter('A',stage='A')
        p.layer_create('ground')
        p.stroke('ground','taper','#264263',10,[(1,2),(11,45)],intent='base')
        p.begin_chapter('B',stage='B')
        p.layer_create('light')
        p.stroke('light','taper','#f1f1f1',2,[(3,7),(29,39)],intent='tip')
        p.end_chapter()
        self.meta=p.dump(path,extra_meta={'end_event_counts':[2,4]})
        self.source=read_events_jsonl(path/'events.jsonl')
        self.repo=History(path/'history')
        self.repo.init(path,'start')

    def test_revise_and_switch(self):
        plan={'operations':[dict(op='patch',id='s0002',values={'control_points':[[2,4],[14,40]]})]}
        self.repo.commit('edit','start','s0002',plan)
        self.repo.switch('edit')
        events,meta=self.repo.snapshot()
        self.assertNotEqual(events[1]['samples'],self.source[1]['samples'])
        self.assertEqual(events[-1]['samples'],self.source[-1]['samples'])
        self.assertEqual(meta['chapters'][0]['end_ms'],meta['chapters'][1]['start_ms'])
        self.assertEqual(meta['chapters'][1]['start_ms'],events[2]['t0_ms'])
        self.repo.switch('start')
        self.assertEqual(self.repo.snapshot()[0],self.source)
        self.assertEqual(len(targets(self.source)),2)
        self.assertTrue(self.repo.render('edit','s0002').is_file())
        with self.assertRaises(ValueError):self.repo.commit('edit','start',None,{'operations':[]})

    def test_insert_delete_and_move(self):
        event=dict(self.source[1],id='added')
        ops=[dict(op='insert',event=event,after='s0002'),dict(op='delete',ids=['s0002']),
             move(['s0004'],'added','ground')]
        events,meta=compile_plan(self.source,self.meta,{'operations':ops},'v')
        self.assertEqual([e['id'] for e in events],['L0001','added','s0004','L0003'])
        self.assertEqual(meta['stroke_count'],2)
        self.assertEqual(meta['end_event_counts'],[3,4])
        self.assertEqual(events[2]['stage'],'A')
        self.assertEqual(events[2]['layer'],'ground')

    def test_reject_cross_goal_edit_and_invalid_layer_order(self):
        with self.assertRaises(ValueError):
            self.repo.commit('x','start','s0002',dict(operations=[dict(op='delete',ids=['s0004'])]))
        with self.assertRaises(ValueError):
            self.repo.commit('x','start',None,dict(operations=[move(['s0004'],'s0002')]))
        self.assertFalse(self.repo.ref('x').exists())
        with self.assertRaises(ValueError):self.repo.ref('../start')

    def test_binding_tracks_early_curve_only(self):
        link=dict(op='bind',id='s0004',guide='s0002')
        self.repo.commit('linked','start',None,dict(operations=[link]))
        change=dict(op='patch',id='s0002',values=dict(control_points=[[3,8],[40,13]]))
        self.repo.commit('edit','linked','s0002',dict(operations=[change]))
        events,_=self.repo.snapshot('edit')
        self.assertEqual(events[1]['control_points'],events[3]['control_points'])
        self.assertEqual(events[3]['color'],self.source[3]['color'])
        self.assertEqual(events[3]['layer'],'light')
        self.assertNotEqual(self.repo.snapshot('linked')[0][3]['samples'],events[3]['samples'])
        with self.assertRaises(ValueError):
            self.repo.commit('illegal','linked',None,dict(operations=[dict(change,id='s0004')]))
        self.repo.commit('unlink','linked',None,dict(operations=[dict(link,guide=None),change]))
        detached,_=self.repo.snapshot('unlink')
        self.assertNotEqual(detached[1]['control_points'],detached[3]['control_points'])

    def test_binding_rejects_missing_guide(self):
        for target in ('s0004','missing','L0001'):
            with self.assertRaises(ValueError):
                compile_plan(self.source,self.meta,dict(operations=[
                    dict(op='bind',id='s0002',guide=target)]),'bad')

    def test_additive_paint_layer(self):
        new=dict(op='create_layer',after='s0004',id='next_layer',layer='wet',name='water')
        stroke=dict(self.source[1],layer='wet',id='wet_01')
        plan=dict(operations=[new, dict(op='insert',after='next_layer',event=stroke)])
        self.repo.commit('wet','start',None,plan)
        events,meta=self.repo.snapshot('wet')
        self.assertEqual([e['op'] for e in events[-2:]],['layer.create','stroke'])
        self.assertEqual(meta['stroke_count'],3)
        self.assertEqual(events[1]['samples'],self.source[1]['samples'])
        for bad in (dict(new,layer='ground'),dict(new,mask_layer='ground'),dict(new,id='s0002')):
            with self.assertRaises(ValueError):
                compile_plan(self.source,self.meta,dict(operations=[bad]),'bad')

    def test_moon_rejects_stamps_before_storing(self):
        meta=dict(self.meta,canvas={'width':1727,'height':2428})
        self.repo.store('moon',dict(parent=None,events=self.source,meta=meta),self.source)
        self.repo.commit('ok','moon',None,dict(operations=[]))
        stamp=dict(self.source[1],id='stamp',texture='face.png')
        with self.assertRaisesRegex(ValueError,'unknown event fields'):
            self.repo.commit('bad','moon',None,dict(operations=[
                dict(op='insert',event=stamp,after='s0002')]))
        self.assertFalse(self.repo.ref('bad').exists())
