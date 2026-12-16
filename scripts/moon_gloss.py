"""Propose sparse pressure strokes from light and dark ridges, evaluate complete marks."""
from moon_clarity import ROOT,save_plan,read_image,fit
from moon_detail import stroke,weighted_color,local_name
from moon_gloss_report import dest
from src.brush_limits import rebuild,audit
from src.engine import read_events_jsonl
from moon_timeline import compile_plan
from pathlib import Path
import cv2 as cv, numpy as np, json, math, sys
from PIL import Image

def lum(a):return cv.cvtColor(a,cv.COLOR_RGB2GRAY)
def blur(a,s):return cv.GaussianBlur(a,(0,0),s)
def band(a):return blur(a,.65)-blur(a,3.1)
def peaks(g,scale,sign):
    v=sign*blur(g,scale)
    strength=np.zeros_like(v)
    for dx,dy in ((1,0),(0,1),(1,1),(1,-1)):
        r=round(3.2*scale/math.hypot(dx,dy))
        def shift(k):return np.roll(v,(k*dy,k*dx),(0,1))
        a,b=v-shift(r),v-shift(-r)
        hit=(v>=shift(1))&(v>shift(-1))
        np.maximum(strength,(np.minimum(a,b)*.8+(a+b)*.1)*hit,out=strength)
    strength[:12]=strength[-12:]=0
    strength[:,:12]=strength[:,-12:]=0
    strength[1740:1974,1080:1400]=0 # keep R55 hand layers separable
    return strength

def tracks(strength,thresh):
    ys,xs=np.where(strength>thresh)
    pts=set(zip(xs.tolist(),ys.tolist()))
    steps=[(x,y,math.hypot(x,y)) for x in range(-2,3) for y in range(-2,3) if 0<x*x+y*y<=5]
    for k in np.argsort(-strength[ys,xs]):
        start=int(xs[k]),int(ys[k])
        if start not in pts:continue
        pts.remove(start)
        points=[start]
        for j in (0,1):
            points.reverse()
            while len(points)<190:
                x,y=points[-1];u,v=points[max(0,len(points)-7)]
                dx,dy=x-u,y-v
                n=max(.01,math.hypot(dx,dy))
                best=-100;winner=None
                for i,j,d in steps:
                    q=x+i,y+j
                    if q not in pts:continue
                    cos=(dx*i+dy*j)/n/d
                    if len(points)>1 and cos<.58:continue
                    value=cos*2+.014*strength[y+j,x+i]-d*.9
                    if value>best:best=value;winner=q
                if winner is None:break
                points.append(winner);pts.remove(winner)
        if len(points)>=9:yield np.array(points)

def propose(ref,im):
    g=lum(ref);z=lum(im)
    out=[]
    for sign in (1,-1):
        err=sign*(g-z)
        for scale,thresh in [(.73,7 if sign==1 else 12),(1.65,9 if sign==1 else 14),(3.4,10 if sign==1 else 17)]:
            s=peaks(g,scale,sign)
            for xy in tracks(s,thresh):
                x,y=xy.T
                v=s[y,x]
                delta=err[y,x]
                priority=np.sum(np.minimum(v*1.4,delta.clip(0,95)))
                if priority<130 or (len(x)<16 and sign<0):continue
                # Weighted least squares smooths gross path geometry. Retain few landmarks.
                dist=np.r_[0,np.linalg.norm(np.diff(xy,axis=0),axis=1).cumsum()]
                t=np.linspace(0,dist[-1],int(np.clip(2+dist[-1]/14,3,14)))
                a=np.exp(-.5*((t[:,None]-dist[None,:])/1.8)**2)*(v+6)
                a/=a.sum(1,keepdims=True)
                curve=a@xy+.5
                pressure=np.sqrt((a@np.maximum(delta,4))/max(10,np.mean(np.maximum(delta,4))))*.69
                pressure[[0,-1]]*=.4
                q=np.c_[curve,pressure.clip(.135,.94)].round(3)
                score=priority/math.sqrt(len(x))*(1 if sign==1 else .65)
                out.append([float(score),scale,sign,q.tolist()])
    return sorted(out,key=lambda r:-r[0])

def quality(g):
    return band(g),blur(g,1.8)
