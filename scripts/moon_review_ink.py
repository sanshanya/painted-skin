"""Fit one sparse ink pass to unresolved highlights and dark ridges."""
from moon_review_finish import (ROOT, OUT, fit, read_image, source, lum, cv, np, json, stroke,
                                stream, compile_plan, save_plan, audit, freeze_samples, align, Counter)


def paths(e, gray, residual):
    yield e
    for signal in (gray, gray+1.6*residual):
        q = e
        for _ in range(2):
            p = np.array(align(q, signal))
            if np.max(abs(p[:, :2]-np.array(e['control_points'])[:,:2])) > 5:
                break
            if np.max(abs(p-np.array(q['control_points']))) < .12:
                break
            q = dict(e, **freeze_samples(p.tolist(), 'taper', 1.))
            yield q


def finish():
    im = source('R48')
    ref = read_image(ROOT/'reference/source.jpg')
    gray = cv.GaussianBlur(lum(ref), (3,3), .5)
    residual = gray-lum(im)
    edge = gray-cv.GaussianBlur(gray, (13,13), 2.6)
    es, meta = stream(48)
    last = es[-1]['id']
    ops = []
    counts = Counter()
    lines = []
    for file in ['moon_review.paint','moon_review_ink.paint']:
        lines.extend((ROOT/'scripts'/file).read_text().splitlines())
    for line in lines:
        if line.startswith('@'):
            group = line[2:]
        if not line.startswith('I '):
            continue
        _, ink, d, *points = line.split()
        q = np.array([[*map(float, p.split(',')), .63] for p in points])
        q[[0,-1],2] = .16
        e = stroke('detail21', q, max(1.4, round(float(d)*.85, 2)), 1., 'taper', 1.)
        e.update(color='#'+ink, flow=1., op='stroke')
        best = None
        gain = 0
        for path in paths(e, gray, residual):
            mark = fit.Mark(path)
            z, r, g = im[mark.area], ref[mark.area], edge[mark.area]
            sign = 1 if mark.c.mean()>170 else -1
            a = mark.a
            if (a*g*sign).sum() < 4*a.sum():
                continue
            delta = a[:,:,None]*(mark.c-z)
            weight = .7+np.clip(sign*g/48,0,1)
            diff = r-z
            def dot(x,y):
                return float((x*y*weight[:,:,None]).sum())
            opacity = np.clip(dot(delta,diff)/max(1.,dot(delta,delta)),0,.94)
            if opacity < .12:
                continue
            choice = dict(path, opacity=round(float(opacity),3))
            alpha = fit.Mark(choice).a
            change = (mark.c-z)*alpha[:,:,None]
            value = 2*dot(change,diff)-dot(change,change)
            if value < max(3200, gain, 61*a.sum()):
                continue
            if cv.norm(diff-change,cv.NORM_L1)>cv.norm(diff,cv.NORM_L1)+a.sum()*1.5:
                continue
            if cv.norm(diff-change,cv.NORM_L2SQR)>=cv.norm(diff,cv.NORM_L2SQR):
                continue
            gain = value
            best = (choice, mark.area, change)
        if best:
            e, area, change = best
            im[area] += change
            del e['samples']
            e.update(id=f'R49_{len(ops):04}', group='detail21', tags=[group], intent=group)
            ops.append(dict(op='insert',after=last,event=e))
            last = e['id']
            counts[group] += 1
    print(counts, len(ops), np.abs(im-ref).mean()/255, flush=True)
    (OUT/'ink.json').write_text(json.dumps(ops, ensure_ascii=False))
    audit(compile_plan(es, meta, dict(operations=ops), 'candidate')[0])
    save_plan('R49','R48',ops,'在虹膜、发梢、指环和衣褶的转折处收细线。')


if __name__=='__main__':
    finish()
