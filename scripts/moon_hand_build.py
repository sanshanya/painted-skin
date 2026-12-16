from moon_hand_split import *
from src.sampling import freeze_samples
from src.brush_limits import audit,rebuild
from moon_timeline import compile_plan
from moon_regions import features,difference,summarize
from pathlib import Path
import cv2 as cv
from moon_prune import fit
from src.engine import Canvas

removed.add('s2064')
BRACELET=['s1604','s2661','s2172','s2758']
# One old stroke spans a wing and a nail. Retain its nail end.
tip=next(e for e in ES if e['id']=='s2430')['control_points'][5:]
tip=[[x,y,p,t-tip[0][3]] for x,y,p,t in tip]
META=json.loads((ROOT/'runs/Moon_R52/run.json').read_text())
PREFIX=[dict(op='delete',ids=sorted(removed)),dict(op='patch',id='s2430',values={'control_points':tip})]
BASE,_=compile_plan(ES,META,dict(operations=PREFIX),'base')
roles={'shared':'指根与手背','program':'指间转折','model':'指间转折','shadow':'白蝶投影','wings':'白蝶翅面与收边'}
def marks():
    result={k:[] for k in roles}
    for line in Path(__file__).with_suffix('.paint').read_text().splitlines():
        if line.startswith(';') or not line:continue
        if line.startswith('@'):
            key=line[1:]
            continue
        col,d,o,*coords=line.split()
        q=[]
        for a in coords:
            x,y,p=map(float,a.split(','))
            q.append([x+930,y+1690,p])
        layer='hand_'+(key if key in ('shadow','wings') else 'structure')
        e=dict(id=f'hand_{key}_{len(result[key]):02}',op='stroke',layer=layer,group=layer,
               color='#'+col,diameter_px=float(d),opacity=float(o),preset='taper',flow=1.,
               intent=roles[key],tags=[roles[key]],**freeze_samples(q,'taper',.8,155))
        e['samples']=rebuild(e)
        result[key].append(e)
    return result

def operations(m,arm,show=True):
    ops=PREFIX.copy()
    last=BASE[-1]['id']
    for layer,name,items in [('hand_structure','手背与指根',m['shared']+m[arm]),
                             ('hand_shadow','蝶翼投影',m['shadow']),('hand_wings','手背白蝶',m['wings'])]:
        if layer=='hand_shadow':
            if not show:break
            ops.append(dict(op='move',ids=BRACELET,after=last,layer='hand_structure'))
            last=BRACELET[-1]
        uid='create_'+layer
        ops.append(dict(op='create_layer',id=uid,name=name,layer=layer,after=last))
        last=uid
        for item in items:
            e=item.copy()
            e.pop('samples')
            ops.append(dict(op='insert',after=last,event=e,gap_ms=600))
            last=e['id']
    return ops

def compile_events(m,arm,show=True):
    return compile_plan(ES,META,dict(operations=operations(m,arm,show)),'candidate')[0]

def metrics(im):
    d=difference(features(REF),features(im))
    return {k:summarize(d,box) for k,box in [('butterfly',(191,69,444,278)),('hand',(52,30,642,436))]}

def check(m,tag):
    for arm in ('program','model'):
        for show in (False,True):
            es=compile_events(m,arm,show)
            im=render(es)
            im.save(OUT/(tag+'_'+arm+('_final' if show else '_hand')+'.png'))
            if show:
                print(arm,metrics(im)['butterfly'])
                audit(es)
if __name__=='__main__':
    m=marks()
    print('before',metrics(Image.open(OUT/'R52.png'))['butterfly'])
    print(len(removed),{k:len(v)for k,v in m.items()})
    check(m,'first')
