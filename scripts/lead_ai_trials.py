"""Estimate edit rewards from real brush footprints (Lead branch).

Adapted from the shared moon_ai trial generator; writes to reports/moon_lead_ai only.
Only the full-canvas replay is authoritative; these rewards are training labels.
"""
import json
import cv2 as cv
import numpy as np
from moon_prune import prepare, fit, read_image
from moon_timeline import ROOT, read_events_jsonl
from moon_detail import weighted_color

OUT = ROOT / 'reports/moon_lead_ai'
OUT.mkdir(exist_ok=True, parents=True)

def gray(a): return cv.cvtColor(a, cv.COLOR_RGB2GRAY)
def band(g): return cv.GaussianBlur(g, (3, 3), .6) - cv.GaussianBlur(g, (21, 21), 4)
def l1(v): return cv.norm(v, cv.NORM_L1)

def describe(m, z, t, alpha):
    """Pre-edit signals only; no labels or post-edit measurements."""
    err = t - z
    mass = alpha.sum()
    def avg(a): return float((alpha * a).sum() / mass)
    diff = gray(err)
    rgb = [avg(err[:, :, i]) for i in range(3)]
    g = gray(t); b = band(g); current = gray(z)
    size = np.abs(err).mean(2)
    gradient = cv.magnitude(cv.Sobel(g, -1, 1, 0), cv.Sobel(g, -1, 0, 1))
    dx = cv.Sobel(current, -1, 1, 0); dy = cv.Sobel(current, -1, 0, 1)
    length = sum(np.hypot(p[0] - q[0], p[1] - q[1]) for p, q in zip(m.e['control_points'], m.e['control_points'][1:]))
    return {k: float(v) for k, v in dict(
        mass=mass, coverage=mass / m.a.sum(), peak=alpha.max(), length=length,
        diameter=m.width, opacity=m.opacity, guide='guide_id' in m.e, stage=int(m.e['stage'][:2]),
        soft=m.e['preset'] == 'airbrush', area=alpha.size, ink=avg(abs(gray(m.before.astype('f')) - m.c.mean())),
        error=avg(size), tone=avg(abs(diff)), bias=np.linalg.norm(rgb), cast=np.ptp(rgb),
        coherent=abs(avg(diff)) / (.01 + avg(abs(diff))), change=avg(abs(b - band(current))),
        texture=avg(abs(b)), contrast=avg(gradient), light=avg(g), horizontal=abs(avg(dx * diff)),
        vertical=abs(avg(dy * diff)), coarse=avg(abs(cv.blur(diff, (17, 17)))),
        local=avg(abs(cv.blur(diff, (5, 5)))), total=avg(size) * mass, energy=avg(size ** 2),
        pressure=avg(alpha)).items()}

def experiment(m, z, t, trans):
    alpha = trans * m.a
    desc = describe(m, z, t, alpha)
    before = m.before.astype('f')
    base = z - (m.c - before) * alpha[:, :, None]
    best = 0.; winner = {}
    dif = z - t
    fine = band(gray(dif))
    base_l = l1(dif) / 3
    base_f = l1(fine)
    base_c = l1(cv.blur(dif, (9, 9))) / 3
    def test(a, ops):
        nonlocal best, winner
        if a.sum() < 5: return
        u = base + (m.c - before) * a[:, :, None]
        col = weighted_color(u, t, a)
        if col is None: return
        for c in [m.c, np.rint(m.c + np.clip(col - m.c, -32, 32))]:
            if not ops and np.array_equal(c, m.c): continue
            d = (u - t) + (c - m.c) * a[:, :, None]
            gain = base_l - l1(d) / 3
            if gain < 10: continue
            detail = base_f - l1(band(gray(d)))
            coarse = base_c - l1(cv.blur(d, (9, 9))) / 3
            reward = gain + 1.65 * detail + .40 * coarse
            if detail < -.10 * gain or coarse < -.23 * gain or reward <= best: continue
            winner = ops.copy()
            if not np.array_equal(c, m.c): winner['color'] = fit.color(c)
            best = reward
    test(alpha, {})
    for scale in (.83, 1.18):
        if m.width * scale < 1: continue
        temp = fit.Mark(dict(m.e, diameter_px=round(m.width * scale, 4)))
        y, x = m.area[0].start - temp.y, m.area[1].start - temp.x
        aa = cv.warpAffine(temp.a, np.float32([[1, 0, -x], [0, 1, -y]]), m.a.shape[::-1], flags=cv.INTER_NEAREST)
        if temp.a.sum() - aa.sum() > 1.: continue
        test(aa * trans, {'diameter_px': temp.width})
    if 'guide_id' not in m.e:
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            aa = cv.warpAffine(m.a, np.float32([[1, 0, dx], [0, 1, dy]]), m.a.shape[::-1], flags=cv.INTER_NEAREST)
            if m.a.sum() - aa.sum() > 1.: continue
            pts = [[round(x + dx, 3), round(y + dy, 3), p, s] for x, y, p, s in m.e['control_points']]
            test(aa * trans, {'control_points': pts})
    return desc, best, winner

def run():
    src = ROOT / 'runs/Moon_R55'
    events = read_events_jsonl(src / 'events.jsonl')
    stack, proxy = prepare(events)
    z = read_image(src / 'final.png'); t = read_image(ROOT / 'reference/source.jpg')
    print('proxy MAE', np.abs(z - proxy).mean(), flush=True)
    above = np.ones(fit.shape, np.float32)
    rows = []
    for layer, group in reversed(stack):
        left = above.copy(); reveal = np.zeros_like(left)
        for m in reversed(group):
            area = m.area; trans = left[area]; weight = trans * m.a
            sy, sx = area
            box = [sx.start, sy.start, sx.stop, sy.stop]
            if m.fixed: reveal[area] += weight
            skip = layer in ('night', 'hand_shadow', 'hand_wings', 'hand_structure') or (sx.start < 475 and sx.stop > 315 and sy.start < 1890 and sy.stop > 1660)
            if not m.fixed and not skip and 9 <= weight.sum() and m.a.size <= 125000:
                features, gain, values = experiment(m, z[area], t[area], trans)
                rows.append(dict(id=m.e['id'], box=box, features=features, reward=round(gain, 3), values=values))
            trans *= 1 - m.a
        above = left + reveal
        print(layer, len(rows), flush=True)
    (OUT / 'trials.json').write_text(json.dumps(rows, ensure_ascii=False, allow_nan=False))
    print('wins', sum(r['reward'] > 100 for r in rows), flush=True)

if __name__ == '__main__':
    run()
