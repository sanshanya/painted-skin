"""Replay bounded edits of the Moon study and optional hand-written finishing passes.
Inputs are gestures, presets and the frozen per-stroke edits. No reference needed.
"""
import argparse,json,tempfile
from pathlib import Path
from PIL import Image
from paint_moon import ROOT,paint,Canvas

from src.sampling import freeze_samples

def build(revision):
    base=ROOT/'scripts'
    files=['moon_study.paint','moon_refine.paint']
    if revision>=4:files.append('moon_polish.paint')
    if revision>=5:files.append('moon_finish.paint')
    if revision>=7:files.append('moon_light.paint')
    with tempfile.TemporaryDirectory() as d:
        score=Path(d)/'study.paint'
        score.write_text('\n'.join((base/f).read_text().rstrip() for f in files)+'\n')
        p,stops=paint(score)
    p.version=f'Moon_R{revision}'
    p.parent_version=f'Moon_R{revision-1}'
    edits=json.loads((ROOT/'reports/moon_explore/trial3.json').read_text())
    for e in p.events:
        e['parent_version']=p.parent_version
        if e['id'] not in edits:continue
        dx,dy,r,c=edits.pop(e['id'])
        e['color']=c
        e['diameter_px']=round(e['diameter_px']*r,6)
        for key in ('control_points','samples'):
            e[key]=[[round(x+dx,3),round(y+dy,3),q,t] for x,y,q,t in e[key]]
        e['tags'].append('bounded-trial3')
    assert not edits
    for name,minimum in [('gesture3',3),('finish3',6),('light3',8)]:
        if revision<minimum:continue
        edits=json.loads((ROOT/'reports/moon_explore'/f'{name}.json').read_text())
        for e in p.events:
            if e['id'] not in edits:continue
            e['color'],delta=edits.pop(e['id'])
            assert len(delta)==len(e['control_points'])
            if any(any(d) for d in delta):
                pts=[[round(x+u,3),round(y+v,3),round(q+r,4),t] for (x,y,q,t),(u,v,r) in zip(e['control_points'],delta)]
                e.update(freeze_samples(pts,e['preset'],e['sample_step_px']))
            e['tags'].append('bounded-'+name)
        assert not edits
    if revision>=6:
        for e in p.events:
            if e['op']=='stroke' and e['layer']=='polish' and e['diameter_px']<=4.7:
                e['diameter_px']=round(e['diameter_px']*.72,5)
                e['tags'].append('fine-edge')
    if revision>=9:
        edits=json.loads((ROOT/'reports/moon_explore/balance2.json').read_text())
        for e in p.events:
            if e['id'] not in edits:continue
            dx,dy,r,e['color'],e['opacity']=edits.pop(e['id'])
            e['diameter_px']=round(e['diameter_px']*r,6)
            for key in ('control_points','samples'):
                e[key]=[[round(x+dx,3),round(y+dy,3),q,t] for x,y,q,t in e[key]]
            e['tags'].append('balance2')
        assert not edits
    return p,stops

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('revision',type=int,choices=range(2,10))
    p,stops=build(parser.parse_args().revision)
    out=ROOT/'runs'/p.version
    p.dump(out,extra_meta={'stage':'整图逼近试绘','end_event_counts':stops})
    c=Canvas(p.width,p.height,origin=p.origin)
    try:
        for e in p.events:c.apply_event(e)
        im=Image.fromarray(c.composite())
        im.save(out/'final.png')
        im.thumbnail((820,1153),Image.Resampling.LANCZOS)
        im.save(out/'preview.png')
        print(p.version,p.stroke_count,len(p.events))
    finally:c.close()
if __name__=='__main__':main()
