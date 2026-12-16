"""Probe: residual-ridge following fine strokes on top of R12a."""
import sys,json,time,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np, cv2
from PIL import Image
from moon_direct import fit,ROOT
from paint_moon_next import build
from src.sampling import freeze_samples

def run(base='Moon_R12_align',out='Moon_R12_edges_probe',max_strokes=120,wmin=1.6,wmax=4.2,opacity_choices=(0.45,0.6,0.75,0.9)):
    t0=time.time()
    es=list(map(json.loads,open(ROOT/'runs'/base/'events.jsonl')))
    ref=np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB')).astype(np.float32)
    cur=np.asarray(Image.open(ROOT/'runs'/base/'final.png').convert('RGB')).astype(np.float32)
    H,W=cur.shape[:2]
    gray=cv2.cvtColor(ref.astype(np.uint8),cv2.COLOR_RGB2GRAY).astype(np.float32)
    gcur=cv2.cvtColor(cur.astype(np.uint8),cv2.COLOR_RGB2GRAY).astype(np.float32)
    # residual high-pass: difference minus blur, and ref fine detail
    d=cur-ref; mag=np.abs(d).mean(2)
    hp=mag-cv2.GaussianBlur(mag,(0,0),2.5)
    # also ref highpass edges
    rh=gray-cv2.GaussianBlur(gray,(0,0),2.5)
    # residual edge energy
    score=cv2.GaussianBlur(np.maximum(hp,0),(0,0),0.8)
    # candidate map: high residual energy AND ref has local structure
    rg=np.abs(cv2.Sobel(gray,cv2.CV_32F,1,0,ksize=3))+np.abs(cv2.Sobel(gray,cv2.CV_32F,0,1,ksize=3))
    cand=((score>np.percentile(score,90)) & (rg>np.percentile(rg,55))).astype(np.uint8)*255
    # thin/close? use contours
    cs,_=cv2.findContours(cand,cv2.RETR_LIST,cv2.CHAIN_APPROX_NONE)
    items=[]
    for c in cs:
        pts=c[:,0,:].astype(np.float32)
        if len(pts)<8: continue
        # arc length
        seg=np.linalg.norm(np.diff(pts,axis=0),axis=1); L=float(seg.sum())
        if L<10: continue
        # mean residual
        xs=np.clip(pts[:,0].astype(int),0,W-1); ys=np.clip(pts[:,1].astype(int),0,H-1)
        items.append((float(np.abs(d[ys,xs]).mean()),L,pts))
    items.sort(key=lambda z:-z[0]); print('candidates',len(items),'top score',items[0][0] if items else None,flush=True)
    new=[]; E=np.abs(d).sum(2); t1=time.time()
    for si,(sc,L,pts) in enumerate(items):
        if len(new)>=max_strokes: break
        # resample contour at ~ spacing, simplify to control points; split long contours into segments
        # choose subsegment around max residual
        if L>110:
            # split into chunks of ~70px
            chunks=[]; start=0; acc=0
            for i in range(1,len(pts)):
                acc+=float(np.linalg.norm(pts[i]-pts[i-1]))
                if acc>=70: chunks.append(pts[start:i+1]); start=i; acc=0
            if start<len(pts)-4: chunks.append(pts[start:])
        else: chunks=[pts]
        for chunk in chunks:
            if len(new)>=max_strokes: break
            # subsample control every ~12px, keep endpoints; use pressure profile
            cl=np.linalg.norm(np.diff(chunk,axis=0),axis=1).cumsum(); total=float(cl[-1]) if len(cl) else 0
            if total<9: continue
            ncp=max(2,min(7,int(round(total/14))+1)); targets=np.linspace(0,total,ncp)
            cps=[]
            for k,t in enumerate(targets):
                j=int(np.searchsorted(cl,t)); j=min(j,len(chunk)-1); x,y=chunk[j]
                u=k/(ncp-1); pr=0.35+0.6*math.sin(math.pi*min(1,max(0,u)))**0.6
                cps.append([float(x),float(y),float(pr),float(t/total*180)])
            # choose width based on ref gradient & residual; random small variation
            wd=float(np.clip(wmin+ (wmax-wmin)*min(1,sc/26.0),wmin,wmax))
            ev=dict(id=f'es{len(new)+1:04d}',seq=0,parent_version=base,stage='12细节修订',group='retouch',op='stroke',layer='retouch',preset='taper',color='#808080',diameter_px=wd,opacity=1.0,flow=1.0,t0_ms=float(len(new)*500),intent='残差脊线细节修订',sample_step_px=float(min(4.0,max(1.4,wd*.45))),fit_rule='probe',tags=['residual-edge'])
            ev.update(freeze_samples(cps,'taper',ev['sample_step_px']))
            m=fit.Mark(ev); a=m.a; ys=slice(m.y,m.y+m.h); xs=slice(m.x,m.x+m.w)
            if a.size==0 or a.max()<.05: continue
            tgt=ref[ys,xs]; cc=cur[ys,xs]
            best=None
            for op in opacity_choices:
                aa=a*op
                # try colors: target weighted mean, and 25/50/75% blend to cur mean
                cm=(tgt*aa[...,None]).sum((0,1))/max(aa.sum(),1e-6)
                for c in (cm,):
                    newim=cc+aa[...,None]*(c-cc)
                    loss=float(np.abs(newim-ref[ys,xs]).sum())
                    if best is None or loss<best[0]: best=(loss,op,c,newim)
            loss,op,c,newim=best
            oldloss=float(np.abs(cc-tgt).sum())
            if loss>=oldloss-5: continue
            cur[ys,xs]=newim; E[ys,xs]=np.abs(cur[ys,xs]-ref[ys,xs]).sum(2)
            ev['opacity']=float(op); ev['color']=fit.color(c); new.append(ev)
            if len(new)%20==0: print(len(new),'MAE',round(float(np.abs(cur-ref).mean()/255),5),'t',round(time.time()-t1,1),flush=True)
    print('approx MAE',np.abs(cur-ref).mean()/255,'accepted',len(new),'time',time.time()-t0)
    lay=dict(id='L9001',seq=0,parent_version=base,stage='12细节修订',group='layer',op='layer.create',layer='retouch',name='retouch',opacity=1.0,blend_mode='normal',visible=True,clip_to_below=False,alpha_lock=False,role='paint',mask_layer=None,t0_ms=0.0)
    for i,e in enumerate(new): e['seq']=len(es)+i+1
    es2=es+[lay]+new
    p,stops=build(9); p.events=es2; p.version=out; p.parent_version=base
    dest=ROOT/'runs'/out; p.render(dest,extra_meta={'stage':'R12 残差脊线细节修订','end_event_counts':stops})
    res=np.asarray(Image.open(dest/'final.png').convert('RGB')).astype(np.float32)
    print('EXACT MAE',np.abs(res-ref).mean()/255,'n',len(new))
    json.dump({'n_new':len(new),'exact_mae':float(np.abs(res-ref).mean()/255),'approx_mae':float(np.abs(cur-ref).mean()/255)},open(ROOT/'reports/moon_diag'/f'{out}.json','w'),indent=1)

if __name__=='__main__':
    run(max_strokes=int(sys.argv[1]) if len(sys.argv)>1 else 120,out=sys.argv[2] if len(sys.argv)>2 else 'Moon_R12_edges_probe')
