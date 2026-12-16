"""Evaluate hand-authored interface lines through the real stack and prefer early placement."""
from moon_ink_stack import *
from moon_lustre import Cluster
from moon_optics import tune
from moon_patch_review import compare_sheet
from collections import Counter
import sys
def lines(name,box,title,doc):
    g=Cluster(name,box,title)
    for line in doc.strip().splitlines():
        intent,rgb,d,a,*path=line.split()
        pts=[[float(v) for v in p.split(',')] for p in path]
        for j,pt in enumerate(pts):
            if len(pt)==2:pt.append(.09 if j in (0,len(pts)-1) else .87)
        g.line(intent,rgb,float(d),float(a),*pts,h=.96,move=4.8,span=.30,limit=30)
    return g

def trial(g):
    rect=g.box
    l,t,r,b=rect
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(rect)
    goal=np.float32(ref)
    old=Image.open(ROOT/'runs/Moon_R69/final.png').convert('RGB').crop(rect)
    start=np.float32(Image.open(OUT/'base.png').crop(rect))
    stack=[]
    for i in range(len(DEPTHS)):
        rgba=np.float32(np.load(OUT/f'slice{i}.npy',mmap_mode='r')[t:b,l:r])
        a=rgba[:,:,3:4]/255
        stack.append((rgba[:,:,:3]*a,1-a))
    if g.key.startswith("fine"):
        # Insert the earlier groups into the depth model before testing finishing lines.
        from moon_ink_marks import groups
        start=np.float32(Image.open(OUT/'first.png').crop(rect))
        with Canvas(r-l,b-t,(l,t)) as c:
            for j in range(len(stack)):c.create_layer(str(j))
            for prev in groups():
                if prev.key.startswith("fine"):continue
                for row in json.loads((OUT/(prev.key+'.json')).read_text()):
                    s=row['event']
                    c.draw_stroke(dict(s,samples=rebuild(s),layer=str(row['depth'])))
            for j,(paint,thru) in enumerate(stack):
                rgba=np.float32(c.export_layer(str(j)))
                a=rgba[:,:,3:4]/255
                paint+=a*(rgba[:,:,:3]-paint)
                thru*=1-a
    marks=Brushes()
    kept=[]
    z=start.copy()
    try:
        steps=(.95,.55,.4,0,.3,.2,.15,0) if g.key.startswith('fine') else (2.8,1.7,1,.65,0,.55,.35,.23,0,.18,.12,0)
        tune(g.strokes,g.limits,rect,start,goal,mask=marks,steps=steps)
        for i,e in enumerate(g.strokes):
            alpha=marks(e,rect)
            x,y,w,h=cv.boundingRect(np.uint8(alpha>0))
            sl=np.s_[max(0,y-4):y+h+4,max(0,x-4):x+w+4]
            a=alpha[sl][...,None]
            col=fit.rgb(e['color'])
            below=[]
            under=np.zeros_like(z[sl])
            for paint,thru in stack:
                under=paint[sl]+thru[sl]*under
                below.append(under)
            d=z[sl]-goal[sl]
            u,v=score(d)
            gains=[]
            through=1.
            for j in reversed(range(len(stack))):
                delta=a*through*(col-below[j])
                x1,y1=score(d+delta)
                gains.append((0 if x1>u or y1>v else (u-x1)+1.3*(v-y1),j,delta))
                through=through*stack[j][1][sl]
            best=max(x[0] for x in gains)
            if best<30:continue
            # Prefer the earliest insertion retaining at least 85% of the available improvement.
            gain,j,delta=next(z1 for z1 in reversed(gains) if z1[0]>=.85*best)
            z[sl]+=delta
            premult,tr=stack[j]
            premult[sl]+=a*(col-premult[sl])
            tr[sl]*=1-a
            e.pop('samples')
            e.update(id=f'ink_{g.key}_{i:02}',layer=DEPTHS[j][0] if j<5 else 'ink_surface')
            kept.append(dict(depth=j,gain=round(gain,1),event=e))
    finally:marks.close()
    dump(g.key+'.json',kept)
    print(g.key,len(kept),Counter(k['depth'] for k in kept),*[round(float(np.abs(pic-goal).mean()),3) for pic in (start,z)],flush=True)
    compare_sheet([('原画',ref),('R69',old),('试画',Image.fromarray(z.round().clip(0,255).astype('uint8')))],max(1,min(4,510//(r-l))),OUT/(g.key+'_trial.png'))

def assemble(keys,archive=False):
    meta,events,ops,f=prepared()
    rollback=OUT/'rollback.json'
    if rollback.exists():
        reject=set(json.loads(rollback.read_text()))
        ops=[op for op in ops if op['id'] not in reject]
    insertions=[a for key in keys if key!='fineband' for a in json.loads((OUT/(key+'.json')).read_text())]
    for i,(layer,anchor) in enumerate(DEPTHS):
        if i==5:
            ops.append(dict(op='create_layer',after=anchor,id='make_ink_surface',layer='ink_surface',name='穿过轮廓的水光和前景收锋'))
            anchor='make_ink_surface'
        for row in insertions:
            if row['depth']!=i:continue
            e=row['event']
            ops.append(dict(op='insert',after=anchor,event=e,gap_ms=410))
            anchor=e['id']
    notes='全画逐笔校正轮廓，在原层修订颜色、位置和笔径。发影、丝带、银扣与发束按可见性分阶段重画。'
    final,_=compile_plan(events,meta,dict(operations=ops,notes=notes),'Moon_R70')
    audit(final)
    dump('plan.json',dict(base=meta['version'],operations=ops,notes=notes))
    if archive:
        from moon_clarity import save_plan
        save_plan('R70','R69',ops,notes)
    else:
        with Canvas(1727,2428) as c:
            c.apply_events(final)
            Image.fromarray(c.composite()).convert('RGB').save(OUT/'trial.png')

if __name__=='__main__':
    from moon_ink_marks import groups
    gs=groups()
    if sys.argv[1] in ('assemble','archive'):assemble([g.key for g in gs],sys.argv[1]=='archive')
    else:
        for g in gs:
            if g.key in sys.argv or 'all' in sys.argv:trial(g)
