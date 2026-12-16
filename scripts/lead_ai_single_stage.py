"""Single-edit full-canvas verification of the final stage-model top-192 selection."""
import sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
from lead_ai_apply import load_trials, apply_edits
from src.engine import read_events_jsonl, replay_events
from PIL import Image
def work(item):
    uid, vals = item; dest = ROOT / 'runs' / 'LeadAI_single_stage' / uid
    if (dest / 'final.png').exists(): return uid, 0.0
    t0 = time.time(); events = read_events_jsonl(ROOT / 'runs/Moon_R55/events.jsonl'); ev, ch = apply_edits(events, [(uid, vals)]); dest.mkdir(parents=True, exist_ok=True)
    rgba = replay_events(1727, 2428, (0.0, 0.0), ev); Image.fromarray(rgba, mode='RGBA').save(dest / 'final.png')
    return uid, round(time.time() - t0, 1)
if __name__ == '__main__':
    rows = load_trials(); d = np.load(ROOT / 'reports/moon_lead_ai/model_stage/oof.npz'); pred = d['pred_all']; edit = np.array([bool(r['values']) for r in rows])
    order = np.argsort(-np.where(edit, pred, -1e18))[:192]
    plan = [(rows[i]['id'], rows[i]['values']) for i in order]
    with ProcessPoolExecutor(max_workers=6) as ex:
        for r in ex.map(work, plan): print('done', r, flush=True)
