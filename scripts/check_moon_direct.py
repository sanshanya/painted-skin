"""Verify event budgets, order and independent replay of the selected candidate."""
from pathlib import Path
import json, tempfile, shutil, subprocess, sys
root=Path(__file__).resolve().parents[1]
dest=root/'reports/moon_direct'
def load(version):
    return list(map(json.loads,(root/'runs'/version/'events.jsonl').read_text().splitlines()))
def structure(e):
    return (e['id'],e['op'],e['layer'],e.get('preset'),len(e.get('control_points',[])))
def check(version):
    baseline=load('Moon_R9')
    current=load(version)
    assert list(map(structure,current))==list(map(structure,baseline))
    for e in current:
        if e['op']=='stroke':
            assert all(p>0 for x,y,p,t in e['samples'])
            assert all(a[3]<b[3] for a,b in zip(e['samples'],e['samples'][1:]))
    with tempfile.TemporaryDirectory() as name:
        d=Path(name)
        for path in ['src','presets']:shutil.copytree(root/path,d/path)
        (d/'replay').mkdir()
        shutil.copy(root/'replay/replay.py',d/'replay')
        shutil.copy(root/'runs'/version/'events.jsonl',d)
        subprocess.run([sys.executable,'-B','replay/replay.py','--events','events.jsonl',
                        '--width','1727','--height','2428','--origin','0','0','--out','replay.png',
                        '--report',str(dest/(version+'_cold.json'))],cwd=d,check=True)
        assert (d/'replay.png').read_bytes()==(root/'runs'/version/'final.png').read_bytes()
    print(version,'verified',sum(len(e.get('control_points',[])) for e in current),'controls')
if __name__=='__main__':
    for version in ('Moon_R10','Moon_R11'):check(version)
