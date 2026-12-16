"""Independent audit of a Moon candidate against its base and the reference.

Read-only: never edits runs/ or reference/. Produces JSON + a review board.
Usage: python3 -B scripts/moon_audit.py --candidate R64 --base R63 --out reports/moon_audit/r64
"""
import argparse, json, sys
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from moon_regions import features, difference, summarize

AREAS = {
    '全幅': (0, 0, 1727, 2428),
    '水流全段': (330, 1700, 402, 1908),
    '银饰整体': (345, 1760, 467, 1880),
    '交界': (342, 1758, 384, 1832),
    '暗面': (356, 1777, 376, 1805),
    '上段亮光': (357, 1732, 376, 1777),
    '下游': (341, 1823, 385, 1894),
    '白蝶': (1121, 1759, 1374, 1968), '左前翅': (1153, 1771, 1229, 1853), '右前翅': (1229, 1781, 1366, 1857),
    '左后翅': (1129, 1853, 1220, 1903), '右后翅': (1220, 1857, 1312, 1960), '翅根': (1206, 1832, 1248, 1881),
    '手背上下文': (1070, 1690, 1400, 1990),
}
PROFILE_BOX = {'water': (330, 1700, 467, 1908), 'butterfly': (1100, 1690, 1400, 1990)}

def load(name):
    p = ROOT / 'reference/source.jpg' if name == 'ref' else ROOT / 'runs' / f'Moon_{name}' / 'final.png'
    return Image.open(p).convert('RGB')

