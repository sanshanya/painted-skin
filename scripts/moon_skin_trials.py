"""Replay brush trials only on the indicated layers, then verify with full canvas renders."""
from moon_patch_review import ROOT,Canvas,load,near,compare_sheet,compile_plan
from src.sampling import freeze_samples
from PIL import Image
import numpy as np
import cv2 as cv
import json

OUT=ROOT/'reports/moon_skin/brush'
OUT.mkdir(exist_ok=True,parents=True)
# layer, last early mark, chosen marks, brush diameter, centre line, evaluation window
STUDIES={
 'slope':('detail13','s1262',['s1261','s1262'],26,[(784,2209,.11),(854,2124,.83),(910,2067,.92),(956,2023,.93),(1016,1970,.53),(1048,1951,.1)],(770,1927,1060,2223)),
 'right':('arms','s0422',['s0421','s0422'],53,[(1513,1038,.08),(1525,1092,.85),(1548,1210,.96),(1576,1350,.8),(1581,1427,.13)],(1470,1015,1692,1455)),
 'chin':('face','s0103',['s0102','s0094'],54,[(608,764,.12),(664,769,.77),(714,783,.91),(767,781,.88),(838,749,.13)],(576,709,867,876)),
 'cheek':('face','s0107',['s0093','s0106'],50,[(580,650,.1),(632,647,.76),(686,661,.8),(728,681,.15)],(556,604,743,718)),
 'neck':('clothes','s0235',['s0235','s0234'],44,[(748,1146,.07),(800,1117,.78),(845,1117,.85),(893,1102,.11)],(715,1050,930,1172)),
 'upper':('clothes','s0241',['s0240','s0241'],40,[(390,1670,.1),(398,1710,.74),(410,1757,.84),(418,1790,.15)],(358,1651,475,1804))}
LABELS=dict(slope='斜前臂',right='抬起的前臂',chin='下巴',cheek='面颊',neck='颈带下方',upper='银饰旁上臂')

def stroke(key,tool,sigma,strength,early):
    layer,anchor,ids,dia,path,box=STUDIES[key]
    pts=[list(p) for p in path]
    e=dict(id='skin_'+key+'_'+tool,op='stroke',preset=tool,layer=layer,diameter_px=dia,
           control_points=pts,sample_step_px=1.5,hardness=.14,strength=strength,
           intent=LABELS[key]+('柔化明暗交界' if tool=='blur' else '沿转面带色'),group='肤色过渡',tags=['皮肤'])
    e['blur_radius_px' if tool=='blur' else 'drag_px']=sigma
    return dict(op='insert',after=anchor if early else 'stream_fade',gap_ms=420,event=e)

def patch(uid,h):return dict(op='patch',id=uid,values={'hardness':h})

def score(rgb,ref):
    def band(im):
        g=cv.cvtColor(im,cv.COLOR_RGB2GRAY)
        return cv.GaussianBlur(g,(3,3),.8)-cv.GaussianBlur(g,(0,0),4)
    delta=np.abs(rgb-ref)
    return [float(delta.mean()),float(np.abs(band(rgb)-band(ref)).mean()),
            float((delta**2).mean())]

def cost(row):return row[0]+row[1]*.85+row[2]*.002

