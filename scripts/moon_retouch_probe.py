"""Probe: greedy residual-driven taper dabs on top of an existing Moon render."""
import sys,json,time,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np, cv2
from PIL import Image
from moon_direct import fit,ROOT
from paint_moon_next import build
from src.sampling import freeze_samples

BASE='Moon_R12_align'
OUTDIR=ROOT/'reports/moon_diag'

def load_marks(events):
    vis={}
    for e in events:
        if e['op'] in ('layer.create','layer.update'): vis[e['layer']]=e.get('visible',True)
    order=[e['layer'] for e in events if e['op']=='layer.create']
    return [fit.Mark(e) for l in order if vis.get(l,True) for e in events if e['op']=='stroke' and e['layer']==l]

def run(n=100,wchoices=(12,18,26,36),seed=0,base=BASE,out='Moon_R12_retouch_probe',sig_pick=7.0):
    rng=np.random.default_rng(seed)
    es=list(map(json.loads,open(ROOT/'runs'/base/'events.jsonl')))
    ref=np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB')).astype(np.float32)
    cur=np.asarray(Image.open(ROOT/'runs'/base/'final.png').convert('RGB')).astype(np.float32)
    H,W=cur.shape[:2]
    gray=cv2.cvtColor(ref.astype(np.uint8),cv2.COLOR_RGB2GRAY).astype(np.float32)
    gx=cv2.Sobel(gray,cv2.CV_32F,1,0,ksize=3); gy=cv2.Sobel(gray,cv2.CV_32F,0,1,ksize=3)
    # structure tensor orientation (along edge)
    Jxx=cv2.GaussianBlur(gx*gx,(0,0),4); Jyy=cv2.GaussianBlur(gy*gy,(0,0),4); Jxy=cv2.GaussianBlur(gx*gy,(0,0),4)
    theta=0.5*np.arctan2(2*Jxy,Jxx-Jyy)  # gradient dir
    # along-edge unit vector
    ex,ey=-np.sin(theta),np.cos(theta)
    new_events=[]; t0=time.time(); E=np.abs(cur-ref).sum(2)
    for it in range(n):
        Es=cv2.GaussianBlur(E,(0,0),sig_pick)
        y,x=np.unravel_index(Es.argmax(),Es.shape)
        w=wchoices[int(rng.integers(len(wchoices)))]
        L=max(2.2*w, 18.0)
        # orientation along edge; random flip
        ang=math.atan2(ey[y,x],ex[y,x]); 
        # if gradient weak, use residual gradient orientation
        if math.hypot(gx[y,x],gy[y,x])<8:
            # along residual contour
            ee=cv2.GaussianBlur(np.abs(cur-ref).mean(2),(0,0),3); gxx,gyy=cv2.Sobel(ee,cv2.CV_32F,1,0,ksize=3),cv2.Sobel(ee,cv2.CV_32F,0,1,ksize=3); ang=math.atan2(gxx[y,x],-gyy[y,x])
        if rng.random()<.5: ang+=math.pi
        dx,dy=math.cos(ang)*L/2,math.sin(ang)*L/2
        # clip endpoints
        pts=[[x-dx,y-dy,0.35,0],[x,y,0.95,90],[x+dx,y+dy,0.35,180]]
        ev=dict(id=f'rt{it+1:04d}',seq=0,parent_version=base,stage='12残差修订',group='retouch',op='stroke',layer='retouch',preset='taper',color='#808080',diameter_px=float(w),opacity=1.0,flow=1.0,t0_ms=float(it*1000),intent='残差驱动的细节修订',sample_step_px=float(min(9,max(3,w*.2))),fit_rule='probe',tags=['residual-retouch'])
        ev.update(freeze_samples(pts,'taper',ev['sample_step_px']))
        m=fit.Mark(ev); a=m.a; ys=slice(m.y,m.y+m.h); xs=slice(m.x,m.x+m.w)
        tgt=ref[ys,xs]; cc=cur[ys,xs]
        # choose opacity & color by weighted mean target; try opacity grid
        best=None
        for op in (0.35,0.5,0.65,0.8,0.95,1.0):
            aa=a*op
            # optimal uniform color for L1: weighted median approx = weighted mean; refine mean
            c=(tgt*aa[...,None]).sum((0,1))/max(aa.sum(),1e-6)
            new=cc+aa[...,None]*(c-cc)
            loss=np.abs(new-ref[ys,xs]).sum()
            if best is None or loss<best[0]: best=(loss,op,c,new)
        loss,op,c,new=best
        oldloss=np.abs(cc-tgt).sum()
        if loss>=oldloss-1: # no improvement
            E[ys,xs]=np.abs(cur[ys,xs]-ref[ys,xs]).sum(2); continue
        cur[ys,xs]=new; E[ys,xs]=np.abs(cur[ys,xs]-ref[ys,xs]).sum(2)
        ev['opacity']=float(op); ev['color']=fit.color(c); ev['diameter_px']=float(w); ev['seq']=it+1
        # freeze samples again with opacity irrelevant; append
        new_events.append(ev)
        if (it+1)%25==0: print(it+1,'MAE',round(float(np.abs(cur-ref).mean()/255),5),'accepted',len(new_events),'t',round(time.time()-t0,1),flush=True)
    print('final approx MAE',np.abs(cur-ref).mean()/255,'accepted',len(new_events),'time',time.time()-t0)
    # export exact: append layer.create retouch + events; renumber seq/id? Keep unique IDs
    # append layer.create after all events; strokes order -> layer order
    es2=[e for e in es]
    lay=dict(id='L9001',seq=0,parent_version=base,stage='12残差修订',group='layer',op='layer.create',layer='retouch',name='retouch',opacity=1.0,blend_mode='normal',visible=True,clip_to_below=False,alpha_lock=False,role='paint',mask_layer=None,t0_ms=0.0)
    for i,e in enumerate(new_events): e['seq']=len(es2)+i+1
    es2=es2+[lay]+new_events
    p,stops=build(9); p.events=es2; p.version=out; p.parent_version=base
    dest=ROOT/'runs'/out
    p.render(dest,extra_meta={'stage':'R12 残差驱动细节修订','end_event_counts':stops})
    res=np.asarray(Image.open(dest/'final.png').convert('RGB')).astype(np.float32)
    print('EXACT MAE',np.abs(res-ref).mean()/255,'nstrokes',sum(1 for e in es2 if e['op']=='stroke'))
    json.dump({'n_new':len(new_events),'exact_mae':float(np.abs(res-ref).mean()/255),'base_mae':float(np.abs(cur-ref).mean()/255)},open(OUTDIR/f'{out}.json','w'),indent=1)

if __name__=='__main__':
    n=int(sys.argv[1]) if len(sys.argv)>1 else 80
    out=sys.argv[2] if len(sys.argv)>2 else 'Moon_R12_retouch_probe'
    run(n=n,out=out)
