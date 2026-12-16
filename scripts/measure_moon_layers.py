"""Read-only reference comparisons with R21's crops and edge tolerance."""
from moon_timeline import ROOT,OUT,estimate_duration_ms
from PIL import Image,ImageDraw,ImageFont
from src.sampling import path_length
import json
import numpy as np
import cv2 as cv
ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
def edges(im):
    return cv.Canny(cv.GaussianBlur(np.asarray(im.convert('L')),(5,5),1.1),45,100,L2gradient=True)
def dt(e):
    return cv.distanceTransform(255-e,cv.DIST_L2,cv.DIST_MASK_PRECISE)
a=edges(ref)
d=dt(a)
boxes={'eyes':(449,518,977,627),'forearm':(700,1920,1100,2260),'sleeve':(300,1320,530,1605),
       'lower_hand':(988,1731,1577,2110),'reflection':(760,1780,930,1970),'strap':(1330,1210,1540,1450)}
def src(n):
    if n=='forearm':
        from moon_history import History
        history=History(OUT/'history')
        return history.path/'renders'/history.resolve(n)[:16]
    return ROOT/'runs'/('Moon_R'+n)
def image(n):return Image.open(src(n)/'final.png').convert('RGB')
base=np.array(image('21'))
def measure(n):
    im=image(n)
    b=edges(im)
    precision=(d[b>0]<=3).mean()
    recall=(dt(b)[a>0]<=3).mean()
    err=np.abs(np.asarray(ref,dtype=float)-np.asarray(im)).mean(axis=2)/255.
    es=[e for e in map(json.loads,(src(n)/'events.jsonl').open()) if e['op']=='stroke']
    data={'N':len(es),'controls':sum(len(e['control_points']) for e in es),
          'seconds_model':estimate_duration_ms(es)/1000,
          'length_px':sum(path_length(e['samples']) for e in es),
          'changed_pixels':int((base!=np.asarray(im)).any(2).sum()),
          'mae':float(err.mean()),'f1':float(2*precision*recall/(precision+recall))}
    data.update({name:float(err[y:t,x:u].mean()) for name,(x,y,u,t) in boxes.items()})
    return data
if __name__=='__main__':
    versions=['21','22_time','22_under','23','23_light','24','24_light','25','25_light','26','27','28']
    if (OUT/'history/refs/forearm').exists():versions.insert(1,'forearm')
    data={}
    for n in versions:
        if not (src(n)/'final.png').exists():continue
        v=measure(n)
        data[n]=v
        print(n,v['N'],v['changed_pixels'],*(round(v[k],6) for k in ['mae','f1',*boxes]))
    (OUT/'scores.json').write_text(json.dumps(data,indent=2)+'\n')
