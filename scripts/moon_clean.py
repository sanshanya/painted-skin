"""Adjust a single constant colour per mark. Preserve existing curves and alpha.
Fit at three scales. Dampen isolated contrast where the reference is smooth.
"""
import json,time
import cv2 as cv
import numpy as np
from moon_direct import fit, read_image,ROOT
from moon_repair import resume, OUT, save

def blur(a,s):
    return cv.GaussianBlur(a,(0,0),s)
def solve(samples):
    # L1 regression on signed basis responses including negative filter lobes.
    votes=np.zeros((3,256),float)
    for current,basis,penalty in samples:
        active=np.abs(basis)>.012
        if not np.any(active):continue
        b=basis[active]
        e=current[active]
        optimum=np.clip(np.rint(-e/b[:,None]),-128,127).astype(np.int32)+128
        weights=np.abs(b)*penalty
        for i in range(3):
            votes[i]+=np.bincount(optimum[:,i],weights=weights,minlength=256)
    votes[:,128]+=2+.007*votes.sum(axis=1)
    return np.array([np.searchsorted(v.cumsum(),.5*v.sum())-128 for v in votes],np.float32)

def main():
    start=time.monotonic()
    p,stops=resume('Moon_R18','Moon_R17')
    img=read_image(ROOT/'runs/Moon_R17/final.png')
    ref=read_image(ROOT/'reference/source.jpg')
    layers=[e['layer'] for e in p.events if e['op']=='layer.create' and e['layer'] not in ('sketch','tones')]
    marks=[fit.Mark(e) for l in layers for e in p.events if e['op']=='stroke' and e['layer']==l]
    # Measure flatness over the neighbourhood, not on the reference edge itself.
    lum=cv.cvtColor(ref,cv.COLOR_RGB2GRAY)
    lap=np.abs(blur(lum,1.25)-blur(lum,6))
    smooth=1/(1+cv.dilate(lap,np.ones((7,7),np.uint8))*.24)
    for i in range(2):
        trans=np.ones(fit.shape,np.float32)
        changed=0
        for m in reversed(marks):
            view=trans[m.area]
            w=m.a*view
            view*=1-m.a
            if m.fixed or cv.sumElems(w)[0]<3:continue
            z=img[m.area]
            r=ref[m.area]
            err=z-r
            base=[(err,w,1.)]
            if m.width<260:
                # Structural errors at small scale and contrast disallowed by the smooth reference.
                low=blur(err,1.7)
                a=blur(w,1.7)
                b=blur(w,6)
                base.extend([(err-low,w-a,.9),(low-blur(err,6),a-b,1.2)])
                s=smooth[m.area]
                grey=blur(z,1.7)-blur(z,6)
                base.append((grey*s[:,:,None],(a-b)*s,4.8))
            delta=np.clip(solve(base),-m.c,255-m.c)
            if not np.any(delta):continue
            delta=np.clip(delta,-48,48)
            m.c+=delta
            z+=w[:,:,None]*delta
            m.e['color']=fit.color(m.c)
            changed+=1
        print('iter',i,changed,np.abs(img-ref).mean()/255,flush=True)
    for e in p.events:e['parent_version']='Moon_R17'
    save(p,stops[:-1])
    actual=read_image(ROOT/'runs/Moon_R18/final.png')
    data=dict(mae=float(np.abs(actual-ref).mean()/255),seconds=time.monotonic()-start)
    (OUT/'Moon_R18.json').write_text(json.dumps(data)+'\n')
    print(data,flush=True)
if __name__=='__main__':main()
