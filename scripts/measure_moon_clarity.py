"""Full replay evaluation, with distinct flat-area and true-edge checks."""
from moon_clarity import REPORT, ROOT, cv, np, Image, json
from measure_moon_layers import ref,image,edges,dt,src
from PIL import ImageDraw,ImageFont
import sys

def lum(im):return np.float32(im.convert('L'))
def blur(l,s):return cv.GaussianBlur(l,(0,0),s)
def band(l):return blur(l,1.3)-blur(l,6)
def evaluate(names):
    z=lum(ref)
    target=edges(ref)>0
    near=dt(edges(ref))<=3
    regular=blur(z,1.5)
    k=np.ones((11,11),np.uint8)
    flat=(cv.dilate(regular,k)-cv.erode(regular,k)<11)&~near
    grain=np.abs(band(z))
    results={}
    for n in ['ref']+names:
        im=ref if n=='ref' else image(n)
        l=lum(im)
        e=edges(im)
        pre=(near[e>0]).mean()
        rec=(dt(e)[target]<=3).mean()
        a=np.abs(band(l))
        err=np.abs(np.float32(im)-np.float32(ref)).mean(2)/255.
        results[n]=dict(n=0 if n=='ref' else json.loads((src(n)/'run.json').read_text())['stroke_count'],
            mae=float(err.mean()),precision=float(pre),recall=float(rec),f1=float(2*pre*rec/(pre+rec)),
            false_edges=int((~near & (e>0)).sum()),smooth_area_px=int(flat.sum()),
            extra_contrast=float(np.maximum(0,a-grain-1)[flat].mean()),
            blotches=int((flat&(a>grain+5)).sum()),flat_mae=float(err[flat].mean()))
        print(n,*[round(v,6) for v in results[n].values()])
    (REPORT/'metrics.json').write_text(json.dumps(results,indent=2)+'\n')
def sheet(name,labels,boxes,width):
    gap=12
    heights=[round(width*(b[3]-b[1])/(b[2]-b[0])) for b in boxes]
    out=Image.new('RGB',((width+gap)*len(labels)+gap,sum(heights)+gap*len(boxes)+55),'#14192a')
    draw=ImageDraw.Draw(out)
    font=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',21)
    for col,(label,im) in enumerate(labels):
        x=gap+col*(gap+width)
        draw.text((x,11),label,font=font,fill='#e2e6fc')
        y=55
        for box,h in zip(boxes,heights):
            out.paste(im.crop(box).resize((width,h),Image.Resampling.LANCZOS),(x,y))
            y+=h+gap
    out.save(REPORT/(name+'.png'))
if __name__=='__main__':
    names=sys.argv[1:]
    evaluate(names)
    last=names[-1]
    labels=[('原画',ref),('R28  /  上一版',image('28')),('R'+last+'  /  整理后',image(last))]
    sheet('whole',labels,[(0,0,1727,2428)],504)
    sheet('face',labels,[(324,260,1134,912),(350,803,1115,1198)],516)
    sheet('fabric',labels,[(136,1150,802,1630),(638,1375,1138,1845),(1012,1685,1640,2120)],452)
    sheet('focus',labels,[(376,465,1010,804),(0,1180,602,1615),(838,1890,1426,2250)],426)
