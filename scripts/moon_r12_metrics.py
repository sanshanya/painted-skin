"""Read-only metrics for the independent R12 (Moon_R12_lead) branch.
No drawing code depends on this file; writes only reports/moon_diag/r12_metrics.json.
"""
from pathlib import Path
import json, hashlib
import numpy as np, cv2
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/moon_diag'; OUT.mkdir(exist_ok=True,parents=True)
LUMA=np.array([.299,.587,.114],np.float32)
def load(p): return np.asarray(Image.open(p).convert('RGB')).astype(np.float32)
ref=load(ROOT/'reference/source.jpg')
R11=load(ROOT/'runs/Moon_R11/final.png'); R12=load(ROOT/'runs/Moon_R12_lead/final.png')
boxes={'full':(0,0,1727,2428),'face':(445,413,976,918),'eyes':(449,518,977,627),
       'raised_hand':(1300,365,1654,1007),'lower_hand':(988,1731,1577,2110),
       'upper_butterfly':(1243,65,1717,479),'left_cuff':(107,1162,700,1532),
       'lower_butterfly':(0,1936,434,2428),'robe':(678,1353,1437,1782),
       'hair_top':(420,350,1250,1250),'background_top':(0,0,1727,360),'background_bottom':(0,2000,1727,2428)}
def mae(a,b): return float(np.abs(a-b).mean()/255)
def luma(a): return a@LUMA
def grey(a): return cv2.cvtColor(np.clip(a,0,255).astype(np.uint8),cv2.COLOR_RGB2GRAY).astype(np.float32)
def canny(a):
    g=cv2.GaussianBlur(grey(a),(5,5),1.1)
    return cv2.Canny(g.astype(np.uint8),45,100,L2gradient=True)
