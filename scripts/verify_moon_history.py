"""Recreate the experiment's labels, check edit scopes and verify replay from history."""
import json, tempfile, shutil, subprocess, sys, os
from pathlib import Path
from moon_history import History,targets
from moon_timeline import ROOT,OUT,BASE

def main():
    repo=History(OUT/'history')
    repo.init()
    src,meta=repo.snapshot('R21')
    refit=json.loads((OUT/'refit.json').read_text())
    edit=dict(base=meta['version'],operations=[
        op for op in refit['operations'] if 's0366'<=op.get('id','')<='s0402'])
    repo.commit('forearm','R21','s0402',edit,'重画前臂定形，后续笔触不变')
    (OUT/'forearm.json').write_text(json.dumps(edit,ensure_ascii=False,indent=1)+'\n')
    arm,_=repo.snapshot('forearm')
    assert len(src)==len(arm)
    def payload(e):return {k:v for k,v in e.items() if k not in ['parent_version','seq','t0_ms']}
    assert all(payload(a)==payload(b) for a,b in zip(src[402:],arm[402:]))
    changes=[a['id'] for a,b in zip(src,arm) if payload(a)!=payload(b)]
    assert changes and set(changes)<={e['id'] for e in src[365:402]}
    for n in ['22_time','22_under','23','24','24_light','25','25_light','26','27','28']:
        d=ROOT/'runs'/('Moon_R'+n)
        plan=json.loads((d/'plan.json').read_text())
        parent='R21'
        if n=='28':
            parent='forearm'
            # Fold the tested target revision into this branch without applying it twice.
            plan['operations']=[op for op in plan['operations'] if op not in edit['operations']]
            plan['base']=parent
        repo.commit('R'+n,parent,None,plan,plan.get('notes',n),version='Moon_R'+n)
    saved=repo.resolve('R28')
    assert repo.obj(saved)['parent']==repo.resolve('forearm')
    candidate,run=repo.snapshot('R28')
    direct=ROOT/'runs/Moon_R28'
    original=[json.loads(line) for line in (direct/'events.jsonl').read_text().splitlines()]
    def render_fields(e):return {k:v for k,v in e.items() if k!='parent_version'}
    assert list(map(render_fields,candidate))==list(map(render_fields,original))
    assert len(set(e['id'] for e in candidate))==len(candidate)
    assert all(i==e['seq'] for i,e in enumerate(candidate,1))
    assert run['end_event_counts'][-1]==len(candidate)
    assert all(a['t0_ms']+a.get('samples',[[0]])[-1][-1]<=b['t0_ms'] for a,b in zip(candidate,candidate[1:]))
    for name in ('R21','forearm'):
        repo.render(name,'s0402')
    repo.render('forearm')
    # Rebuild from the stored parent plus edit plans, then cold-replay its event log
    # in directories containing no reference image, saved canvases or plan files.
    final=repo.render('R28')
    assert final.read_bytes()==(direct/'final.png').read_bytes()
    for seed in [0,1]:
        with tempfile.TemporaryDirectory() as name:
            d=Path(name)
            for part in ['src','presets']:shutil.copytree(ROOT/part,d/part)
            (d/'replay').mkdir()
            shutil.copy(ROOT/'replay/replay.py',d/'replay')
            shutil.copy(direct/'events.jsonl',d)
            subprocess.run([sys.executable,'-B','replay/replay.py','--events','events.jsonl',
                            '--width','1727','--height','2428','--origin','0','0','--out','replay.png',
                            '--report',str(OUT/f'R28_seed{seed}.json')],cwd=d,
                           env=dict(os.environ,PYTHONHASHSEED=str(seed)),stdout=subprocess.DEVNULL,check=True)
            assert (d/'replay.png').read_bytes()==final.read_bytes()
    report={'base_goals':len(targets(src)),'branch':saved,'goal':'s0402','revised':changes,
            'unchanged_suffix_events':len(src)-402,'history_png_match':True,'cold_seeds':[0,1]}
    (OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report)
if __name__=='__main__':main()
