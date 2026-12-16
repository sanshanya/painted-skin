"""Residual-ridge paint sweep on top of an arbitrary event stream (Lead branch)."""
import sys, json, copy, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, cv2
from PIL import Image
from moon_borders import Study, stroke
from moon_detail import components, curve, freeze_samples
from paint_moon_next import build
from moon_clarity import read_image, ROOT

def make_study(base_name, name):
    p = Study.__new__(Study)
    p.name = name; p.parent = base_name
    p.ref = read_image(ROOT/'reference/source.jpg')
    p.goal = cv2.GaussianBlur(p.ref, (3,3), .58)
    p.im = read_image(ROOT/'runs'/('Moon_'+base_name)/'final.png')
    p.ops = []; p.layer = 'detail21'
    p.last = list(map(json.loads, (ROOT/'runs'/('Moon_'+base_name)/'events.jsonl').read_text().splitlines()))[-1]['id']
    lum = cv2.GaussianBlur(cv2.cvtColor(p.ref, cv2.COLOR_RGB2GRAY), (5,5), 1.)
    from moon_borders import contrast
    p.flat = 1/(1+(np.abs(contrast(p.ref))/5)**2)
    p.flat = cv2.erode(p.flat, np.ones((5,5), np.uint8))
    return p

def render(base_events, p, out_name, notes):
    es = list(base_events)
    for op in p.ops:
        e = dict(op['event'])
        e.update(freeze_samples(e['control_points'], e['preset'], e.get('sample_step_px', 1.0)))
        es.append(e)
    pr, st = build(9); pr.events = es; pr.version = 'Moon_' + out_name; pr.parent_version = 'Moon_' + p.parent
    dest = ROOT/'runs'/('Moon_' + out_name); pr.render(dest, extra_meta={'stage': notes})
    im = read_image(dest/'final.png'); ref = p.ref
    print(out_name, 'strokes+', len(p.ops), 'MAE', float(np.abs(im-ref).mean()/255), flush=True)

def main(base_name, out_name, configs):
    base_events = list(map(json.loads, (ROOT/'runs'/('Moon_'+base_name)/'events.jsonl').read_text().splitlines()))
    p = make_study(base_name, out_name)
    res = cv2.cvtColor(p.ref - p.im, cv2.COLOR_RGB2GRAY)
    for sigma, threshold, minarea, minlength, cap, min_gain, soft in configs:
        batch = sorted(components(res, sigma, threshold, minarea, minlength), key=lambda a: -a[0])
        print(f'cfg {sigma} {threshold}: batch {len(batch)} top {[round(float(g[0])) for g in batch[:4]]}', flush=True)
        start = len(p.ops)
        for grp in batch:
            if len(p.ops) - start >= cap or grp[0] < min_gain: break
            tag = ('提亮' if grp[1] > 0 else '压暗') + f' σ{sigma}'
            p.take(curve(grp, p.layer, soft), tag, cost=min_gain * 3)
        print('  accepted', len(p.ops)-start, 'total', len(p.ops), 'proxy', float(np.abs(p.im-p.ref).mean()/255), flush=True)
    render(base_events, p, out_name, '残差脊线多尺度补画（Lead 自定义 sweep）')

if __name__ == '__main__':
    base, out = sys.argv[1], sys.argv[2]
    cfgs = json.loads(sys.argv[3]) if len(sys.argv) > 3 else [
        (6.0,3,700,90,60,300,True),(4.0,5,450,60,70,250,True),(2.8,9,230,40,80,200,True),
        (1.7,20,100,28,90,180,True),(1.0,38,40,18,100,150,False),(.6,58,25,15,100,150,False)]
    main(base, out, [tuple(c) for c in cfgs])
