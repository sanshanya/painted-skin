"""Solve brush colours and sparse landmark motion on Moon_R9. No reference needed for replay."""
import json,time
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
import moon_fit as fit
from paint_moon_next import ROOT,build
from src.sampling import freeze_samples

fit.S=1
fit.shape=(fit.H,fit.W)
OUT=ROOT/'reports/moon_direct'
START=time.perf_counter()
def log(*s):
    print(round(time.perf_counter()-START,2),*s,flush=True)

def setup():
    OUT.mkdir(exist_ok=True,parents=True)
    p,stops=build(9)
    visible={}
    for e in p.events:
        if e['op']=='layer.create' or e['op']=='layer.update':
            visible[e['layer']]=e.get('visible',True)
    marks=[fit.Mark(e) for l in visible if visible[l] for e in p.events
           if e['op']=='stroke' and e['layer']==l]
    return p,stops,marks

def color_solve(marks,diff):
    # Visible weight at each pixel equals footprint times uncovered fraction.
    # Minimize absolute residual per channel via a weighted median. Bin in
    # integer RGB, accounting for the existing colour of this stroke.
    trans=np.ones(fit.shape,np.float32)
    updates=0
    for m in reversed(marks):
        view=trans[m.area]
        weight=view*m.a
        view*=1-m.a
        if m.fixed:continue
        y,x=np.nonzero(weight>.024)
        if len(x)<6:continue
        w=weight[y,x]
        mass=w.sum()
        if mass<4:continue
        errors=diff[m.area]
        z=errors[y,x]
        est=np.clip(np.rint(m.c-z/w[:,None]),0,255).astype(np.int32)
        new=m.c.copy()
        for j in range(3):
            votes=np.bincount(est[:,j],weights=w,minlength=256)
            votes[int(m.c[j])]+=max(2.,.025*mass)
            new[j]=np.searchsorted(votes.cumsum(),votes.sum()*.5)
        # Limit unstable estimates from nearly occluded marks.
        new=m.c+np.clip(new-m.c,-55,55)
        if np.any(new!=m.c):
            delta=weight[:,:,None]*(new-m.c)
            if cv2.norm(errors+delta,cv2.NORM_L1)<cv2.norm(errors,cv2.NORM_L1):
                errors+=delta
                m.c=new
                updates+=1
    log('palette updates',updates,'estimated MAE',np.abs(diff).mean()/255)

def export(p,stops,marks,name,parent):
    p.version=name
    p.parent_version=parent
    by_id={m.e['id']:m for m in marks}
    for i,e in enumerate(p.events):
        if e['id'] in by_id:
            m=by_id[e['id']]
            m.e['color']=fit.color(m.c)
            p.events[i]=m.e
        p.events[i]['parent_version']=parent
    dest=ROOT/'runs'/name
    p.render(dest,extra_meta={'stage':'程序辅助调色与定位','preset_group':'computed_brush_strokes',
                               'end_event_counts':stops})
    im=Image.open(dest/'final.png').convert('RGB')
    result=np.asarray(im).astype(np.float32)
    im.thumbnail((820,1153),Image.Resampling.LANCZOS)
    im.save(dest/'preview.png')
    log(name,'rendered')
    return result

def read_image(path):
    return np.asarray(Image.open(path).convert('RGB'),dtype=np.float32)

def main():
    p,stops,marks=setup()
    log('footprints',len(marks))
    ref=read_image(ROOT/'reference/source.jpg')
    before=read_image(ROOT/'runs/Moon_R9/final.png')
    diff=before-ref
    for _ in range(2):color_solve(marks,diff)
    painted=export(p,stops,marks,'Moon_R10_color','Moon_R9')
    log('actual MAE',np.abs(painted-ref).mean()/255)
    (OUT/'color.json').write_text(json.dumps({m.e['id']:m.e['color'] for m in marks})+'\n')
    (OUT/'timings.json').write_text(json.dumps({'color_with_setup_and_render':time.perf_counter()-START})+'\n')
if __name__=='__main__':main()
