"""Refit actual brush colours, penalizing unmotivated contrast at two scales."""
import json, shutil
from pathlib import Path
import numpy as np
import cv2 as cv
from PIL import Image
from moon_prune import prepare, fit, read_image
from moon_history import History, OUT
from moon_timeline import ROOT

REPORT=ROOT/'reports/moon_clarity'
REPORT.mkdir(exist_ok=True)
repo=History(OUT/'history')

def save_plan(name,parent,ops,notes):
    plan=dict(base=repo.snapshot(parent)[1]['version'],operations=ops,notes=notes)
    folder=ROOT/'runs'/('Moon_'+name)
    repo.commit(name,parent,None,plan,notes,version='Moon_'+name)
    folder.mkdir(exist_ok=True)
    (folder/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=1)+'\n')
    img=repo.render(name)
    for file in ('events.jsonl','run.json','final.png'):
        shutil.copyfile(img.parent/file,folder/file)
    im=Image.open(img)
    im.thumbnail((820,1153),Image.Resampling.LANCZOS)
    im.save(folder/'preview.png')
    print(name,len(ops),flush=True)

def source(name):return read_image(ROOT/'runs'/('Moon_'+name)/'final.png')

def visible_basis(events):
    stack,base=prepare(events)
    above=np.ones(fit.shape,np.float32)
    for layer,group in reversed(stack):
        remaining=above.copy()
        reveal=np.zeros_like(remaining)
        for m in reversed(group):
            w=remaining[m.area]
            weight=w*m.a
            if m.fixed:reveal[m.area]+=weight
            w-=weight
            if m.fixed or weight.sum()<6:continue
            y,x=np.where(weight>.006)
            if not len(x):continue
            yield m.e,weight[y,x],(y+m.area[0].start)*fit.W+x+m.area[1].start
        above=remaining+reveal

def fit_clean(parent,name,strength=1.,detail=False):
    ref=read_image(ROOT/'reference/source.jpg')
    im=source(parent)
    # Rows represent pairwise differences at distances of 3 and 10 pixels.
    # Damp extra variation on smooth regions without softening a true contour.
    goal=cv.GaussianBlur(ref,(5,5),.86)
    L=cv.cvtColor(goal,cv.COLOR_RGB2GRAY)
    band=cv.dilate(L,np.ones((5,5),np.uint8))-cv.erode(L,np.ones((5,5),np.uint8))
    flat=1/(1+(band/12)**2)
    smooth=flat.ravel()
    basis=list(visible_basis(repo.snapshot(parent)[0]))
    print('visible',len(basis),flush=True)
    cols={e['id']:fit.rgb(e['color']) for e,w,idx in basis}
    z=im.reshape(-1,3)
    t=goal.reshape(-1,3)
    mask=np.zeros(z.shape[0],np.float32)
    for it in range(3 if detail else 4):
        for e,w,i in (basis if it%2==0 else reversed(basis)):
            if w.size>420000:continue
            orig=fit.rgb(e['color'])
            c=cols[e['id']]
            mask[i]=w
            err=z[i]-t[i]
            def equation(d,a,weight):
                r=(weight/np.sqrt(1+(d*d).mean(1)/(64 if detail else 324)))*a
                return (d*r[:,None]).sum(0),np.dot(r,a)
            b,h=equation(err,w,1.7+smooth[i] if detail else 1.)
            for step,penalty in ((3,2.3),(10,1.45)):
                for stride in (step,step*fit.W):
                    for sign in (1,-1):
                        j=i+stride*sign
                        valid=(j>=0)&(j<len(z))
                        if stride==step:valid&=i//fit.W==j//fit.W
                        j=np.clip(j,0,len(z)-1)
                        u=mask[j]
                        a=w-u
                        active=valid&(np.abs(a)>.004)
                        if sign<0:active&=u==0
                        p,q=i[active],j[active]
                        s=np.minimum(smooth[p],smooth[q])
                        target=t[p]-t[q]
                        s=s/(1+(target**2).mean(1)/170.)
                        d=z[p]-z[q]-target*(1-(.25 if detail else .7)*s[:,None])
                        db,dh=equation(d,a[active],penalty*(.24+strength*2.6*s))
                        b+=db;h+=dh
            mask[i]=0
            reg=.019*w.sum()+.8
            new=np.clip(c-(b+reg*(c-orig))/(h+reg),0,255)
            new=np.rint(orig+np.clip(new-orig,-52,52))
            z[i]+=w[:,None]*(new-c)
            c[:]=new
        print(it,np.abs(im-ref).mean()/255,flush=True)
    ops=[dict(op='patch',id=e['id'],values={'color':fit.color(cols[e['id']])})
         for e,w,i in basis if fit.color(cols[e['id']])!=e['color']]
    save_plan(name,parent,ops,'保持笔形，在原画平缓处降低笔触间的突兀色差')
if __name__=='__main__':
    import sys
    if '--balance' in sys.argv:fit_clean('R30','R31',.33,True)
    else:fit_clean('R28','R29')
