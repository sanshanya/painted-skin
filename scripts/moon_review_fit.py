"""Fit sparse existing brush gestures through the whole visible layer stack."""
from moon_clarity import ROOT, save_plan, source, read_image, fit, cv, json, np
from moon_timeline import compile_plan
from moon_prune import prepare
from moon_align import motion, shift_points
from moon_detail import weighted_color
from src.sampling import freeze_samples
from view_moon_eyes import stream
from src.brush_limits import audit
from PIL import Image
import time
OUT=ROOT/'reports/moon_review'
OUT.mkdir(exist_ok=True)
def band(g):
    return cv.GaussianBlur(g,(5,5),.9)-cv.GaussianBlur(g,(13,13),2.8)
def lum(z):
    return cv.cvtColor(z,cv.COLOR_RGB2GRAY)

def improve(events,image,iteration):
    ref=read_image(ROOT/'reference/source.jpg')
    goal=cv.GaussianBlur(ref,(3,3),.58)
    flow=motion(image,goal)
    l=lum(goal)
    k=np.ones((9,9),np.uint8)
    grad=cv.dilate(l,k)-cv.erode(l,k)
    smooth=1/(1+(grad/15)**2)
    stack,approx=prepare(events)
    print('stack ready',round(float(np.abs(approx-image).mean()),3),flush=True)
    above=np.ones(fit.shape,np.float32)
    ops=[]
    drop=[]
    for layer,group in reversed(stack):
        w=above.copy()
        reveal=np.zeros_like(w)
        for m in reversed(group):
            t=w[m.area]
            if m.fixed:reveal[m.area]+=m.a*t
            if m.fixed or m.width>330 or layer=='night' or m.a.size==0:
                t*=1-m.a
                continue
            original=m.e
            uid=original['id']
            # The iris and overlapping forelocks have already had a dedicated pass.
            if (uid.startswith(('eye_','lid_','comb_','iris_','bang_')) or
                any(442<x<984 and 396<y<650 for x,y,*_ in original['control_points'])):
                t*=1-m.a
                continue
            z=image[m.area]
            r=goal[m.area]
            f=smooth[m.area]
            mass=cv.sumElems(t*m.a)[0]
            if mass<.5:
                t*=1-m.a
                continue
            target=band(l[m.area])*(1-.7*f)
            def cost(v):
                diff=v-r
                g=band(lum(v))
                return (cv.norm(diff,cv.NORM_L1)+.0025*cv.norm(diff,cv.NORM_L2SQR)
                        +cv.norm((g-target)*(1.7+4*f),cv.NORM_L1)
                        +cv.norm(g*f,cv.NORM_L1)*6)
            best=cost(z)
            delta=(m.c-m.before)*t[:,:,None]
            blank=z-delta*m.a[:,:,None]
            if (iteration==0 and not original.get('guide_id') and m.width<35
                and int(original['stage'][:2])>=10 and cv.norm(z,blank,cv.NORM_L1)<20000
                and cost(blank)<best+730):
                z[:]=blank
                drop.append(uid)
                continue
            prior=original
            def test(q):
                nonlocal best,prior
                m.e=q
                a=m.render(1)
                x=m.area[1].start-m.x;y=m.area[0].start-m.y
                b=a[y:y+m.a.shape[0],x:x+m.a.shape[1]]
                if cv.sumElems(a)[0]-cv.sumElems(b)[0]>.12:return
                pred=blank+delta*b[:,:,None]
                loss=cost(pred)
                if loss+max(45,.07*mass)<best:
                    best=loss
                    z[:]=pred
                    m.a=b.copy()
                    prior=q
            if mass>3 and m.a.size<480000:
                pts,offset,dp=shift_points(m,flow)
                offset=np.clip(offset,-3.5,3.5)
                if original.get('guide_id'):offset[[0,-1]]*=.28
                for factor in ((1.,.47) if iteration<2 else (.72,.30)):
                    q=pts.copy()
                    q[:,:2]+=factor*offset
                    if m.width>8:q[:,2]=np.clip(q[:,2]+.48*dp*factor,.025,1.)
                    if np.max(abs(q-pts))>.08:
                        test(dict(original,**freeze_samples(q.round(3).tolist(),original['preset'],original['sample_step_px'])))
                for ratio in ((.79,1.22) if not iteration else ((.9,1.10) if iteration<2 else (.94,1.06))):
                    d=round(m.width*ratio,3)
                    if d>=1.15:test(dict(prior,diameter_px=d))
                if iteration==0 and original['opacity']>.65 and m.width<42:
                    test(dict(prior,opacity=round(original['opacity']*.68,3)))
            changes={k:prior[k] for k in ('diameter_px','opacity') if original[k]!=prior[k]}
            if original['control_points']!=prior['control_points']:
                ops.append(dict(op='patch',id=original.get('guide_id',uid),values=dict(control_points=prior['control_points'])))
            weight=t*m.a
            if mass>3:
                col=weighted_color(np.broadcast_to(m.c,z.shape),m.c+r-z,weight)
                if col is not None:
                    # A common value shift keeps the hue of fine dark ink.
                    shift=col-m.c
                    shift=.58*shift+.42*np.median(shift)
                    c=np.rint(np.clip(m.c+np.clip(shift,-16,16),0,255))
                    pred=z+(c-m.c)*weight[:,:,None]
                    if cost(pred)+max(85,mass*.32)<best:
                        changes['color']=fit.color(c)
                        z[:]=pred
            if changes:ops.append(dict(op='patch',id=uid,values=changes))
            t*=1-m.a
        above=w+reveal
        print(layer,len(ops),len(drop),round(time.monotonic()-start,1),flush=True)
    if drop:ops.append(dict(op='delete',ids=drop))
    print('approx',np.abs(image-ref).mean()/255,flush=True)
    return ops

def run(parent=45):
    es,m=stream(parent)
    im=source('R'+str(parent))
    ops=[]
    for i in range(2):
        a,_=compile_plan(es,m,dict(operations=ops),'tmp')
        ops+=improve(a,im,i+(parent-45)*2)
        (OUT/f'fit{parent}_{i}.json').write_text(json.dumps(ops))
        Image.fromarray(np.clip(im,0,255).astype('uint8')).resize((820,1153)).save(OUT/f'proxy{parent}_{i}.png')
    compact(es,m,ops,parent)

def compact(es,m,ops,parent):
    a,_=compile_plan(es,m,dict(operations=ops),'tmp')
    lookup={e['id']:e for e in a}
    changes=[]
    for e in es:
        uid=e['id']
        if uid not in lookup:continue
        updated=lookup[uid]
        keys=['opacity','diameter_px','color']
        if 'guide_id' not in e:keys.append('control_points')
        delta={k:updated[k] for k in keys if updated.get(k)!=e.get(k)}
        if delta:changes.append(dict(op='patch',id=uid,values=delta))
    changes.extend(o for o in ops if o['op']=='delete')
    a,_=compile_plan(es,m,dict(operations=changes),'tmp')
    audit(a)
    save_plan('R'+str(parent+1),'R'+str(parent),changes,'校准已画曲线的粗细和位置，保留眼部，减少平滑区域的多余笔迹')

if __name__=='__main__':
    start=time.monotonic()
    import sys
    run(int(sys.argv[1]) if len(sys.argv)>1 else 45)
