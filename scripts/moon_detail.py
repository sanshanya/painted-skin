"""Trial brush strokes from elongated differences in lightness. No raster stamps.
The image analysis proposes sparse curves. Scoring uses libmypaint coverage and
the result is always replayed from blank by the regular engine.
"""
import time,json,sys
import numpy as np
import cv2 as cv
from moon_repair import OUT,ROOT,resume,save
from moon_direct import fit,read_image,freeze_samples

def local_name(x,y):
    if y<520 and x>1210:return '右上蝶翼与夜色'
    if y<990 and x>1300:return '抬手与指缘'
    if y<440 or (x<395 and y<1150):return '帽檐与白蝶'
    if y<850 and 427<x<1002:return '眉眼与脸侧发束'
    if y<1130:return '后发与颈饰'
    if y>1930 and x<411:return '左下蝶翼与冷光'
    if x<556 and y<1930:return '左袖与臂钏'
    if x>1460 and y<1920:return '抬臂与袖缘'
    if y<1780:return '丝带与衣褶'
    if x>1000 and y<2110:return '手背与蝶饰'
    return '前臂与裙面'

def weighted_color(z,ref,w):
    ids=w>.065
    if ids.sum()<4:return None
    a=w[ids]
    t=z[ids]
    ideal=np.clip(np.rint(t+(ref[ids]-t)/a[:,None]),0,255).astype(np.int32)
    return np.array([np.searchsorted(np.bincount(c,a,minlength=256).cumsum(),a.sum()*.5)
                     for c in ideal.T],np.float32)

