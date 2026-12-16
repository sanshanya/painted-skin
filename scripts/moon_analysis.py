"""Stage-aware Moon measurements. All comparisons use unmodified reference coordinates."""
from collections import Counter
import numpy as np
import cv2 as cv
from PIL import Image
from moon_regions import features, difference, FOCUS, NAMES
from moon_color_blocks import spread
from moon_profiles import find, measure, sections, classify, views

# Near-matches should not turn into misses just because the stage changed.
# We only change the order of inspection, not definitions of the audit metrics.
SCALES=(129,65,33,17,9,5,1)
STAGES=[
    ('构图与结构','guide',129,'核对已落笔的结构线，暂缓处理肌理和反光。'),
    ('黑白灰','value',129,'先看大明暗的位置和面积，检查人物与背景的分离。'),
    ('大色稿','c65',65,'按通道方向调整大色块，忽略局部细线。'),
    ('形体塑造','c33',33,'检查形体转折和投影，先看相连区域是否都偏向同一颜色。'),
    ('明暗与受光','c17',17,'检查受光面、暗面和渐变，先排除成片偏色。'),
    ('轮廓与材质','c9',9,'核对反射面和轮廓是否完整，区分漏线和多余线。'),
    ('细线与反光','c5',5,'检查亮暗相邻的线条、反光位置和线宽，留意平坦处新增的噪点。'),
    ('收笔复核','detail',1,'核对高光、暗线、彩边与局部回退。保留仍未解决的大色偏。')]
def phase(name):
    if not name[:2].isdigit():return 7
    chapter=int(name[:2])
    return next((i for i,end in enumerate([2,3,4,7,8,13,15]) if chapter<=end),7)

def regions(size):
    if size!=(1727,2428):
        return {'全图':(0,0,*size)}
    from moon_review import boxes
    return {**{NAMES[k]:v for k,v in boxes.items()},**views,**FOCUS,
            '左臂银饰亮面':(369,1787,430,1859),'全图':(0,0,*size)}

def residual(d,k):
    """Signed error is averaged before taking the magnitude. k=1 is ordinary RGB MAE."""
    return cv.blur(d,(k,k)) if k>1 else d

def coherent(d,k,point_spread=None):
    m=residual(d,k)
    size=spread(m)
    ratio=size/np.maximum(.001,cv.blur(spread(d) if point_spread is None else point_spread,(k,k)))
    return m,size,ratio

def components(m,size,ratio,limit=25):
    mask=((size>18)&(ratio>.8)).astype('uint8')
    n,ids,stats,centers=cv.connectedComponentsWithStats(mask)
    issues=[]
    for j in np.argsort(-stats[:,4],kind='stable'):
        if not j:continue
        x,y,w,h,count=map(int,stats[j])
        if count<limit:break
        q=ids[y:y+h,x:x+w]==j
        yy,xx=np.nonzero(q)
        cx,cy=centers[j]
        k=((xx+x-cx)**2+(yy+y-cy)**2).argmin()
        delta=m[y:y+h,x:x+w][q].mean(0)
        issues.append(dict(box=[x,y,x+w,y+h],point=[int(x+xx[k]),int(y+yy[k])],area=count,
                           delta=[round(float(v),1) for v in delta],agreement=round(float(ratio[y:y+h,x:x+w][q].mean()),3)))
    return issues

def guide_dist(events,stop,ref_dist):
    """Distances to the nearest reference edge for placed sketch strokes only."""
    total=[]
    worst=[]
    for e in events[:stop]:
        if e['op']!='stroke' or e['layer']!='sketch':continue
        p=np.float32(e['samples'])[:,:2]
        x,y=np.floor(p).astype(int).T
        good=(x>=0)&(y>=0)&(x<ref_dist.shape[1])&(y<ref_dist.shape[0])
        if not good.any():continue
        x,y=x[good],y[good]
        a=ref_dist[y,x]
        total.extend(a.tolist())
        i=int(a.argmax())
        worst.append(dict(id=e['id'],point=[int(x[i]),int(y[i])],distance=round(float(a.mean()),2)))
    return (float(np.mean(total)) if total else None), sorted(worst,key=lambda u:-u['distance'])[:10]

def avg(a):
    return round(float(np.mean(a,dtype=np.float64)),5) if a.size else None

def extra_features(rgb):
    gray=cv.cvtColor(rgb,cv.COLOR_RGB2GRAY)
    c=cv.cvtColor(rgb,cv.COLOR_RGB2YCrCb)[:,:,1:]
    def blur(z,s):return cv.GaussianBlur(z,(0,0),s)
    return np.maximum(0,blur(gray,3)-blur(gray,12)),blur(c,.75)-blur(c,2.5)

def hotspots(field,width,limit=8):
    # Rank by a neighbourhood mean with non-maximum suppression, not by a single pixel.
    h,w=field.shape
    width=min(width,h,w)
    r=width//2
    mean=cv.blur(np.float32(field),(width,width))
    if r:mean[:r]=mean[-r:]=mean[:,:r]=mean[:,-r:]=0
    rows=[]
    for _ in range(limit):
        _,v,_,(x,y)=cv.minMaxLoc(mean)
        if v<=1.e-5:break
        rows.append(dict(point=[x,y],box=[x-r,y-r,x-r+width,y-r+width],score=round(v,4)))
        pad=max(width,36)
        mean[max(0,y-pad):y+pad,max(0,x-pad):x+pad]=0
    return rows

