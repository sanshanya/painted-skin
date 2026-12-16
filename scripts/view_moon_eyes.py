"""Local evaluation of the eye construction through the original brush engine."""
from moon_timeline import ROOT,Canvas
from PIL import Image,ImageDraw,ImageFont
import numpy as np
import json
OUT=ROOT/'reports/moon_eyes'
OUT.mkdir(exist_ok=True)
BOX=(420,480,1000,670)
def crop(path):return Image.open(ROOT/path).convert('RGB').crop(BOX)
def original():return crop('reference/source.jpg')
def exported(n):return crop('runs/Moon_R'+str(n)+'/final.png')
def stream(n=39):
    folder=ROOT/'runs'/f'Moon_R{n}'
    return [json.loads(l) for l in (folder/'events.jsonl').read_text().splitlines()],json.loads((folder/'run.json').read_text())
def local(e):
    if e['op']!='stroke':return True
    d=e['diameter_px']+5
    x,y,u,v=BOX
    return any(x-d<a<u+d and y-d<b<v+d for a,b,*_ in e['samples'])
def stages(es,ends):
    out=[]
    with Canvas(580,190,BOX[:2]) as c:
        for i,e in enumerate(es,1):
            if local(e):c.apply_event(e)
            if i in ends:out.append(Image.fromarray(c.composite()).convert('RGB'))
    return out
def study(name,ims,b=(435,510,990,638),scale=2,grid=False):
    x,y,u,v=b
    w,h=(u-x)*scale,(v-y)*scale
    r=Image.new('RGB',(w+58,(h+45)*len(ims)+15),'#171d2e')
    d=ImageDraw.Draw(r)
    font=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',19)
    for i,(text,im) in enumerate(ims):
        sy=(h+45)*i+38
        d.text((44,sy-31),text,fill='#dbf1ff',font=font)
        r.paste(im.crop((x-420,y-480,u-420,v-480)).resize((w,h),Image.Resampling.LANCZOS),(44,sy))
        if grid:
            for a in range(x,u,10):
                xx=44+(a-x)*scale
                d.text((xx-9,sy-12),str(a),fill='#ddddee')
                for t in range(0,h,10*scale):d.line((xx,sy+t,xx+2,sy+t),fill='#e15243')
            for a in range(y,v,10):
                d.text((12,sy+(a-y)*scale-6),str(a),fill='#ddddee')
    r.save(OUT/(name+'.png'))
if __name__=='__main__':
    es,m=stream()
    imgs=stages(es,[m['end_event_counts'][4],m['end_event_counts'][8],len(es)])
    print('replay crop diff',np.abs(np.float32(imgs[-1])-np.float32(exported(39))).max())
    study('before',[('原画',original())]+list(zip(['R39 · 05','R39 · 09','R39 · 终稿'],imgs)))
    for side,box in [('L',(430,520,680,630)),('R',(790,520,990,630))]:
        study('grid'+side,[('Reference',original()),('R39',imgs[-1])],box,5,True)
