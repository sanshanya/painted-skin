"""Larger-budget MLP/rule edits on R55 and on LeadX4 base."""
import json, sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
from lead_ai_apply import load_trials, apply_edits, render
from src.engine import read_events_jsonl

KEYS = ['mass','coverage','peak','length','diameter','opacity','guide','stage','soft','area','ink','error','tone',
        'bias','cast','coherent','change','texture','contrast','light','horizontal','vertical','coarse','local',
        'total','energy','pressure']

def plan():
    rows = load_trials(); d = np.load(ROOT / 'reports/moon_lead_ai/model/oof.npz'); pred = d['pred_all']; y = d['y']
    X = np.array([[r['features'][k] for k in KEYS] for r in rows], float); edit = np.array([bool(r['values']) for r in rows])
    scores = {'mlp': pred, 'energy': X[:, KEYS.index('energy')], 'oracle': y}
    out = []
    for base in ['R55', 'X4']:
        for name, sc in scores.items():
            ks = [24, 32, 48, 64, 96, 128] if name == 'mlp' else ([32, 64] if name == 'energy' else [32, 64])
            for k in ks:
                order = np.argsort(-np.where(edit, sc, -1e18))[:k]
                out.append((f'{base}_{name}{k}', base, [(rows[i]['id'], rows[i]['values']) for i in order]))
    return out

def work(item):
    name, base, edits = item; t0 = time.time()
    events = read_events_jsonl(ROOT / 'runs' / ('Moon_' + ('LeadX4' if base == 'X4' else base)) / 'events.jsonl')
    ev, ch = apply_edits(events, edits, base_version='Moon_' + base, version='Moon_LeadAI_' + name)
    render(ev, ROOT / 'runs' / ('Moon_LeadAI_' + name), version='Moon_LeadAI_' + name,
           extra_meta={'edits': [u for u, _ in edits], 'base': base, 'stage': 'AI large-budget comparison'})
    return name, round(time.time() - t0, 1)

if __name__ == '__main__':
    p = plan()
    with ProcessPoolExecutor(max_workers=8) as ex:
        for r in ex.map(work, p): print('done', r, flush=True)
