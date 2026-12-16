"""Probe: broad airbrush tone correction restricted to a hotspot box."""
import sys,json,time,math,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np, cv2
from PIL import Image
from moon_direct import fit,ROOT
from paint_moon_next import build
from src.sampling import freeze_samples

def run(box,n=60,base='Moon_R12_color2',out='Moon_R12_tone_probe',wmin=110,wmax=220,seed=0):
    x0,y0,x1,y1=box; t0=time.time(); rng=np.random.default_rng(seed)
    es=list(map(json.loads,open(ROOT/'runs'/base/'events.jsonl')))
    ref=np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB')).astype(np.float32)
    cur=np.asarray(Image.open(ROOT/'runs'/base/'final.png').convert('RGB')).astype(np.float32)
    H,W=cur.shape[:2]; E=np.abs(cur-ref).sum(2); mask=np.zeros((H,W),np.float32); mask[y0:y1,x0:x1]=1
    new=[]
    for it in range(n):
        Es=cv2.GaussianBlur(E*mask,(0,0),14)
        y,x=np.unravel_index(Es.argmax(),Es.shape)
        if Es[y,x]<50: break
        w=float(rng.uniform(wmin,wmax)); L=float(rng.uniform(1.2,2.2)*w)
        ang=float(rng.uniform(0,math.pi)); dx,dy=math.cos(ang)*L/2,math.sin(ang)*L/2
        # 3 control points; keep inside-ish
        pts=[[x-dx,y-dy,0.65,0],[x,y,0.9,100],[x+dx,y+dy,0.65,200]]
        ev=dict(id=f'tn{it+1:04d}',seq=0,parent_version=base,stage='12局部调子修订',group='retouch',op='stroke',layer='retouch',preset='airbrush',color='#808080',diameter_px=w,opacity=1.0,flow=1.0,t0_ms=float(it*1000),intent='大面积局部调子校正',sample_step_px=float(min(10,max(4,w*.055))),fit_rule='probe',tags=['tone-retouch'])
        ev.update(freeze_samples(pts,'airbrush',ev['sample_step_px']))
        m=fit.Mark(ev); a=m.a
        if a.size==0 or a.max()<.02: continue
        ys=slice(m.y,m.y+m.h); xs=slice(m.x,m.x+m.w); tgt=ref[ys,xs]; cc=cur[ys,xs]
        # restrict alpha outside box? no; evaluate improvements whole crop
        best=None
        for op in (0.5,0.7,0.85,1.0,1.15,1.3):
            aa=np.clip(a*op,0,1)
            c=(tgt*aa[...,None]).sum((0,1))/max(aa.sum(),1e-6)
            newim=cc+aa[...,None]*(c-cc)
            loss=float(np.abs(newim-ref[ys,xs]).sum())
            if best is None or loss<best[0]: best=(loss,op,c,newim)
        loss,op,c,newim=best
        if loss>=float(np.abs(cc-tgt).sum())-5: 
            E[ys,xs]=np.abs(cur[ys,xs]-tgt).sum(2); continue
        cur[ys,xs]=newim; E[ys,xs]=np.abs(cur[ys,xs]-tgt).sum(2)
        ev['opacity']=float(op); ev['color']=fit.color(c); new.append(ev)
        if (it+1)%10==0: print(it+1,'acc',len(new),'MAE',round(float(np.abs(cur-ref).mean()/255),5),'boxMAE',round(float(np.abs(cur-ref)[y0:y1,x0:x1].mean()/255),5),'t',round(time.time()-t0,1),flush=True)
    print('approx',np.abs(cur-ref).mean()/255,'n',len(new))
    lay=dict(id='L9002',seq=0,parent_version=base,stage='12局部调子修订',group='layer',op='layer.create',layer='retouch',name='retouch',opacity=1.0,blend_mode='normal',visible=True,clip_to_below=False,alpha_lock=False,role='paint',mask_layer=None,t0_ms=0.0)
    for i,e in enumerate(new): e['seq']=len(es)+i+1
    es2=es+[lay]+new
    p,stops=build(9); p.events=es2; p.version=out; p.parent_version=base
    dest=ROOT/'runs'/out; p.render(dest,extra_meta={'stage':'R12 局部调子修订','end_event_counts':stops})
    res=np.asarray(Image.open(dest/'final.png').convert('RGB')).astype(np.float32)
    print('EXACT MAE',np.abs(res-ref).mean()/255,'boxMAE',np.abs(res-ref)[y0:y1,x0:x1].mean()/255,'n',len(new))
    json.dump({'n_new':len(new),'exact_mae':float(np.abs(res-ref).mean()/255),'boxMAE':float(np.abs(res-ref)[y0:y1,x0:x1].mean()/255)},open(ROOT/'reports/moon_diag'/f'{out}.json','w'),indent=1)

if __name__=='__main__':
    box=(790,1760,1100,2240); n=int(sys.argv[1]) if len(sys.argv)>1 else 60
    run(box,n=n,out=sys.argv[2] if len(sys.argv)>2 else 'Moon_R12_tone_probe')
