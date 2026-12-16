"""Check thin contours with a margin around the target and both underpaintings."""
from moon_hand_finish import *

def edge(z):
    return cv.Canny(cv.GaussianBlur(np.uint8(np.clip(np.rint(gray(z)),0,255)),(5,5),1.1),45,100,L2gradient=True)
def dist(e):
    return cv.distanceTransform(255-e,cv.DIST_L2,cv.DIST_MASK_PRECISE)
def sharpen(events,base):
    roi=np.s_[42:314,141:480]
    goal=G[roi]
    key=edge(goal)
    near=dist(key)<=3
    t=band(gray(goal))
    def objective(im):
        z=im[roi]
        e=edge(z)
        miss=((key>0)&(dist(e)>3)).sum()
        extra=((e>0)&~near).sum()
        return float(np.abs(z-goal).mean(2).sum()+1.6*np.abs(band(gray(z))-t).sum()+180*miss+190*extra)
    for step in [1.,.55]:
        im=base.copy()
        stack=[]
        for e in events:
            rect=boxof(e)
            l,t0,r,b=rect
            v=im[t0:b,l:r]
            a=footprint(e,rect)
            stack.append((e,rect,v.copy(),a))
            v+=(fit.rgb(e['color'])-v)*a[:,:,None]
        trans=np.ones(im.shape[:2],np.float32)
        best=objective(im)
        for e,rect,before,a in reversed(stack):
            l,t0,r,b=rect
            remain=trans[t0:b,l:r]
            z=im[t0:b,l:r]
            under=z-(fit.rgb(e['color'])-before)*(remain*a)[:,:,None]
            if e['diameter_px']<=6.5 or e['layer']=='hand_shadow':
                winner=z.copy()
                original=e.copy()
                def test(q):
                    nonlocal best,a,winner
                    mask=footprint(q,rect)
                    z[:]=under+(fit.rgb(q['color'])-before)*(remain*mask)[:,:,None]
                    score=objective(im)
                    if score<best-20:
                        e.update(q)
                        best=score
                        a=mask
                        winner=z.copy()
                for ratio in [.87,1.1,1.22,1.38]:
                    test(dict(original,diameter_px=round(max(1.,original['diameter_px']*ratio),3)))
                for op in [.64,.87,1.]:test(dict(e,opacity=op))
                c=fit.rgb(e['color'])
                for d in [-15,-30,12]:
                    test(dict(e,color=fit.color(c+d)))
                if e['diameter_px']<=3:
                    cp=np.array(e['control_points'])
                    for dx,dy in ((step,0),(-step,0),(0,step),(0,-step)):
                        alt=cp.copy()
                        alt[:,:2]+=[dx,dy]
                        test(reflow(e,alt))
                z[:]=winner
            remain*=1-a
        print('edges',step,best,metrics(Image.fromarray(np.uint8(np.rint(im))))['butterfly'],flush=True)

def run_edge():
    a,adj=json.loads((OUT/'A.json').read_text())
    b,_=json.loads((OUT/'B.json').read_text())
    base=np.mean([np.float32(Image.open(OUT/(name+'_hand.png'))) for name in ('A','B')],axis=0)
    sharpen(b['shadow']+b['wings'],base)
    for k in ('shadow','wings'):a[k]=deepcopy(b[k])
    for name,m in [('A',a),('B',b)]:
        im=real(m,adj)
        im.save(OUT/(name+'_edge.png'))
        (OUT/(name+'_edge.json')).write_text(json.dumps([m,adj]))
        print(name,metrics(im),flush=True)
if __name__=='__main__':run_edge()