def trial(key,events,source,original,refine=False):
    layer,anchor,ids,dia,pts,box=STUDIES[key]
    x,y,r,b=box
    ox,oy=(x-40)//64*64,(y-40)//64*64
    subset=[e for e in events if near(e,(ox,oy,r+50,b+50))]
    roi=np.s_[y-oy:b-oy,x-ox:r-ox]
    goal=np.float32(source.crop(box))
    target=[e for e in subset if e['op']=='stroke' and e['layer']==layer]
    log=[]
    with Canvas(r+50-ox,b+50-oy,(ox,oy)) as canvas:
        canvas.apply_events(e for e in subset if e['op']!='stroke' or e['layer']!=layer)
        active=canvas._get_layer(layer)
        # Cache normal source-over from layers that stay unchanged.
        background=np.zeros_like(goal)
        over=np.zeros_like(goal)
        through=np.ones_like(goal[:,:,:1])
        above=False
        for other in canvas.layers:
            if other.id==layer:
                above=True
                continue
            if not other.visible:continue
            assert other.blend_mode=='normal' and not other.mask_layer and not other.clip_to_below
            rgba=np.float32(canvas.export_layer(other.id)[roi])/255
            a=rgba[:,:,3:]*other.opacity
            if above:
                through*=1-a
                over=over*(1-a)+rgba[:,:,:3]*a
            else:background=background*(1-a)+rgba[:,:,:3]*a
        def run(ops,tag):
            canvas.adapter.surface_clear(active.surface)
            active.invalidate()
            row=list(target)
            for op in ops:
                if op['op']=='patch':
                    idx=next(i for i,e in enumerate(row) if e['id']==op['id'])
                    row[idx]=dict(row[idx],**op['values'])
                elif op['op']=='delete':
                    row=[e for e in row if e['id'] not in op['ids']]
                else:
                    e=op['event']
                    frozen={**e,**freeze_samples(e['control_points'],e['preset'],e['sample_step_px'])}
                    idx=next((i+1 for i,s in enumerate(row) if s['id']==op['after']),len(row))
                    row.insert(idx,frozen)
            canvas.apply_events(row)
            p=np.float32(canvas.export_layer(layer)[roi])/255
            pix=np.rint(255*(over+through*(background*(1-p[:,:,3:])+p[:,:,:3]*p[:,:,3:])))
            vals=score(pix,goal)
            log.append(dict(tag=tag,score=vals,ops=ops))
            if tag=='A':print(key,'drift',float(np.abs(pix-np.float32(original.crop(box))).mean()),flush=True)
            return cost(vals),ops,pix
        A=run([],'A')
        if refine:
            def section(z):
                # The 66 central sections lie completely inside the slope window.
                X=np.arange(873,939,dtype='f')[:,None]
                T=np.arange(-16,13,dtype='f')[None,:]/np.sqrt(2.)
                return cv.remap(z,np.float32(X+T-x),np.float32(2977-X+T-y),cv.INTER_LINEAR)
            reference=section(goal)
            def value(test):
                cost_,_,z=test
                lum=np.median(section(z)@[.299,.587,.114],axis=0)
                return cost_+.17*np.abs(section(z)-reference).mean()+.02*abs(4.735-np.max(abs(np.diff(lum))))
            def proposal(params):
                h1,h2,sigma,eff,tint,light=params
                ops=[patch('s1261',h1), patch('s1262',h2)]
                for o,offset,colour in zip(ops,(tint,light),('#d0b8ca','#fae3e6')):
                    if offset:o['values']['color']='#'+''.join('%02x'%min(255,k+offset) for k in bytes.fromhex(colour[1:]))
                ops=[o for o in ops if o['values']!={'hardness':.9}]
                ops.append(stroke(key,'blur',sigma,eff,False))
                return run(ops,'calibration')
            params=[.9,.9,2.5,.93,0,0]
            baseline=proposal(params)
            best=baseline
            for j,values in [(2,[1.5,1.8,2.1,2.8]),(0,[.85,.94,.99]),(1,[.85,.94,.99]),(4,[-4,-2,-1,1]),(5,[-1,1,2,3,4]),(3,[.55,.78,1]),(2,[1.5,1.8,2.1,2.3,2.5,2.8])]:
                for v in values:
                    q=params.copy()
                    q[j]=v
                    z=proposal(q)
                    if value(z)<value(best) and z[0]<baseline[0]+.012:
                        best=z
                        params=q
            print(params,'score',best[0],'errors',*[round(float(np.abs(section(z[2])-reference).mean()),3) for z in [A,baseline,best]],flush=True)
            (OUT/'calibrated.json').write_text(json.dumps(best[1],ensure_ascii=False,indent=1))
            return
        B=min([run([patch(uid,h)],'B') for uid in ids for h in [.38,.58,.72,.8,.86,.94] ],key=lambda z:z[0])
        def mix(ops,tag,early):
            return min((run(ops+[stroke(key,'blur',s,v,early)],tag)
                        for s in [1.5,2.5,4,6,9] for v in [.45,.93]),key=lambda z:z[0])
        C=mix([],'C',False)
        D=mix(B[1],'D',True)
        E=min((run([stroke(key,'smudge',s,.35,True)],'E') for s in [1,2,4]),key=lambda z:z[0])
        F=mix([],'F',True)
        winners=[A,B,C,D,E,F]
        folder=OUT/key
        folder.mkdir(exist_ok=True)
        (folder/'trials.json').write_text(json.dumps(log,ensure_ascii=False,indent=1))
        best={k:dict(cost=c,ops=ops) for k,(c,ops,_) in zip('ABCDEF',winners)}
        (folder/'best.json').write_text(json.dumps(best,ensure_ascii=False,indent=1))
        print(key,[(k,round(v['cost'],4)) for k,v in best.items()],flush=True)
        compare_sheet([('原画',source.crop(box))]+[(k,Image.fromarray(np.uint8(p))) for k,(_,_,p) in zip('ABCDEF',winners)],1,folder/'review.png')
if __name__=='__main__':
    import sys
    meta,events=load('R66')
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    art=Image.open(ROOT/'runs/Moon_R66/final.png').convert('RGB')
    for k in sys.argv[1:] or STUDIES:
        trial(k,events,ref,art)
        if k=='slope':trial(k,events,ref,art,refine=True)
