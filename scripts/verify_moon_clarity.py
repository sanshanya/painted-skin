"""Check the clarity revision against archived plans and two isolated replays."""
import os,tempfile,shutil,subprocess,sys,hashlib
from pathlib import Path
from moon_clarity import ROOT,repo,REPORT,json
from moon_timeline import compile_plan

def main(version):
    src=ROOT/'runs'/('Moon_'+version)
    saved=repo.resolve(version)
    h=saved
    path=[]
    while h!=repo.resolve('R28'):
        obj=repo.obj(h)
        path.append(obj['version'])
        h=obj['parent']
    events,meta=repo.snapshot('R28')
    for v in path[::-1]:
        plan=json.loads((ROOT/'runs'/v/'plan.json').read_text())
        events,meta=compile_plan(events,meta,plan,v)
    assert events==[json.loads(line) for line in (src/'events.jsonl').read_text().splitlines()]
    assert meta==json.loads((src/'run.json').read_text())
    assert len(set(e['id'] for e in events))==len(events)
    assert all(e['seq']==i for i,e in enumerate(events,1))
    assert all(e['t0_ms']+e.get('samples',[[0]])[-1][-1]<=b['t0_ms'] for e,b in zip(events,events[1:]))
    assert meta['end_event_counts'][-1]==len(events)
    assert all(e['op'] in ['stroke','layer.create','layer.update'] for e in events)
    png=(src/'final.png').read_bytes()
    assert repo.render(version).read_bytes()==png
    for seed in (0,1):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            for sub in ('src','presets'):shutil.copytree(ROOT/sub,base/sub,ignore=shutil.ignore_patterns('__pycache__'))
            (base/'replay').mkdir()
            shutil.copy(ROOT/'replay/replay.py',base/'replay')
            shutil.copy(src/'events.jsonl',base)
            subprocess.run([sys.executable,'-B','replay/replay.py','--events','events.jsonl',
                            '--width','1727','--height','2428','--origin','0','0','--out','replay.png',
                            '--report',str(REPORT/f'{version}_seed{seed}.json')],cwd=base,
                           env=dict(os.environ,PYTHONHASHSEED=str(seed)),stdout=subprocess.DEVNULL,check=True)
            assert (base/'replay.png').read_bytes()==png
    result=dict(version=version,history_hash=saved,path=['Moon_R28']+path[::-1],stroke_count=meta['stroke_count'],
                history_match=True,isolated_png_match=[0,1],png_sha256=hashlib.sha256(png).hexdigest())
    (REPORT/f'{version}_verification.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
if __name__=='__main__':main(sys.argv[1])
