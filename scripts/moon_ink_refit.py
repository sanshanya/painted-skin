"""R70. Revisit existing contours at their original depth, with all overpaint in place."""
from moon_patch_review import ROOT,Image,load,compile_plan,audit
from moon_prune import prepare,fit,read_image
from moon_lustre import Brushes
from moon_junctions import gradients,norm
from src.brush_limits import rebuild
import numpy as np,cv2 as cv,json,time
OUT=ROOT/'reports/moon_ink'
OUT.mkdir(exist_ok=True)
def dump(name,obj):
    (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=1))
def score(z):
    return (cv.norm(z,cv.NORM_L1),sum(cv.norm(cv.Sobel(z,-1,i,1-i,scale=.125),cv.NORM_L1) for i in (1,0)))
def adjust(e,brush,rect,a,bg,w,delta,edge,move):
    c=fit.rgb(e['color'])
    other=delta-(w*a)[...,None]*(c-bg)
    start,grad=score(delta)
    best=start+grad*1.25
    chosen=None
    # Preserve the gesture, brush, intent and stage. Test pressure footprint via the native brush.
    def consider(q,alpha,col):
        nonlocal best,chosen
        candidate=other+(alpha*w)[...,None]*(col-bg)
        x,g=score(candidate)
        v=x+1.25*g
        if x<start-1 and g<grad-1 and v<best-5:
            best=v
            chosen=(q,alpha,col,candidate)
    def test(q):
        aa=brush(q,rect)
        consider(q,aa,c)
    d=e['diameter_px']
    if d<26:
        for f in [.84,1.16]:
            if d*f>=1:test(dict(e,diameter_px=round(d*f,4)))
        for h in (.96,.75):
            if abs(h-e.get('hardness',.8))>.06:test(dict(e,hardness=h))
        if e['opacity']<.97:test(dict(e,opacity=round(min(1,e['opacity']+.12),4)))
        if e['opacity']>.18:test(dict(e,opacity=round(e['opacity']-.09,4)))
    if move and d<=15:
        for dx,dy in [(.55,0),(-.55,0),(0,.55),(0,-.55)]:
            pts=[[round(x+dx,4),round(y+dy,4),p,t] for x,y,p,t in e['control_points']]
            q=dict(e,control_points=pts)
            try:q['samples']=rebuild(q)
            except ValueError:continue
            test(q)
    q,aa,col,err=chosen or (e,a,c,delta)
    # Solve a single swatch subject to a small bound. Never store an image as paint.
    visible=w*aa
    y,x=np.where(visible>.02)
    if len(x):
        u=visible[y,x,None]
        residual=err[y,x]
        wt=u*(.55+edge[y,x,None])/np.maximum(10.,np.abs(residual))
        dc=-(residual*wt).sum(0)/(.025+(wt*u).sum(0))
        new=np.clip(col+np.clip(dc,-18,18),0,255).round()
        if np.any(new!=col):consider(dict(q,color=fit.color(new)),aa,new)
    return chosen

def refit():
    t=time.time()
    meta,events=load('R69')
    # Blur modifies neighbouring pixels. Exclude any line crossing a mixing pass.
    ref=read_image(ROOT/'reference/source.jpg')
    art=read_image(ROOT/'runs/Moon_R69/final.png')
    diff=art-ref
    gx,gy=gradients(ref)
    edge=cv.dilate(np.float32(np.hypot(norm(gx),norm(gy))>=12),np.ones((3,3),np.uint8))
    del gx,gy
    skip=np.zeros(edge.shape,'uint8')
    for e in events:
        if e.get('preset') in ('blur','smudge'):
            cv.polylines(skip,[np.int32(np.array(e['samples'])[:,:2])],False,1,int(e['diameter_px']+18))
    stack,base=prepare([e for e in events if e.get('preset') not in ('blur','smudge')])
    print('prepared',time.time()-t,'proxy MAE',np.abs(base-art).mean(),flush=True)
    links={e['guide_id'] for e in events if 'guide_id' in e}
    above=np.ones(edge.shape,'f')
    ops=[]
    brush=Brushes()
    try:
        for layer,group in reversed(stack):
            remain=above.copy()
            reveal=np.zeros_like(remain)
            for m in reversed(group):
                e=m.e
                sl=m.area
                w=remain[sl]
                a=m.a
                if m.fixed:reveal[sl]+=w*a
                elif (e['preset']=='taper' and m.width<50 and a.size<145000 and
                      not np.any(skip[sl]*a) and (w*a*edge[sl]).sum()>5):
                    y,x=sl
                    rect=(x.start,y.start,x.stop,y.stop)
                    result=adjust(e,brush,rect,a,np.float32(m.before),w,diff[sl],edge[sl],
                                  not e.get('guide_id') and e['id'] not in links and a.size<38000)
                    if result:
                        q,a,_,diff[sl]=result
                        values={k:q[k] for k in ('diameter_px','opacity','color','hardness','control_points') if q.get(k)!=e.get(k)}
                        ops.append(dict(op='patch',id=e['id'],values=values))
                w*=1-a
            above=remain+reveal
            print(layer,len(ops),round(time.time()-t,1),flush=True)
    finally:brush.close()
    dump('refit.json',ops)
    f,_=compile_plan(events,meta,dict(operations=ops),'ink_test')
    audit(f)
    print('proxy',np.abs(diff).mean(),flush=True)
    from moon_patch_review import Canvas
    with Canvas(1727,2428) as c:
        c.apply_events(f)
        Image.fromarray(c.composite()).convert('RGB').save(OUT/'base.png')
if __name__=='__main__':refit()
