"""Palette feasibility check. Only uses R9 gestures. No reference input."""
import json
import numpy as np
from PIL import Image
from paint_moon_next import ROOT,build,Canvas
from src.sampling import path_length,count_switches

def main():
    p,stops=build(9)
    p.version='Moon_R9_64'
    p.parent_version='Moon_R9'
    for e in p.events:e['parent_version']=p.parent_version
    strokes=[e for e in p.events if e['op']=='stroke' and e['preset']!='eraser']
    rgb=np.array([list(bytes.fromhex(e['color'][1:])) for e in strokes],float)
    areas=np.array([path_length(e['samples'])*e['diameter_px']*e['opacity'] for e in strokes])
    w=np.clip((areas/3000.)**.55,.32,20.)
    def d2(palette):
        return ((rgb[:,None,:]-palette[None,:,:])**2).mean(axis=2)
    palette=np.array([rgb[w.argmax()]])
    while len(palette)<64:
        k=(d2(palette).min(axis=1)*w).argmax()
        palette=np.vstack((palette,rgb[k]))
    for _ in range(24):
        pick=d2(palette).argmin(axis=1)
        for i in range(64):
            mask=pick==i
            if mask.any():palette[i]=np.average(rgb[mask],axis=0,weights=w[mask])
    palette=np.rint(palette)
    # Penalize switching colours within a run, while protecting broad masses.
    loss=d2(palette)*w[:,None]
    back=[]
    for i in range(1,len(strokes)):
        a,b=strokes[i-1:i+1]
        cost=160 if a['layer']==b['layer'] and b['seq']==a['seq']+1 and a['preset']==b['preset'] else 0
        prev=loss[i-1]
        best=prev.argmin()
        back.append(np.where(prev<=prev[best]+cost,np.arange(64),best))
        loss[i]+=prev[back[-1]]+cost*(back[-1]!=np.arange(64))
    ix=loss[-1].argmin()
    colors=['#'+bytes(c.astype('uint8')).hex() for c in palette]
    for i in reversed(range(len(strokes))):
        strokes[i]['color']=colors[ix]
        strokes[i]['tags'].append('palette64')
        if i:ix=back[i-1][ix]
    out=ROOT/'runs'/p.version
    p.dump(out,extra_meta={'stage':'限色对照','end_event_counts':stops,'palette':colors})
    c=Canvas(p.width,p.height,origin=p.origin)
    try:
        for e in p.events:c.apply_event(e)
        im=Image.fromarray(c.composite())
        im.save(out/'final.png')
        im.thumbnail((820,1153),Image.Resampling.LANCZOS)
        im.save(out/'preview.png')
    finally:c.close()
    print(len(set(e['color'] for e in strokes)),count_switches(p.events))
if __name__=='__main__':main()
