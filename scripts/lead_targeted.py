"""ROI-targeted residual-ridge strokes on top of an event stream (Lead branch)."""
import sys, json, copy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, cv2
from moon_detail import components, curve, freeze_samples
from paint_moon_next import build
from moon_clarity import read_image, ROOT

ROIS = {
 'M1_neck': (1040,1090,1260,1245),
 'M2_eyes': (455,515,975,625),
 'M3_hand': (1140,1780,1400,2000),
 'M4_arm': (330,1780,470,1900),
 'M5_shoulder': (690,990,870,1170),
 'G_skirt': (860,2050,1140,2190),
 'D_ornament': (1050,1805,1330,1945),
}

def make_study(base_name, name):
    from moon_borders import contrast
    p = type('P', (), {})()
    p.name=name; p.parent=base_name
    p.ref=read_image(ROOT/'reference/source.jpg')
    p.goal=cv2.GaussianBlur(p.ref,(3,3),.58)
    p.im=read_image(ROOT/'runs'/('Moon_'+base_name)/'final.png')
    p.ops=[]; p.layer='detail21'
    p.last=list(map(json.loads,(ROOT/'runs'/('Moon_'+base_name)/'events.jsonl').read_text().splitlines()))[-1]['id']
    lum=cv2.GaussianBlur(cv2.cvtColor(p.ref,cv2.COLOR_RGB2GRAY),(5,5),1.)
    p.flat=1/(1+(np.abs(contrast(p.ref))/5)**2)
    p.flat=cv2.erode(p.flat,np.ones((5,5),np.uint8))
    from moon_borders import Study
    p.score=Study.score.__get__(p); p.take=Study.take.__get__(p)
    return p

def run(base_name, out_name, cfg):
    base=list(map(json.loads,(ROOT/'runs'/('Moon_'+base_name)/'events.jsonl').read_text().splitlines()))
    p=make_study(base_name,out_name)
    res0=cv2.cvtColor(p.ref-p.im,cv2.COLOR_RGB2GRAY)
    for roi,cap in cfg.items():
        x0,y0,x1,y1=ROIS[roi]
        # collect candidate components across scales, keep unique-ish by center
        cands=[]
        for sigma,thr,ma,ml in [(.6,18,10,7),(.85,12,16,9),(1.2,8,30,13),(1.8,5,80,20),(2.6,3,180,26)]:
            for g in components(res0,sigma,thr,ma,ml):
                cx,cy=g[2][0]
                if x0<=cx<=x1 and y0<=cy<=y1 and g[0]>=120:
                    cands.append((g[0],sigma,g))
        cands.sort(key=lambda a:-a[0])
        taken=0; used=[]
        for merit,sigma,g in cands:
            if taken>=cap: break
            cx,cy=g[2][0]
            if any((cx-ux)**2+(cy-uy)**2 < 6**2 for ux,uy in used): continue
            before=len(p.ops)
            p.take(curve(g,p.layer,sigma>=2), f'残差{roi} σ{sigma}', cost=4)
            if len(p.ops)>before:
                taken+=1; used.append((cx,cy))
        print(roi,'taken',taken,'total',len(p.ops),flush=True)
    es=[]
    for op in p.ops:
        e=dict(op['event']); e.update(freeze_samples(e['control_points'],e['preset'],e.get('sample_step_px',1.0))); es.append(e)
    pr,st=build(9); pr.events=base+es; pr.version='Moon_'+out_name; pr.parent_version='Moon_'+base_name
    dest=ROOT/'runs'/('Moon_'+out_name); pr.render(dest,extra_meta={'stage':'ROI targeted residual strokes'})
    im=read_image(dest/'final.png'); print(out_name,'strokes+',len(es),'MAE',float(np.abs(im-p.ref).mean()/255),flush=True)
    for roi,(x0,y0,x1,y1) in ROIS.items():
        print(' ',roi,round(float(np.abs(im[y0:y1,x0:x1]-p.ref[y0:y1,x0:x1]).mean()/255),5),flush=True)

if __name__=='__main__':
    base,out=sys.argv[1],sys.argv[2]
    cfg=json.loads(sys.argv[3]) if len(sys.argv)>3 else {'M1_neck':12,'M2_eyes':18,'M3_hand':15,'M4_arm':10,'M5_shoulder':12,'G_skirt':10,'D_ornament':12}
    run(base,out,cfg)
