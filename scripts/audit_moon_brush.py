"""Publish and test sparse, paced Moon gestures in an isolated replay tree."""
import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.brush_limits import audit, rebuild
from src.sampling import pressure_jumps


def pace(score):
    """Conservative playback design, not estimates of individual human limits."""
    previous=None
    cursor=0
    for original in score:
        e=dict(original)
        cursor=max(cursor,e['t0_ms'])
        if e['op']!='stroke':
            yield dict(e,t0_ms=cursor)
            cursor+=300
            continue
        controls=e['control_points']
        if previous:
            last,finish,tool=previous
            travel=math.ceil(math.dist(last[:2],controls[0][:2])/2)
            switches=sum(a!=b for a,b in zip(tool,settings(e)))
            cursor=max(cursor,finish+110+travel+300*switches)
        e['t0_ms']=cursor
        s=rebuild(e)
        for _ in range(8):
            rate=pressure_jumps(s)['max_rate_per_100ms']
            scale=max(120/s[-1][3],rate/1.8)
            if scale<=1:break
            e['control_points']=[[x,y,p,math.ceil(t*scale*1.05)] for x,y,p,t in e['control_points']]
            s=rebuild(e)
        if s[-1][3]<120 or pressure_jumps(s)['max_rate_per_100ms']>2:
            raise ValueError('cannot pace '+e['id'])
        cursor+=s[-1][3]
        previous=(s[-1],cursor,settings(e))
        yield e


def settings(e):
    return e['layer'],e['preset'],e.get('color'),e['diameter_px']


def check(version):
    base=ROOT/'runs'/('Moon_'+version)
    folder=ROOT/'reports/moon_brush'/version
    folder.mkdir(exist_ok=True,parents=True)
    events=base/'events.jsonl'
    with events.open() as f:
        score,old=audit(map(json.loads,f))
    paced=list(pace(score))
    _,new=audit(paced,compact=True)
    controls=folder/'controls.jsonl'
    controls.write_text(''.join(json.dumps(e,ensure_ascii=False,separators=(',',':'))+'\n' for e in paced))
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        for name in ('src','presets'):
            shutil.copytree(ROOT/name,work/name,ignore=shutil.ignore_patterns('__pycache__'))
        (work/'replay').mkdir()
        shutil.copy(ROOT/'replay/brush_only.py',work/'replay')
        shutil.copy(controls,work)
        subprocess.run([sys.executable,'-E','-B','replay/brush_only.py','controls.jsonl','redrawn.png'],
                       cwd=work,check=True)
        rendered=(work/'redrawn.png').read_bytes()
        expected=(base/'final.png').read_bytes()
        same=rendered==expected
        if not same:shutil.copy(work/'redrawn.png',folder/'mismatch.png')
    report=dict(version=version,original=old,paced=new,byte_identical=same,
                controls_sha256=hashlib.sha256(controls.read_bytes()).hexdigest(),
                events_sha256=hashlib.sha256(events.read_bytes()).hexdigest(),
                output_sha256=hashlib.sha256(rendered).hexdigest(),
                expected_sha256=hashlib.sha256(expected).hexdigest())
    (folder/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    for label,d in [('original',old),('paced',new)]:
        print(label,{k:len(v) if isinstance(v,list) else v for k,v in d.items()})
    if not same:raise SystemExit('control-only replay differs')
    print('identical',report['output_sha256'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('revision',nargs='?',default='R45')
    check(parser.parse_args().revision)
