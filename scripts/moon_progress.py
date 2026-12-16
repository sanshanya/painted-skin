"""Replay true chapter ends. A later trial is included only as a verified extension."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.engine import Canvas, read_events_jsonl

def load(version):
    folder=ROOT/'runs'/('Moon_'+version)
    meta=json.loads((folder/'run.json').read_text())
    events=read_events_jsonl(folder/'events.jsonl')
    ends=meta['end_event_counts']
    if (len(ends)!=len(meta['chapters']) or ends[-1]!=len(events)
        or any(a>=b for a,b in zip([0]+ends,ends))):
        raise ValueError('Invalid chapter boundaries')
    return meta,events

def extends(events,trial):
    def core(e):
        return {k:v for k,v in e.items() if k!='parent_version'}
    return len(trial)>len(events) and all(core(a)==core(b) for a,b in zip(events,trial))

def replay(version,trial,folder):
    meta,events=load(version)
    canvas=meta['canvas']
    checkpoints=[(c['stage'],n,None) for c,n in zip(meta['chapters'],meta['end_event_counts'])]
    checkpoints[-1]=(checkpoints[-1][0],len(events),version)
    if trial:
        other,extra=load(trial)
        if not extends(events,extra) or other['canvas']!=canvas or other['viewport_xywh']!=meta['viewport_xywh']:
            raise ValueError('Trial and baseline do not share the same painting history')
        events=extra
        checkpoints.append(('反光与轮廓试画',len(events),trial))
    folder.mkdir(parents=True,exist_ok=True)
    records=[]
    count=start=0
    with Canvas(canvas['width'],canvas['height'],meta['viewport_xywh'][:2]) as c:
        for i,(name,stop,revision) in enumerate(checkpoints,1):
            for e in events[start:stop]:
                c.apply_event(e)
                count+=e['op']=='stroke'
            rgba=c.composite()
            if revision:
                expected=Image.open(ROOT/'runs'/('Moon_'+revision)/'final.png').convert('RGBA')
                if not np.array_equal(rgba,np.asarray(expected)):
                    raise ValueError('Replay differs from '+revision)
            path=folder/f'{i:02d}.png'
            Image.fromarray(rgba).save(path,compress_level=2)
            record=dict(name=name,stop=stop,strokes=count,revision=revision,path=path.name,
                        alpha_min=int(rgba[:,:,3].min()),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            records.append(record)
            print(i,name,count,record['alpha_min'],flush=True)
            start=stop
    manifest=dict(version=version,trial=trial,frames=records)
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--version',default='R55')
    parser.add_argument('--trial',default=None)
    parser.add_argument('--out',type=Path,default=ROOT/'reports/moon_analyzer/frames')
    a=parser.parse_args()
    replay(a.version,a.trial,a.out)


def trace_pixel(events, checkpoints, folder, x, y):
    """Record actual composited colour changes, not just bounding-box overlaps."""
    stops={f['stop']:f for f in checkpoints}
    changes=[]
    with Canvas(1,1,(x,y)) as c:
        prev=c.composite()[0,0]
        for i,e in enumerate(events,1):
            draw=True
            if e['op']=='stroke':
                margin=2*e['diameter_px']+10
                draw=any(abs(p[0]-x)<margin and abs(p[1]-y)<margin for p in e['samples'])
            if draw:
                c.apply_event(e)
                rgba=c.composite()[0,0]
                if not np.array_equal(rgba,prev):
                    changes.append(dict(seq=i,id=e['id'],layer=e['layer'],stage=e['stage'],
                                        intent=e.get('intent',e['op']),brush=e.get('color'),
                                        rgb=rgba[:3].tolist(),alpha=int(rgba[3])))
                prev=rgba
            if i in stops:
                with Image.open(folder/stops[i]['path']) as im:
                    if tuple(prev)!=im.getpixel((x,y)):
                        raise ValueError('Trace and full replay disagree at '+str(i))
    return changes
