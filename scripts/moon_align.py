"""Use local image registration to propose control points, never to warp the painting."""
from moon_direct import (fit,cv2,np,json,ROOT,OUT,setup,export,log,read_image,
                         freeze_samples,time,START,color_solve)

def motion(canvas,ref):
    def gray(x):
        return cv2.cvtColor(x.astype(np.uint8),cv2.COLOR_RGB2GRAY)
    alg=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    alg.setFinestScale(0)
    f=alg.calc(gray(canvas),gray(ref),None)
    return cv2.GaussianBlur(f,(0,0),1.6)

def shift_points(m,f):
    pts=np.array(m.e['control_points'],dtype=float)
    xy=pts[:,:2]
    # Probe the centre and flanks of the brush. An expanding field can also
    # indicate a wider silhouette at the same knot.
    d=np.gradient(xy,axis=0)
    normals=np.stack((-d[:,1],d[:,0]),axis=1)
    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-6)
    radius=m.width*.63*pts[:,2:3]
    def sample(v):
        pix=np.rint(xy+v*radius*normals).astype(int)
        return f[pix[:,1].clip(0,fit.H-1),pix[:,0].clip(0,fit.W-1)]
    hi,lo=sample(1),sample(-1)
    delta=.5*sample(0)+.25*(hi+lo)
    limit=min(18,6+m.width*.15)
    delta*=np.minimum(1,limit/np.maximum(.01,np.linalg.norm(delta,axis=1,keepdims=True)))
    lengths=np.linalg.norm(np.diff(xy,axis=0),axis=1)
    strain=np.linalg.norm(np.diff(delta,axis=0),axis=1)/np.maximum(.1,lengths)
    if strain.max()>.45:
        mean=delta.mean(axis=0)
        delta=mean+(delta-mean)*(.45/strain.max())
    dp=((hi-lo)*normals).sum(axis=1)/(1.26*m.width)
    return pts,delta,np.clip(dp,-.13,.13) if m.width>10 else np.zeros_like(dp)

def align(marks,before,ref):
    field=motion(before,ref)
    log('motion field ready')
    # Use a byte cache of the underlying brush colour to score location changes.
    base=np.zeros_like(ref)
    layer=None
    for m in marks:
        if layer!=m.e['layer']:
            layer=m.e['layer']
            under=base.copy()
        z=base[m.area]
        if not m.fixed and m.width<400:
            m.prev=np.rint(z).astype(np.uint8)
        z+=((under[m.area] if m.fixed else m.c)-z)*m.a[:,:,None]
    diff=before-ref
    trans=np.ones(fit.shape,np.float32)
    winners=0
    for m in reversed(marks):
        view=trans[m.area]
        if not hasattr(m,'prev') or cv2.sumElems(view*m.a)[0]<2:
            view*=1-m.a
            continue
        pts,delta,dp=shift_points(m,field)
        z=diff[m.area]
        contrast=(m.c-m.prev)*view[:,:,None]
        del m.prev
        loss=lambda a:cv2.norm(a,cv2.NORM_L1)+.001*cv2.norm(a,cv2.NORM_L2SQR)
        best=loss(z)
        winner=m.e
        footprint=m.a
        original=m.e
        for factor,expand in [(1,False),(.50,False),(1,True)]:
            if expand and np.max(np.abs(dp))<.01:continue
            q=pts.copy()
            q[:,:2]=np.round(q[:,:2]+factor*delta,3)
            if expand:q[:,2]=np.clip(q[:,2]+dp,.025,1).round(4)
            event=dict(original,**freeze_samples(q.tolist(),original['preset'],original['sample_step_px']))
            m.e=event
            a=m.render(1)
            score=loss(z+contrast*(a-m.a)[:,:,None])
            if score<best-.1:
                best,winner,footprint=score,event,a
        m.e=winner
        if winner is not original:
            winners+=1
            m.e['tags']=m.e['tags']+['reference-motion']
            z+=contrast*(footprint-m.a)[:,:,None]
            m.a=footprint
        view*=1-m.a
    log('accepted',winners,'estimated MAE',np.abs(diff).mean()/255)
    return winners

def main():
    p,stops,marks=setup()
    colors=json.loads((OUT/'color.json').read_text())
    for m in marks:m.c=fit.rgb(colors[m.e['id']])
    ref=read_image(ROOT/'reference/source.jpg')
    before=read_image(ROOT/'runs/Moon_R10_color/final.png')
    accepted=align(marks,before,ref)
    painted=export(p,stops,marks,'Moon_R10','Moon_R10_color')
    log('aligned MAE',np.abs(painted-ref).mean()/255)
    stats=json.loads((OUT/'timings.json').read_text())
    stats.update(accepted=accepted,align_with_setup_and_render=time.perf_counter()-START)
    (OUT/'timings.json').write_text(json.dumps(stats,indent=2)+'\n')
if __name__=='__main__':main()
