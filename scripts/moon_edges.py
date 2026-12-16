"""Fit small strokes to reference ridges. Keep all motion in editable brush controls."""
from moon_direct import (fit,cv2,np,json,ROOT,OUT,setup,export,log,read_image,
                         freeze_samples,time,START)

def snap(e,gray):
    # Match each sample along its local normal to the centre of a nearby
    # dark/light ridge. Fit the observed displacements to sparse knots.
    s=np.array(e['samples'],np.float32)
    pts=np.array(e['control_points'],float)
    t=s[:,3]
    n=np.gradient(s[:,:2],axis=0)[:,::-1].copy()
    n[:,0]*=-1
    n/=np.maximum(.01,np.linalg.norm(n,axis=1,keepdims=True))
    offsets=np.arange(-8,9,dtype=np.float32)
    center=s[:,None,:2]+offsets[None,:,None]*n[:,None,:]
    probe=n[:,None,:]*np.clip(e['diameter_px']*.82,2.,6.)
    def sample(x):
        return cv2.remap(gray,x.astype(np.float32),None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    z=sample(center)
    a,b=sample(center+probe),sample(center-probe)
    tone=fit.rgb(e['color'])@np.array([.299,.587,.114])
    sign=1. if tone>153 else -1.
    score=sign*(z-(a+b)*.5)-.20*np.abs(z-tone)-.43*offsets[None,:]**2
    j=score.argmax(axis=1)
    weights=np.clip(score.max(axis=1),0,55)
    if weights.sum()<12:return None
    basis=np.eye(len(pts))
    mat=np.stack([np.interp(t,pts[:,3],v) for v in basis],axis=1)
    # Project only the normal component, regularize very short paths.
    A=(mat[:,:,None]*n[:,None,:]).reshape(len(t),-1)
    D=np.diff(basis,axis=0)
    reg=np.kron(6*basis+12*D.T@D,np.eye(2))
    W=A.T*weights
    q=np.linalg.solve(W@A+reg,W@offsets[j]).reshape(-1,2)
    if np.abs(q).max()<.2:return None
    pts[:,:2]+=np.clip(q,-7,7)
    pts[:,:2]=pts[:,:2].round(3)
    return dict(e,**freeze_samples(pts.tolist(),e['preset'],e['sample_step_px']))

def main():
    p,stops,marks=setup()
    prev={e['id']:e for e in map(json.loads,(ROOT/'runs/Moon_R10/events.jsonl').open())}
    ref=read_image(ROOT/'reference/source.jpg')
    before=read_image(ROOT/'runs/Moon_R10/final.png')
    gray=cv2.GaussianBlur(cv2.cvtColor(ref,cv2.COLOR_RGB2GRAY),(5,5),.85)
    base=np.zeros_like(ref)
    layer=None
    for m in marks:
        m.r9=m.c
        m.e=prev[m.e['id']]
        m.c=fit.rgb(m.e['color'])
        if 'reference-motion' in m.e['tags']:m.a=m.render(1.)
        if layer!=m.e['layer']:
            layer=m.e['layer']
            under=base.copy()
        z=base[m.area]
        if m.width<=10 and not m.fixed:m.prev=z.copy()
        z+=((under[m.area] if m.fixed else m.c)-z)*m.a[:,:,None]
    trans=np.ones(fit.shape,np.float32)
    moved=restored=0
    for m in reversed(marks):
        view=trans[m.area]
        if not hasattr(m,'prev') or cv2.sumElems(view*m.a)[0]<2:
            view*=1-m.a
            continue
        orig=m.e
        z=before[m.area]
        a=m.a
        old=m.c
        minus=z-(old-m.prev)*(a*view)[:,:,None]
        target=ref[m.area]
        def gradient(im):
            g=cv2.cvtColor(im,cv2.COLOR_RGB2GRAY)
            g=cv2.GaussianBlur(g,(5,5),1.)
            return cv2.magnitude(cv2.Sobel(g,-1,1,0,scale=.125),cv2.Sobel(g,-1,0,1,scale=.125))
        gt=cv2.dilate(gradient(target),np.ones((3,3),np.uint8))
        def loss(img):
            # Reward edges at measured locations, tolerate one pixel.
            return cv2.norm(img,target,cv2.NORM_L1)+6*cv2.norm(gradient(img),gt,cv2.NORM_L1)
        best=loss(z)
        chosen=orig
        footprint=a
        color=old
        for e in [orig,snap(dict(orig,color=fit.color(m.r9)),gray)]:
            if e is None:continue
            m.e=e
            alpha=a if e is orig else m.render(1.)
            for c in [old,m.r9,np.rint(.5*(old+m.r9))]:
                if e is orig and np.array_equal(c,old):continue
                pred=minus+(c-m.prev)*(alpha*view)[:,:,None]
                score=loss(pred)
                if score+.5<best:
                    best,chosen,footprint,color=score,e,alpha,c
        if chosen is not orig:
            moved+=1
            chosen['tags']=chosen['tags']+['normal-ridge']
        if not np.array_equal(color,old):restored+=1
        m.e,m.a,m.c=chosen,footprint,color
        z[:]=minus+(color-m.prev)*(footprint*view)[:,:,None]
        view*=1-footprint
    log('snapped',moved,'contrast',restored)
    painted=export(p,stops,marks,'Moon_R11','Moon_R10')
    log('actual MAE',np.abs(painted-ref).mean()/255)
    stats=json.loads((OUT/'timings.json').read_text())
    stats.update(snapped=moved,contrast=restored,edges_with_setup_and_render=time.perf_counter()-START)
    (OUT/'timings.json').write_text(json.dumps(stats,indent=2)+'\n')
if __name__=='__main__':main()
