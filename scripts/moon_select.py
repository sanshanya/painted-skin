"""Restore a short list of sensitive strokes after inspecting the economy pass."""
from moon_timeline import load,write,OUT,ROOT
import json

def select():
    baseline,_=load()
    plan=json.loads((OUT/'Moon_R26.json').read_text())
    drop=set(plan['operations'][-1]['ids'])
    moderate=set(json.loads((OUT/'Moon_R25.json').read_text())['operations'][-1]['ids'])
    keep=set()
    for e in baseline:
        if e['op']!='stroke':continue
        uid=e['id']
        def touches(a,b,u,v):
            return any(a<=x<u and b<=y<v for x,y,q,t in e['samples'])
        if (touches(708,620,805,768) or
            (e['diameter_px']<12 and (touches(1230,65,1727,480) or touches(0,1935,405,2428))) or
            (uid not in moderate and (touches(690,1910,1100,2280) or touches(1325,1200,1550,1460)))):
            keep.add(uid)
    plan['operations'][-1]['ids']=sorted(drop-keep)
    plan['operations']=[op for op in plan['operations']
                        if not (op['op']=='patch' and (op['id'] in plan['operations'][-1]['ids'] or
                               op['id'] in ['s0109','s0110']))]
    plan['notes']='第六阶段处理手臂与衣料修正，保留独立图层。按最终可见度回修底稿，保护鼻唇、蝶翼与前臂细节。'
    (OUT/'restored.json').write_text(json.dumps(sorted(drop&keep),indent=1)+'\n')
    write('Moon_R28',plan,('06','08'))
if __name__=='__main__':select()
