"""Full-size eight-pass painting study. Input is a handwritten score, one line per stroke.
No reference image, external paths, pixel reads, fills, generated contours or stamps.
Coordinates are canvas pixels. Pressures are percentages. Nominal widths are
converted to diameters for the existing libmypaint presets.
"""
from pathlib import Path
import sys, argparse
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.paintlib import Painter
from src.engine import Canvas

def paint(score,revision=False):
    p=Painter("Moon_R1" if revision else "Moon_R0",width=1727,height=2428,origin=(0,0))
    stops=[]
    lines=score.read_text().splitlines()
    if revision:
        lines.extend(score.with_name("moon_refine.paint").read_text().splitlines())
    for n,line in enumerate(lines,1):
        line=line.strip()
        if not line or line.startswith(';'): continue
        op,*args=line.split()
        if op=='layers':
            for l in args: p.layer_create(l)
        elif op=='stage':
            if p.chapters: stops.append(len(p.events))
            p.begin_chapter(args[0],stage=args[0],group=args[0])
        elif op=='on':
            layer,action=args
        elif op=='opacity':
            p.layer_update(args[0],opacity=float(args[1]),visible=float(args[1])>0)
        elif op=='lock':
            p.layer_update(args[0],alpha_lock=bool(int(args[1])))
        else:
            try:
                color,_,opacity=op.partition('/')
                preset={'a':'airbrush','e':'eraser','p':'pencil','f':'flat'}.get(args[0][0],'taper')
                width=float(args[0].lstrip('aepf'))
                pts=[]
                for item in args[1:]:
                    x,y,*pr=map(float,item.split(','))
                    pts.append((x,y,pr[0]*.01 if pr else .91))
                if len(pts)==2:
                    (x,y,q),(u,v,r)=pts
                    pts.insert(1,((x+u)/2,(y+v)/2,min(1,(q+r)*.5+.08)))
                p.stroke(layer,preset,'#'+color,width*(.78 if preset=='taper' else 1),pts,
                         opacity=float(opacity or 100)/100, intent=action,group=layer,
                         tags=['score:'+str(n)],sample_step_px=min(10,max(1.35,width*.073)),
                         speed_px_s=min(460,145+width*1.4),post_gap_ms=128)
            except Exception as exc:
                raise ValueError((n,line)) from exc
    p.end_chapter()
    stops.append(len(p.events))
    return p,stops

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path)
    parser.add_argument('--refine',action='store_true')
    parser.add_argument('--all',action='store_true')
    args=parser.parse_args()
    p,stops=paint(Path(__file__).with_name('moon_study.paint'),args.refine)
    if args.out is None:
        args.out=ROOT/'runs'/p.version
    p.dump(args.out,extra_meta={'stage':'八阶段整图试绘','end_event_counts':stops})
    c=Canvas(p.width,p.height,origin=p.origin)
    try:
        for i,e in enumerate(p.events,1):
            c.apply_event(e)
            if i==stops[-1] or (args.all and i in stops):
                im=Image.fromarray(c.composite())
                print(i,p.chapters[stops.index(i)]['title'],flush=True)
                if args.all: im.save(args.out/('stage_%02d.png'%(1+stops.index(i))))
                if i==stops[-1]:
                    im.save(args.out/'final.png')
                    im.thumbnail((820,1153),Image.Resampling.LANCZOS)
                    im.save(args.out/'preview.png')
    finally: c.close()
if __name__=='__main__': main()
