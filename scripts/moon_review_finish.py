"""Select whole, single-colour finishing strokes against the live R47 composite."""
from collections import Counter
from moon_review_fit import (ROOT, OUT, fit, read_image, source, lum, band, cv, np, json,
                             stream, compile_plan, save_plan, audit, freeze_samples)
from moon_detail import stroke, weighted_color
from moon_linework import align
from src.brush_limits import rebuild


def proposals(kind, ink, diameter, points, gray):
    air = kind == 'A'
    q = np.array([[*map(float, p.split(',')), .95 if air else .77] for p in points])
    q[[0, -1], 2] = .42 if air else .19
    step, tool = (2.7, 'airbrush') if air else (1.1, 'taper')
    e = stroke('detail21', q, diameter, step, tool, 1.)
    e.update(color='#'+ink.lower(), op='stroke', flow=1.)
    if air:
        e['dabs_per_actual_radius'] = 10.
    options = [e]
    if kind == 'I':
        pts = np.array(e['control_points'])
        moved = np.array(align(e, gray))
        if np.max(abs(pts - moved)) > .15:
            for w in (1., .5):
                path = (pts+w*(moved-pts)).round(3).tolist()
                options.append(dict(e, **freeze_samples(path, tool, step)))
    for base in options:
        for ratio, opacity in ((.78, .85), (1., .51), (1.12, .95)):
            yield dict(base, diameter_px=max(1., round(diameter*ratio, 3)), opacity=opacity)


def choose(im, goal):
    gray = cv.GaussianBlur(lum(goal), (5, 5), .7)
    k = np.ones((9, 9), np.uint8)
    smooth = 1/(1+((cv.dilate(gray,k)-cv.erode(gray,k))/15)**2)
    for line in (ROOT/'scripts/moon_review.paint').read_text().splitlines():
        if not line.strip() or line.startswith(';'):
            continue
        if line.startswith('@'):
            group = line[1:].strip()
            continue
        kind, ink, d, *points = line.split()
        threshold = {'I': 950, 'T': 3800, 'A': 6500}[kind]
        best = None
        for e in proposals(kind, ink, float(d), points, gray):
            mark = fit.Mark(e)
            a, z, r, f = mark.a, im[mark.area], goal[mark.area], smooth[mark.area]
            c = weighted_color(z, r, a)
            if c is None:
                continue
            target = band(lum(r))*(1-.7*f)

            def cost(v):
                g = band(lum(v))
                diff = v-r
                return (cv.norm(diff, cv.NORM_L1)+.002*cv.norm(diff, cv.NORM_L2SQR)
                        +cv.norm((g-target)*(2+4*f), cv.NORM_L1)
                        +6*cv.norm(g*f, cv.NORM_L1))

            before = cost(z)
            area = mark.area
            palette = mark.c
            bias = np.clip(c-palette, -36, 36)
            for color in (palette+bias, palette+.35*bias):
                color = np.rint(color)
                pred = z+(color-z)*a[:,:,None]
                gain = before-cost(pred)
                if gain > threshold and cv.norm(pred-r, cv.NORM_L1) < cv.norm(z-r, cv.NORM_L1):
                    best = (dict(e, color=fit.color(color)), area, pred)
                    threshold = gain
        if best:
            e, area, pred = best
            rebuild(e)
            im[area] = pred
            del e['samples']
            yield group, e


def main():
    es, meta = stream(47)
    last = es[-1]['id']
    im = source('R47')
    ref = read_image(ROOT/'reference/source.jpg')
    ops = []
    counts = Counter()
    for i, (group, e) in enumerate(choose(im, cv.GaussianBlur(ref, (3, 3), .56))):
        e.update(id=f'R48_{i:04}', group='detail21', tags=[group], intent=group)
        ops.append(dict(op='insert', after=last, event=e))
        last = e['id']
        counts[group] += 1
    print(counts, np.abs(im-ref).mean()/255, flush=True)
    (OUT/'finish.json').write_text(json.dumps(ops, ensure_ascii=False))
    audit(compile_plan(es, meta, dict(operations=ops), 'candidate')[0])
    save_plan('R48', 'R47', ops, '补足蝶翼、投影、银饰和衣褶的转折与反光，收整眼神。')


if __name__ == '__main__':
    main()
