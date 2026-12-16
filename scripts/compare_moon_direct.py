"""Read-only evaluation of already rendered passes. No drawing code depends on this file."""
from pathlib import Path
import json
import numpy as np
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1]
out=root/'reports/moon_direct'
out.mkdir(exist_ok=True,parents=True)
boxes={'full':(0,0,1727,2428),'face':(445,413,976,918),'eyes':(449,518,977,627),
       'raised_hand':(1300,365,1654,1007),'lower_hand':(988,1731,1577,2110),
       'upper_butterfly':(1243,65,1717,479),'left_cuff':(107,1162,700,1532),
       'lower_butterfly':(0,1936,434,2428),'robe':(678,1353,1437,1782)}
ref=Image.open(root/'reference/source.jpg').convert('RGB')
def scores(img):
    def mae(a,b):
        return round(float(np.abs(np.asarray(a,dtype=float)-np.asarray(b,dtype=float)).mean()/255),6)
    d={name:mae(ref.crop(box),img.crop(box)) for name,box in boxes.items()}
    d['grey256']=mae(*[i.convert('L').resize((256,360),Image.Resampling.LANCZOS) for i in (ref,img)])
    return d
versions={}
images=[('原图',ref)]
for title,n in [('R9','Moon_R9'),('自动调色','Moon_R10_color'),('R10','Moon_R10'),('R11','Moon_R11')]:
    p=root/'runs'/n
    if not (p/'final.png').exists(): continue
    img=Image.open(p/'final.png').convert('RGB')
    assert img.size==ref.size
    images.append((title,img))
    versions[n]=scores(img)
(out/'errors.json').write_text(json.dumps(versions,indent=2)+'\n')
print(versions)
def panel(file,pics,boxes,width,cols):
    font=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',max(16,int(width/28)))
    h=16
    rows=[]
    for index,box in enumerate(boxes):
        height=round(width*(box[3]-box[1])/(box[2]-box[0]))
        rows.append((h,box,height))
        h+=height+60
    bg=Image.new('RGB',((width+16)*cols+16,h),'#101727')
    draw=ImageDraw.Draw(bg)
    for i,(label,im) in enumerate(pics):
        y,box,height=rows[i//cols]
        x=16+(width+16)*(i%cols)
        draw.text((x,y+2),label,font=font,fill='#e2e7f4')
        bg.paste(im.crop(box).resize((width,height),Image.Resampling.LANCZOS),(x,y+43))
    bg.save(out/file)
pair=[images[0],images[-1]]
panel('comparison.png',pair,[boxes['full']],640,2)
panel('details.png',pair*3,[(419,360,1087,912),(1185,52,1727,956),(1005,1710,1605,2120)],510,2)
if len(images)>=3: panel('versions.png',[images[0],images[1],images[-1]],[boxes['full']],460,3)
from PIL import ImageChops
panel('full-size.png',pair,[boxes['full']],1727,2)
panel('grey256.png',[(label,im.convert('L')) for label,im in [images[0],images[1],images[-1]]],[boxes['full']],256,3)
panel('face.png',[images[0],images[1],images[-1]],[(423,367,1050,915)],627,3)
ImageChops.difference(ref,pair[-1][1]).save(out/'absolute_diff.png')

panel('local.png',[images[0],images[1],images[-1]]*3,
      [(430,445,1030,758),(1208,408,1688,888),(1000,1710,1600,2110)],455,3)
import cv2
def edges(im):
    a=np.asarray(im.convert('L'))
    return cv2.Canny(cv2.GaussianBlur(a,(5,5),1.1),45,100,L2gradient=True)
def distance(e):
    return cv2.distanceTransform(255-e,cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
a=edges(ref)
dist=distance(a)
rates={}
for name,im in images[1:]:
    b=edges(im)
    precision=float((dist[b>0]<=3).mean())
    recall=float((distance(b)[a>0]<=3).mean())
    rates[name]=dict(precision=precision,recall=recall,f1=2*precision*recall/(precision+recall))
(out/'edges.json').write_text(json.dumps(rates,indent=2)+'\n')
print(rates)
if images[-1][0]=='R11':
    panel('edges.png',[images[0],images[-2],images[-1]]*2,
          [(430,445,1030,758),(1000,1710,1600,2110)],530,3)
