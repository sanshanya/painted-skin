"""Replay the paired alternatives at full resolution; never read a generated plate here."""
from moon_hand_commit import joined
from moon_hand_build import (ROOT,OUT,BOX,Image,ES,META,Canvas,compile_plan,operations,
                             np,json,audit,features,difference,summarize)
from moon_regions import FOCUS
from src.engine import read_events_jsonl

def execute():
    events=read_events_jsonl(ROOT/'runs/Moon_R55/events.jsonl')
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    r=features(ref)
    results={}
    def record(name,im):
        im=im.convert('RGB')
        im.crop(BOX).save(OUT/(name+'.png'))
        d=difference(r,features(im))
        results[name]={k:summarize(d,box) for k,box in [('白蝶',FOCUS['手背白蝶']),('手背',(982,1720,1572,2126)),('指环',FOCUS['手背指环'])]}
    ref.crop(BOX).save(OUT/'original.png')
    record('old',Image.open(ROOT/'runs/Moon_R52/final.png'))
    branches={}
    for arm in ('A','B'):
        m,adj=joined(arm)
        ops=operations(m,'program')+adj
        es,meta=compile_plan(ES,META,dict(operations=ops),'Moon_R53')
        for v in ['Moon_R54','Moon_R55']:
            patch=json.loads((ROOT/'runs'/v/'plan.json').read_text())
            es,meta=compile_plan(es,meta,patch,v)
        _,summary=audit(es)
        branches[arm]=es
        print(arm,summary['strokes'],flush=True)
        if arm=='B':
            assert es==events
        else:
            (OUT/'control_plan.json').write_text(json.dumps(dict(base='Moon_R52',operations=ops,follow_with=['Moon_R54','Moon_R55']),ensure_ascii=False))
        with Canvas(*ref.size) as canvas:
            canvas.apply_events(es)
            im=Image.fromarray(canvas.composite())
            record(arm+'_full',im)
            if arm=='B':
                assert np.array_equal(im,Image.open(ROOT/'runs/Moon_R55/final.png'))
                for key in ['hand_shadow','hand_wings']:
                    Image.fromarray(canvas.export_layer(key)).save(OUT/(key+'.png'))
                canvas.update_layer('hand_wings',visible=False)
                Image.fromarray(canvas.composite()).crop(BOX).save(OUT/'B_shadow.png')
            canvas.update_layer('hand_wings',visible=False)
            canvas.update_layer('hand_shadow',visible=False)
            Image.fromarray(canvas.composite()).crop(BOX).save(OUT/(arm+'_bare.png'))
    changed=[]
    assert len(branches['A'])==len(branches['B'])
    for a,b in zip(branches['A'],branches['B']):
        if a!=b:
            assert a['layer']==b['layer']=='hand_structure'
            changed.append(a['id'])
    print('paired differences',changed,flush=True)
    (OUT/'paired.json').write_text(json.dumps(dict(scores=results,differing_ids=changed),ensure_ascii=False,indent=2))
if __name__=='__main__':execute()
