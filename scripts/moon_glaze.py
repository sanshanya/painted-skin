"""Local source-over measurements for a hand-authored set of Moon strokes.
Only the preview solver sees the reference. It produces ordinary single-colour brush edits.
"""
import json
from copy import deepcopy
import numpy as np
import cv2 as cv
from PIL import Image
from moon_patch_review import ROOT,load,compile_plan,compare_sheet,replay
from moon_silver_fit import mask,fit
from moon_water import LAYERS
from src.brush_limits import audit,rebuild

OUT=ROOT/'reports/moon_glaze'
AREA=(336,1696,400,1900)
DARK=(356,1777,376,1805)
FOCUS=(343,1763,396,1829)
# Keys are hand selected. Bounds are brush opacity, allowed RGB change, and travel in pixels.
WET={'stream_cast':(.23,.48,22,0),'stream_film':(.10,.33,25,0),
     'stream_bend':(.06,.32,30,1.4),'stream_reflect':(.25,.68,22,1.2),
     'stream_refraction':(.18,.52,33,1.6),'stream_lilac':(.38,.72,22,0),
     'stream_dark':(.55,.90,26,1.3),'stream_lip':(.60,.92,24,.9)}

def local(rect,area=AREA):
    x,y,_,_=area
    return tuple(a-(y if i%2 else x) for i,a in enumerate(rect))

def rgb_solution(under,through,over,alpha,target,weight,prior,limit):
    # Later paint contributes over + through * current. Solve a single RGB, not a field.
    w=(through*alpha)[...,None]
    residual=target-(over+(through*(1-alpha))[...,None]*under)
    # One robust reweighting around the proposed swatch, so that grain has less leverage.
    gain=weight[...,None]/np.maximum(12.,np.abs(residual-w*prior))
    num=(gain*w*(residual-w*prior)).sum((0,1))
    den=(gain*w*w).sum((0,1))+.008
    return np.clip(prior+np.clip(num/den,-limit,limit),0,255).round()

def accents(mode):
    # Continue the metal before covering it in water. Preserve the outline on the upper bevel.
    ops=[]
    bounds=dict(WET)
    def line(key,after,layer,title,c,diam,opacity,points,bound):
        ev=dict(op='stroke',id=key,layer=layer,group='流过银饰暗面的水膜',intent=title,
                tags=['银饰' if layer=='detail21' else '水痕'],preset='taper',flow=1.,sample_step_px=.75,
                opacity=opacity,color='#'+c,diameter_px=diam,control_points=points)
        ops.append(dict(op='insert',after=after,event=ev,gap_ms=430))
        bounds[key]=bound
    line('glaze_shadow','join_10','detail21','连接金属背光的明暗两面','534d62',5.9,.51,
         [[361,1786,.06],[364,1793,.67],[365,1799,.8],[367,1808,.09]],(.25,.69,20,1.3))
    line('glaze_bevel','glaze_shadow','detail21','收住上方银面露出的浅角','565063',4.5,.65,
         [[366,1780,.07],[371,1786,.59],[374,1790,.69],[380,1797,.12]],(.42,.83,23,1.45))
    line('glaze_turn','glaze_bevel','detail21','金属上沿的灰绿反射','96aca2',2.35,.55,
         [[367,1773,.09],[373,1779,.61],[379,1783,.68],[388,1788,.08]],(.32,.78,26,1.35))
    line('glaze_rim','stream_refraction','stream_body','沿水膜右缘透出的青绿窄光','b2ecd0',2.65,.52,
         [[370,1786,.06],[372,1791,.72],[375,1796,.42],[381,1803,.09]],(.28,.73,30,1.45))
    if mode in ('return','sheen'):
        line('glaze_return','glaze_turn','detail21','上沿下方的细暗线','151729',1.45,.75,
             [[356,1770,.1],[367,1781,.58],[375,1788,.76],[385,1794,.09]],(.46,.92,17,1.2))
        line('glaze_cool','stream_reflect','stream_edge','水流左侧的冷光转向暗面','879ba7',2.3,.30,
             [[359,1776,.07],[361,1782,.68],[360,1793,.56],[361,1802,.11]],(.1,.48,22,1.2))
    if mode=='sheen':
        line('glaze_warm','glaze_return','detail21','银面转暗之前的一点暖灰','988294',5.8,.31,
             [[368,1793,.07],[372,1806,.62],[378,1820,.64],[389,1834,.09]],(.14,.42,15,1.45))
        line('glaze_facet','glaze_warm','detail21','浅色斜面在暗银旁的窄反射','88b6a0',2.3,.48,
             [[372,1792,.12],[378,1801,.6],[386,1811,.67],[397,1822,.08]],(.26,.62,22,1.2))
        line('glaze_fall','glaze_cool','stream_edge','暗面右侧的窄冷反射','64948c',2.65,.43,
             [[369,1787,.12],[368,1797,.57],[368,1808,.59],[368,1817,.68],[365,1826,.11]],(.23,.55,25,1.4))
        line('glaze_ink','glaze_fall','stream_edge','背光水缘的暗紫细线','692572',1.9,.57,
             [[365,1805,.07],[365,1813,.79],[362,1821,.7],[362,1827,.09]],(.36,.76,23,1.2))
        bounds.update(stream_green=(.8,1.,29,1.2),stream_violet=(.51,.75,24,.9))
    return ops,bounds

