"""Independent R12 branch for Moon R11 -> R12_lead.

Stages (all computed from reference/source.jpg; events remain ordinary libmypaint
strokes replayable from blank):
  1. color re-solve on the visible R11 marks             (Moon_R12a)
  2. local motion alignment of existing marks             (Moon_R12_align)
  3. three fitting steps: position / width / colour       (Moon_R12_fit)
  4. two more colour re-solve passes                      (Moon_R12_color2)
  5. nine soft airbrush tone strokes in the lower-dark ROI (Moon_R12_lead)

The 9-airbrush stage is implemented in moon_tone_probe.py and re-used here.
This branch is deliberately separate from the parallel external runs/Moon_R12..R23.
Usage: python3 -B scripts/moon_r12.py [out_version]
"""
from pathlib import Path
import copy, json, sys, time
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import moon_direct as md
from moon_direct import fit, ROOT
import moon_align as ma
import moon_tone_probe as tone
from paint_moon_next import build

R11 = ROOT / 'runs' / 'Moon_R11'

def load_marks(events):
    vis = {}
    for e in events:
        if e['op'] in ('layer.create', 'layer.update'):
            vis[e['layer']] = e.get('visible', True)
    order = [e['layer'] for e in events if e['op'] == 'layer.create']
    return [fit.Mark(e) for l in order if vis.get(l, True) for e in events
            if e['op'] == 'stroke' and e['layer'] == l]

def render(events, version, parent, stage, out=None, stops=None):
    p, st = build(9)
    p.events = events
    p.version = version
    p.parent_version = parent
    dest = ROOT / 'runs' / (out or version)
    p.render(dest, extra_meta={'stage': stage, 'end_event_counts': st if stops is None else stops})
    return dest

def main(out='Moon_R12_lead_repro'):
    t0 = time.time()
    ref = md.read_image(ROOT / 'reference/source.jpg')
    es = list(map(json.loads, (R11 / 'events.jsonl').read_text().splitlines()))
    # 1. colour re-solve (3 passes)
    marks = load_marks(es)
    before = md.read_image(R11 / 'final.png')
    diff = before - ref
    for _ in range(3):
        md.color_solve(marks, diff)
    cols = {m.e['id']: fit.color(m.c) for m in marks}
    new = []
    for e in es:
        if e['op'] == 'stroke' and e['id'] in cols and cols[e['id']] != e['color']:
            e = dict(e, color=cols[e['id']], parent_version='Moon_R11',
                     tags=e.get('tags', []) + ['r12-color-resolve'])
        new.append(e)
    es = new
    print('stage1 colour', np.abs(md.read_image(render(es, 'Moon_R12a', 'Moon_R11', 'R12a colour re-solve') / 'final.png') - ref).mean() / 255, round(time.time() - t0, 1), flush=True)
    # 2. local motion alignment
    marks = load_marks(es)
    before = md.read_image(ROOT / 'runs' / 'Moon_R12a' / 'final.png')
    ma.align(marks, before, ref)
    by = {m.e['id']: m.e for m in marks}
    new = []
    for e in es:
        if e['op'] == 'stroke' and e['id'] in by:
            ne = dict(by[e['id']], parent_version='Moon_R12a')
            if 'reference-motion' in ne.get('tags', []) and 'r12-refmotion' not in ne.get('tags', []):
                ne['tags'] = ne['tags'] + ['r12-refmotion']
            new.append(ne)
        else:
            new.append(e)
    es = new
    print('stage2 align', np.abs(md.read_image(render(es, 'Moon_R12_align', 'Moon_R12a', 'R12 align pass') / 'final.png') - ref).mean() / 255, round(time.time() - t0, 1), flush=True)
    # 3. width / position / colour fitting
    marks = [fit.Mark(copy.deepcopy(e)) for e in es if e['op'] == 'stroke' and e['layer'] not in ('sketch', 'tones')]
    # preserve layer order for approximate cascade
    marks = load_marks(es)
    for step in range(3):
        fit.iterate(marks, ref, step)
    by = {m.e['id']: m for m in marks}
    new = []; changed = 0
    for e in es:
        if e['op'] == 'stroke' and e['id'] in by:
            m = by[e['id']]; ch = m.changes(); ne = copy.deepcopy(e)
            if ch != [0, 0, 1., e['color']]:
                dx, dy, r, c = ch
                ne['color'] = c; ne['diameter_px'] = round(ne['diameter_px'] * r, 6)
                for key in ('control_points', 'samples'):
                    ne[key] = [[round(x + dx, 3), round(y + dy, 3), q, t] for x, y, q, t in ne[key]]
                ne['tags'] = ne.get('tags', []) + ['r12-fit']; changed += 1
            ne['parent_version'] = 'Moon_R12_align'; new.append(ne)
        else:
            new.append(e)
    es = new
    print('stage3 fit changed', changed, np.abs(md.read_image(render(es, 'Moon_R12_fit', 'Moon_R12_align', 'R12 fit pass') / 'final.png') - ref).mean() / 255, round(time.time() - t0, 1), flush=True)
    # 4. second colour re-solve (2 passes)
    marks = load_marks(es)
    before = md.read_image(ROOT / 'runs' / 'Moon_R12_fit' / 'final.png')
    diff = before - ref
    for _ in range(2):
        md.color_solve(marks, diff)
    by = {m.e['id']: m for m in marks}; new = []; changed = 0
    for e in es:
        if e['op'] == 'stroke' and e['id'] in by:
            m = by[e['id']]; c = fit.color(m.c); ne = copy.deepcopy(e)
            if c != e['color']:
                ne['color'] = c; ne['tags'] = ne.get('tags', []) + ['r12-color2']; changed += 1
            ne['parent_version'] = 'Moon_R12_fit'; new.append(ne)
        else:
            new.append(e)
    es = new
    print('stage4 colour2 changed', changed, np.abs(md.read_image(render(es, 'Moon_R12_color2', 'Moon_R12_fit', 'R12 colour2 pass') / 'final.png') - ref).mean() / 255, round(time.time() - t0, 1), flush=True)
    # 5. lower-dark airbrush tone strokes (deterministic, 9 accepted)
    tone.run(box=(790, 1760, 1100, 2240), n=50, base='Moon_R12_color2', out=out, wmin=110, wmax=220, seed=0)
    print('done', out, round(time.time() - t0, 1), flush=True)

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'Moon_R12_lead_repro')
