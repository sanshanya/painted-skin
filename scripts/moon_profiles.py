"""Same-location normal sections across reference ridges. Diagnostic use only."""
from pathlib import Path
import json,base64
import numpy as np,cv2 as cv
from PIL import Image
from moon_gloss_report import base,dest,boxes
cv.setNumThreads(1)
views={'刘海':(604,267,967,486),'双眼':(447,510,978,635),'颈饰':boxes['gem'],'左臂与银环':boxes['arm'],
       '肩带':boxes['silver'],'银扣':boxes['clasp'],'指尖蓝蝶':boxes['top'],'左下蓝蝶':boxes['low'],
       '手背白蝶':(1121,1759,1374,1968),'手臂水珠':(1513,1190,1690,1628),'水痕':boxes['water'],
       '侧发与发梢':(875,681,1269,992),'衣褶':boxes['dress'],'全图':(0,0,1727,2428)}
paths=[base/'reference/source.jpg',base/'runs/Moon_R55/final.png',base/'runs/Moon_R56/final.png']
def read(path):
    return np.float32(Image.open(path).convert('L'))
def blur(g,s):return cv.GaussianBlur(g,(0,0),s)
def find(g):
    # Choose one representative normal per 6x6 cell per polarity, from reference alone.
    smooth=blur(g,1.15)
    gx=cv.Sobel(smooth,-1,1,0);gy=cv.Sobel(smooth,-1,0,1)
    u=blur(gx**2-gy**2,2.1);v=blur(2*gx*gy,2.1)
    theta=.5*np.arctan2(v,u)
    fine=blur(g,.65)-blur(g,2.6)
    h,w=g.shape
    y,x=np.where((np.abs(fine)>5)&(cv.magnitude(u,v)>190))
    ids=np.argsort(-np.abs(fine[y,x]),kind='stable')
    _,keep=np.unique(((y[ids]//6)*300+x[ids]//6)*2+(fine[y[ids],x[ids]]>0),return_index=True)
    y,x=y[ids[keep]],x[ids[keep]]
    ok=(x>14)&(x<w-14)&(y>14)&(y<h-14)
    x=x[ok];y=y[ok]
    return x,y,np.cos(theta[y,x]),np.sin(theta[y,x]),np.sign(fine[y,x])
def sections(g,x,y,nx,ny):
    t=np.arange(-12,12.25,.5,dtype='f')[None,:]
    smooth=blur(g,.6)
    def sample(k):
        xx=x[:,None]+nx[:,None]*t-ny[:,None]*k
        yy=y[:,None]+ny[:,None]*t+nx[:,None]*k
        return np.concatenate([cv.remap(smooth,np.float32(xx[i:i+16000]),np.float32(yy[i:i+16000]),cv.INTER_LINEAR) for i in range(0,len(x),16000)])
    return (sample(-1)+2*sample(0)+sample(1))*.25
def measure(a,sign,radius):
    # Peak prominence above the higher of the two local minima within 6px.
    a=a*sign[:,None]
    p=np.arange(24-radius,25+radius)
    left=np.minimum.reduce([a[:,p-k] for k in range(1,13)])
    right=np.minimum.reduce([a[:,p+k] for k in range(1,13)])
    strength=a[:,p]-np.maximum(left,right)
    peak=(a[:,p]>=a[:,p-1])&(a[:,p]>a[:,p+1])
    strength=np.maximum(0,strength*peak)
    i=np.arange(len(a))
    k=np.argmax(strength/(1+np.abs(p-24)*.12),axis=1)
    j=p[k];prom=strength[i,k]
    level=a[i,j]-prom/2
    width=np.zeros(len(a))
    for d in [-1,1]:
        values=a[i[:,None],j[:,None]+np.arange(1,13)*d]
        below=values<=level[:,None]
        m=np.argmax(below,axis=1)
        last=a[i,j+m*d]
        width+=np.where(below.any(1),m+np.clip((last-level)/np.maximum(.001,last-values[i,m]),0,1),12)*.5
    return np.column_stack([(j-24)/2,prom,width,a[i,j]*sign])
def classify(r,m):
    pos,h,w,_=m
    if h<max(4,r[1]*.22):return '未匹配'
    if abs(pos-r[0])>=1.5:return '偏位'
    if w>r[2]*1.38 and w-r[2]>.8:return '过宽'
    if h<r[1]*.68:return '偏弱'
    if h>r[1]*1.4:return '偏强'
    if w<r[2]*.65 and r[2]-w>.8:return '过窄'
    return '接近'
def analyze(sources):
    imgs=[read(file) for file in sources]
    x,y,nx,ny,sign=find(imgs[0])
    profiles=[sections(g,x,y,nx,ny) for g in imgs]
    data=[measure(a,sign,2 if k==0 else 8)for k,a in enumerate(profiles)]
    good=(data[0][:,1]>=12)&(data[0][:,2]>=1)&(data[0][:,2]<=8)
    i=np.where(good)[0]
    pts=[]
    for j in i:
        m=[v[j] for v in data]
        pts.append([int(x[j]),int(y[j]),round(float(nx[j]),4),round(float(ny[j]),4),int(sign[j]),
                    [v.round(2).tolist() for v in m],[classify(m[0],v) for v in m[1:]]])
    return pts,np.stack([a[i] for a in profiles],axis=1).round().astype('uint8')
def wider_light(sources):
    # Positive bandpass isolates local pools of light, not global exposure.
    rgb=[np.float32(Image.open(f).convert('RGB')) for f in sources]
    def soft(a):
        g=cv.cvtColor(a,cv.COLOR_RGB2GRAY)
        return np.maximum(0,blur(g,3)-blur(g,12))
    def fringe(a):
        c=cv.cvtColor(a,cv.COLOR_RGB2YCrCb)[:,:,1:]
        return blur(c,.75)-blur(c,2.5)
    pools=[soft(a) for a in rgb]
    colors=[fringe(a) for a in rgb]
    gray=blur(cv.cvtColor(rgb[0],cv.COLOR_RGB2GRAY),1.)
    edge=cv.dilate(cv.Canny(gray.round().astype('uint8'),45,100,L2gradient=True),np.ones((5,5),np.uint8))>0
    result={}
    for name,(x,y,u,v) in views.items():
        roi=np.s_[y:v,x:u]
        bright=pools[0][roi]>=6
        def scores(group,mask):
            a,b,c=[z[roi][mask] for z in group]
            return [round(float(np.abs(z-a).mean()),3) for z in (b,c)] if len(a) else []
        result[name]=dict(soft=scores(pools,bright),fringe=scores(colors,edge[roi]))
    return result

def save(sources):
    from collections import Counter
    pts,profiles=analyze(sources)
    report={}
    for key,(x,y,u,v) in views.items():
        rows={}
        for s,label in [(1,'亮脊'),(-1,'暗线')]:
            ids=[i for i,p in enumerate(pts) if x<=p[0]<u and y<=p[1]<v and p[4]==s]
            if not ids:continue
            a=profiles[ids].astype(float)
            rows[label]=[dict(n=len(ids),classes=dict(Counter(pts[i][6][k] for i in ids)),
                      mae=round(float(np.abs(a[:,k+1,12:37]-a[:,0,12:37]).mean()),3))for k in range(2)]
        report[key]=rows
    (dest/'profiles.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    wide=wider_light(sources)
    (dest/'light.json').write_text(json.dumps(wide,ensure_ascii=False,indent=2))
    doc=dict(views=views,wide=wide,pts=pts,profiles=base64.b64encode(profiles.tobytes()).decode())
    if sources==paths:
        doc['images']=['data:image/'+typ+';base64,'+base64.b64encode(file.read_bytes()).decode()for typ,file in zip(['jpeg','png','png'],sources)]
        (dest/'index.html').write_text(Path(__file__).with_suffix('.html').read_text().replace('/*DATA*/',json.dumps(doc,ensure_ascii=False,separators=(',',':'))))
    print(len(pts),report['全图'])
if __name__=='__main__':
    import sys
    save(paths[:2]+[dest/'study.png'] if 'trial' in sys.argv else paths)
