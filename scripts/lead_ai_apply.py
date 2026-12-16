"""Apply learned stroke edits to Moon_R55 and render full canvas (Lead AI branch)."""
import copy, json, sys, time
from pathlib import Path
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.engine import read_events_jsonl, write_events_jsonl, replay_events
from src.sampling import freeze_samples

BASE = ROOT / 'runs/Moon_R55'
OUT = ROOT / 'runs'

def load_trials(path=None):
    return json.loads(Path(path or ROOT / 'reports/moon_lead_ai/trials.json').read_text())

def apply_edits(events, edits, base_version='Moon_R55', version='Moon_LeadAI'):
    """edits: list of (row_id, values). Returns deep-copied events."""
    by = {e['id']: e for e in events}
    out = copy.deepcopy(events)
    by2 = {e['id']: e for e in out}
    changed = []
    for uid, vals in edits:
        e = by2[uid]
        if 'color' in vals: e['color'] = vals['color']
        if 'diameter_px' in vals: e['diameter_px'] = float(vals['diameter_px'])
        if 'control_points' in vals:
            cp = [[float(x), float(y), float(p), float(t)] for x, y, p, t in vals['control_points']]
            e['control_points'] = cp
            e.update(freeze_samples(cp, e['preset'], e['sample_step_px']))
        e['parent_version'] = base_version
        changed.append(uid)
    return out, changed

def render(events, dest_dir, version='Moon_LeadAI', extra_meta=None):
    dest = Path(dest_dir); dest.mkdir(parents=True, exist_ok=True)
    write_events_jsonl(dest / 'events.jsonl', events)
    t0 = time.time()
    rgba = replay_events(1727, 2428, (0.0, 0.0), events)
    Image.fromarray(rgba, mode='RGBA').save(dest / 'final.png')
    im = Image.open(dest / 'final.png').convert('RGB')
    im.thumbnail((820, 1153), Image.Resampling.LANCZOS)
    im.save(dest / 'preview.png')
    meta = {'version': version, 'parent_version': 'Moon_R55', 'stroke_count': sum(1 for e in events if e.get('op') == 'stroke'),
            'canvas': {'width': 1727, 'height': 2428}, 'stage': 'AI-guided old-stroke revision', 'replay_seconds': round(time.time() - t0, 3)}
    if extra_meta: meta.update(extra_meta)
    (dest / 'run.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return rgba

if __name__ == '__main__':
    rows = {r['id']: r for r in load_trials()}
    events = read_events_jsonl(BASE / 'events.jsonl')
    uid = sys.argv[1]; name = sys.argv[2]
    r = rows[uid]
    ev, ch = apply_edits(events, [(uid, r['values'])])
    render(ev, OUT / ('Moon_' + name), version='Moon_' + name, extra_meta={'edits': [uid], 'values': r['values']})
    print('done', name, ch)
