"""Batch-render top-K learned / rule edit candidates on top of R55."""
import json, sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
from lead_ai_apply import load_trials, apply_edits, render, BASE
from src.engine import read_events_jsonl

KEYS = ['mass','coverage','peak','length','diameter','opacity','guide','stage','soft','area','ink','error','tone',
        'bias','cast','coherent','change','texture','contrast','light','horizontal','vertical','coarse','local',
        'total','energy','pressure']

def build_plan():
    rows = load_trials(); d = np.load(ROOT / 'reports/moon_lead_ai/model/oof.npz')
    pred = d['pred_all']; y = d['y']
    X = np.array([[r['features'][k] for k in KEYS] for r in rows], float)
    edit = np.array([bool(r['values']) for r in rows])
    scores = {
        'mlp': pred,
        'energy': X[:, KEYS.index('energy')],
        'total': X[:, KEYS.index('total')],
        'bias': X[:, KEYS.index('bias')] * X[:, KEYS.index('mass')],
        'oracle': y,
    }
    plan = []
    for name, sc in scores.items():
        for k in ([8, 12, 16] if name in ('mlp', 'energy', 'oracle') else [8, 12]):
            order = np.argsort(-np.where(edit, sc, -1e18))[:k]
            plan.append((f'LeadAI_{name}{k}', [(rows[i]['id'], rows[i]['values']) for i in order]))
    return plan

def work(item):
    name, edits = item
    t0 = time.time()
    events = read_events_jsonl(BASE / 'events.jsonl')
    ev, changed = apply_edits(events, edits)
    render(ev, ROOT / 'runs' / ('Moon_' + name), version='Moon_' + name,
           extra_meta={'edits': [u for u, _ in edits], 'stage': 'AI ranker vs rule, same budget'})
    return name, round(time.time() - t0, 1)

if __name__ == '__main__':
    plan = build_plan()
    for name, edits in plan:
        print(name, len(edits), [u for u, _ in edits], flush=True)
    with ProcessPoolExecutor(max_workers=5) as ex:
        for r in ex.map(work, plan):
            print('done', r, flush=True)
