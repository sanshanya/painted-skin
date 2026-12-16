"""Remove redundant repainting while protecting the clean field and line work."""
from moon_clarity import repo,save_plan,ROOT,read_image,cv,np,fit,source
from moon_prune import prepare,edge_score
from moon_borders import gray,contrast

def reduce(parent,name,limit):
    stack,_=prepare(repo.snapshot(parent)[0])
    z=source(parent)
    ref=read_image(ROOT/'reference/source.jpg')
    g=cv.GaussianBlur(gray(ref),(5,5),1.1)
    edges=cv.Canny(np.uint8(np.rint(g)),45,100,L2gradient=True)
    near=cv.distanceTransform(255-edges,cv.DIST_L2,cv.DIST_MASK_PRECISE)<=3
    k=np.ones((9,9),np.uint8)
    flat=(cv.dilate(g,k)-cv.erode(g,k)<14)&~near
    above=np.ones(fit.shape,np.float32)
    removed=[]
    for layer,group in reversed(stack):
        remain=above.copy()
        reveal=np.zeros_like(remain)
        for m in reversed(group):
            w=remain[m.area]
            if m.fixed:reveal[m.area]+=w*m.a
            elif layer!='night' and not m.e['id'].startswith('R34_'):
                image=z[m.area]
                target=ref[m.area]
                alpha=m.a*w
                delta=(m.before-m.c)*alpha[:,:,None]
                risk=cv.norm(delta,cv.NORM_L1)/3
                t=limit
                mid=m.e['control_points'][len(m.e['control_points'])//2]
                if (420<mid[0]<980 and 485<mid[1]<775) or (mid[0]>1190 and mid[1]<470) or (mid[0]<430 and mid[1]>1940):t*=.24
                if risk<t*7:
                    proposal=image+delta
                    score=(cv.norm(proposal,target,cv.NORM_L1)-cv.norm(image,target,cv.NORM_L1))/3
                    if risk>120 and score<t*1.6:
                        s=flat[m.area]
                        h=contrast(target)*(1.-s*.7)
                        score+=1.4*(cv.norm(contrast(proposal)-h,cv.NORM_L1)-cv.norm(contrast(image)-h,cv.NORM_L1))
                        if score<t:
                            a=edge_score(image,edges[m.area]>0,near[m.area])
                            b=edge_score(proposal,edges[m.area]>0,near[m.area])
                            if b<a-2:score=t
                    if score<t:
                        image[:]=proposal
                        removed.append(m.e['id'])
                        continue
            w*=1-m.a
        above=remain+reveal
    print('removed',len(removed),'proxy',np.abs(z-ref).mean()/255,flush=True)
    save_plan(name,parent,[dict(op='delete',ids=sorted(removed))],'保护长线与平滑色面，清理重复修补')
if __name__=='__main__':reduce('R34','R35',2800)
