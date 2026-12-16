"""Water-streak micro dabs on top of an event stream (Lead branch)."""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, cv2
from moon_detail import components, freeze_samples
from paint_moon_next import build
from moon_clarity import read_image, ROOT
from lead_targeted_taper import make_study

BOXES = {
 'waterL': (1090, 1350, 1240, 1545),
 'waterR': (1535, 1045, 1620, 1518),
}

def dab_stroke(group, layer, diam, length):
    merit, side, mean, axes, loc, strength, glen, width = group
    # principal-axis 3-point short taper
    m = np.asarray(mean, float).reshape(2)
    axis = np.asarray(axes[0], float).reshape(2)
    axis = axis / max(1e-6, np.linalg.norm(axis))
    L = float(max(length, 2.4))
    p = np.array([[m[0]-axis[0]*L/2, m[1]-axis[1]*L/2],
                  [m[0]+axis[0]*L*0.10, m[1]+axis[1]*L*0.10],
                  [m[0]+axis[0]*L/2, m[1]+axis[1]*L/2]])
    q = np.column_stack([p, [.22, .72, .28]]).round(3)
    return dict(id='test', layer=layer, color='#ffffff', diameter_px=float(diam),
                preset='taper', opacity=1.0,
                **freeze_samples(q.tolist(), 'taper', min(3.0, max(1.0, diam*.2))))

def run(base_name, out_name):
    base = list(map(json.loads, (ROOT/'runs'/('Moon_'+base_name)/'events.jsonl').read_text().splitlines()))
    p = make_study(base_name, out_name)
    res0 = cv2.cvtColor(p.ref - p.im, cv2.COLOR_RGB2GRAY)
    for box, (x0, y0, x1, y1) in BOXES.items():
        cap = 12
        cands = []
        for sigma, thr, ma, ml in [(.45, 8, 4, 4), (.65, 5, 6, 5), (.9, 4, 9, 7), (1.3, 2.5, 16, 9)]:
            for g in components(res0, sigma, thr, ma, ml):
                cx, cy = g[2][0]
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    cands.append((g[0], sigma, g))
        cands.sort(key=lambda a: -a[0])
        taken = 0; used = []
        for merit, sigma, g in cands:
            if taken >= cap: break
            cx, cy = g[2][0]
            if any((cx-ux)**2 + (cy-uy)**2 < 4**2 for ux, uy in used): continue
            # candidate variants: short dabs along principal axis
            opts = []
            for d in (1.8, 2.4, 3.0, 3.8):
                for L in (2.5, 4.0, 6.0):
                    opts.append(dab_stroke(g, p.layer, d, L))
            before = len(p.ops)
            p.take(opts, f'水痕高光/暗部 {box}', cost=18)
            if len(p.ops) > before:
                taken += 1; used.append((cx, cy))
        print(box, 'taken', taken, 'total', len(p.ops), flush=True)
    es = []
    for op in p.ops:
        e = dict(op['event']); e.update(freeze_samples(e['control_points'], e['preset'], e.get('sample_step_px', 1.0))); es.append(e)
    pr, st = build(9); pr.events = base + es; pr.version = 'Moon_'+out_name; pr.parent_version = 'Moon_'+base_name
    dest = ROOT/'runs'/('Moon_'+out_name); pr.render(dest, extra_meta={'stage': 'water detail micro dabs'})
    im = read_image(dest/'final.png')
    print(out_name, 'strokes+', len(es), 'MAE', float(np.abs(im-p.ref).mean()/255), flush=True)
    for box, (x0, y0, x1, y1) in BOXES.items():
        print(' ', box, round(float(np.abs(im[y0:y1, x0:x1]-p.ref[y0:y1, x0:x1]).mean()/255), 6), flush=True)

if __name__ == '__main__':
    run(sys.argv[1], sys.argv[2])
