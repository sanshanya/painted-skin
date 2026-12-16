"""Rebuild the eyes as early, ordered, connected gestures."""
from view_moon_eyes import OUT,stream,stages,study,original,exported
from moon_timeline import compile_plan,ROOT,move
from src.sampling import freeze_samples
from pathlib import Path
import json

def obsolete(es):
    ids=set()
    for lo,hi in [(117,136),(141,159),(704,711),(717,717),(720,723),(922,953)]:
        ids.update(f's{i:04d}' for i in range(lo,hi+1))
    ids.update('s1369 s1564 s1867 s2149 s2307 s2363 s2499 s2622 s2709 s2714 s2789 s2810 s2848 s3101 s3170 s3267 s3350 R30_0684'.split())
    return [e['id'] for e in es if e['id'] in ids or ('R34_0048'<=e['id']<='R34_0063')]

def marks():
    for line in Path(__file__).with_suffix('.paint').read_text().splitlines():
        if not line or line.startswith(';'):continue
        if line.startswith('@'):
            intent=line[2:];continue
        key,hue,d,*path=line.split()
        pts=[list(map(float,t.split(','))) for t in path]
        for p in pts:p[2]/=100
        yield dict(id='eye_'+key,intent=intent,group='eyes',op='stroke',layer='face',preset='taper',
                   color='#'+hue,diameter_px=float(d),opacity=1.,flow=1.,control_points=pts,
                   sample_step_px=.85,tags=['moon_eyes.paint',key])
def plan(es,mode='fringe'):
    ops=[dict(op='delete',ids=obsolete(es)+['s0031','s0032'])]
    draft='s0030'
    anchor='s0191' if mode=='fringe' else 's0139'
    ops.append(move(['s0703','s0719','s0727'],anchor,mode))
    anchor='s0727'
    for e in marks():
        key=e['tags'][1]
        if key[1:] in ('root','lowerInk','crest','corner'):
            guide=dict(e,id='guide_'+key,layer='sketch',group='sketch',intent='眼裂和睫毛整体轮廓',
                       color='#ffbad1',diameter_px=3.2)
            ops.append(dict(op='insert',event=guide,after=draft))
            draft=guide['id']
        e['layer']=mode
        ops.append(dict(op='insert',event=e,after=anchor))
        anchor=e['id']
    return ops
def trial(mode):
    es,m=stream()
    a,b=compile_plan(es,m,dict(operations=plan(es,mode)),'trial')
    return stages(a,[b['end_event_counts'][1],next(e['seq'] for e in a if e['id']=='eye_Rtip3'),b['end_event_counts'][4],len(a)])
if __name__=='__main__':
    f=trial('face')
    h=trial('fringe')
    study('options',[('原画',original()),('眼形 · 遮挡前',h[1]),('脸层 · 终稿',f[-1]),('发层 · 终稿',h[-1])])
    study('initial',[('02',h[0]),('05',h[2])])
