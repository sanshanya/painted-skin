"""Extend a recorded Moon study with sparse repair strokes."""
import json
from PIL import Image
from paint_moon import ROOT, Painter, paint
from src.engine import read_events_jsonl

OUT=ROOT/'reports/moon_detail'
def resume(version,parent):
    src=ROOT/'runs'/parent
    meta=json.loads((src/'run.json').read_text())
    p=Painter(version,parent,width=1727,height=2428,origin=(0,0))
    p.events=read_events_jsonl(src/'events.jsonl')
    p.seq=len(p.events)
    p.chapters=meta['chapters']
    p.cursor_ms=p.chapters[-1]['end_ms']
    p.stroke_count=meta['stroke_count']
    p.aux_count=meta['aux_count']
    return p,meta['end_event_counts']

def save(p,stops):
    p.end_chapter()
    dest=ROOT/'runs'/p.version
    p.render(dest,extra_meta={'stage':'整图细节修正','preset_group':'computed_brush_strokes',
                              'end_event_counts':stops+[len(p.events)]})
    im=Image.open(dest/'final.png')
    im.thumbnail((820,1153),Image.Resampling.LANCZOS)
    im.save(dest/'preview.png')
    print(p.version,p.stroke_count,flush=True)

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    p,stops=resume('Moon_R12','Moon_R11')
    extra,_=paint(ROOT/'scripts/moon_repair.paint')
    p.begin_chapter(extra.chapters[0]['title'],stage='12遮挡修正')
    p.layer_create('restore')
    for e in extra.events:
        if e['op']=='stroke':
            p.stroke('restore',e['preset'],e['color'],e['diameter_px'],e['control_points'],
                     opacity=e['opacity'],intent=e['intent'],group='restore',
                     tags=['moon_repair.paint',*e['tags']],sample_step_px=e['sample_step_px'],post_gap_ms=128)
    save(p,stops)
if __name__=='__main__':main()
