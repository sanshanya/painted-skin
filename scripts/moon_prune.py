"""Compare deletion with upstream edits on R21. Final measurements require a cold replay."""
import json,sys,time
from collections import defaultdict
import cv2 as cv
import numpy as np
from moon_timeline import ROOT,OUT,load,compile_plan,write
from moon_direct import fit,read_image
from src.presets import PresetStore
from src.engine import Canvas
from PIL import Image

class Coverage(PresetStore):
    # Alpha of a single eraser dab is the coverage it removes. Render the
    # same tip in normal mode ONLY in the estimator to measure that alpha.
    def build_brush(self,name,event,alpha_lock=False):
        doc=super().build_brush(name,event,alpha_lock)
        if name=='eraser':doc['settings']['eraser']['base_value']=0.
        return doc

store=Coverage()
class Footprint(fit.Mark):
    def render(self,factor):
        with Canvas(self.w,self.h,(self.x,self.y),adapter=fit.adapter) as c:
            c.store=store
            c.create_layer(self.e['layer'])
            c.draw_stroke(self.e)
            return c.export_layer(self.e['layer'])[:,:,3].astype(np.float32)/255

def prepare(events):
    layers={}
    for e in events:
        if e['op']=='layer.create':layers[e['layer']]=e['visible']
        if e['op']=='layer.update':layers[e['layer']]=e.get('visible',True)
    stack=[]
    base=np.zeros((*fit.shape,3),np.float32)
    for layer,visible in layers.items():
        if not visible:continue
        under=base.copy()
        group=[]
        for e in events:
            if e['op']!='stroke' or e['layer']!=layer:continue
            m=Footprint(e)
            x,y,w,h=cv.boundingRect((m.a>0).astype(np.uint8))
            if w and h and m.width<370:
                gap=min(20,int(4+.14*m.width))
                x,y,w,h=max(0,x-gap),max(0,y-gap),min(m.w,x+w+gap)-max(0,x-gap),min(m.h,y+h+gap)-max(0,y-gap)
            m.area=np.s_[m.y+y:m.y+y+h,m.x+x:m.x+x+w]
            m.a=m.a[y:y+h,x:x+w].copy()
            z=base[m.area]
            m.before=np.rint(z).astype(np.uint8)
            if m.fixed:m.c=under[m.area].copy()
            z+=(m.c-z)*m.a[:,:,None]
            group.append(m)
        stack.append((layer,group))
    return stack,base

def edge_score(img,target,near):
    gray=cv.cvtColor(np.clip(np.rint(img),0,255).astype(np.uint8),cv.COLOR_RGB2GRAY)
    b=cv.Canny(cv.GaussianBlur(gray,(5,5),1.1),45,100,L2gradient=True)
    match=(cv.distanceTransform(255-b,cv.DIST_L2,cv.DIST_MASK_PRECISE)<=3)
    return float((match & target).sum())+.18*float((near & (b>0)).sum())-.72*float((~near & (b>0)).sum())

def prune(stack,base,ref,tol,guard=False):
    if guard:
        gray=np.asarray(Image.open(ROOT/'reference/source.jpg').convert('L'))
        ed=cv.Canny(cv.GaussianBlur(gray,(5,5),1.1),45,100,L2gradient=True)
        near=cv.distanceTransform(255-ed,cv.DIST_L2,cv.DIST_MASK_PRECISE)<=3
        target=ed>0
    diff=base-ref
    above=np.ones(fit.shape,np.float32)
    removed={}
    for layer,group in reversed(stack):
        # Erasing an upper layer exposes lower layers. Propagate that part
        # separately from within-layer transmittance.
        remain=above.copy()
        exposed=np.zeros_like(remain)
        for m in reversed(group):
            w=remain[m.area]
            z=diff[m.area]
            if layer!='night' and not m.fixed:
                delta=(m.before-m.c)*(m.a*w)[:,:,None]
                risk=cv.norm(delta,cv.NORM_L1)/3
                score=(cv.norm(z+delta,cv.NORM_L1)-cv.norm(z,cv.NORM_L1))/3
                # Protect the gaze and short accents near the face.
                limit=tol*(.34 if m.y<890 and 360<m.x<1000 else 1.)
                if score<=limit and risk<max(3500,limit*8):
                    if guard and risk>60 and min(z.shape[:2])>0:
                        roi=ref[m.area]+z
                        a=edge_score(roi,target[m.area],near[m.area])
                        b=edge_score(roi+delta,target[m.area],near[m.area])
                        if a-b>1.5: # protect unique edges and small features
                            w*=1-m.a
                            continue
                    z+=delta
                    removed[m.e['id']]=[round(score,2),round(risk,2)]
                    continue
            if m.fixed:exposed[m.area]+=w*m.a
            w*=1-m.a
        above=remain+exposed
    return removed,float(np.abs(diff).mean()/255)

def solve(plan,variants):
    source,meta=load()
    events,_=compile_plan(source,meta,plan,'candidate')
    stack,base=prepare(events)
    ref=read_image(ROOT/'reference/source.jpg')
    print('proxy',np.abs(base-ref).mean()/255,flush=True)
    for name,tol,*opts in variants:
        drops,loss=prune(stack,base,ref,tol,*opts)
        print(name,tol,len(drops),loss,flush=True)
        new=dict(base='Moon_R21',operations=plan['operations']+[dict(op='delete',ids=sorted(drops))])
        (OUT/(name+'.json')).write_text(json.dumps(new,ensure_ascii=False,indent=1)+'\n')
        (OUT/(name+'_drop.json')).write_text(json.dumps(drops,indent=1)+'\n')
    del stack
    for name,tol,*opts in variants:
        write(name,json.loads((OUT/(name+'.json')).read_text()),('06',))
if __name__=='__main__':
    solve({'operations':[]},[('Moon_R23',900),('Moon_R23_light',2350)])
