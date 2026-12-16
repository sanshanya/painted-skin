"""Remove unsupported trial strokes and archive the accepted pressure gestures."""
from moon_lustre import *
from copy import deepcopy
from src.brush_limits import audit
from moon_patch_review import near
import sys

LAYERS=[('planes','发束、发影和下颌悬滴',['bangs','left','right','chin']),
        ('light','皮肤明暗与反射',['glow','valley','collar']),
        ('trails','沿手臂流下的水痕',['elbow','wrist','fore'])]

def prune(key):
    folder=OUT/key
    obj=json.loads((folder/'score.json').read_text())
    rect=obj['box']
    base=np.float32(Image.open(OLD).crop(rect).convert('RGB'))
    goal=np.float32(Image.open(REF).crop(rect).convert('RGB'))
    events=[{**e,'samples':rebuild(e)} for e in obj['events']]
    m=Brushes()
    try:
        alpha=[m(e,rect) for e in events]
    finally:m.close()
    before=[]
    for e,a in zip(events,alpha):
        before.append(base)
        base=base+(fit.rgb(e['color'])-base)*a[...,None]
    transmission=np.ones_like(a)
    over=np.zeros_like(goal)
    drop=[]
    for i in reversed(range(len(events))):
        e,a=events[i],alpha[i]
        x,y,w,h=cv.boundingRect(np.uint8(a>0))
        sl=np.s_[max(0,y-6):y+h+6,max(0,x-6):x+w+6]
        under=before[i][sl]
        color=fit.rgb(e['color'])
        def cost(z):
            delta=over[sl]+transmission[sl][...,None]*z-goal[sl]
            gray=cv.cvtColor(delta,cv.COLOR_RGB2GRAY)
            band=gray-cv.GaussianBlur(gray,(9,9),1.6)
            return cv.norm(delta,cv.NORM_L1)/3+cv.norm(band,cv.NORM_L1)*.62
        gain=cost(under)-cost(under+(color-under)*a[sl][...,None])
        if gain<6:
            drop.append(e['id'])
            continue
        over+=(transmission*a)[...,None]*color
        transmission*=1-a
    print(key,len(events)-len(drop),'dropped',*[i.split('_')[-1] for i in drop],flush=True)
    obj['events']=[e for e in obj['events'] if e['id'] not in drop]
    (folder/'accepted.json').write_text(json.dumps(obj,ensure_ascii=False,indent=1))
    return obj['events']

def assemble():
    meta,events=load('R67')
    ops=json.loads((OUT/'soft.json').read_text())
    after=events[-1]['id']
    for name,title,keys in LAYERS:
        layer='lustre_'+name
        new='make_'+layer
        ops.append(dict(op='create_layer',after=after,id=new,layer=layer,name=title))
        after=new
        for k in keys:
            for e in prune(k):
                e['layer']=layer
                ops.append(dict(op='insert',event=e,after=after,gap_ms=415))
                after=e['id']
    doc=dict(base=meta['version'],operations=ops,notes='分开画硬边发影、肤色明暗转折和水膜反光。以 R67 为底层，回到两处早期阴影柔化接缝。')
    final,_=compile_plan(events,meta,doc,'Moon_R68')
    audit(final)
    (OUT/'plan.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1))
    return doc
if __name__=='__main__':
    doc=assemble()
    if 'archive' in sys.argv:
        from moon_clarity import save_plan
        save_plan('R68','R67',doc['operations'],doc['notes'])