class Trial:
    def __init__(self,v,parent,title):
        self.start=time.monotonic()
        self.p,self.stops=resume('Moon_R'+str(v),'Moon_R'+str(parent))
        self.ref=read_image(ROOT/'reference/source.jpg')
        self.im=read_image(ROOT/f'runs/Moon_R{parent}/final.png')
        self.layer='detail'+str(v)
        self.p.begin_chapter(title,stage=title)
        self.p.layer_create(self.layer)
        self.record=[]
        self.count=0
    def take(self,opts,tag,cost=0):
        # Compare whole marks, including pixels outside the proposed region.
        best=None
        gain=cost
        for e in opts:
            m=fit.Mark(e)
            z=self.im[m.area]; r=self.ref[m.area]
            c=weighted_color(z,r,m.a)
            if c is None:continue
            test=z+(c-z)*m.a[:,:,None]
            improvement=cv.norm(z,r,cv.NORM_L1)-cv.norm(test,r,cv.NORM_L1)
            self.count+=1
            if improvement>gain:
                best=(e,c,m.area,test)
                gain=improvement
        if not best:return False
        e,c,area,test=best
        self.im[area]=test
        pts=e['control_points']
        x,y=pts[len(pts)//2][:2]
        ev=self.p.stroke(self.layer,e['preset'],fit.color(c),e['diameter_px'],pts,
                         opacity=e['opacity'],sample_step_px=e['sample_step_px'],
                         intent=e.get('intent',local_name(x,y)),group=self.layer,tags=[tag])
        self.record.append([ev['id'],tag,round(gain/3,1),ev['intent']])
        return True
    def write(self):
        print('trials',self.count,'accepted',len(self.record),'proxy',np.abs(self.im-self.ref).mean()/255,flush=True)
        save(self.p,self.stops)
        real=read_image(ROOT/'runs'/self.p.version/'final.png')
        metric=float(np.abs(real-self.ref).mean()/255)
        data=dict(tested=self.count,retained=len(self.record),mae=metric,
                  seconds=time.monotonic()-self.start,log=self.record)
        (OUT/(self.p.version+'.json')).write_text(json.dumps(data,ensure_ascii=False)+'\n')
        print(self.p.version,metric,data['seconds'],flush=True)

def salvage():
    p=Trial(13,11,'12筛选前臂和袖口修正')
    for e in map(json.loads,(ROOT/'runs/Moon_R12/events.jsonl').open()):
        if e['op']!='stroke' or e['layer']!='restore':continue
        opts=[]
        for dx,dy in [(0,0),(0,4),(0,-4),(-5,0),(5,0)]:
            pts=[[x+dx,y+dy,q,t] for x,y,q,t in e['control_points']]
            path=freeze_samples(pts,e['preset'],e['sample_step_px'])
            for scale in [1,.65,1.18]:
                opts.append(dict(e,**path,diameter_px=scale*e['diameter_px']))
        p.take(opts,'repair:'+e['id'],cost=1400)
    p.write()

if __name__=='__main__' and sys.argv[1]=='13':salvage()

def components(signed,sigma,threshold,minarea,minlength):
    # Combine related residuals before fitting any curve. Thin noise, isolated
    # points and entire connected networks are excluded from the candidates.
    lum=cv.GaussianBlur(signed,(0,0),sigma)
    for side in [1,-1]:
        field=side*lum
        mask=(field>threshold).astype(np.uint8)
        if sigma>=1.5:
            size=int(sigma*1.55)*2+1
            mask=cv.morphologyEx(mask,cv.MORPH_OPEN,cv.getStructuringElement(cv.MORPH_ELLIPSE,(size,size)))
        _,labels,stats,_=cv.connectedComponentsWithStats(mask)
        valid=np.where((stats[:,4]>=minarea)&(np.max(stats[:,2:4],axis=1)>=minlength)&
                       (np.max(stats[:,2:4],axis=1)<540))[0]
        for k in valid:
            if k==0:continue
            x,y,w,h,area=stats[k]
            iy,ix=np.nonzero(labels[y:y+h,x:x+w]==k)
            X=np.stack((ix+x,iy+y),axis=1).astype(np.float32)
            strength=field[iy+y,ix+x]
            mean,axes,vals=cv.PCACompute2(X,mean=None)
            loc=(X-mean)@axes.T
            length=float(np.ptp(loc[:,0]))
            width=area/max(length,1)
            if length<minlength or length<width*1.15 or width>140:continue
            if vals[0,0]<1.6*vals[1,0]:continue
            merit=float(strength.sum())
            yield merit,side,mean,axes,loc,strength,length,width

def curve(group,layer,soft=False):
    merit,side,mean,axes,loc,strength,length,width=group
    # Cross sections along the principal axis produce 3–9 editable knots.
    bins=int(np.clip(round(length/max(14,width*1.25)),3,9))
    pitch=length/bins
    bucket=np.clip(((loc[:,0]-loc[:,0].min())/pitch).astype(int),0,bins-1)
    points=[]
    for i in range(bins):
        ok=bucket==i
        section=loc[ok]
        if len(section)<2: return
        t=strength[ok]
        ctr=np.average(section,axis=0,weights=t)
        spread=float(np.ptp(section[:,1]))
        thick=len(section)/pitch
        if spread>max(7,2.35*thick+pitch*.38):return
        points.append([*ctr,thick])
    q=np.array(points)
    if bins>3:q[1:-1,1:]=.15*q[:-2,1:]+.7*q[1:-1,1:]+.15*q[2:,1:]
    if np.abs(np.diff(q[:,1])).max()>pitch*1.7:return
    q[[0,-1],0]+=np.array([-1,1])*max(0,.45*pitch-.18*width)
    q[:,:2]=q[:,:2]@axes+mean
    wide=float(np.percentile(q[:,2],85))
    diam=max(1.45,wide*.84)
    q[:,2]=np.interp(q[:,2]/max(1,wide),[0,.25,.5,.75,1,1.4],[.10,.18,.37,.55,.78,.99])
    if pitch>width:q[[0,-1],2]*=.68
    q=q.round(3)
    step=min(6,max(1.,diam*.062))
    for scale in ([.85,1.12] if wide>5 else [.93,1.28]):
        yield stroke(layer,q,diam*scale,step,'taper',1.)
    if soft and wide>12:
        q[:,2]=np.maximum(q[:,2],.4)
        yield stroke(layer,q,diam*1.6,step,'airbrush',.78)

def stroke(layer,q,d,step,preset,opacity):
    return dict(id='test',layer=layer,color='#ffffff',diameter_px=float(d),
                preset=preset,opacity=opacity,**freeze_samples(q.tolist(),preset,step,min(460,145+d*1.5)))

def sweep(p,sigma,threshold,minarea,minlength,cap,min_gain):
    residual=cv.cvtColor(p.ref-p.im,cv.COLOR_RGB2GRAY)
    batch=sorted(components(residual,sigma,threshold,minarea,minlength),key=lambda a:-a[0])
    start=len(p.record)
    for grp in batch:
        if len(p.record)-start>=cap or grp[0]<min_gain:break
        tag=('提亮' if grp[1]>0 else '压暗')+f' σ{sigma}'
        p.take(curve(grp,p.layer,sigma>=2),tag,cost=min_gain*3)
    print(sigma,threshold,len(batch),len(p.record)-start,round(float(np.abs(p.im-p.ref).mean()/255),6),flush=True)

if __name__=='__main__' and sys.argv[1]=='14':
    p=Trial(14,13,'13补齐大片明暗与折面')
    for cfg in [(7,12,750,54,130,11000),(4,20,260,35,160,8000),
                (2,29,110,24,200,5500),(3,12,300,44,115,5100)]:
        sweep(p,*cfg)
    p.write()
if __name__=='__main__' and sys.argv[1]=='15':
    p=Trial(15,14,'14发丝眼睑与细窄反光')
    for cfg in [(1.1,40,46,20,220,3000),(.65,59,27,15,220,2200),
                (1.65,19,63,23,180,2050)]:
        sweep(p,*cfg)
    p.write()
