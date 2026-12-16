"""Read-only skin study. Measure candidate operations without exporting altered paintings."""
import json
import numpy as np
import cv2 as cv
from PIL import Image
from moon_patch_review import ROOT,compare_sheet
from moon_silver_fit import mask
from src.brush_limits import rebuild

OUT=ROOT/'reports/moon_skin'
# Windows and one continuous gesture per sample, in source coordinates.
SAMPLES={
  '面颊':((616,622,707,691),74,[(615,654),(645,649),(677,654),(709,669)]),
  '下巴':((681,764,785,841),78,[(679,800),(717,795),(756,801),(789,813)]),
  '右前臂亮面':((1559,1222,1630,1292),66,[(1571,1221),(1586,1241),(1600,1270),(1617,1295)]),
  '右前臂背光':((1517,1085,1560,1162),52,[(1528,1081),(1533,1105),(1541,1137),(1548,1164)]),
  '银饰下方皮肤':((393,1696,466,1763),60,[(392,1726),(416,1721),(444,1726),(468,1733)]),
  '斜前臂亮面':((711,2100,765,2151),66,[(708,2144),(728,2137),(749,2121),(768,2107)]),
  '斜前臂阴影及外轮廓':((894,2040,953,2098),54,[(884,2097),(911,2070),(936,2048),(956,2028)]),
}
CONTROLS={'手臂外轮廓':(1578,1080,1674,1230),'手臂细带':(1521,974,1602,1042),
          '银饰边缘':(365,1588,510,1646),'嘴唇':(720,717,785,756)}
def blur(a,s):
    return cv.GaussianBlur(a,(0,0),s) if s else a

def measure(a,ref,sl):
    gray=cv.cvtColor(a,cv.COLOR_RGB2GRAY)
    gauss=[blur(gray,s) for s in [0,1.4,6,18]]
    band=[float(np.abs((u-v)[sl]).mean()) for u,v in zip(gauss,gauss[1:])]
    return dict(rgb=float(np.abs(a[sl]-ref[sl]).mean()),tone=float(np.abs((blur(a,4)-blur(ref,4))[sl]).mean()),
                fine=band[0],small=band[1],broad=band[2])

def probe(name,box,ref,src):
    x,y,r,b=box
    margin=52
    crop=(x-margin,y-margin,r+margin,b+margin)
    roi=np.s_[margin:-margin,margin:-margin]
    old=np.float32(src.crop(crop))
    goal=np.float32(ref.crop(crop))
    result={label:measure(img,goal,roi) for label,img in [('原画',goal),('R66',old)]}
    for s in [1,2,4,8,12]:
        result['blur'+str(s)]=measure(blur(old,s),goal,roi)
    if name not in SAMPLES:return result
    _,size,path=SAMPLES[name]
    e=dict(op='stroke',layer='probe',id='probe',preset='airbrush',diameter_px=size,flow=1.,opacity=1.,
           sample_step_px=1.,color='#ffffff',dabs_per_actual_radius=5.,
           control_points=[[x,y,p,i*110] for i,((x,y),p) in enumerate(zip(path,[.22,.88,.86,.22]))])
    e['samples']=rebuild(e)
    alpha=mask(e,crop)[...,None]
    result['coverage']=float(alpha[roi].mean())
    for strength in [.25,.5,1.]:
        a=alpha*strength
        for s in [2,4,8]:
            candidate=old+a*(blur(old,s)-old)
            result[f'local{s}/{strength}']=measure(candidate,goal,roi)
        # One fitted swatch for this same footprint. No free pixel colours.
        z=a[roi]
        c=np.clip((z*(goal[roi]-old[roi]*(1-z))).sum((0,1))/(z*z).sum(),0,255).round()
        result[f'spray/{strength}']=dict(measure(old+a*(c-old),goal,roi),color=c.tolist())
    return result

def study():
    OUT.mkdir(exist_ok=True,parents=True)
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    src=Image.open(ROOT/'runs/Moon_R66/final.png').convert('RGB')
    results={}
    for name,box in {**{k:v[0] for k,v in SAMPLES.items()},**CONTROLS}.items():
        results[name]=d=probe(name,box,ref,src)
        print(name,'fine/small/broad',*[','.join('%.2f'%d[k][i] for i in ('fine','small','broad')) for k in ('原画','R66')],
              'rgb',*[round(d[k]['rgb'],3) for k in ('R66','blur1','blur2','blur4','blur8','blur12')])
        if name in SAMPLES:
            print('  coverage',round(d['coverage'],2),'local4/8,spray',*[round(d[k]['rgb'],4) for k in ('local4/1.0','local8/1.0','spray/0.25','spray/0.5','spray/1.0')])
    (OUT/'study.json').write_text(json.dumps(dict(samples=SAMPLES,controls=CONTROLS,results=results),ensure_ascii=False,indent=1))
    for key,reg in [('face',(480,560,972,880)),('hand',(610,1840,1110,2240)),('arm',(1430,915,1727,1660)),('upper',(300,1470,566,1990))]:
        compare_sheet([('原画',ref.crop(reg)),('R66',src.crop(reg))],1,OUT/(key+'.png'))
if __name__=='__main__':study()
