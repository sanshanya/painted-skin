"""Oblique profiles across the arm. Hypothetical blends only return measurements."""
import cv2 as cv
import numpy as np
from moon_skin_probe import ROOT,OUT,Image,mask,blur,rebuild,json
BOX=(784,1928,1030,2220)

def read(path):
    return np.float32(Image.open(ROOT/path).convert('RGB').crop(BOX))

def trace(a):
    # Move on (1,1) through 66 cross-sections of the same diagonal shadow.
    x=np.arange(873,939,dtype='f')[:,None]
    t=np.arange(-22,34,dtype='f')[None,:]/np.sqrt(2.)
    return cv.remap(a,np.float32(x+t-BOX[0]),np.float32(2977-x+t-BOX[1]),cv.INTER_LINEAR)

def profile(a,ref):
    z=trace(a)
    y=z@[.299,.587,.114]
    lum=np.median(y,axis=0)
    err=np.abs(z-ref).mean(axis=(0,2))
    return dict(rgb=float(err[6:35].mean()),edge=float(err[41:54].mean()),
                steep=float(np.max(abs(np.diff(lum[6:35])))),
                avg=float(err.mean()),luma=np.round(lum,2).tolist(),errors=err.round(3).tolist())

def test():
    base=read('runs/Moon_R66/final.png')
    goal=read('reference/source.jpg')
    ref=trace(goal)
    stroke=dict(op='stroke',layer='probe',id='probe',preset='airbrush',diameter_px=26,flow=1.,
                sample_step_px=1.,color='#ffffff',opacity=1.,dabs_per_actual_radius=5.,
                control_points=[[840,2137,.18,0],[873,2104,.87,110],[903,2074,.94,220],
                                [935,2042,.88,330],[969,2008,.16,440]])
    stroke['samples']=rebuild(stroke)
    alpha=mask(stroke,BOX)[...,None]
    result={k:profile(im,ref) for k,im in [('原画',goal),('R66',base)]}
    for s in [1,2,3,4,5,6,8]:
        g=blur(base,s)
        result[f'全域{s}']=profile(g,ref)
        for passes in [1,3,6]:
            w=1-(1-alpha)**passes
            result[f'局部{s}/{passes}']=profile(base+w*(g-base),ref)
    for passes in [1,3,6]:
        w=1-(1-alpha)**passes
        # Fit one colour on alternate sections, then evaluate on the full set.
        z=trace(w[:,:,0])[::2,6:35,None]
        u=trace(base)[::2,6:35]
        c=np.clip((z*(ref[::2,6:35]-u*(1-z))).sum((0,1))/(z*z).sum(),0,255).round()
        result[f'喷笔/{passes}']=dict(profile(base+w*(c-base),ref),rgb_color=c.tolist())
    for k,v in result.items():
        print(k,*[round(v[a],3) for a in ['rgb','steep','edge','avg']])
    (OUT/'section.json').write_text(json.dumps(dict(stroke=stroke,results=result),ensure_ascii=False,indent=1))
if __name__=='__main__':test()
