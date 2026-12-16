"""Render single-stroke edits for top candidates; measure actual full-canvas gain."""
import json, sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
from lead_ai_apply import load_trials, apply_edits, render, BASE
from src.engine import read_events_jsonl
from PIL import Image

def work(item):
    uid, vals = item
    t0=time.time(); events = read_events_jsonl(BASE / 'events.jsonl'); ev, ch = apply_edits(events, [(uid, vals)])
    dest = ROOT / 'runs' / 'LeadAI_single' / uid; dest.mkdir(parents=True, exist_ok=True)
    rgba = __import__('src.engine', fromlist=['replay_events']).replay_events(1727, 2428, (0.0, 0.0), ev)
    Image.fromarray(rgba, mode='RGBA').save(dest / 'final.png')
    return uid, round(time.time()-t0,1)

if __name__ == '__main__':
    rows = load_trials(); d = np.load(ROOT / 'reports/moon_lead_ai/model/oof.npz'); pred = d['pred_all']; y=d['y']
    edit = np.array([bool(r['values']) for r in rows])
    order = list(np.argsort(-np.where(edit, pred, -1e18))[:24])
    # add oracle top 8
    for i in np.argsort(-y)[:8]:
        if i not in order: order.append(int(i))
    plan = [(rows[i]['id'], rows[i]['values']) for i in order]
    with ProcessPoolExecutor(max_workers=8) as ex:
        for r in ex.map(work, plan): print('done', r, flush=True)
