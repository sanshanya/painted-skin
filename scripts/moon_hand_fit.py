"""Fit the visible butterfly independently of inferred knuckles. Use only sparse brush events."""
from moon_hand_build import *
from moon_linework import align
from moon_detail import weighted_color
from moon_align import motion
from copy import deepcopy
from time import monotonic
O=np.array(BOX[:2])
G=np.float32(REF)
def gray(v):
    return cv.cvtColor(v,cv.COLOR_RGB2GRAY)
def band(v):
    return cv.GaussianBlur(v,(3,3),.6)-cv.GaussianBlur(v,(21,21),4)
def ink(e):
    p=np.array(e['samples'])[:,:2]-O
    l,t=np.floor(p.min(0)-e['diameter_px']*1.2-5).astype(int).clip(0)
    r,b=np.minimum((690,460),np.ceil(p.max(0)+e['diameter_px']*1.2+5).astype(int))
    area=np.s_[t:b,l:r]
    with Canvas(r-l,b-t,(l+930,t+1690),adapter=fit.adapter) as c:
        c.store=fit.store
        c.create_layer(e['layer'])
        c.draw_stroke(e)
        a=c.export_layer(e['layer'])[:,:,3].astype(np.float32)/255
    return area,a
def boxof(e):
    p=np.array(e['samples'])[:,:2]-O
    l,t=np.floor(p.min(0)-e['diameter_px']*1.4-15).astype(int).clip(0)
    r,b=np.minimum((690,460),np.ceil(p.max(0)+e['diameter_px']*1.4+15).astype(int))
    return l,t,r,b
def footprint(e,rect):
    l,t,r,b=rect
    with Canvas(r-l,b-t,(l+930,t+1690),adapter=fit.adapter) as c:
        c.store=fit.store
        c.create_layer(e['layer'])
        c.draw_stroke(e)
        return c.export_layer(e['layer'])[:,:,3].astype(np.float32)/255

def reflow(q,pts):
    e=dict(q,control_points=pts.round(3).tolist())
    try:e['samples']=rebuild(e)
    except ValueError:return q
    return e
def improve(events,bases,rounds,coverage=None,weight=0.,locked_layer=None):
    start=monotonic()
    for n in range(rounds):
        z=bases.copy()
        cache=[]
        clear=np.ones(G.shape[:2],np.float32)
        for e in events:
            rect=boxof(e)
            l,t,r,b=rect
            a=footprint(e,rect)
            sub=z[t:b,l:r]
            cache.append((e,rect,a,sub.copy(),clear[t:b,l:r].copy()))
            clear[t:b,l:r]*=1-a
            sub+=(fit.rgb(e['color'])-sub)*a[:,:,None]
        field=motion(z,G)
        above=np.ones(G.shape[:2],np.float32)
        for e,rect,alpha,before,under_clear in reversed(cache):
            l,t,r,b=rect
            trans=above[t:b,l:r]
            if e["layer"]==locked_layer:
                trans*=1-alpha
                continue
            ref=G[t:b,l:r]
            view=z[t:b,l:r]
            refband=band(gray(ref))
            target=gray(ref)
            smooth=1/(1+(cv.dilate(target,np.ones((7,7),np.uint8))-cv.erode(target,np.ones((7,7),np.uint8)))**2/225)
            def cost(v,opacity):
                penalty=0.
                if coverage is not None:
                    predicted=1-under_clear*(1-opacity)*trans
                    penalty=weight*cv.norm(predicted-coverage[t:b,l:r],cv.NORM_L1)
                err=v-ref
                bd=band(gray(v))
                return penalty+cv.norm(err,cv.NORM_L1)+.003*cv.norm(err,cv.NORM_L2SQR)+cv.norm(bd-refband,cv.NORM_L1)*3.6+cv.norm(smooth*bd,cv.NORM_L1)*4
            best=cost(view,alpha)
            orig=e.copy()
            under=view-(fit.rgb(e['color'])-before)*(alpha*trans)[:,:,None]
            def test(q,a=None):
                nonlocal alpha,best
                if a is None:a=footprint(q,rect)
                pred=under+(fit.rgb(q['color'])-before)*(a*trans)[:,:,None]
                loss=cost(pred,a)
                if loss+4<best:
                    best=loss
                    alpha=a
                    view[:]=pred
                    e.update(q)
            pts=np.array(e['control_points'])
            xy=np.rint(pts[:,:2]-O).astype(int)
            delta=field[xy[:,1],xy[:,0]].clip(-4,4)
            for k in (.55,1.):
                p=pts.copy()
                p[:,:2]+=delta*k
                test(reflow(e,p))
            for k in (.67,.83,1.15,1.29) if n==0 else (.92,1.08):
                d=round(orig['diameter_px']*k,3)
                if d>=1:test(dict(e,diameter_px=d))
            if n<2:
                for o in (.48,.77,1.):test(dict(e,opacity=o))
            step=[2.6,1.6,.95,.55,.32,.22][min(5,n)]
            for i in range(len(pts)):
                pt=np.array(e['control_points'])
                for j in (0,1,2):
                    d=step if j<2 else min(.16,step*2/e['diameter_px'])
                    for sign in (-1,1):
                        p=np.array(e['control_points'])
                        p[i,j]=pt[i,j]+d*sign
                        if j==2:p[i,j]=np.clip(p[i,j],.055,1.)
                        test(reflow(e,p))
            w=alpha*trans
            c=fit.rgb(e['color'])
            col=weighted_color(np.broadcast_to(c,view.shape),c+ref-view,w)
            if col is not None:
                test(dict(e,color=fit.color(c+np.clip(col-c,-14,14))),alpha)
            trans*=1-alpha
        print(n,round(monotonic()-start,1),metrics(Image.fromarray(np.uint8(np.clip(np.rint(z),0,255))))['butterfly']['rgb'],flush=True)
        if coverage is None:(OUT/'fit.json').write_text(json.dumps(events))
    return events

def base(m,arm):
    return np.float32(render(compile_events(m,arm,False)))
def hand_test(m,tag):
    for key in ['program','model']:
        for show in (True,False):
            im=render(compile_events(m,key,show))
            im.save(OUT/(tag+'_'+key+('_final' if show else '_hand')+'.png'))
            if show:print(key,metrics(im)['butterfly'],flush=True)
def run():
    m=marks()
    bottom=.5*(base(m,'program')+base(m,'model'))
    improve(m['shadow']+m['wings'],bottom,7)
    (OUT/'initial.json').write_text(json.dumps(m))
    hand_test(m,'fitted')
if __name__=='__main__':run()