def rgb_metrics(ref, im, box):
    x, y, u, v = box
    a = np.asarray(ref)[y:v, x:u].astype(np.float32)
    b = np.asarray(im)[y:v, x:u].astype(np.float32)
    d = b - a
    ad = np.abs(d)
    gray = cv.cvtColor(b.astype(np.uint8), cv.COLOR_RGB2GRAY).astype(np.float32)
    lap = cv.Laplacian(gray, cv.CV_32F, ksize=3)
    gx = cv.Sobel(gray, cv.CV_32F, 1, 0, ksize=3); gy = cv.Sobel(gray, cv.CV_32F, 0, 1, ksize=3)
    hsv = cv.cvtColor(b.astype(np.uint8), cv.COLOR_RGB2HSV)
    return dict(rgb_mae=float(ad.mean()), rgb_p95=float(np.percentile(ad.mean(2), 95)), rgb_max=float(ad.max()),
                bias=[round(float(d[..., c].mean()), 3) for c in range(3)],
                luma_bias=round(float((d @ np.array([.299, .587, .114], np.float32)).mean()), 3),
                sat_mean=float(hsv[..., 1].mean()), grad_mean=float(np.hypot(gx, gy).mean()),
                lap_std=float(lap.std()), rgb_std=float(b.std()))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--candidate', default='R64'); ap.add_argument('--base', default='R63')
    ap.add_argument('--out', default='reports/moon_audit/r64'); ap.add_argument('--profile', default='water', choices=['water', 'butterfly'])
    a = ap.parse_args(); out = ROOT / a.out; out.mkdir(parents=True, exist_ok=True)
    ref, base, cand = load('ref'), load(a.base), load(a.candidate)
    R, B, C = (np.asarray(z).astype(np.float32) for z in (ref, base, cand))
    rep = dict(candidate=a.candidate, base=a.base, areas={})
    # independent error + texture summaries
    fref = features(ref); fbase = features(base); fcand = features(cand)
    for name, box in AREAS.items():
        row = {}
        for tag, im, f in [('base', base, fbase), ('cand', cand, fcand)]:
            m = rgb_metrics(ref, im, box); m['summary'] = summarize(difference(fref, f), box); row[tag] = m
        rep['areas'][name] = row
    # change mask and pixel outcomes vs base
    delta = C - B; dabs = np.abs(delta); ad_ref_c = np.abs(C - R); ad_ref_b = np.abs(B - R)
    ch = dabs.max(2); chref = ad_ref_c.mean(2) - ad_ref_b.mean(2)
    rep['change'] = dict(pixels_any=int((ch > 0).sum()), pixels_gt1=int((ch > 1).sum()), pixels_gt5=int((ch > 5).sum()),
                         pixels_gt20=int((ch > 20).sum()), max_channel=float(ch.max()),
                         improved=int((chref < -0.05).sum()), worsened=int((chref > 0.05).sum()),
                         net_l1_gain=float(-chref.sum()))
    yy, xx = np.nonzero(ch > 0)
    rep['change']['bbox'] = [int(xx.min()), int(yy.min()), int(xx.max()) + 1, int(yy.max()) + 1]
    # changes outside declared water/armlet box? (silver + stream)
    mask_box = np.zeros(ch.shape, bool); bx = PROFILE_BOX[a.profile]; mask_box[bx[1]:bx[3], bx[0]:bx[2]] = True
    rep['change']['outside_box_pixels_gt1'] = int(((ch > 1) & ~mask_box).sum())
    rep['change']['outside_box_max'] = float(ch[~mask_box].max())
    # 16px block regressions vs base (reference error), only blocks with change
    H, W = ch.shape; bs = 16; blocks = []
    for y in range(0, H, bs):
        for x in range(0, W, bs):
            if ch[y:y+bs, x:x+bs].max() <= 0: continue
            e0 = ad_ref_b[y:y+bs, x:x+bs].mean(); e1 = ad_ref_c[y:y+bs, x:x+bs].mean()
            blocks.append(dict(x=x, y=y, base=round(float(e0), 3), cand=round(float(e1), 3), delta=round(float(e1 - e0), 3)))
    blocks.sort(key=lambda b: -b['delta'])
    rep['blocks'] = dict(n=len(blocks), worse=[b for b in blocks if b['delta'] > 0.05][:12], better=[b for b in blocks if b['delta'] < -0.05][:12],
                         worse_count=sum(1 for b in blocks if b['delta'] > 0.05), better_count=sum(1 for b in blocks if b['delta'] < -0.05))
    # mean colors and apparent glaze shift in dark area
    x, y, u, v = AREAS['暗面']; dark = {}
    for tag, im in [('ref', R), ('base', B), ('cand', C)]:
        q = im[y:v, x:u]; dark[tag] = dict(mean=[round(float(q[..., c].mean()), 2) for c in range(3)], std=round(float(q.std()), 2))
    dark['mean_shift_cand_minus_base'] = [round(dark['cand']['mean'][c] - dark['base']['mean'][c], 2) for c in range(3)]
    rep['dark_mean'] = dark
    # save JSON
    (out / 'audit.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    # ---------- review board ----------
    if a.profile == 'water':
        crops = [('① 水流全段（上下文）', (313, 1690, 483, 1925)), ('② 暗面与水膜（40×28 放大）', (350, 1768, 392, 1814)),
                 ('③ 上沿亮光 / 交界', (344, 1734, 396, 1792)), ('④ 下沿与尾部', (336, 1810, 408, 1902))]
    else:
        crops = [('① 手背白蝶（上下文）', (1080, 1710, 1400, 2010)), ('② 左前翅', (1140, 1760, 1235, 1870)),
                 ('③ 右前翅与翅根', (1215, 1770, 1375, 1895)), ('④ 左后翅', (1115, 1840, 1230, 1915)),
                 ('⑤ 右后翅与翅尖', (1210, 1845, 1375, 1980)), ('⑥ 指缝与投影', (1235, 1820, 1360, 1890))]
    W = 1800; pad = 30; gap = 14; cw = (W - 2 * pad - 4 * gap) // 5
    try:
        f_title = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 40)
        f_sub = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 21)
        f_lab = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 19)
    except Exception:
        f_title = f_sub = f_lab = ImageFont.load_default()
    BG = (10, 14, 24); FG = (234, 239, 248); MUT = (148, 160, 180); ACC = (92, 200, 255)
    rows = []
    for title, box in crops:
        ims = []
        for im in (ref, base, cand):
            c = im.crop(box); ims.append(c.resize((cw, int(c.height * cw / c.width)), Image.Resampling.LANCZOS))
        h = ims[0].height
        dc = np.abs(np.asarray(cand.crop(box)).astype(np.float32) - np.asarray(ref.crop(box)).astype(np.float32)).mean(2)
        dimg = Image.fromarray(np.clip(dc * 8, 0, 255).astype(np.uint8)).convert('RGB').resize((cw, h), Image.Resampling.LANCZOS)
        dd = np.abs(np.asarray(cand.crop(box)).astype(np.float32) - np.asarray(base.crop(box)).astype(np.float32)).mean(2)
        dimg2 = Image.fromarray(np.clip(dd * 16, 0, 255).astype(np.uint8)).convert('RGB').resize((cw, h), Image.Resampling.LANCZOS)
        rows.append((title, ims + [dimg, dimg2], h))
    Htot = 178 + sum(h + 58 for _, _, h in rows) + 30
    board = Image.new('RGB', (W, Htot), BG); dr = ImageDraw.Draw(board)
    dr.text((pad, 24), f'{a.candidate} 独立复核  ·  原画 vs {a.base} vs {a.candidate}', font=f_title, fill=FG)
    dr.text((pad, 82), '程序只做测量与并排对照；结论由大模型看图判断。第 4 列 = |候选−原画|×8；第 5 列 = |候选−基线|×16（改动热图）。', font=f_sub, fill=MUT)
    labs = ['原画 reference', f'基线 {a.base}', f'候选 {a.candidate}', '|候选−原画| ×8', f'|{a.candidate}−{a.base}| ×16']
    y = 130
    for title, ims, h in rows:
        dr.text((pad, y), title, font=f_lab, fill=ACC); y += 32
        for i, im in enumerate(ims):
            xx = pad + i * (cw + gap); board.paste(im, (xx, y))
        y += h + 26
    board.save(out / 'review_board.png')
    # print compact summary
    for name in AREAS:
        b, c = rep['areas'][name]['base'], rep['areas'][name]['cand']
        print(f"{name:8s} rgb {b['rgb_mae']:.3f}->{c['rgb_mae']:.3f}  detail {b['summary']['detail']:.3f}->{c['summary']['detail']:.3f}  miss {b['summary']['miss']}->{c['summary']['miss']} extra {b['summary']['extra']}->{c['summary']['extra']} noisy {b['summary']['noisy']}->{c['summary']['noisy']}  lap {b['lap_std']:.2f}->{c['lap_std']:.2f} sat {b['sat_mean']:.1f}->{c['sat_mean']:.1f}")
    print('change', rep['change']); print('blocks', rep['blocks']['n'], 'worse', rep['blocks']['worse_count'], 'better', rep['blocks']['better_count'], 'top worse', rep['blocks']['worse'][:3]); print('dark', rep['dark_mean'])

if __name__ == '__main__': main()
