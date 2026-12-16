"""Read-only local review of a plan authored by a person or a language model."""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moon_progress import load, ROOT, Canvas
from moon_timeline import compile_plan
from moon_regions import features, difference, summarize
from src.brush_limits import audit

def near(e,box):
    if e['op']!='stroke':return True
    x,y,u,v=box
    pad=2*e['diameter_px']+12
    pts=np.asarray(e['samples'])[:,:2]
    lo=pts.min(0)
    hi=pts.max(0)
    return hi[0]>=x-pad and hi[1]>=y-pad and lo[0]<u+pad and lo[1]<v+pad

def replay(events,box,ends,*,absolute=False):
    x,y,r,b=box
    cut=(x%64,y%64,x%64+r-x,y%64+b-y)
    x-=x%64; y-=y%64
    if absolute:
        # Preserve floating-point brush trajectories in original canvas coordinates.
        cut=tuple(box)
        x=y=0
    r=((r+63)//64)*64; b=((b+63)//64)*64
    result=[]
    pos=0
    with Canvas(r-x,b-y,(x,y)) as c:
        for end in ends:
            c.apply_events(e for e in events[pos:end] if near(e,box))
            result.append(Image.fromarray(c.composite()).convert('RGB').crop(cut))
            pos=end
    return result

def compare_sheet(views,scale,file):
    w,h=views[0][1].size
    w*=scale
    h*=scale
    sheet=Image.new('RGB',((w+12)*len(views)+12,h+60),'#141924')
    d=ImageDraw.Draw(sheet)
    try:font=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',19)
    except OSError:font=ImageFont.load_default()
    for i,(title,im) in enumerate(views):
        x=12+i*(w+12)
        d.text((x,10),title,font=font,fill='#dbe9fb')
        sheet.paste(im.resize((w,h),Image.Resampling.LANCZOS),(x,48))
    sheet.save(file)

def stroke_changes(before,after):
    """List actual edits, including guide effects, without timestamp changes."""
    def index(events):
        return {e['id']:e for e in events if e['op']=='stroke'}
    old,new=index(before),index(after)
    fields=('control_points','diameter_px','opacity','color','preset','flow','layer','guide_id','hardness','strength','blur_radius_px','drag_px')
    edits={}
    for key in new:
        if key in old:
            changed=[k for k in fields if old[key].get(k)!=new[key].get(k)]
            if changed:
                edits[key]=changed
    return dict(before=len(old),after=len(new),inserted=[k for k in new if k not in old],
                deleted=[k for k in old if k not in new],changed_fields=edits,
                reordered=[k for k in old if k in new]!=[k for k in new if k in old])

def inspect(version,box,chapter,out,plan=None,scale=3):
    meta,events=load(version)
    W,H=meta['canvas']['width'],meta['canvas']['height']
    x,y,r,b=box
    if not(0<=x<r<=W and 0<=y<b<=H and 0<chapter<=len(meta['chapters']) and scale>0):
        raise ValueError('Invalid crop, chapter or scale')
    out.mkdir(exist_ok=True,parents=True)
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(box)
    stop=meta['end_event_counts'][chapter-1]
    old,final=replay(events,box,[stop,len(events)])
    actual=Image.open(ROOT/'runs'/('Moon_'+version)/'final.png').convert('RGB').crop(box)
    gap=np.abs(np.float32(final)-np.float32(actual))
    print('preview drift',gap.mean(),gap.max())
    absolute=gap.max()>2
    if absolute:
        old,final=replay(events,box,[stop,len(events)],absolute=True)
        gap=np.abs(np.float32(final)-np.float32(actual))
        if gap.max()>2:raise ValueError('Local replay mismatch')
    final=actual
    views=[('原画',ref),(f'{version} · 第 {chapter} 步',old),(version,final)]
    if plan is not None:
        other,m=compile_plan(events,meta,plan,'preview')
        audit(other)
        early,now=replay(other,box,[m['end_event_counts'][chapter-1],len(other)],absolute=absolute)
        views.extend([(f'试画 · 第 {chapter} 步',early),('试画 · 重放后',now)])
    compare_sheet(views,scale,out/'review.png')
    info=dict(version=version,box=box,chapter=chapter,metrics={},strokes=[],
              preview_drift=dict(mean=float(gap.mean()),max=float(gap.max())),
              stroke_scope='候选笔触按包围框筛选，可能被遮挡。需要结合分阶段重放判断。',
              delta_rgb_definition='原画减去对应画面，各通道有符号平均值')
    if plan is not None:
        info['changes']=stroke_changes(events,other)
        print('stroke changes',json.dumps(info['changes'],ensure_ascii=False))
    gt=features(ref)
    for title,z in views[1:]:
        delta=np.asarray(ref,dtype=float)-np.asarray(z)
        metrics=summarize(difference(gt,features(z)),(0,0,r-x,b-y))
        metrics['delta_rgb']=delta.mean((0,1)).round(3).tolist()
        info['metrics'][title]=metrics
        print(title, *(round(metrics[k],3) for k in ['rgb','detail','miss','extra']),metrics['delta_rgb'])
    for e in events:
        if e['op']=='stroke' and near(e,box):
            info['strokes'].append({k:e[k] for k in ('seq','id','layer','stage','intent','color','opacity','diameter_px','guide_id','control_points') if k in e})
    (out/'context.json').write_text(json.dumps(info,ensure_ascii=False,indent=1))
    return info
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version',default='R55')
    p.add_argument('--box',type=int,nargs=4,required=True)
    p.add_argument('--chapter',type=int,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--plan',type=Path)
    p.add_argument('--scale',type=int,default=3)
    args=p.parse_args()
    inspect(args.version,args.box,args.chapter,args.out,json.loads(args.plan.read_text()) if args.plan else None,args.scale)
