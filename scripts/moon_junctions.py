"""Read-only interface audit on registered RGB images. No paint or score output."""
import cv2 as cv
import numpy as np


def gradients(rgb):
    # The 3x2 colour Jacobian retains isoluminant steps, e.g. a blue rim.
    s=cv.GaussianBlur(np.float32(rgb),(5,5),.7)
    return tuple(cv.Sobel(s,-1,i,1-i,ksize=3,scale=1/8) for i in (1,0))


def sample(im,x,y):
    return cv.remap(im,x.astype('f'),y.astype('f'),cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)


def norm(a):
    return np.sqrt(np.mean(a*a,axis=-1))


def avg(values):
    return round(float(np.mean(values,dtype='d')),3) if values.size else None


def review(reference,painting,areas,paths=None):
    """Return per-area bands and optional named polylines in original pixel coordinates.
    Paths identify the interface for review, never a drawing instruction. No registration warp.
    """
    a,b=np.asarray(reference),np.asarray(painting)
    if a.shape!=b.shape or a.ndim!=3 or a.shape[-1]!=3:
        raise ValueError('registered RGB images required')
    h,w=a.shape[:2]
    gx,gy=gradients(a)
    u,v=(gx*gx-gy*gy).sum(-1),(2*gx*gy).sum(-1)
    theta=.5*np.arctan2(v,u)
    strength=np.hypot(norm(gx),norm(gy))
    y,x=np.where(strength>=12)
    nx,ny=np.cos(theta[y,x]),np.sin(theta[y,x])
    ok=(x>=6)&(x<w-6)&(y>=6)&(y<h-6)
    for i in range(0,len(x),16000):
        z=slice(i,i+16000)
        for sign in (-1,1):
            q=sample(strength,(x[z]+sign*nx[z])[:,None],(y[z]+sign*ny[z])[:,None]).ravel()
            ok[z]&=(strength[y[z],x[z]]>q if sign<0 else strength[y[z],x[z]]>=q)
    x,y,nx,ny=[p[ok] for p in (x,y,nx,ny)]
    edge=np.zeros((h,w),np.uint8)
    edge[y,x]=1
    dist=cv.distanceTransform(1-edge,cv.DIST_L2,5)
    mae=np.abs(np.float32(a)-np.float32(b)).mean(-1)
    hx,hy=gradients(b)
    err=np.hypot(norm(gx-hx),norm(gy-hy))
    # Compare the signed colour change in the SAME direction. Locate a local peak,
    # not the first point on a ramp. A missing edge gets no fabricated displacement.
    rows=[]
    offsets=np.arange(-4.5,4.51,.5,dtype='f')
    for i in range(0,len(x),12000):
        z=slice(i,i+12000)
        xx,yy=x[z],y[z]
        dx,dy=nx[z,None],ny[z,None]
        ref=gx[yy,xx]*dx+gy[yy,xx]*dy
        px,py=xx[:,None]+dx*offsets,yy[:,None]+dy*offsets
        act=sample(hx,px,py)*dx[...,None]+sample(hy,px,py)*dy[...,None]
        ratio=(act*ref[:,None,:]).sum(-1)/(ref*ref).sum(-1)[:,None]
        mid=ratio[:,1:-1]
        peaks=(mid>=ratio[:,:-2])&(mid>=ratio[:,2:])&(mid>=.25)
        weight=np.where(peaks,np.minimum(mid,1.0)/(1+.28*np.abs(offsets[1:-1])),0)
        j=weight.argmax(1)+1
        ratio=ratio[np.arange(len(j)),j]
        shift=np.where(peaks.any(1),np.abs(offsets[j]),np.inf)
        rows.append(np.column_stack((shift,ratio)))
    shift,ratio=np.concatenate(rows).T if rows else (np.array([]),np.array([]))
    status=np.select([~np.isfinite(shift),shift>=1.5,ratio<.65,ratio>1.5],[1,2,3,4],default=0)
    def evidence(idx):
        q=status[idx]
        matched=idx&np.isfinite(shift)
        return dict(count=len(q),counts=np.bincount(q,minlength=5).tolist(),
                    shift=avg(shift[matched]),gain=avg(ratio[matched]),gradient=avg(err[y[idx],x[idx]]),
                    points=np.column_stack((x[idx],y[idx],q)).tolist())
    report={}
    for name,(l,t,r,d) in areas.items():
        if not 0<=l<r<=w or not 0<=t<d<=h:raise ValueError(name)
        sl=np.s_[t:d,l:r]
        ds=dist[sl]
        row=evidence((x>=l)&(x<r)&(y>=t)&(y<d))
        row.update(rgb=avg(mae[sl]),bands={})
        for k,m in [('edge',ds<=2),('near',(ds>2)&(ds<=5)),('field',ds>5)]:
            row['bands'][k]=dict(pixels=int(m.sum()),rgb=avg(mae[sl][m]),gradient=avg(err[sl][m]))
        # Avoid discarding entire chains in favour of isolated high peaks.
        # Join nearby findings for triage, retaining each measured sample separately.
        flags=np.zeros(ds.shape,np.uint8)
        for xx,yy,k in row['points']:
            if k:flags[yy-t,xx-l]=1
        _,labels,stats,_=cv.connectedComponentsWithStats(cv.dilate(flags,np.ones((3,3),np.uint8)))
        hits=np.bincount(labels[flags!=0],minlength=len(stats))
        row['clusters']=[]
        for j in np.argsort(-hits,kind='stable'):
            if hits[j]<5:break
            u,v,ww,hh,_=map(int,stats[j])
            row['clusters'].append(dict(box=[l+u,t+v,l+u+ww,t+v+hh],count=int(hits[j])))
        report[name]=row
    lines={}
    for name,pts in (paths or {}).items():
        pts=np.float32(pts)
        if len(pts)<2 or pts.ndim!=2 or pts.shape[1]!=2:raise ValueError(name)
        # Only near-parallel edge normals. Prevent a crossing from counting as support.
        idx=np.zeros(len(x),bool)
        for (a0,b0),(a1,b1) in zip(pts,pts[1:]):
            dx,dy=a1-a0,b1-b0
            size=np.hypot(dx,dy)
            if not size:raise ValueError(name)
            dx,dy=dx/size,dy/size
            along=(x-a0)*dx+(y-b0)*dy
            idx|=(along>=-1)&(along<=size+1)&(np.abs((x-a0)*dy-(y-b0)*dx)<=1.6)&(np.abs(nx*dy-ny*dx)>.8)
        item=evidence(idx)
        # Normal orientation follows the guide. At a fork, either side may include
        # the next boundary; these samples describe local colour, not material IDs.
        vx,vy=pts[-1]-pts[0]
        flip=np.sign(ny[idx]*vx-nx[idx]*vy)
        for key,d in [('minus',-3),('plus',3)]:
            xx=np.rint(x[idx]+d*flip*nx[idx]).astype(int)
            yy=np.rint(y[idx]+d*flip*ny[idx]).astype(int)
            item[key]=avg(mae[yy,xx])
        lines[name]=item
    return dict(areas=report,paths=lines)


def scan(reference,painting,size=96,minimum=80):
    """No annotations. Rank non-overlapping windows by original-coordinate edge error.
    Each row includes the strongest connected group of abnormal samples for inspection.
    """
    h,w=np.asarray(reference).shape[:2]
    if size<8 or minimum<1:raise ValueError('invalid inspection window')
    boxes={'all':(0,0,w,h)}
    for y0 in range(0,h,size):
        for x0 in range(0,w,size):
            boxes[f'{x0},{y0}']=(x0,y0,min(w,x0+size),min(h,y0+size))
    regions=review(reference,painting,boxes)['areas']
    rows=[]
    for k,area in regions.items():
        if k=='all' or area['count']<minimum:continue
        rows.append(dict(box=boxes[k],gradient=area['gradient'],bands=area['bands'],
                         burden=round(area['gradient']*area['count'],3),
                         counts=area['counts'],count=area['count'],clusters=area['clusters'][:3]))
    whole=regions['all']
    return dict(size=size,minimum=minimum,count=whole['count'],counts=whole['counts'],
                bands=whole['bands'],by_total=[r['box'] for r in sorted(rows,key=lambda d:-d['burden'])],
                ranked=sorted(rows,key=lambda d:-d['gradient']))
