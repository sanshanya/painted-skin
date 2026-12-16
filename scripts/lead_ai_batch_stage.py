"""Render top-K stage-normalized MLP edits on LeadX4."""
import sys, time
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
from lead_ai_apply import load_trials, apply_edits, render
from src.engine import read_events_jsonl
if __name__ == '__main__':
    rows = load_trials(); d = np.load(ROOT / 'reports/moon_lead_ai/model_stage/oof.npz'); pred = d['pred_all']; edit = np.array([bool(r['values']) for r in rows])
    for k in [24, 32, 48, 64, 80, 96, 112, 128]:
        t0 = time.time(); o = np.argsort(-np.where(edit, pred, -1e18))[:k]; ed = [(rows[i]['id'], rows[i]['values']) for i in o]
        ev, ch = apply_edits(read_events_jsonl(ROOT / 'runs/Moon_LeadX4/events.jsonl'), ed, base_version='Moon_LeadX4', version=f'Moon_LeadAI_X4_smlp{k}')
        render(ev, ROOT / 'runs' / f'Moon_LeadAI_X4_smlp{k}', version=f'Moon_LeadAI_X4_smlp{k}', extra_meta={'edits': [u for u, _ in ed], 'base': 'X4', 'model': 'stage-normalized MLP', 'stage': 'AI ranker vs rule, same budget'})
        print('done', k, round(time.time() - t0, 1), flush=True)
