"""Compile an editable plan into a chronological Moon event stream.
IDs survive edits. Only seq, timestamps and chapter boundaries are regenerated.
Each move specifies a point in time independently of its target layer.
"""
import argparse,json
from copy import deepcopy
from PIL import Image
from paint_moon import ROOT,Canvas
from src.engine import read_events_jsonl,write_events_jsonl
from src.sampling import freeze_samples, estimate_duration_ms

BASE=ROOT/'runs/Moon_R21'
OUT=ROOT/'reports/moon_layers'
OUT.mkdir(exist_ok=True,parents=True)

def load():
    return read_events_jsonl(BASE/'events.jsonl'),json.loads((BASE/'run.json').read_text())

def duration(e):
    return e['samples'][-1][3] if e['op']=='stroke' else 0

def compile_plan(source,meta,plan,name):
    """Delete, patch, insert or move after stable IDs. Preserve lift time per stroke."""
    if plan.get('base',meta['version'])!=meta['version']:raise ValueError('wrong base')
    chapters=meta['chapters']
    slots={}
    first=0
    for chapter,end in enumerate(meta['end_event_counts']):
        for e in source[first:end]:slots[e['id']]=chapter
        first=end
    order=[e['id'] for e in source]
    items={e['id']:dict(e) for e in source}
    if len(items)!=len(source):raise ValueError('duplicate id')
    gaps={}
    for i,e in enumerate(source):
        end=source[i+1]['t0_ms'] if i+1<len(source) else chapters[-1]['end_ms']
        gaps[e['id']]=max(0,end-e['t0_ms']-duration(e))
    for op in plan['operations']:
        kind=op['op']
        if kind=='bind':
            uid=op['id']
            if uid not in order or items[uid]['op']!='stroke':
                raise ValueError('expected active stroke')
            if op['guide'] is None:
                items[uid].pop('guide_id',None)
            else:
                items[uid]['guide_id']=op['guide']
            continue
        if kind=='delete':
            for uid in op['ids']:
                if items[uid]['op']!='stroke':raise ValueError('expected stroke')
                order.remove(uid)
            continue
        if kind=='patch':
            uid=op['id'];e=items[uid];changes=op['values']
            if uid not in order or e['op']!='stroke':raise ValueError('expected active stroke')
            if e.get('guide_id') and 'control_points' in changes:
                raise ValueError('edit the guide or unbind first')
            if set(changes)-{'color','opacity','control_points','diameter_px','dabs_per_actual_radius','hardness','strength','drag_px','blur_radius_px'}:
                raise ValueError('unsupported patch')
            e.update(changes)
            if 'control_points' in changes:
                e.update(freeze_samples(e['control_points'],e['preset'],e['sample_step_px']))
            continue
        if kind=='create_layer':
            # Always append a blank, visible, normal paint layer at this point.
            if set(op)!={'op','after','id','name','layer'} or op['id'] in items:
                raise ValueError('expected new blank layer')
            uid=op['id']
            items[uid]=dict(id=uid,op='layer.create',name=op['name'],layer=op['layer'],
                            visible=True,opacity=1.,blend_mode='normal')
            gaps[uid]=300
            ids=[uid]
        elif kind=='insert':
            e=deepcopy(op['event'])
            uid=e['id']
            if uid in items or e['op']!='stroke':raise ValueError('insert requires new stroke ID')
            e.update(freeze_samples(e['control_points'],e['preset'],e['sample_step_px']))
            items[uid]=e
            gaps[uid]=op.get('gap_ms',110)
            ids=[uid]
        elif kind=='move':
            ids=op['ids']
            for uid in ids:order.remove(uid)
        else:raise ValueError(kind)
        anchor=op['after']
        idx=order.index(anchor)+1
        for uid in ids:
            slots[uid]=slots[anchor]
            e=items[uid]
            e['stage']=chapters[slots[anchor]]['stage']
            if 'layer' in op and kind!='create_layer':
                if e['op']!='stroke':raise ValueError('layer assignment on non-stroke')
                e['layer']=op['layer']
        order[idx:idx]=ids
    clock=0.;active=set();evs=[];stops=[];chs=[]
    last=-1
    drawn=set()
    for uid in order:
        e=items[uid]
        if 'guide_id' in e:
            guide=e['guide_id']
            if guide not in drawn or items[guide]['op']!='stroke':
                raise ValueError('guide must be drawn before its dependent')
            e.update(freeze_samples(items[guide]['control_points'],e['preset'],e['sample_step_px']))
        drawn.add(uid)
        slot=slots[uid]
        if slot<last:raise ValueError('nonmonotone chapter')
        if slot!=last:
            if chs:
                chs[-1]['end_ms']=clock
                stops.append(len(evs))
            chs.append(dict(chapters[slot],start_ms=clock,index=len(chs)+1))
            last=slot
        if e['op']=='layer.create':
            if e['layer'] in active:raise ValueError('duplicate layer')
            active.add(e['layer'])
        elif e['layer'] not in active:raise ValueError('layer not created')
        e.update(t0_ms=clock,seq=len(evs)+1,parent_version=meta['version'])
        evs.append(e)
        clock=round(clock+duration(e)+gaps[uid],1)
    chs[-1]['end_ms']=clock
    stops.append(len(evs))
    n=sum(e['op']=='stroke' for e in evs)
    return evs,dict(meta,version=name,candidate_id=name,parent_version=meta['version'],
                    chapters=chs,end_event_counts=stops,stroke_count=n,aux_count=len(evs)-n,
                    estimated_ms=estimate_duration_ms(evs),stage='重排与删笔对照',notes=plan.get('notes',''))

