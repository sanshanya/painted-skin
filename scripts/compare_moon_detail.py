"""Diagnostic only. No composites used in any replay."""
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image,ImageFont,ImageDraw,ImageChops
import json
root=Path(__file__).resolve().parents[1]
out=root/'reports/moon_detail'
out.mkdir(exist_ok=True,parents=True)
ref=Image.open(root/'reference/source.jpg').convert('RGB')
boxes={'face':(445,413,976,918),'eyes':(449,518,977,627),
       'raised_hand':(1300,365,1654,1007),'lower_hand':(988,1731,1577,2110),
       'upper_butterfly':(1243,65,1717,479),'left_cuff':(107,1162,700,1532),
       'lower_butterfly':(0,1936,434,2428),'robe':(678,1353,1437,1782),
       'forearm':(700,1920,1100,2260),'reflection':(760,1780,930,1970),
       'strap':(1330,1210,1540,1450),'sleeve_shadow':(300,1320,530,1605)}
def read(i):
    return Image.open(root/f'runs/Moon_R{i}/final.png').convert('RGB')
def edges(im):
    return cv.Canny(cv.GaussianBlur(np.array(im.convert('L')),(5,5),1.1),45,100,L2gradient=True)
def dt(e):
    return cv.distanceTransform(255-e,cv.DIST_L2,cv.DIST_MASK_PRECISE)
def gray(im):
    return im.convert('L').resize((256,360),Image.Resampling.LANCZOS)
edge=edges(ref)
d=dt(edge)
def metric(im):
    b=edges(im)
    dist=dt(b)
    precision=float((d[b>0]<=3).mean())
    recall=float((dist[edge>0]<=3).mean())
    err=np.asarray(ImageChops.difference(ref,im)).mean(2)/255
    data=dict(full=float(err.mean()),grey256=float(np.asarray(ImageChops.difference(gray(ref),gray(im))).mean()/255),
              precision=precision,recall=recall,F1=2*precision*recall/(precision+recall))
    data.update({name:float(err[y:v,x:u].mean()) for name,(x,y,u,v) in boxes.items()})
    cats={}
    for name,mask in [('both',(d<=3)&(dist<=3)),('reference_only',(d<=3)&(dist>3)),('paint_only',(d>3)&(dist<=3)),('neither',(d>3)&(dist>3))]:
        cats[name]={'area':float(mask.mean()),'error_fraction':float(err[mask].sum()/err.sum()),'mae':float(err[mask].mean())}
    data['bands']=cats
    return data
scores={}
for i in range(11,22):
    im=read(i)
    assert im.size==ref.size
    scores[i]=metric(im)
    scores[i]['N']=json.loads((root/f'runs/Moon_R{i}/run.json').read_text())['stroke_count']
    print(i,*(round(scores[i][k],6) for k in ('full','F1','eyes','reflection','forearm','sleeve_shadow','strap')),flush=True)
(out/'metrics.json').write_text(json.dumps(scores,indent=2)+'\n')
base,now=read(11),read(21)
old,new=(ImageChops.difference(ref,im) for im in [base,now])
old.save(out/'R11_diff.png')
new.save(out/'R21_diff.png')
assert old.tobytes()==Image.open(root/'reports/moon_direct/absolute_diff.png').tobytes()
font=lambda size:ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',size)
def grid(file,rows,size,labels):
    gap=16
    w=size*len(labels)+gap*(len(labels)+1)
    heights=[round(size*(v-y)/(u-x)) for _,(x,y,u,v) in rows]
    h=60+sum(heights)+len(rows)*(72 if rows[0][0] else gap)
    canvas=Image.new('RGB',(w,h),'#101829')
    pen=ImageDraw.Draw(canvas)
    for j,(label,_) in enumerate(labels):
        pen.text((gap+j*(gap+size),14),label,font=font(23),fill='#e4edff')
    top=60
    for (label,b),height in zip(rows,heights):
        if label:
            pen.text((gap,top+8),label,font=font(21),fill='#8adbd9')
            top+=56
        for j,(_,im) in enumerate(labels):
            canvas.paste(im.crop(b).resize((size,height),Image.Resampling.LANCZOS),(gap+j*(gap+size),top))
        top+=height+gap
    canvas.save(out/file)
area=[('',(0,0,*ref.size))]
grid('comparison.png',area,650,[('原画',ref),('R21',now)])
grid('versions.png',area,470,[('原画',ref),('R11',base),('R21',now)])
grid('full-size.png',area,1727,[('原画',ref),('R21',now)])
grid('error_pair.png',area,565,[('R11 绝对差  ×2',old.point(lambda t:min(255,2*t))),('R21 绝对差  ×2',new.point(lambda t:min(255,2*t)))])
slices=[('01    前臂下缘与腕后饰带     ·     手臂画窄，后方的浅色空隙被深色盖住',(762,1910,1112,2160)),
        ('02    手腕上方的衣料     ·     折返面和斜向反光缺失',(672,1742,988,1968)),
        ('03    左袖投影     ·     画了阴影，折角和明暗范围有偏差',(283,1375,577,1585)),
        ('04    右肩饰带     ·     黑白扣带不完整，袖边压进背景',(1230,1196,1566,1436)),
        ('05    眼睑与发丝     ·     已有线条的走向、粗细和遮挡不一致',(424,436,718,646))]
grid('explain.png',slices,320,[('原画',ref),('R11',base),('R11 绝对差  ·  原值',old),('R21',now)])
grid('focus.png',[('眼睛与刘海',(424,380,1024,740)),('前景手与蝶饰',(1000,1730,1600,2090)),('蓝蝶与夜色',(1200,80,1720,392))],460,[('原画',ref),('R11',base),('R21',now)])
grid('spacing.png',[('喷枪落点密度对照',(1210,0,1660,330))],450,[('原画',ref),('R19  ·  间距较大',read(19)),('R20  ·  加密后',read(20))])
def signed(im):
    err=np.asarray(im.convert('L'),np.float32)-np.asarray(ref.convert('L'),np.float32)
    strength=np.minimum(np.abs(err)/80,1)[:,:,None]
    hue=np.where(err[:,:,None]>0,np.array([255,159,85]),np.array([95,214,255]))
    return Image.fromarray((strength*hue+(1-strength)*np.array([9,16,29])).astype(np.uint8))
grid('signed.png',area,540,[('R11  ·  橙偏亮，蓝偏暗',signed(base)),('R21  ·  橙偏亮，蓝偏暗',signed(now))])
