"""Budget sweep: MLP around the knee, plus rule baselines at matched budgets."""
import sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
from lead_ai_apply import load_trials, apply_edits, render
from src.engine import read_events_jsonl
KEYS = ['mass','coverage','peak','length','diameter','opacity','guide','stage','soft','area','ink','error','tone','bias','cast','coherent','change','texture','contrast','light','horizontal','vertical','coarse','local','total','energy','pressure']
def plan():
    rows = load_trials(); d = np.load(ROOT / 'reports/moon_lead_ai/model/oof.npz'); pred = d['pred_all']; y = d['y']
    X = np.array([[r['features'][k] for k in KEYS] for r in rows], float); edit = np.array([bool(r['values']) for r in rows])
    scores = {'mlp': pred, 'energy': X[:, KEYS.index('energy')], 'total': X[:, KEYS.index('total')], 'bias': X[:, KEYS.index('bias')] * X[:, KEYS.index('mass')], 'oracle': y}
    out = []
    for name, ks in [('mlp', [72, 80, 88, 104, 112, 120]), ('energy', [24, 48, 96, 128]), ('total', [24, 48, 64, 96, 128]), ('bias', [24, 48, 64, 96]), ('oracle', [96, 128])]:
        for k in ks:
            order = np.argsort(-np.where(edit, scores[name], -1e18))[:k]
            out.append((f'X4_{name}{k}', [(rows[i]['id'], rows[i]['values']) for i in order]))
    return out
def work(item):
    name, edits = item; t0 = time.time()
    events = read_events_jsonl(ROOT / 'runs' / 'Moon_LeadX4' / 'events.jsonl')
    ev, ch = apply_edits(events, edits, base_version='Moon_LeadX4', version='Moon_LeadAI_' + name)
    render(ev, ROOT / 'runs' / ('Moon_LeadAI_' + name), version='Moon_LeadAI_' + name, extra_meta={'edits': [u for u, _ in edits], 'base': 'X4', 'stage': 'budget sweep'})
    return name, round(time.time() - t0, 1)
if __name__ == '__main__':
    with ProcessPoolExecutor(max_workers=8) as ex:
        for r in ex.map(work, plan()): print('done', r, flush=True)
