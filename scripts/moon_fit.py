"""Bounded brush trials. Only the scoring side sees the reference.
No pixel colours are sampled for paint. Keep control count, layer, order and brush.
The score is a proxy over a reduced-size composite of brush alpha footprints.
All final measurements use the full-size unmodified engine.
"""
from pathlib import Path
import sys,json,time
import cv2
import numpy as np
from PIL import Image
from paint_moon import ROOT,paint,Canvas
from src.adapter import PaintAdapter
from src.presets import PresetStore

cv2.setNumThreads(1)
S=3
W,H=1727,2428
shape=((H+S-1)//S,(W+S-1)//S)
adapter=PaintAdapter()
store=PresetStore(ROOT/'presets')
dst=ROOT/'reports/moon_explore'
def rgb(c):
    return np.array(list(bytes.fromhex(c[1:])),np.float32)
def color(c):
    return '#'+bytes(np.clip(c,0,255).astype('uint8')).hex()

class Mark:
    def __init__(self,e):
        self.e=e
        self.c=rgb(e['color'])
        self.width=e['diameter_px']
        self.dx=self.dy=0
        self.ratio=1.
        self.opacity=e['opacity']
        self.fixed=e['preset']=='eraser'
        self.limit=0 if self.fixed or e['layer']=='night' else min(11,int(1.4+self.width*.111))
        points=np.array(e['samples'])[:,:2]/S
        a,b=points.min(0); x,y=points.max(0)
        margin=int(6+1.12*self.width/S+self.limit)
        self.x=max(0,int(a)-margin)
        self.y=max(0,int(b)-margin)
        self.w=min(shape[1],int(x)+margin)-self.x
        self.h=min(shape[0],int(y)+margin)-self.y
        self.area=np.s_[self.y:self.y+self.h,self.x:self.x+self.w]
        self.a=self.render(1)
    def render(self,factor):
        # Evaluate the existing gesture on a small empty surface; no target data.
        c=Canvas(self.w,self.h,(self.x,self.y),adapter=adapter)
        c.store=store
        try:
            c.create_layer(self.e['layer'])
            s=[[x/S,y/S,p,t] for x,y,p,t in self.e['samples']]
            c.draw_stroke(dict(self.e,samples=s,diameter_px=self.width*factor/S,
                               preset='taper' if self.fixed else self.e['preset']))
            return c.export_layer(self.e['layer'])[:,:,3].astype(np.float32)/255.
        finally:c.close()
    def shift(self,a,x,y):
        return cv2.warpAffine(a,np.float32([[1,0,x],[0,1,y]]),(self.w,self.h),flags=cv2.INTER_NEAREST)
    def changes(self):
        return [self.dx*S,self.dy*S,round(self.ratio,5),color(self.c)]

def cascade(marks,underpainting=None):
    base=np.zeros((*shape,3),np.float32) if underpainting is None else underpainting.copy()
    layer=None
    for m in marks:
        if layer!=m.e['layer']:
            layer=m.e['layer']
            under=base.copy()
        z=base[m.area]
        m.before=z.copy()
        target=under[m.area] if m.fixed else m.c
        z+=(target-z)*m.a[:,:,None]
    return base

def iterate(marks,ref,step):
    # Walk from foreground to background. Foreground transmittance weights
    # a change to a lower layer. Retain the existing eraser gestures.
    curr=cascade(marks)
    remain=np.ones(shape,np.float32)
    diff=curr-ref
    print('proxy before',np.abs(diff).mean()/255,flush=True)
    for m in reversed(marks):
        a=m.a; startx,starty=m.dx,m.dy
        trans=remain[m.area]
        if m.fixed or not np.any(trans>.012):
            trans*=1-a
            continue
        z=diff[m.area]
        init=(m.c-m.before)*(a*trans)[:,:,None]
        left=z-init
        old=m.c.copy()
        best=float('inf')
        mass=float(cv2.sumElems(a*trans)[0])
        def trial(alpha,clr,x,y,factor):
            nonlocal best
            if abs(x)>m.limit or abs(y)>m.limit: return
            pred=left+(clr-m.before)*(alpha*trans)[:,:,None]
            loss=cv2.norm(pred,cv2.NORM_L1)+cv2.norm(pred,cv2.NORM_L2SQR)*.0025
            loss+=mass*(.07*(abs(x)+abs(y))+2*abs(1-factor))
            if loss<best:
                best=loss
                m.a,m.c,m.dx,m.dy,m.ratio=alpha,clr,x,y,factor
        trial(a,old,m.dx,m.dy,m.ratio)
        if mass>2:
            if m.limit:
                for dist in ([min(m.limit,5),2,1] if step==0 else [2,1]):
                    x,y=m.dx,m.dy
                    for sign in (1,-1):
                        trial(m.shift(a,x+sign*dist-startx, y-starty),old,x+sign*dist,y,m.ratio)
                    x=m.dx
                    for sign in (1,-1):
                        trial(m.shift(a,x-startx,y+sign*dist-starty),old,x,y+sign*dist,m.ratio)
                if m.width>=6 and m.e['preset']=='taper':
                    r=m.ratio
                    for sign in (-1,1):
                        f=r+sign*[.16,.09,.055][step]
                        if .74<=f<=1.26:
                            trial(m.shift(m.render(f),m.dx,m.dy),old,m.dx,m.dy,f)
            # Finite whole-stroke lightness and colour-temperature alternatives.
            delta=[14,8,4][step]
            c0=rgb(m.e['color'])
            for v in ((1,1,1),(1,0,-1),(0,1,0)):
                anchor=m.c.copy()
                for s in (1,-1):
                    col=np.clip(anchor+s*delta*np.array(v,np.float32),0,255)
                    if abs(col-c0).max()<=27: trial(m.a,col,m.dx,m.dy,m.ratio)
            z[:]=left+(m.c-m.before)*(m.a*trans)[:,:,None]
        trans*=1-m.a
        del m.before
    print('proxy after',np.abs(diff).mean()/255,flush=True)

def main():
    dst.mkdir(parents=True,exist_ok=True)
    start=time.time()
    p,_=paint(ROOT/'scripts/moon_study.paint',True)
    layers=[e['layer'] for e in p.events if e['op']=='layer.create' and e['layer'] not in ('sketch','tones')]
    marks=[Mark(e) for l in layers for e in p.events if e['op']=='stroke' and e['layer']==l]
    ref=cv2.resize(np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB')),(shape[1],shape[0]),interpolation=cv2.INTER_AREA).astype(np.float32)
    for i in range(3):
        iterate(marks,ref,i)
        edits={m.e['id']:m.changes() for m in marks if m.changes()!=[0,0,1.,m.e['color']]}
        (dst/f'trial{i+1}.json').write_text(json.dumps(edits,indent=1)+'\n')
        print(i+1,len(edits),time.time()-start,flush=True)
if __name__=='__main__':main()
