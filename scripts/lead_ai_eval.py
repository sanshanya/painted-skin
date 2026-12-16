"""Evaluate AI edit candidates against R55/reference; save reports/moon_lead_ai/eval.json."""
import json, sys
from pathlib import Path
import numpy as np, cv2
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
LUMA = np.array([.299, .587, .114], np.float32)
def load(p): return np.asarray(Image.open(p).convert('RGB')).astype(np.float32)
ref = load(ROOT / 'reference/source.jpg')
def canny(a):
    g = cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
    g = cv2.GaussianBlur(g, (5, 5), 1.1)
    return cv2.Canny(g.astype(np.uint8), 45, 100, L2gradient=True)
def dist(e): return cv2.distanceTransform(255 - e, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
er = canny(ref); dr = dist(er); rb = dr <= 3
regions = {'face':(445,413,976,918),'eyes':(449,518,977,627),'raised_hand':(1300,365,1654,1007),'lower_hand':(988,1731,1577,2110),'upper_butterfly':(1243,65,1717,479),'left_cuff':(107,1162,700,1532),'lower_butterfly':(0,1936,434,2448),'robe':(678,1353,1437,1782),'hair_top':(420,350,1250,1250),'bg_top':(0,0,1727,360),'bg_bottom':(0,2000,1727,2428),'waterL':(1090,1350,1240,1545),'waterR':(1535,1045,1620,1518),'hand_butterfly':(1120,1755,1395,1995),'silver_ornament':(390,1795,455,1850)}
base55 = load(ROOT / 'runs/Moon_R55/final.png'); baseX4 = load(ROOT / 'runs/Moon_LeadX4/final.png')
versions = sorted([p.name[5:] for p in (ROOT / 'runs').glob('Moon_LeadAI_*') if (p / 'final.png').exists()])
out = {}
for v in ['R55', 'LeadX4'] + versions:
    im = base55 if v == 'R55' else (baseX4 if v == 'LeadX4' else load(ROOT / 'runs' / ('Moon_' + v) / 'final.png'))
    base = baseX4 if ('_X4_' in v or v.startswith('X4_')) else base55
    d = im - ref; err = np.abs(d).mean(2); dl = d @ LUMA
    e = canny(im); de = dist(e); P = float((rb[e > 0]).mean()); R = float((de[er > 0] <= 3).mean()); F = 2 * P * R / (P + R)
    ms = {}
    for s in [5, 9, 17, 33, 65]:
        bd = cv2.blur(d, (s, s)); ms[str(s)] = float(np.abs(bd).mean() / 255)
    hp = {}
    for s in [1, 2, 4]:
        rh = ref - cv2.GaussianBlur(ref, (0, 0), s); ih = im - cv2.GaussianBlur(im, (0, 0), s)
        hp[str(s)] = {'ratio': float(np.sqrt((ih ** 2).mean()) / np.sqrt((rh ** 2).mean())), 'corr': float(np.corrcoef(ih.ravel(), rh.ravel())[0, 1])}
    dd = base - ref
    ch = np.abs(im - base).max(2)
    # >1L changed; signed bias by ROI
    roi = {k: float(np.abs(d[y0:y1, x0:x1]).mean() / 255) for k, (x0, y0, x1, y1) in regions.items()}
    # block deltas vs R55 (64px blocks, 32 stride)
    blocks = []
    for yy in range(0, 2428 - 63, 32):
        for xx in range(0, 1727 - 63, 32):
            b0 = float(np.abs(dd[yy:yy+64, xx:xx+64]).mean() / 255); b1 = float(err[yy:yy+64, xx:xx+64].mean() / 255)
            blocks.append((b1 - b0, xx, yy, b0, b1))
    blocks.sort(reverse=True)
    out[v] = {'mae': float(err.mean() / 255), 'mae255': float(err.mean()), 'P': P, 'R': R, 'F1': F, 'canny': int((e > 0).sum()),
              'multiscale_mae255': {k: round(x * 255, 3) for k, x in ms.items()}, 'highpass': hp,
              'roi_mae255': {k: round(x * 255, 3) for k, x in roi.items()},
              'changed_px_gt1': int((ch > 1).sum()), 'changed_frac': float((ch > 1).mean()),
              'over250': int(((im @ LUMA) > 250).sum()), 'lap_std': float(cv2.Laplacian(cv2.cvtColor(im.astype(np.uint8), cv2.COLOR_RGB2GRAY), cv2.CV_64F).std()),
              'top_worse_blocks': [{'x': x, 'y': y, 'delta_mae255': round(de_, 3), 'base': round(b0 * 255, 2), 'new': round(b1 * 255, 2)} for de_, x, y, b0, b1 in blocks[:12]],
              'top_better_blocks': [{'x': x, 'y': y, 'delta_mae255': round(de_, 3)} for de_, x, y, b0, b1 in blocks[-8:]]}
    print(f"{v:18s} MAE {out[v]['mae']:.6f} F1 {F:.4f} P {P:.4f} R {R:.4f} | ch>1 {out[v]['changed_px_gt1']} | over250 {out[v]['over250']} | lap {out[v]['lap_std']:.3f}", flush=True)
(ROOT / 'reports/moon_lead_ai/eval.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
