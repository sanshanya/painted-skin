"""Apply the clarity colour refit directly to an event stream (Lead branch)."""
import sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, cv2 as cv
from moon_clarity import visible_basis, fit, read_image, ROOT
from paint_moon_next import build

def main(base_name, out_name, strength=0.0):
    t0=time.time()
    ev_path=ROOT/'runs'/('Moon_'+base_name)/'events.jsonl'
    events=list(map(json.loads, ev_path.read_text().splitlines()))
    ref=read_image(ROOT/'reference/source.jpg'); im=read_image(ROOT/'runs'/('Moon_'+base_name)/'final.png')
    goal=cv.GaussianBlur(ref,(5,5),.86)
    L=cv.cvtColor(goal,cv.COLOR_RGB2GRAY)
    band=cv.dilate(L,np.ones((5,5),np.uint8))-cv.erode(L,np.ones((5,5),np.uint8))
    flat=1/(1+(band/12)**2)
    smooth=flat.ravel()
    basis=list(visible_basis(events))
    print('visible',len(basis),flush=True)
    cols={e['id']:fit.rgb(e['color']) for e,w,idx in basis}
    z=im.reshape(-1,3); t=goal.reshape(-1,3); mask=np.zeros(z.shape[0],np.float32)
    for it in range(3):
        for e,w,i in (basis if it%2==0 else reversed(basis)):
            if w.size>420000: continue
            orig=fit.rgb(e['color']); c=cols[e['id']]; mask[i]=w
            err=z[i]-t[i]
            def equation(d,a,weight):
                r=(weight/np.sqrt(1+(d*d).mean(1)/324))*a
                return (d*r[:,None]).sum(0),np.dot(r,a)
            b,h=equation(err,w,1.7+smooth[i] if True else 1.)
            for step,penalty in ((3,2.3),(10,1.45)):
                for stride in (step,step*fit.W):
                    for sign in (1,-1):
                        j=i+stride*sign; valid=(j>=0)&(j<len(z))
                        if stride==step: valid&=i//fit.W==j//fit.W
                        j=np.clip(j,0,len(z)-1); u=mask[j]; a=w-u
                        active=valid&(np.abs(a)>.004)
                        if sign<0: active&=u==0
                        p,q=i[active],j[active]
                        s=np.minimum(smooth[p],smooth[q]); target=t[p]-t[q]
                        s=s/(1+(target**2).mean(1)/170.)
                        d=z[p]-z[q]-target*(1-.25*s[:,None])
                        db,dh=equation(d,a[active],penalty*(.24+strength*2.6*s))
                        b+=db; h+=dh
            mask[i]=0; reg=.019*w.sum()+.8
            new=np.clip(c-(b+reg*(c-orig))/(h+reg),0,255)
            new=np.rint(orig+np.clip(new-orig,-52,52))
            z[i]+=w[:,None]*(new-c); c[:]=new
        print(it,np.abs(im-ref).mean()/255,round(time.time()-t0,1),flush=True)
    changed=0
    for e,w,i in basis:
        c=fit.color(cols[e['id']])
        if c!=e['color']: e['color']=c; changed+=1
    print('changed',changed,flush=True)
    p,st=build(9); p.events=events; p.version='Moon_'+out_name; p.parent_version='Moon_'+base_name
    dest=ROOT/'runs'/('Moon_'+out_name); p.render(dest,extra_meta={'stage':'Lead clarity colour refit'})
    out=read_image(dest/'final.png'); print('exact',float(np.abs(out-ref).mean()/255),flush=True)

if __name__=='__main__':
    main(sys.argv[1],sys.argv[2],float(sys.argv[3]) if len(sys.argv)>3 else 0.0)
