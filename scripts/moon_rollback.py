"""Counterfactual replay. Restore one historical stroke plus linked guides at a time."""
from moon_visible_review import ROOT, OUT, read_events_jsonl, json, np
from moon_regions import features, difference, summarize
from src.engine import Canvas
from PIL import Image

def revert(uid, current, previous):
    a,b=current[uid],previous[uid]
    ops=[]
    values={}
    for k in ['color','opacity','diameter_px','control_points']:
        if a[k]==b[k]: continue
        if k=='control_points' and a.get('guide_id'):
            ops.append(dict(op='patch',id=a['guide_id'],values={k:b[k]}))
        else:values[k]=b[k]
    if values:ops.append(dict(op='patch',id=uid,values=values))
    return ops

def evaluate(region,box,changes,current,prev):
    x,y,u,v=box
    target=features(Image.open(ROOT/'reference/source.jpg').crop(box))
    def hits(e):
        if e['op']!='stroke':return True
        p=np.array(e['samples'])[:,:2]
        a,b=p.min(0)
        r,s=p.max(0)
        d=1.5*e['diameter_px']+8
        return r+d>=x and s+d>=y and a-d<u and b-d<v
    subset=[e['id'] for e in current.values() if hits(e) or hits(prev[e['id']])]
    def render(removed):
        with Canvas(u-x,v-y,(x,y)) as c:
            c.apply_events([prev[k] if k in removed else current[k] for k in subset])
            return Image.fromarray(c.composite()).convert('RGB')
    base=render(set())
    baseline=Image.open(ROOT/'runs/Moon_R50/final.png').convert('RGB').crop(box)
    drift=abs(np.float32(base)-np.float32(baseline))
    print(region,'viewport drift',float(drift.mean()),int(drift.max()),flush=True)
    if drift.mean()>.1:raise ValueError('inaccurate local replay')
    def measure(im):
        d=difference(target,features(im))
        return summarize(d,(0,0,u-x,v-y))
    def loss(s):
        return (s['rgb']+1.6*s['detail']+.5*s['tone'])*(u-x)*(v-y)+80*s['miss']+180*s['extra']+120*s['noisy']
    before=best=measure(base)
    removed=set()
    ops=[]
    for group,uid,*_ in changes:
        if group!=region:continue
        action=revert(uid,current,prev)
        ids={a['id'] for a in action}|{uid}
        for e in current.values():
            if e.get('guide_id') in ids:ids.add(e['id'])
        candidate=measure(render(removed|ids))
        if loss(candidate)<loss(best)-12 and candidate['rgb']<=before['rgb']+.003:
            removed.update(ids)
            ops.extend(action)
            best=candidate
            print(region,uid,flush=True)
    print(region,[(k,before[k],best[k])for k in ['miss','extra','noisy','rgb','detail']],flush=True)
    return ops

if __name__=='__main__':
    changes=json.loads((OUT/'changes.json').read_text())
    prev,current=[{e['id']:e for e in read_events_jsonl(ROOT/f'runs/Moon_R{n}/events.jsonl')} for n in (49,50)]
    ops=[]
    for region,box in [('wing',(150,1870,460,2320)),('hood',(0,0,520,700))]:
        ops.extend(evaluate(region,box,changes,current,prev))
        (OUT/'rollback.json').write_text(json.dumps(ops))
