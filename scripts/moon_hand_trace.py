from moon_timeline import ROOT,Canvas,read_events_jsonl,json,Image
from moon_prune import Footprint
import numpy as np
OUT=ROOT/'reports/moon_hand'
BOX=(930,1690,1620,2150)
REF=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(BOX)
ES=read_events_jsonl(ROOT/'runs/Moon_R52/events.jsonl')
def hits(e,box=BOX):
    if e['op']!='stroke':return True
    p=np.float32(e['samples'])[:,:2]
    a,b=p.min(0)
    r,s=p.max(0)
    d=1.5*e['diameter_px']+8
    x,y,u,v=box
    return r+d>=x and s+d>=y and a-d<u and b-d<v
def render(es):
    with Canvas(690,460,BOX[:2]) as c:
        c.apply_events([e for e in es if hits(e)])
        return Image.fromarray(c.composite()).convert('RGB')
if __name__=='__main__':
    render(ES).save(OUT/'R52.png')
    with open(OUT/'local.txt','w') as f:
        for e in ES:
            if e['op']!='stroke' or e['layer'] in ('sketch','tones') or not hits(e,(1120,1750,1380,1980)):continue
            m=Footprint(e)
            x,y=m.x-930,m.y-1690
            yy,xx=np.where(m.a>.01)
            sel=(xx+x>=188)&(xx+x<445)&(yy+y>=70)&(yy+y<288)
            if not sel.any():continue
            p=e['control_points']
            print(e['id'],e['layer'],e['color'],round(e['diameter_px']),e['intent'][:18],int(m.a[yy[sel],xx[sel]].sum()),' '.join(f'{round(x-930)},{round(y-1690)}' for x,y,*_ in p[::max(1,len(p)//4)]),file=f)
