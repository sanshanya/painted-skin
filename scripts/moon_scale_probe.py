"""Read-only R49 study. Same physical gestures at two detail-layer resolutions."""
from pathlib import Path
import sys, json
from PIL import Image
import numpy as np
import cv2 as cv

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.engine import Canvas
from src.sampling import freeze_samples
from src.brush_limits import audit

OUT=ROOT/'reports/moon_scale'
OUT.mkdir(parents=True,exist_ok=True)
# x, y, pressure at native resolution. Light follows the shadow only in short segments.
marks=[
('b27f9d',5.95,0.163,[(1100,1350,.2),(1096,1360,.76),(1094,1375,.58),(1096,1379,.12)]),
('fffbf4',1.5,0.36,[(1094,1374,.14),(1094,1378,.77),(1096,1380,.22)]),
('b888a7',6,0.11,[(1152,1376,.2),(1148,1398,.71),(1145,1429,.37),(1144,1458,.19),(1146,1486,.24),(1151,1504,.64),(1157,1525,.72),(1157,1538,.32)]),
('fffaf8',3.6,0.177,[(1144,1459,.18),(1145,1483,.48),(1148,1500,.35),(1154,1523,.24)]),
('936481',3,0.35,[(1158,1530,.18),(1159,1538,.7),(1156,1543,.9),(1150,1545,.3)]),
('fffaff',4.76,0.96,[(1155,1528,.18),(1156,1536,.72),(1154,1539,.96),(1149,1542,.27)]),
('ae7799',6,0.115,[(1233,1394,.15),(1230,1414,.54),(1228,1431,.77),(1231,1437,.54),(1237,1443,.18)]),
('fffbf9',2.55,0.381,[(1230,1401,.08),(1229,1411,.69),(1227,1419,.16)]),
('aa7897',5,0.156,[(1229,1433,.31),(1226,1443,.63),(1228,1457,.75),(1226,1462,.23)]),
('fffaff',2.33,0.403,[(1223,1455,.17),(1224,1461,.85),(1226,1464,.22)]),
('af7695',4.25,0.24,[(1200,1481,.12),(1203,1483,.67),(1204,1487,.24)]),
('fff6f9',2.12,0.78,[(1199,1482,.15),(1201,1485,.72),(1203,1486,.18)]),
('a97399',6,0.08,[(1193,1497,.22),(1197,1497,.72),(1199,1503,.26)]),
('fffaff',3.5,0.705,[(1196,1497,.22),(1194,1500,.74),(1194,1504,.24)]),
('b589a2',10,0.118,[(1614,1048,.19),(1601,1120,.51),(1575,1180,.46),(1556,1230,.57),(1546,1280,.7),(1546,1320,.79),(1551,1360,.8),(1560,1400,.63),(1570,1440,.42),(1580,1480,.21),(1582,1508,.16)]),
('fffaff',3.2,0.65,[(1541,1347,.15),(1542,1358,.82),(1542,1366,.17)]),
('fffaff',3.8,0.49,[(1546,1370,.22),(1548,1377,.63),(1550,1382,.19)]),
('ffffff',3.6,0.66,[(1542,1416,.19),(1543,1423,.9),(1545,1427,.17)]),
('fff9ff',3.22,0.816,[(1576,1507,.18),(1582,1513,.84),(1584,1516,.18)])]

def detail():
    es=[dict(op='layer.create',id='test_layer',layer='water',t0_ms=0)]
    t=350
    for i,(color,d,opacity,points) in enumerate(marks):
        pts=[[x,y,p,0] for x,y,p in points]
        for a,b in zip(pts,pts[1:]):
            b[3]=a[3]+max(95,round(np.hypot(b[0]-a[0],b[1]-a[1])*6))
        e=dict(op='stroke',id='water_%02d'%i,layer='water',t0_ms=t,preset='taper',flow=1.,
               diameter_px=d,opacity=opacity,color='#'+color,**freeze_samples(pts,'taper',.65))
        es.append(e)
        t+=pts[-1][-1]+800
    score,_=audit(es)
    (OUT/'detail.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in score))
    return es

def render(events, box, scale):
    x,y,right,bottom=box
    w,h=right-x,bottom-y
    with Canvas(w*scale,h*scale,(x*scale,y*scale)) as c:
        c.apply_event(events[0])
        for e in events[1:]:
            s=[[a*scale,b*scale,p,t] for a,b,p,t in e['samples']]
            c.draw_stroke(dict(e,diameter_px=e['diameter_px']*scale,samples=s))
        layer=Image.fromarray(c.composite())
    if scale>1:
        layer=layer.resize((w,h),Image.Resampling.BOX)
    return layer

def band(im):
    g=np.float32(im.convert('L'))
    return cv.GaussianBlur(g,(3,3),.6)-cv.GaussianBlur(g,(21,21),4.)

def main():
    es=detail()
    ref=Image.open(ROOT/'reference/source.jpg')
    art=Image.open(ROOT/'runs/Moon_R49/final.png').convert('RGBA')
    report={}
    for name,box in [('drops',(1080,1340,1250,1560)),('arm',(1510,1260,1605,1530))]:
        base=art.crop(box)
        goal=ref.crop(box)
        layers=[render(es,box,k) for k in (1,2)]
        imgs=[goal,base]+[Image.alpha_composite(base,z) for z in layers]
        mask=cv.dilate(np.maximum(*[np.asarray(z)[:,:,3] for z in layers]),np.ones((5,5),np.uint8))>3
        values=[band(z) for z in imgs]
        errors=[round(float(np.abs(b-values[0])[mask].mean()),4) for b in values[1:]]
        report[name]=dict(area=int(mask.sum()),band_mae=dict(zip(['R49','1x','2x'],errors)),
            mean_rgb_difference_1x_vs_2x=round(float(abs(np.float32(imgs[2])[:,:,:3]-np.float32(imgs[3])[:,:,:3])[mask].mean()),4))
        w,h=base.size
        zoom=2
        sheet=Image.new('RGB',(4*w*zoom+18,h*zoom),'#1b2135')
        for i,z in enumerate(imgs):
            sheet.paste(z.resize((w*zoom,h*zoom),Image.Resampling.NEAREST),((w*zoom+6)*i,0))
        sheet.save(OUT/(name+'.png'))
    print(report)
    (OUT/'metrics.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':
    main()