def evaluate(base,strokes,bounds,target,shape):
    original={s['id']:deepcopy(s) for s in strokes}
    alphas=[mask(s,AREA) for s in strokes]
    weight=np.ones(base.shape[:2],np.float32)
    x,y,r,b=local(DARK)
    weight[y:b,x:r]=4.
    def band(z):
        g=cv.cvtColor(z,cv.COLOR_RGB2GRAY)
        return cv.GaussianBlur(g,(3,3),.6)-cv.GaussianBlur(g,(17,17),3.)
    hi=band(target)
    def error(z):
        return float(np.sum(weight*(np.abs(z-target).mean(2)+1.1*np.abs(band(z)-hi))))
    for step in ([0,1.,.6,.35,.2,0] if shape else [0,0,0]):
        z=base
        below=[]
        for s,a in zip(strokes,alphas):
            below.append(z)
            z=z+(fit.rgb(s['color'])-z)*a[...,None]
        t=np.ones_like(weight)
        o=np.zeros_like(base)
        for i in reversed(range(len(strokes))):
            s=strokes[i]
            uid=s['id']
            if uid in bounds:
                low,high,limit,move=bounds[uid]
                initial=original[uid]
                prior=fit.rgb(initial['color'])
                under=below[i]
                def render(a,c):
                    return o+t[...,None]*(under+(c-under)*a[...,None])
                best=error(render(alphas[i],fit.rgb(s['color'])))
                def consider(trial,solve):
                    nonlocal best
                    a=mask(trial,AREA)
                    color=(rgb_solution(under,t,o,a,target,weight,prior,limit)
                           if solve else fit.rgb(trial['color']))
                    value=error(render(a,color))
                    if value<best-.05:
                        best=value
                        s.update(trial,color=fit.color(color))
                        alphas[i]=a
                if step==0:
                    for op in sorted(set([s['opacity'],*np.linspace(low,high,10).round(3).tolist()])):
                        consider(dict(s,opacity=op),True)
                elif move:
                    for j,origin in enumerate(initial['control_points']):
                        for dim in range(3):
                            for sign in (-1,1):
                                points=deepcopy(s['control_points'])
                                p=points[j]
                                p[dim]=round(p[dim]+sign*step*(.12 if dim==2 else 1),3)
                                if not .04<=p[2]<=1 or abs(p[dim]-origin[dim])>(.25 if dim==2 else move):continue
                                q=dict(s,control_points=points)
                                try:q['samples']=rebuild(q)
                                except ValueError:continue
                                consider(q,False)
                    for mult in [.9,1.1]:
                        d=round(s['diameter_px']*mult,3)
                        if max(1,.73*initial['diameter_px'])<=d<=1.28*initial['diameter_px']:
                            consider(dict(s,diameter_px=d),False)
            a=alphas[i]
            o+=(t*a)[...,None]*fit.rgb(s['color'])
            t*=1-a
    return o+t[...,None]*base

def candidate(mode,meta,events,base,target):
    ops,bounds=([],WET) if mode=='water' else accents(mode)
    doc=dict(base=meta['version'],operations=ops,notes='先调银饰暗面与斜边，再计算水膜覆盖色和透明度，保留上下断光。')
    trial,_=compile_plan(events,meta,doc,'preview')
    strokes=[e for e in trial if e['op']=='stroke' and (e['layer'] in LAYERS or e['id'].startswith('glaze_'))]
    # All additions on detail21 are above the last visible dry stroke in this crop.
    est=evaluate(base,strokes,bounds,target,mode!='water')
    old={e['id']:e for e in events}
    insert={o['event']['id']:o['event'] for o in ops}
    for e in strokes:
        key=e['id']
        if key not in bounds:continue
        params=('color','opacity','diameter_px','control_points')
        if key in insert:
            insert[key].update({k:e[k] for k in params})
        else:
            patch={k:e[k] for k in params if e[k]!=old[key][k]}
            if patch:ops.append(dict(op='patch',id=key,values=patch))
    final,_=compile_plan(events,meta,doc,'preview')
    audit(final)
    end=next(i for i,e in enumerate(final) if e['id']=='layer_stream_body')
    dry,img=replay(final,AREA,[end,len(final)],absolute=True)
    folder=OUT/mode
    folder.mkdir(exist_ok=True,parents=True)
    (folder/'plan.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1))
    img.save(folder/'preview.png')
    dry.save(folder/'dry.png')
    diff=np.abs(np.float32(img)-target).mean(2)
    print(mode,'estimated drift',np.abs(np.float32(img)-est).mean(),'MAE',*[round(float(np.asarray(Image.fromarray(diff).crop(local(box))).mean()),3) for box in (DARK,FOCUS,AREA)],flush=True)
    return img

def study():
    OUT.mkdir(exist_ok=True,parents=True)
    meta,events=load('R63')
    end=next(i for i,e in enumerate(events) if e['id']=='layer_stream_body')
    base,actual=replay(events,AREA,[end,len(events)],absolute=True)
    old=Image.open(ROOT/'runs/Moon_R63/final.png').convert('RGB').crop(AREA)
    if not np.array_equal(old,actual):raise ValueError('Check preview coordinates')
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(AREA)
    views=[('原画',ref),('R63',old)]
    for mode,title in [('water','仅调水色'),('base','底色与水膜'),('return','增加回折线'),('sheen','局部反射')]:
        im=candidate(mode,meta,events,np.float32(base),np.float32(ref))
        views.append((title,im))
        compare_sheet([(name,img.crop(local(FOCUS))) for name,img in views],6,OUT/'trials.png')

if __name__=='__main__':
    study()