class Finish:
    def __init__(self):
        self.ref=read_image(ROOT/'reference/source.jpg')
        self.im=read_image(ROOT/'runs/Moon_R55/final.png')
        self.marks=[]
        self.scores=[]
    def take(self,options,tag,minimum,sign=0):
        win=None
        best=minimum
        for q,d,op,c,preset in options:
            try:
                e=stroke('finish_R56',q,d,.8 if d<10 else 1.2,preset,op)
                e.update(flow=1.,op='stroke')
                e['samples']=rebuild(e)
            except ValueError:continue
            m=fit.Mark(e)
            a=m.a
            y,x=np.where(a>.005)
            if len(x)<5:continue
            X=slice(max(0,x.min()-7),x.max()+8);Y=slice(max(0,y.min()-7),y.max()+8)
            z=self.im[m.area][Y,X];r=self.ref[m.area][Y,X];a=a[Y,X]
            rgb=weighted_color(z,r,a) if c is None else fit.rgb(c)
            if rgb is None:continue
            if c is None:
                # Keep the ink in the local family of colours even at low opacity.
                mid=np.average(r.reshape(-1,3),axis=0,weights=a.ravel())
                rgb=np.clip(rgb,mid-68,mid+68).clip(0,255).round()
            pred=z+(rgb-z)*a[:,:,None]
            delta=lum(pred)-lum(z)
            if sign and sign*delta.sum()<.35*np.abs(delta).sum():continue
            ref=lum(r);cur=lum(z)
            r0,r1=quality(ref);z0,z1=quality(cur);p0,p1=quality(cur+delta)
            # Suppress new contrast on unmarked flats and reward restored light cores.
            quiet=1/(1+(r0/6)**2)
            base=(cv.norm(z,r,cv.NORM_L1)-cv.norm(pred,r,cv.NORM_L1))/3
            fine=cv.norm(z0,r0,cv.NORM_L1)-cv.norm(p0,r0,cv.NORM_L1)
            coarse=cv.norm(z1,r1,cv.NORM_L1)-cv.norm(p1,r1,cv.NORM_L1)
            noise=np.sum(quiet*(np.abs(p0)-np.abs(z0)))
            score=base+1.8*fine+.28*coarse-1.9*noise
            if base<20 or score<=best or fine<-.14*base:continue
            best=score
            win=e,z,pred,rgb
        if win is None:return False
        e,z,pred,rgb=win
        e.pop('samples')
        x,y,*_=e['control_points'][len(e['control_points'])//2]
        e.update(id=f'gloss56_{len(self.marks):03d}',intent=tag,group='finish_R56',
                 tags=[local_name(x,y)],color=fit.color(rgb))
        z[:]=pred
        self.marks.append(e)
        self.scores.append([e['id'],tag,round(best),round(x),round(y)])
        return True
    def lines(self,paths,limits):
        counts={1:0,-1:0}
        for rank,scale,sign,path in paths:
            if counts[sign]>=limits[sign]:continue
            q=np.array(path)
            x,y=q[len(q)//2,:2]
            if sign<0 and rank<64:continue
            if sign>0 and rank<42:continue
            diam=[1.45,2.45,3.7] if scale<1 else ([2.6,4.3,6.6] if scale<2 else [5.,8.,12.])
            options=[(q,d,o,None,'taper')for d,o in zip(diam,[.97,.86,.69])]
            if self.take(options,'边缘反光' if sign>0 else '暗部收线',950 if sign>0 else 1900,sign):
                counts[sign]+=1
        print(counts,flush=True)
    def record(self,name):
        (dest/(name+'.json')).write_text(json.dumps(self.marks,ensure_ascii=False))
        (dest/(name+'_log.json')).write_text(json.dumps(self.scores,ensure_ascii=False))
        Image.fromarray(self.im.round().clip(0,255).astype('uint8')).save(dest/(name+'.png'))
def run(custom=False):
    f=Finish()
    path=dest/'tracks.json'
    if not path.exists():path.write_text(json.dumps(propose(f.ref,f.im)))
    paths=json.loads(path.read_text())
    print('proposals',len(paths),flush=True)
    if custom:
        from moon_gloss_marks import accents
        accents(f)
        print('designed',len(f.marks),flush=True)
    f.lines(paths,{1:122,-1:108})
    f.record('study' if custom else 'lines')
def publish():
    marks=json.loads((dest/'study.json').read_text())
    src=ROOT/'runs/Moon_R55'
    es=read_events_jsonl(src/'events.jsonl')
    ops=[dict(op='create_layer',id='create_finish56',layer='finish_R56',name='反光与轮廓收笔',after=es[-1]['id'])]
    last=ops[0]['id']
    for e in marks:
        ops.append(dict(op='insert',after=last,event=e,gap_ms=480))
        last=e['id']
    events,_=compile_plan(es,json.loads((src/'run.json').read_text()),dict(operations=ops),'check')
    audit(events)
    save_plan('R56','R55',ops,'分开校准发束反光、眼神光、金属暗沿、蝶翼渐变和轮廓亮线。')
if __name__=='__main__':
    if 'publish' in sys.argv:publish()
    else:run('custom' in sys.argv)