def dist(e): return cv2.distanceTransform(255-e,cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
er=canny(ref); dist_ref=dist(er)
res={'files':{},'regions':{},'edge':{},'bands':{},'highpass':{},'dark_ridge':{},'blocks':{}}
for name,p in [('Moon_R11',ROOT/'runs/Moon_R11/final.png'),('Moon_R12_lead',ROOT/'runs/Moon_R12_lead/final.png')]:
    res['files'][name]={'final_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
                        'events_sha256':hashlib.sha256((p.parent/'events.jsonl').read_bytes()).hexdigest()}
res['files']['Moon_R12_lead']['cold_report']=json.loads((OUT/'Moon_R12_lead_cold.json').read_text())
for name,im in [('Moon_R11',R11),('Moon_R12_lead',R12)]:
    res['regions'][name]={k:round(mae(im[y0:y1,x0:x1],ref[y0:y1,x0:x1]),6) for k,(x0,y0,x1,y1) in boxes.items()}
    res['regions'][name]['grey256']=round(mae(*[np.asarray(i.convert('L').resize((256,360),Image.Resampling.LANCZOS),np.float32) for i in (Image.open(ROOT/'reference/source.jpg').convert('RGB'),Image.open(ROOT/('runs/Moon_R11/final.png' if name=='Moon_R11' else 'runs/Moon_R12_lead/final.png')).convert('RGB'))]),6) if False else None
    # luma stats
    d=luma(im)-luma(ref)
    res['regions'][name]['luma_bias']=float(d.mean()); res['regions'][name]['luma_mae']=float(np.abs(d).mean()/255)
    res['regions'][name]['luma_abs_percentiles']={str(q):float(np.percentile(np.abs(d),q)) for q in (50,75,90,95,99)}
    res['regions'][name]['pixel_abs_lt']={str(t):float((np.abs(im-ref).mean(2)<t).mean()) for t in (8,16,32)}
    # edges
    e=canny(im); de=dist(e)
    prec=float((dist_ref[e>0]<=3).mean()); rec=float((de[er>0]<=3).mean())
    res['edge'][name]={'canny_pixels':int((e>0).sum()),'canny_share':float((e>0).mean()),'precision3':prec,'recall3':rec,'f1':2*prec*rec/(prec+rec)}
    # band shares (ref edge 3px)
    band=dist_ref<=3
    res['bands'][name]={'band3_pixel_share':float(band.mean()),'band3_error_mass_share':float(np.abs(im-ref).sum(2)[band].sum()/np.abs(im-ref).sum()),'band3_mae':float(np.abs(im-ref)[band].mean()/255),'outside_mae':float(np.abs(im-ref)[~band].mean()/255)}
    # edge groups both/ref-only/im-only/neither
    b3=dist_ref<=3; i3=de<=3
    tot=np.abs(im-ref).sum()
    res['bands'][name]['groups']={'both':float(np.abs(im-ref).sum(2)[b3&i3].sum()/tot),'ref_only':float(np.abs(im-ref).sum(2)[b3&~i3].sum()/tot),'im_only':float(np.abs(im-ref).sum(2)[~b3&i3].sum()/tot),'neither':float(np.abs(im-ref).sum(2)[~b3&~i3].sum()/tot)}
    # high pass
    hp={}
    for sig in (1,2,4):
        r_hi=ref-cv2.GaussianBlur(ref,(0,0),sig); i_hi=im-cv2.GaussianBlur(im,(0,0),sig)
        hp[str(sig)]={'energy_ratio':float(np.sqrt((i_hi**2).mean())/np.sqrt((r_hi**2).mean())),'corr':float(np.corrcoef(i_hi.ravel(),r_hi.ravel())[0,1]),'ref_energy':float(np.sqrt((r_hi**2).mean())),'im_energy':float(np.sqrt((i_hi**2).mean()))}
    res['highpass'][name]=hp
    # dark residual ridge from R11
    if name=='Moon_R11': dL=d; sel=(er>0)&(luma(ref)<112)&(d>20); res['dark_ridge']['n_pixels']=int(sel.sum()); res['dark_ridge']['mean_absL_before']=float(np.abs(d)[sel].mean()); res['dark_ridge']['too_bright_share_before']=float((d[sel]>0).mean())
    else: res['dark_ridge']['mean_absL_after']=float(np.abs(d)[sel].mean()); res['dark_ridge']['too_bright_share_after']=float((d[sel]>0).mean())
    # top blocks
    err=np.abs(im-ref).mean(2); dl=d
    blocks=[]
    for yy in range(0,2428-63,32):
        for xx in range(0,1727-63,32):
            blocks.append((float(err[yy:yy+64,xx:xx+64].mean()/255),xx,yy,float(dl[yy:yy+64,xx:xx+64].mean())))
    blocks.sort(reverse=True); res['blocks'][name]=[{'x':x,'y':y,'mae':round(v,4),'biasL':round(b,1)} for v,x,y,b in blocks[:12]]
    # laplacian flat regions
    lap=cv2.Laplacian(grey(im),cv2.CV_32F); rlap=cv2.Laplacian(grey(ref),cv2.CV_32F)
    # flat = ref gradient low
    gx=cv2.Sobel(grey(ref),cv2.CV_32F,1,0,ksize=3); gy=cv2.Sobel(grey(ref),cv2.CV_32F,0,1,ksize=3); flat=(gx*gx+gy*gy)<16
    res['highpass'][name]['laplacian_flat_std']=float(lap[flat].std()); res['highpass'][name]['ref_laplacian_flat_std']=float(rlap[flat].std())
# experiments table (measured exact MAE from runs)
exp=[('R11 基线','Moon_R11'),('+ 颜色重解 (R12a)','Moon_R12_probe'),('+ 局部位移对齐 (R12a+align)','Moon_R12_align'),('+ 宽度/位置/颜色拟合 (R12_fit)','Moon_R12_fit'),('+ 二次调色 (R12_color2)','Moon_R12_color2'),('+ 9 条下中暗块 airbrush 调子 (R12_lead)','Moon_R12_tone_probe')]
res['experiments']=[]
base=mae(R11,ref)
for lab,v in exp:
    p=ROOT/'runs'/v/'final.png'
    if p.exists():
        im=load(p); m=mae(im,ref); res['experiments'].append({'label':lab,'run':v,'mae':round(m,6),'relative_to_R11_pct':round((m/base-1)*100,2)})
# rejected probes
res['rejected_probes']=[]
for lab,v,note in [('42 条残差高斯 dab（全图）','Moon_R12_retouch_probe','手背/裙面出现明显浅色斑块'),('80 条残差脊线 taper','Moon_R12_edges_probe','暗部出现弯曲噪声线'),('24 条热点参考轮廓重描','Moon_R12_contour_probe','暗区出现亮色钩状伪线')]:
    p=ROOT/'runs'/v/'final.png'
    if p.exists(): res['rejected_probes'].append({'label':lab,'run':v,'mae':round(mae(load(p),ref),6),'issue':note})
# parallel external pipeline (read-only context; not produced by this session)
res['parallel_external_pipeline']={}
for v in ['Moon_R12','Moon_R13','Moon_R14','Moon_R15','Moon_R17','Moon_R21']:
    p=ROOT/'runs'/v/'final.png'
    if p.exists(): res['parallel_external_pipeline'][v]=round(mae(load(p),ref),6)
(OUT/'r12_metrics.json').write_text(json.dumps(res,ensure_ascii=False,indent=2)+'\n')
print('full',res['regions']['Moon_R11']['full'],'->',res['regions']['Moon_R12_lead']['full'])
print('experiments',[(e['run'],e['mae']) for e in res['experiments']])
print('rejected',[(e['run'],e['mae']) for e in res['rejected_probes']])
print('external',res['parallel_external_pipeline'])
print('edge',res['edge']); print('bands',res['bands']); print('hp',res['highpass']); print('dark',res['dark_ridge'])
