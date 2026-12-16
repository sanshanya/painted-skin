"""Isolate actual single gestures on blank paper for inspection, without an image input."""
import json
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.brush_limits import audit, rebuild
from src.engine import Canvas


def sheet(folder, ids, path):
    with (folder/'controls.jsonl').open() as f:
        gestures,_ = audit(map(json.loads,f),compact=True)
    by_id = {e['id']:e for e in gestures}
    paper=Image.new('RGB',(1110,60+len(ids)*162),'#f1f3f5')
    text=ImageDraw.Draw(paper)
    font=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',18)
    for x,title in [(24,'单笔记录'),(264,'控制点与轨迹'),(720,'这一笔单独落下的效果')]:
        text.text((x,20),title,font=font,fill='#1a2743')
    for i,uid in enumerate(ids):
        e=by_id[uid]
        s=rebuild(e)
        p=e['control_points']
        y=60+i*162
        pad=int(e['diameter_px']*1.4)+3
        x0=int(min(q[0] for q in s))-pad
        y0=int(min(q[1] for q in s))-pad
        w=int(max(q[0] for q in s))-x0+pad
        h=int(max(q[1] for q in s))-y0+pad
        with Canvas(w,h,(x0,y0)) as c:
            c.create_layer(e['layer'])
            c.draw_stroke(dict(e,samples=s))
            ink=Image.fromarray(c.composite(background='#ffffff')).convert('RGB')
        scale=min(410/w,142/h)
        sw,sh=round(w*scale),round(h*scale)
        left=220+(440-sw)//2
        top=y+(154-sh)//2
        text.rectangle((220,y,659,y+154),fill='white')
        text.rectangle((665,y,1104,y+154),fill='white')
        paper.paste(ink.resize((sw,sh),Image.Resampling.LANCZOS),(left+445,top))
        def point(q):
            return left+scale*(q[0]-x0),top+scale*(q[1]-y0)
        text.line([point(q) for q in s],fill='#5a789a',width=2)
        for j,q in enumerate(p):
            u,v=point(q)
            r=2+3*q[2]
            text.ellipse((u-r,v-r,u+r,v+r),fill='#c26533' if j==0 else '#24416a')
        text.text((24,y+30),uid,font=font,fill='#283d5b')
        text.text((24,y+61),f"{len(p)} 点 · {s[-1][3]} ms",font=font,fill='#556984')
        text.text((24,y+93),f"{e['preset']}  {e['color']}",font=font,fill='#556984')
    paper.save(folder/path)


if __name__=='__main__':
    folder=ROOT/'reports/moon_brush/R45'
    sheet(folder,['eye_Lash2','R34_0027','s1226','R34_0122','R33_0027'],'examples.png')
    data=json.loads((folder/'audit.json').read_text())
    sheet(folder,data['paced']['sharp_turns'],'turns.png')
