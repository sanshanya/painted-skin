"""Inspection only. All displays are derived from source JPEG or unmodified replay outputs."""
from PIL import Image, ImageDraw, ImageFont
from moon_timeline import ROOT
from measure_moon_layers import ref, edges, dt
from measure_moon_clarity import band, lum, blur
import numpy as np
import cv2 as cv
import json, sys
OUT=ROOT/'reports/moon_review'
OUT.mkdir(exist_ok=True)
boxes={'face':(366,335,1030,897),'eyes':(449,518,977,627),'locks':(310,714,1220,1200),
       'top':(1250,40,1727,476),'right':(1290,351,1727,1054),'hand':(982,1720,1572,2126),
       'dress':(460,1348,1130,1874),'sleeve':(87,1160,660,1830),'blue':(0,1914,453,2428),
       'hat':(0,0,452,881),'arm':(1430,870,1727,1830),'ribbon':(1000,1030,1582,1766)}
def get(n):
    if n=='ref':return ref
    if n.isdigit():return Image.open(ROOT/f'runs/Moon_R{n}/final.png').convert('RGB')
    return Image.open(OUT/(n+'.png')).convert('RGB')
def compare(labels,areas):
    ims=[get(n) for n in labels]
    for area in areas:
        box=boxes[area]
        w,h=box[2]-box[0],box[3]-box[1]
        out=Image.new('RGB',((w+6)*len(ims)-6,h),'#232336')
        for i,im in enumerate(ims):out.paste(im.crop(box),((w+6)*i,0))
        out.save(OUT/(area+'.png'))
def metrics(ids):
    g=lum(ref)
    key=edges(ref)
    near=dt(key)<=3
    regular=blur(g,1.5)
    k=np.ones((11,11),np.uint8)
    flat=(cv.dilate(regular,k)-cv.erode(regular,k)<11)&~near
    grain=np.abs(band(g))
    rows={}
    for i in ids:
        im=get(i)
        b=edges(im)
        p=float(near[b>0].mean());r=float((dt(b)[key>0]<=3).mean())
        err=np.abs(np.float32(ref)-np.float32(im)).mean(2)/255.
        extra=np.abs(band(lum(im)))
        data=dict(mae=float(err.mean()),f1=2*p*r/(p+r),precision=p,recall=r,
                  false_edges=int(((b>0)&~near).sum()),blotches=int((flat&(extra>grain+5)).sum()),
                  flat_mae=float(err[flat].mean()),regions={n:round(float(err[y:v,x:u].mean()),7) for n,(x,y,u,v) in boxes.items()})
        if i.isdigit():data['strokes']=json.loads((ROOT/f'runs/Moon_R{i}/run.json').read_text())['stroke_count']
        rows[i]=data
        print(i,data,flush=True)
    (OUT/'metrics.json').write_text(json.dumps(rows,indent=2)+'\n')
if __name__=='__main__':
    if sys.argv[1]=='metrics':metrics(sys.argv[2:])
    else:compare(sys.argv[1].split(','),sys.argv[2:])
