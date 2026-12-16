"""Render with only the engine, presets and one event stream in a temporary directory."""
import json,os,tempfile,sys,shutil,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root/'reports/moon_detail'
for version,seed in [(11,0),(21,0),(21,1)]:
    name=f'Moon_R{version}'
    folder=root/'runs'/name
    meta=json.loads((folder/'run.json').read_text())
    es=[json.loads(s) for s in (folder/'events.jsonl').read_text().splitlines()]
    assert meta['end_event_counts'][-1]==len(es)
    assert len(set(e['id'] for e in es))==len(es)
    assert len(meta['chapters'])==len(meta['end_event_counts'])
    assert len(es)==meta['stroke_count']+meta['aux_count']
    for k,e in enumerate(es,1):
        assert e['seq']==k and e['op'] in ('layer.create','layer.update','stroke')
        if e['op']=='stroke':
            assert all(s[2]>0 for s in e['samples'])
            assert all(a[3]<b[3] for a,b in zip(e['samples'],e['samples'][1:]))
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp)
        for path in ('src','presets'):shutil.copytree(root/path,d/path)
        (d/'replay').mkdir()
        shutil.copy(root/'replay/replay.py',d/'replay')
        shutil.copy(folder/'events.jsonl',d)
        subprocess.run([sys.executable,'-B','replay/replay.py','--events','events.jsonl',
                        '--width','1727','--height','2428','--origin','0','0','--out','replay.png',
                        '--report',str(out/f'{name}_seed{seed}.json')],cwd=d,check=True,
                       env=dict(os.environ,PYTHONHASHSEED=str(seed)),stdout=subprocess.DEVNULL)
        assert (d/'replay.png').read_bytes()==(folder/'final.png').read_bytes()
    print(name,seed,'PASS',flush=True)
