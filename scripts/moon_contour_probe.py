"""Probe: trace high-residual reference contours inside a hotspot with thin taper strokes."""
import sys,json,time,math,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np, cv2
from PIL import Image
from moon_direct import fit,ROOT
from paint_moon_next import build
from src.sampling import freeze_samples

def run(base,out,box,max_strokes=24,wmin=2.0,wmax=4.6):
    x0,y0,x1,y1=box; t0=time.time()
    es=list(map(json.loads,open(ROOT/'runs'/base/'events.jsonl')))
    ref=np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB')).astype(np.float32)
    cur=np.asarray(Image.open(ROOT/'runs'/base/'final.png').convert('RGB')).astype(np.float32)
    H,W=cur.shape[:2]
    crop=ref[y0:y1,x0:x1].astype(np.uint8)
    g=cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)
    gb=cv2.GaussianBlur(g,(3,3),0.7)
    ed=cv2.Canny(gb,35,90)
    cs,_=cv2.findContours(ed,cv2.RETR_LIST,cv2.CHAIN_APPROX_NONE)
    E=np.abs(cur-ref).sum(2)
    items=[]
    for c in cs:
        pts=c[:,0,:].astype(np.float32)+np.array([x0,y0],np.float32)
        if len(pts)<8: continue
        seg=np.linalg.norm(np.diff(pts,axis=0),axis=1); L=float(seg.sum())
        if L<18 or L>220: continue
        xs=np.clip(pts[:,0].astype(int),0,W-1); ys=np.clip(pts[:,1].astype(int),0,H-1)
        # mean residual and ref contrast along contour
        er=float(np.abs(cur[ys,xs]-ref[ys,xs]).mean())
        items.append((er,L,pts,seg))
    items.sort(key=lambda z:-z[0]); print('contours',len(items),'top',items[0][0] if items else None,flush=True)
    new=[]; used_centers=[]
    for er,L,pts,seg in items:
        if len(new)>=max_strokes: break
        # split long closed loops? use as is; resample to control points every ~12px
        cum=np.concatenate([[0],np.cumsum(seg)])
        # skip contour if too close to already used center
        mx,my=pts.mean(0)
        if any((mx-ux)**2+(my-uy)**2 < 38**2 for ux,uy in used_centers): continue
        ncp=max(3,min(9,int(round(L/13))+1)); targets=np.linspace(0,L,ncp)
        px=np.interp(targets,cum,pts[:,0]); py=np.interp(targets,cum,pts[:,1])
        cps=[]; ns=max(3,min(30,int(round(L/2.2))+1)); ss=np.linspace(0,L,ns); sx=np.interp(ss,cum,pts[:,0]); sy=np.interp(ss,cum,pts[:,1])
        u=ss/max(L,1e-6); pres=0.42+0.5*np.sin(np.pi*u)**0.6; pres[0]=pres[-1]=0.38
        samples=[[round(float(x),3),round(float(y),3),round(float(p),4),int(round(s))] for x,y,p,s in zip(sx,sy,pres,ss)]
        cpidx=np.unique(np.linspace(0,ns-1,ncp).round().astype(int)); cps=[samples[j] for j in cpidx]
        wd=float(np.clip(wmin+(wmax-wmin)*min(1,er/38),wmin,wmax))
        ev=dict(id=f'cs{len(new)+1:04d}',seq=0,parent_version=base,stage='12轮廓修订',group='retouch',op='stroke',layer='retouch',preset='taper',color='#808080',diameter_px=round(wd,3),opacity=1.0,flow=1.0,t0_ms=float(2000000+len(new)*2000),intent='热点参考轮廓重描',sample_step_px=float(min(3.0,max(1.4,wd*.42))),fit_rule='contour',tags=['contour-retouch'],control_points=cps,samples=samples)
        m=fit.Mark(ev); a=m.a
        if a.size==0 or a.max()<.04: continue
        ys=slice(m.y,m.y+m.h); xs=slice(m.x,m.x+m.w); tgt=ref[ys,xs]; cc=cur[ys,xs]
        best=None
        for op in (0.55,0.7,0.85,1.0):
            aa=a*op
            # try target mean along centerline and darker/lighter variants
            cm=(tgt*aa[...,None]).sum((0,1))/max(aa.sum(),1e-6)
            for c in (cm,):
                newim=cc+aa[...,None]*(c-cc); loss=float(np.abs(newim-ref[ys,xs]).sum())
                if best is None or loss<best[0]: best=(loss,op,c,newim)
        loss,op,c,newim=best; old=float(np.abs(cc-tgt).sum())
        if loss>=old-8: continue
        cur[ys,xs]=newim; E[ys,xs]=np.abs(cur[ys,xs]-ref[ys,xs]).sum(2); ev['opacity']=float(op); ev['color']=fit.color(c); new.append(ev); used_centers.append((mx,my))
        print('accept',len(new),'er',round(er,1),'L',round(L,1),'w',round(wd,2),'op',op,'gain',round(old-loss))
    print('approx',np.abs(cur-ref).mean()/255,'box',np.abs(cur-ref)[y0:y1,x0:x1].mean()/255,'n',len(new))
    lay=dict(id='L9003',seq=0,parent_version=base,stage='12轮廓修订',group='layer',op='layer.create',layer='retouch',name='retouch',opacity=1.0,blend_mode='normal',visible=True,clip_to_below=False,alpha_lock=False,role='paint',mask_layer=None,t0_ms=0.0)
    for i,e in enumerate(new): e['seq']=len(es)+i+1
    es2=es + ([] if any(e.get('op')=='layer.create' and e.get('layer')=='retouch' for e in es) else [lay]) + new
    p,stops=build(9); p.events=es2; p.version=out; p.parent_version=base
    dest=ROOT/'runs'/out; p.render(dest,extra_meta={'stage':'R12 热点轮廓修订','end_event_counts':stops})
    res=np.asarray(Image.open(dest/'final.png').convert('RGB')).astype(np.float32)
    print('EXACT MAE',np.abs(res-ref).mean()/255,'box',np.abs(res-ref)[y0:y1,x0:x1].mean()/255,'n',len(new),'time',time.time()-t0)
    json.dump({'n_new':len(new),'exact_mae':float(np.abs(res-ref).mean()/255),'boxMAE':float(np.abs(res-ref)[y0:y1,x0:x1].mean()/255)},open(ROOT/'reports/moon_diag'/f'{out}.json','w'),indent=1)

if __name__=='__main__':
    run(sys.argv[1] if len(sys.argv)>1 else 'Moon_R12_tone_probe', sys.argv[2] if len(sys.argv)>2 else 'Moon_R12_contour_probe', (790,1690,1270,2240), int(sys.argv[3]) if len(sys.argv)>3 else 24)
