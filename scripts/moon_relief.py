"""Read-only ridge and trough review for the Moon analyser.
The two flanks must both support the sign. A single step has near-zero response.
A candidate is evidence of a local contrast deficit, not a semantic label.
"""
import cv2 as cv
import numpy as np

SCALES=((3,.8),(8,1.75),(21,5.))

def relief(lum,radius,sigma):
    smooth=cv.GaussianBlur(np.asarray(lum,np.float32),(0,0),sigma)
    h,w=smooth.shape
    p=cv.copyMakeBorder(smooth,radius,radius,radius,radius,cv.BORDER_REPLICATE)
    light=np.zeros_like(smooth)
    dark=np.zeros_like(smooth)
    k=round(radius*.70710678)
    for dx,dy in [(radius,0),(0,radius),(k,k),(-k,k)]:
        a=p[radius+dy:radius+dy+h,radius+dx:radius+dx+w]
        b=p[radius-dy:radius-dy+h,radius-dx:radius-dx+w]
        np.maximum(light,smooth-np.maximum(a,b),out=light)
        np.maximum(dark,np.minimum(a,b)-smooth,out=dark)
    return light,dark

def review(gray,trial,areas,limit=3):
    """Keep separate queues by region, scale and sign. Return scalar evidence only."""
    if gray.shape!=trial.shape or gray.ndim!=2:raise ValueError('registered luminance planes required')
    h,w=gray.shape
    report={name:[] for name in areas}
    for name,(x,y,r,b) in areas.items():
        if not 0<=x<r<=w or not 0<=y<b<=h:raise ValueError(name)
    for radius,sigma in SCALES:
        ref=relief(gray,radius,sigma)
        art=relief(trial,radius,sigma)
        for label,a,z in zip(('light','dark'),ref,art):
            # Allow a one-pixel registration tolerance for narrow accents.
            pad=max(1,radius//5)
            nearby=cv.dilate(z,np.ones((2*pad+1,2*pad+1),np.uint8))
            deficit=np.maximum(0,a-nearby)
            response=cv.GaussianBlur(deficit,(0,0),max(.9,sigma*.7))
            for name,(x,y,r,b) in areas.items():
                sl=np.s_[y:b,x:r]
                score=response[sl].copy()
                row=dict(radius=radius,sign=label,candidates=[],
                         error=round(float(np.abs(a[sl]-z[sl]).mean()),4))
                for _ in range(limit):
                    _,v,_,(cx,cy)=cv.minMaxLoc(score)
                    if v<1.25:break
                    # Locate a supported pixel close to the peak of the neighbourhood.
                    q=max(1,round(sigma))
                    l,t=max(0,cx-q),max(0,cy-q)
                    _,_,_,(u,j)=cv.minMaxLoc(deficit[sl][t:cy+q+1,l:cx+q+1])
                    X,Y=x+l+u,y+t+j
                    row['candidates'].append(dict(point=[X,Y],reference=round(float(a[Y,X]),2),
                        observed=round(float(z[Y,X]),2),nearby=round(float(nearby[Y,X]),2),
                        priority=round(v,3)))
                    gap=max(8,radius*2)
                    score[max(0,cy-gap):cy+gap+1,max(0,cx-gap):cx+gap+1]=0
                report[name].append(row)
    return report