class Analyzer:
    """One cached reference, many candidate paintings or successive canvas states."""
    def __init__(self,reference,areas=None):
        self.size=reference.size
        self.areas=areas or regions(self.size)
        self.ref=features(reference.convert('RGB'))
        self.rgb=np.float32(self.ref['rgb'])
        self.pool,self.fringe=extra_features(self.rgb)
        smooth=cv.GaussianBlur(cv.cvtColor(self.rgb,cv.COLOR_RGB2GRAY),(0,0),1.)
        self.edgezone=cv.dilate(cv.Canny(smooth.round().astype('uint8'),45,100,L2gradient=True),np.ones((5,5),np.uint8))>0
        self.ref_gray=np.float32(reference.convert('L'))
        points=find(self.ref_gray)
        self.points=None
        if len(points[0]):
            a=sections(self.ref_gray,*points[:4])
            val=measure(a,points[4],2)
            ok=(val[:,1]>=12)&(val[:,2]>=1)&(val[:,2]<=8)
            if ok.any():
                self.points=tuple(p[ok] for p in points)
                self.trace=a[ok]
                self.peaks=val[ok]

    def review_junctions(self,im,areas=None,paths=None):
        """Inspect single steps separately from two-sided highlights and troughs."""
        from moon_junctions import review
        return review(self.rgb,im.convert('RGB'),areas or self.areas,paths)

    def review_relief(self,im,areas=None,limit=3):
        """Optional low-contrast inspection with independent bright and dark queues."""
        from moon_relief import review
        return review(self.ref_gray,np.float32(im.convert('L')),areas or self.areas,limit)

    def profiles(self,gray,rows):
        if self.points is None:return {}
        x,y,nx,ny,sign=self.points
        traces=sections(gray,x,y,nx,ny)
        observed=measure(traces,sign,8)
        labels=np.array([classify(a,b) for a,b in zip(self.peaks,observed)])
        # Same integer profile samples as the existing interactive inspector.
        err=np.abs(traces[:,12:37].round()-self.trace[:,12:37].round()).mean(1)
        categories={}
        for polarity,key in [(1,'light'),(-1,'dark')]:
            relevant=sign==polarity
            categories[key]=dict(Counter(labels[relevant].tolist()))
            for name,(l,t,r,b) in self.areas.items():
                ids=relevant&(x>=l)&(x<r)&(y>=t)&(y<b)
                rows[name][key]=avg(err[ids])
        return categories

    def analyze(self,im,stage,emit=None,events=None,stop=0):
        if im.size!=self.size:raise ValueError('Canvas and reference must be registered at the same resolution')
        title,key,width,advice=STAGES[stage]
        im=im.convert('RGB')
        target=features(im)
        dif=difference(self.ref,target)
        gray=np.float32(im.convert('L'))
        d=self.rgb-target['rgb']
        rows={name:{} for name in self.areas}
        def collect(name,a,mask=None,count=False):
            for group,(l,t,r,b) in self.areas.items():
                z=a[t:b,l:r]
                if mask is not None:z=z[mask[t:b,l:r]]
                rows[group][name]=int(z.sum()) if count else avg(z)
        for name in ('tone','detail','miss','extra','noisy'):
            collect(name,dif[name],count=name in ('miss','extra','noisy'))
        for name,(l,t,r,b) in self.areas.items():
            rows[name]['p95']=round(float(np.percentile(dif['rgb'][t:b,l:r],95)),4)
        pool,fringe=extra_features(np.float32(target['rgb']))
        collect('soft',np.abs(pool-self.pool),self.pool>=6)
        collect('fringe',np.abs(fringe-self.fringe),self.edgezone)
        del pool,fringe
        classes=self.profiles(gray,rows)
        value=np.abs(residual(self.ref_gray-gray,129))
        collect('value',value)
        guides=[]
        if stage==0 and events is not None:
            rows['全图']['guide'],guides=guide_dist(events,stop,self.ref['dist'])
        field=value if stage<=1 else dif['detail']
        if stage==0:
            field=np.zeros_like(value)
            for e in (events or [])[:stop]:
                if e['op']!='stroke' or e['layer']!='sketch':continue
                pts=np.int32(np.array(e['samples'])[:,:2])
                cv.polylines(field,[pts],False,1.,3)
            field*=self.ref['dist']
        blocks=[]
        for k in SCALES:
            if k==1:err=dif['rgb']
            elif k==9:
                m,size,ratio=coherent(d,k)
                blocks=components(m,size,ratio)
                err=np.abs(m).mean(2)
                if emit:emit('color',np.where(ratio>.8,size,0))
                del m,size,ratio
            else:err=np.abs(residual(d,k)).mean(2)
            collect('c'+str(k),err)
            if key=='c'+str(k):field=err
        if emit:
            emit('stage',field)
            emit('rgb',dif['rgb'])
            emit('edges',np.stack([dif['miss'],dif['extra'],dif['noisy']],axis=-1))
        return dict(phase=title,primary=key,width=width,advice=advice,rows=rows,classes=classes,
                    issues=hotspots(field,max(25,width)),guides=guides,blocks=blocks)

def compare(before,after):
    """Never subtract stage-specific scores across different metrics."""
    key=after['primary']
    old,new=before['rows'],after['rows']
    diffs={}
    for name,row in new.items():
        diffs[name]={k:round(v-old[name][k],5) for k,v in row.items()
                     if v is not None and old[name].get(k) is not None}
    return dict(primary=key,delta=diffs['全图'].get(key),regions=diffs)
