"""Read-only inspection of a Moon painting. All coordinates in reference pixels."""
import argparse
import json
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw
from moon_patch_review import ROOT, load, near, replay, compare_sheet
from moon_regions import features, difference


def line_rgb(image, line):
    """Sample a directed segment at half-pixel intervals, including both ends."""
    a,b=np.asarray(line,dtype=float).reshape(2,2)
    length=np.linalg.norm(b-a)
    if not length or np.any(np.minimum(a,b)<0) or np.any(np.maximum(a,b)>=image.size):
        raise ValueError("Section must have two distinct on-canvas endpoints")
    p=np.linspace(a,b,1+int(np.ceil(2*length)),dtype=np.float32)
    colors=cv.remap(np.asarray(image),p[:,None,:],None,cv.INTER_LINEAR)[:,0]
    y=colors@[.299,.587,.114]
    return dict(length=float(length),rgb=colors.tolist(),luma=y.round(2).tolist(),
                contrast=round(float(np.ptp(y)),2))


def ablations(events,box,ids,out):
    local=[e for e in events if near(e,box)]
    strokes={e['id']:e for e in local if e['op']=='stroke'}
    if set(ids)-strokes.keys():
        raise ValueError('No nearby stroke for '+str(set(ids)-strokes.keys()))
    base=replay(local,box,[len(local)],absolute=True)[0]
    out.mkdir(exist_ok=True,parents=True)
    base.save(out/'all.png')
    rows=[]
    for uid in ids:
        e=strokes[uid]
        trial=[s for s in local if s['id']!=uid]
        im=replay(trial,box,[len(trial)],absolute=True)[0]
        diff=cv.absdiff(np.asarray(im),np.asarray(base))
        hit=diff.max(2)>=3
        y,x=np.nonzero(hit)
        bounds=[int(v) for v in (x.min()+box[0],y.min()+box[1],x.max()+1+box[0],y.max()+1+box[1])] if len(x) else None
        row={k:e.get(k) for k in ['id','layer','intent','stage','color','guide_id','diameter_px','control_points']}
        row.update(pixels=int(hit.sum()),max_change=int(diff.max()),bounds=bounds)
        print(uid,row['pixels'],row['max_change'],bounds,flush=True)
        rows.append(row)
        compare_sheet([('全部',base),('隐藏 '+uid,im),('差值 × 3',Image.fromarray(cv.convertScaleAbs(diff,alpha=3)))],3,out/(uid+'.png'))
    return rows,base


def observe(version,box,lines,ids,out):
    src=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    art=Image.open(ROOT/'runs'/('Moon_'+version)/'final.png').convert('RGB')
    x,y,r,b=box
    if src.size!=art.size or not(0<=x<r<=src.width and 0<=y<b<=src.height):
        raise ValueError("Invalid box or canvas")
    out.mkdir(parents=True,exist_ok=True)
    result=dict(version=version,box=box,profiles=[],hidden=[])
    if ids:
        _,es=load(version)
        result['hidden'],base=ablations(es,box,ids,out/'hide')
        drift=int(cv.absdiff(np.asarray(base),np.asarray(art.crop(box))).max())
        result['max_preview_drift']=drift
        if drift>2:raise ValueError('Local preview does not agree with full canvas')
    imgs=[('原画',src),(version,art)]
    for size,scale in [(512,1),(128,4),(32,12)]:
        left=max(0,min(src.width-size,(x+r-size)//2))
        top=max(0,min(src.height-size,(y+b-size)//2))
        crop=(left,top,left+size,top+size)
        compare_sheet([(k,im.crop(crop)) for k,im in imgs],scale,out/f'{size}.png')
    overview=src.copy()
    ImageDraw.Draw(overview).rectangle(box,outline='#ff7043',width=6)
    overview.thumbnail((600,840))
    overview.save(out/'location.png')
    diff=difference(features(src),features(art))
    edge=np.zeros((b-y,r-x,3),np.uint8)
    for key,col in [('ref_edges','#718395'),('miss','#ff785b'),('extra','#56e3ff')]:
        edge[diff[key][y:b,x:r]]=tuple(bytes.fromhex(col[1:]))
    compare_sheet([(k,im.crop(box)) for k,im in imgs]+[('橙色漏边 · 蓝色多边',Image.fromarray(edge))],4,out/'edges.png')
    locator=src.crop(box).resize(((r-x)*4,(b-y)*4))
    draw=ImageDraw.Draw(locator)
    for i,line in enumerate(lines):
        result['profiles'].append(dict(line=line,reference=line_rgb(src,line),painting=line_rgb(art,line)))
        coords=[4*(v-(x if n%2==0 else y))+2 for n,v in enumerate(line)]
        draw.line(coords,fill='#ee7147',width=3)
        draw.text(tuple(coords[:2]),str(i+1),fill='black',stroke_width=2,stroke_fill='white')
    locator.save(out/'lines.png')
    (out/'review.json').write_text(json.dumps(result,ensure_ascii=False,indent=1))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version',required=True)
    p.add_argument('--box',type=int,nargs=4,required=True)
    p.add_argument('--line',type=float,nargs=4,action='append',default=[])
    p.add_argument('--hide',nargs='*',default=[])
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    observe(a.version,a.box,a.line,a.hide,a.out)