def write(name,plan,checkpoints=()):
    source,meta=load()
    events,data=compile_plan(source,meta,plan,name)
    dest=ROOT/'runs'/name
    dest.mkdir(parents=True,exist_ok=True)
    write_events_jsonl(dest/'events.jsonl',events)
    for file,d in [('run',data),('plan',plan)]:
        (dest/f'{file}.json').write_text(json.dumps(d,ensure_ascii=False,indent=1)+'\n')
    ends={n:c['stage'][:2] for n,c in zip(data['end_event_counts'],data['chapters'])}
    with Canvas(1727,2428) as canvas:
        for e in read_events_jsonl(dest/'events.jsonl'):
            canvas.apply_event(e)
            if ends.get(e['seq']) in checkpoints:
                Image.fromarray(canvas.composite()).save(dest/('stage_'+ends[e['seq']]+'.png'))
        im=Image.fromarray(canvas.composite())
        im.save(dest/'final.png')
        im.thumbnail((820,1153),Image.Resampling.LANCZOS)
        im.save(dest/'preview.png')
    print(name,data['stroke_count'],flush=True)

def move(ids,after,layer=None):
    op=dict(op='move',ids=ids,after=after)
    if layer:op['layer']=layer
    return op

def early(same_layer):
    ops=[move(['L0921','L1124','L1259'],'s0482')]
    if same_layer:
        ops.append(move([f's{i:04d}' for i in range(1260,1321)],'L1259'))
    else:
        ops.extend([move([f's{i:04d}' for i in range(1260,1271)],'L1259','arms'),
                    move([f's{i:04d}' for i in range(1271,1321)],'s1270','clothes')])
    return dict(base='Moon_R21',operations=ops)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('variant',choices=['time','under','plan'])
    ap.add_argument('--file',type=str)
    ap.add_argument('--name',type=str)
    a=ap.parse_args()
    if a.variant=='plan':
        from pathlib import Path
        write(a.name,json.loads(Path(a.file).read_text()),('06','08'))
    else:write('Moon_R22_'+a.variant,early(a.variant=='time'),('06',))
