"""Optical evidence from aligned originals and painting replays. Report missing ridges."""
import numpy as np
from PIL import Image
from moon_optics import ROOT,REGIONS

def offsets(im,origin,upper):
    # Coordinates are positions of the inner dark rim on vertical scans.
    x0,y0=origin[:2]
    gray=np.float32(im.convert('L'))
    rows=[]
    for x in range(354,376):
        y=x+(1412 if upper else 1452)
        g=gray[y-y0-6:y-y0+7,x-x0]
        i=3+int(np.argmin(g[3:10]))
        contrast=float(min(max(g[:i]),max(g[i+1:]))-g[i])
        valid=contrast>=14 and g[i-1]>=g[i]<=g[i+1] and i not in (3,9)
        dy=float((g[i-1]-g[i+1])/max(.1,2*(2*g[i]-g[i-1]-g[i+1])*(-1))) if valid else 0
        rows.append(dict(x=x,y=y+i-6+dy if valid else None,contrast=round(contrast,2)))
    return rows

def profiles(im,origin,upper):
    # Width at half local prominence in the central bright band. Chromatic spread measured separately.
    x0,y0=origin[:2]
    a=np.asarray(im.convert('RGB'),dtype=float)
    data=[]
    for y in (range(1768,1776) if upper else range(1809,1823)):
        x=366 if upper else round(363-(y-1810)*.31)
        z=a[y-y0,x-7-x0:x+8-x0]
        gray=z@[.299,.587,.114]
        k=4+int(gray[4:11].argmax())
        prom=float(gray[k]-max(gray[:k].min(),gray[k+1:].min()))
        if prom<26:continue
        level=gray[k]-prom*.5
        i=np.flatnonzero(gray[:k]<=level)[-1]
        j=k+1+np.flatnonzero(gray[k+1:]<=level)[0]
        lo=i+(level-gray[i])/(gray[i+1]-gray[i])
        hi=j-(level-gray[j])/(gray[j-1]-gray[j])
        c=z[:,1]-(z[:,0]+z[:,2])/2
        data.append(dict(y=y,width=float(hi-lo),peak=float(gray[k]),contrast=prom,
                         green=float(c[:k+1].max()),magenta=float(-c[k:].min()),
                         gradient=float(np.abs(np.diff(gray)).max()),x0=x-7,rgb=z.astype(int).tolist()))
    return data

def measure(im,origin=(0,0)):
    result={}
    for key,upper in [('upper',True),('lower',False)]:
        rows=offsets(im,origin,upper)
        sections=profiles(im,origin,upper)
        result[key]=dict(rows=rows,sections=sections,medians={k:round(float(np.median([s[k] for s in sections])),3)
            for k in ['width','contrast','green','magenta','gradient']} if sections else {})
    left,right=([r['y']-r['x']-1452 for r in rows if r['y'] is not None and l<=r['x']<=h]
                for l,h in [(354,360),(367,375)])
    result['lower'].update(shift=round(float(np.median(right)-np.median(left)),2)
                           if min(len(left),len(right))>=3 else None,
                           resolved=sum(r['y'] is not None for r in rows))
    return result

if __name__=='__main__':
    for file in ['reference/source.jpg','runs/Moon_R64/final.png']:
        m=measure(Image.open(ROOT/file))
        for k,v in m.items():
            print(k,v['medians'])
            print(' '.join(str(s['x'])+('/%.1f'%(s['y']-s['x']-(1412 if k=='upper' else 1452)) if s['y'] else '/-') for s in v['rows']))

def fringe(im,ref,region):
    """Measure green vs magenta AND sharpness on the same strong reference contours."""
    import cv2 as cv
    from moon_optics import cut,AREAS
    box=cut(AREAS[region],REGIONS['wing'])
    gray=lambda img:np.float32(img.convert('L'))
    z=gray(ref)
    edge=cv.Canny(cv.GaussianBlur(np.uint8(z),(5,5),1.1),45,100,L2gradient=True)
    x,y,r,b=box
    iy,ix=np.nonzero(edge[y:b,x:r])
    iy+=y
    ix+=x
    yx=(iy,ix)
    def normal(g):
        smooth=cv.GaussianBlur(g,(5,5),1.)
        gx,gy=(cv.Sobel(smooth,cv.CV_32F,a,b)[yx] for a,b in [(1,0),(0,1)])
        norm=np.maximum(1,np.hypot(gx,gy))
        return gx/norm,gy/norm
    dx,dy=normal(z)
    steps=np.arange(-4,5,dtype=np.float32)
    def sample(g):
        return cv.remap(g,np.float32(ix[:,None]+dx[:,None]*steps),np.float32(iy[:,None]+dy[:,None]*steps),cv.INTER_LINEAR)
    def opponent(img):
        a=np.float32(img)
        return sample(a[:,:,1]-.5*(a[:,:,0]+a[:,:,2]))
    def sharp(img):
        return np.max(np.abs(np.diff(sample(gray(img)),axis=1)),axis=1)
    def delta(img):
        c=opponent(img)
        return c[:,5:8].mean(axis=1)-c[:,1:4].mean(axis=1)
    strong=np.abs(delta(ref))>=15
    return dict(samples=len(ix),colored=int(strong.sum()),
                polarity_pct=round(100*float(np.mean((delta(im)*delta(ref))[strong]>0)),2) if strong.any() else None,
                fringe_error=round(float(np.abs(delta(im)-delta(ref)).mean()),3),
                gradient_error=round(float(np.abs(sharp(im)-sharp(ref)).mean()),3),
                gradient=round(float(np.median(sharp(im))),3))
