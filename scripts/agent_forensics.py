"""Read-only forensic error analysis of Moon_R11 vs reference/source.jpg.

Writes only reports/moon_diag/agent_* artifacts. Does not touch runs/, other
reports, or existing scripts. Re-run:  python3 -B scripts/agent_forensics.py
"""
from pathlib import Path
import json
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/moon_diag'
OUT.mkdir(parents=True, exist_ok=True)
REF = ROOT / 'reference/source.jpg'
R11 = ROOT / 'runs/Moon_R11/final.png'
R10 = ROOT / 'runs/Moon_R10/final.png'
R9 = ROOT / 'runs/Moon_R9/final.png'

LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def load(p):
    return np.asarray(Image.open(p).convert('RGB'), np.float32)


def luma(a):
    return a @ LUMA


def mae(a, b):
    return float(np.abs(a - b).mean() / 255.0)


ref = load(REF)
r11 = load(R11)
rgba = np.asarray(Image.open(R11))
alpha_info = dict(min=int(rgba[..., 3].min()), max=int(rgba[..., 3].max()),
                  frac_alpha_lt_255=float((rgba[..., 3] < 255).mean()))
g_ref = cv2.cvtColor(ref.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
g11 = cv2.cvtColor(r11.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
Lr, L11 = luma(ref), luma(r11)
err = r11 - ref
dL = L11 - Lr

res = {}
res['meta'] = dict(ref=str(REF.relative_to(ROOT)), r11=str(R11.relative_to(ROOT)),
                   shape=list(ref.shape), alpha=alpha_info)

# ---------------------------------------------------------------- global
pix_abs = np.abs(err).mean(axis=2)               # per-pixel mean |RGB error|, 0..255
absL = np.abs(dL)
q = [50, 75, 90, 95, 99, 99.9]
res['global'] = dict(
    mae_rgb=mae(ref, r11), mae_rgb_255=float(pix_abs.mean()),
    mae_luma=float(absL.mean() / 255.0), mae_luma_255=float(absL.mean()),
    bias_rgb=[float(x) for x in err.mean(axis=(0, 1))],
    bias_luma=float(dL.mean()), std_luma=float(dL.std()),
    abs_luma_percentiles={str(p): float(np.percentile(absL, p)) for p in q},
    pix_abs_percentiles={str(p): float(np.percentile(pix_abs, p)) for p in q},
    frac_pix_abs_lt={str(t): float((pix_abs < t).mean()) for t in (4, 8, 16, 32, 48, 64, 96)},
    frac_pix_abs_gt={str(t): float((pix_abs > t).mean()) for t in (16, 32, 48, 64, 96, 128)},
)
# error-mass concentration
s = np.sort(absL.ravel())[::-1]
cum = np.cumsum(s) / s.sum()
res['global']['error_mass_top_frac'] = {
    str(f): float(cum[max(0, int(f * len(s)) - 1)]) for f in (0.01, 0.05, 0.10, 0.20, 0.30, 0.50)}
res['global']['mean_abs_rgb_gt_frac'] = None
res['global']['mae_contribution_pct'] = {str(t): float(absL[absL > t].sum() / absL.sum() * 100) for t in (16, 32, 48, 64)}

# ---------------------------------------------------------------- multi-scale bands / HF
def band_stats(sig_lo, sig_hi):
    """RMS energy of octave band [sig_lo, sig_hi] in luma; ref vs R11 + correlation."""
    a = cv2.GaussianBlur(Lr, (0, 0), sig_lo) - cv2.GaussianBlur(Lr, (0, 0), sig_hi)
    b = cv2.GaussianBlur(L11, (0, 0), sig_lo) - cv2.GaussianBlur(L11, (0, 0), sig_hi)
    ra, rb = float(np.sqrt((a * a).mean())), float(np.sqrt((b * b).mean()))
    corr = float(np.corrcoef(a.ravel()[::7], b.ravel()[::7])[0, 1])
    return dict(ref_rms=ra, r11_rms=rb, ratio=rb / ra, corr=corr,
                energy_ratio=float((b * b).mean() / (a * a).mean()))


res['bands'] = {
    'band_0.5_1px': band_stats(0.5, 1.0),
    'band_1_2px': band_stats(1.0, 2.0),
    'band_2_4px': band_stats(2.0, 4.0),
    'band_4_8px': band_stats(4.0, 8.0),
    'band_8_16px': band_stats(8.0, 16.0),
    'band_16_32px': band_stats(16.0, 32.0),
}
lap_r = cv2.Laplacian(Lr, cv2.CV_32F, ksize=3)
lap_11 = cv2.Laplacian(L11, cv2.CV_32F, ksize=3)
res['bands']['laplacian_var'] = dict(ref=float(lap_r.var()), r11=float(lap_11.var()),
                                     ratio=float(lap_11.var() / lap_r.var()))
res['bands']['laplacian_corr'] = float(np.corrcoef(lap_r.ravel()[::7], lap_11.ravel()[::7])[0, 1])

# ---------------------------------------------------------------- edges
def canny(g):
    return cv2.Canny(cv2.GaussianBlur(g.astype(np.uint8), (5, 5), 1.1), 45, 100, L2gradient=True)


e_ref = canny(g_ref)
e_11 = canny(g11)
d_ref = cv2.distanceTransform(255 - e_ref, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
d_11 = cv2.distanceTransform(255 - e_11, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
n_ref, n_11 = int((e_ref > 0).sum()), int((e_11 > 0).sum())
edge = {}
for tol in (1, 2, 3, 5, 8):
    rec = float((d_11[e_ref > 0] <= tol).mean())
    prec = float((d_ref[e_11 > 0] <= tol).mean())
    edge[f'tol{tol}'] = dict(recall=rec, precision=prec, f1=2 * prec * rec / (prec + rec))
edge['n_ref_edges'] = n_ref
edge['n_r11_edges'] = n_11
# displacement of reference edge pixels to nearest R11 edge (px)
disp = d_11[e_ref > 0]
edge['refedge_nearest_r11_edge_px'] = {str(p): float(np.percentile(disp, p)) for p in (25, 50, 75, 90, 95)} | {
    'mean': float(disp.mean()), 'frac_gt2': float((disp > 2).mean()), 'frac_gt4': float((disp > 4).mean()),
    'frac_gt8': float((disp > 8).mean())}
# local contrast of reference at edge pixels (gradient magnitude after blur)
def gradmag(g):
    gb = cv2.GaussianBlur(g, (5, 5), 1.0)
    return cv2.magnitude(cv2.Sobel(gb, -1, 1, 0, scale=.125), cv2.Sobel(gb, -1, 0, 1, scale=.125))


gm_ref = gradmag(g_ref)
gm_11 = gradmag(g11)
# polarity: compare blurred luma at ref edge pixel with local mean (sigma 4)
locmean = cv2.GaussianBlur(Lr, (0, 0), 4.0)
pol = Lr - locmean
ys, xs = np.nonzero(e_ref)
vals = pol[ys, xs]
dark = vals < 0
edge['polarity'] = {}
for nm, m in (('dark_line', dark), ('light_line', ~dark)):
    if m.sum() == 0:
        continue
    ee = np.zeros_like(e_ref)
    ee[ys[m], xs[m]] = 255
    dd = cv2.distanceTransform(255 - e_11, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    edge['polarity'][nm] = dict(n=int(m.sum()), recall3=float((dd[ee > 0] <= 3).mean()),
                                recall1=float((dd[ee > 0] <= 1).mean()),
                                mean_grad_ref=float(gm_ref[ys[m], xs[m]].mean()),
                                mean_grad_r11=float(gm_11[ys[m], xs[m]].mean()))
# recall by reference edge strength quartile and by reference luma bin
strength = gm_ref[ys, xs]
qs = np.quantile(strength, [0, .25, .5, .75, 1.0])
edge['recall_by_strength_quartile'] = []
for i in range(4):
    m = (strength >= qs[i]) & (strength <= qs[i + 1] if i == 3 else strength < qs[i + 1])
    edge['recall_by_strength_quartile'].append(dict(q=i + 1, strength_lo=float(qs[i]), strength_hi=float(qs[i + 1]),
                                                     n=int(m.sum()), recall3=float((disp[m] <= 3).mean())))
lv = Lr[ys, xs]
bins = [(0, 60), (60, 100), (100, 140), (140, 180), (180, 215), (215, 256)]
edge['recall_by_ref_luma'] = []
for lo, hi in bins:
    m = (lv >= lo) & (lv < hi)
    if m.sum() == 0:
        continue
    edge['recall_by_ref_luma'].append(dict(lo=lo, hi=hi, n=int(m.sum()), share=float(m.mean()),
                                           recall3=float((disp[m] <= 3).mean())))
# precision by R11 edge luma
l11e = L11[np.nonzero(e_11)]
edge['precision_by_r11_luma'] = []
for lo, hi in bins:
    m = (l11e >= lo) & (l11e < hi)
    if m.sum() == 0:
        continue
    edge['precision_by_r11_luma'].append(dict(lo=lo, hi=hi, n=int(m.sum()), share=float(m.mean()),
                                              precision3=float((d_ref[np.nonzero(e_11)][m] <= 3).mean())))
res['edges'] = edge

# ---------------------------------------------------------------- edge bands (error decomposition)
band_tab = []
for rad in (1, 2, 3, 5, 8, 12):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rad + 1, 2 * rad + 1))
    band = cv2.dilate(e_ref, k) > 0
    frac = float(band.mean())
    m_in = float(absL[band].mean())
    m_out = float(absL[~band].mean())
    mass = float(absL[band].sum() / absL.sum())
    # error density ratio normalized by area
    band_tab.append(dict(radius_px=rad, pixel_share=frac, mae_luma_in=float(m_in / 255), mae_luma_out=float(m_out / 255),
                         in_255=float(m_in), out_255=float(m_out), density_ratio=float(m_in / m_out),
                         error_mass_share=mass, mae_rgb_in=float(np.abs(err[band]).mean() / 255),
                         mae_rgb_out=float(np.abs(err[~band]).mean() / 255)))
res['edge_bands'] = band_tab

# ---------------------------------------------------------------- flat-region noise / texture
flat = (gm_ref < 3.0) & (d_ref > 8)
hp_ref = Lr - cv2.GaussianBlur(Lr, (0, 0), 2.0)
hp_11 = L11 - cv2.GaussianBlur(L11, (0, 0), 2.0)
res['flat_regions'] = dict(
    pixel_share=float(flat.mean()),
    ref_hp_std=float(hp_ref[flat].std()), r11_hp_std=float(hp_11[flat].std()),
    r11_hp_over_ref=float(hp_11[flat].std() / hp_ref[flat].std()),
    mae_luma_flat=float(absL[flat].mean() / 255), bias_luma_flat=float(dL[flat].mean()),
    mae_rgb_flat=float(np.abs(err[flat]).mean() / 255),
    ref_patch_std=float(Lr[flat].std()), r11_patch_std=float(L11[flat].std()),
)

# ---------------------------------------------------------------- local shift probe (tile matchTemplate)
def local_shift_probe(tile=64, search=4, stride=64, min_std=18.0, lam=0.12):
    """For each textured tile of ref, brute-force integer shift <= search px minimizing
    MAE against R11 plus a tiny displacement prior lam*|shift|^2 (px). Reports shift
    statistics and how much tile MAE a pure rigid translation can remove."""
    H, W = Lr.shape
    rows = []
    for y0 in range(search, H - tile - search + 1, stride):
        for x0 in range(search, W - tile - search + 1, stride):
            a = Lr[y0:y0 + tile, x0:x0 + tile]
            if a.std() < min_std:
                continue
            m0 = None
            best = None
            for dy in range(-search, search + 1):
                for dx in range(-search, search + 1):
                    d = float(np.abs(a - L11[y0 + dy:y0 + dy + tile, x0 + dx:x0 + dx + tile]).mean())
                    if dx == 0 and dy == 0:
                        m0 = d
                    score = d + lam * (dx * dx + dy * dy)
                    if best is None or score < best[0]:
                        best = (score, dx, dy, d)
            _, dx, dy, m1 = best
            rows.append((dx, dy, m0, m1, a.std()))
    sh = np.array(rows)
    mag = np.hypot(sh[:, 0], sh[:, 1])
    gain = sh[:, 2] - sh[:, 3]
    return dict(tile=tile, search_px=search, min_tile_std=min_std, prior_lam=lam, n_tiles=int(len(sh)),
                shift_mag_median=float(np.median(mag)), shift_mag_mean=float(mag.mean()),
                shift_mag_p75=float(np.percentile(mag, 75)), shift_mag_p90=float(np.percentile(mag, 90)),
                frac_tiles_shift_ge1=float((mag >= 1).mean()), frac_tiles_shift_ge2=float((mag >= 2).mean()),
                frac_tiles_shift_ge4=float((mag >= 4).mean()),
                mean_abs_dx=float(np.abs(sh[:, 0]).mean()), mean_abs_dy=float(np.abs(sh[:, 1]).mean()),
                mae_before_255=float(sh[:, 2].mean()), mae_after_255=float(sh[:, 3].mean()),
                mae_before=float(sh[:, 2].mean() / 255), mae_after=float(sh[:, 3].mean() / 255),
                explained_frac=float(gain.mean() / max(sh[:, 2].mean(), 1e-9)),
                frac_tiles_mae_improved=float((gain > 0.25).mean()),
                frac_tiles_mae_worsened=float((gain < -0.25).mean()))


res['local_shift_probe'] = local_shift_probe(tile=64, search=4, stride=64)
res['local_shift_probe_32'] = local_shift_probe(tile=32, search=4, stride=32, min_std=22.0)

# ---------------------------------------------------------------- colour / Lab
lab_r = cv2.cvtColor(ref / 255.0, cv2.COLOR_RGB2Lab)
lab_11 = cv2.cvtColor(r11 / 255.0, cv2.COLOR_RGB2Lab)
dLab = lab_11 - lab_r
dE76 = np.sqrt((dLab ** 2).sum(axis=2))
chroma_err = np.sqrt(dLab[..., 1] ** 2 + dLab[..., 2] ** 2)
res['colour'] = dict(
    mean_dE76=float(dE76.mean()), p50=float(np.percentile(dE76, 50)), p90=float(np.percentile(dE76, 90)),
    p95=float(np.percentile(dE76, 95)), p99=float(np.percentile(dE76, 99)),
    mean_abs_dL=float(np.abs(dLab[..., 0]).mean()), mean_abs_da=float(np.abs(dLab[..., 1]).mean()),
    mean_abs_db=float(np.abs(dLab[..., 2]).mean()),
    bias_dL=float(dLab[..., 0].mean()), bias_da=float(dLab[..., 1].mean()), bias_db=float(dLab[..., 2].mean()),
    mean_chroma_err=float(chroma_err.mean()), mean_abs_dL_share=float(np.abs(dLab[..., 0]).mean() / (np.abs(dLab[..., 0]).mean() + chroma_err.mean())),
    chroma_bias=float((np.sqrt(lab_11[..., 1] ** 2 + lab_11[..., 2] ** 2) - np.sqrt(lab_r[..., 1] ** 2 + lab_r[..., 2] ** 2)).mean()),
    ref_chroma_mean=float(np.sqrt(lab_r[..., 1] ** 2 + lab_r[..., 2] ** 2).mean()),
    r11_chroma_mean=float(np.sqrt(lab_11[..., 1] ** 2 + lab_11[..., 2] ** 2).mean()),
)
# luma decile bias / error
bins = np.quantile(Lr, np.linspace(0, 1, 11))
bins[0], bins[-1] = -1, 256
bstat = []
for i in range(10):
    m = (Lr >= bins[i]) & (Lr < bins[i + 1])
    bstat.append(dict(bin=i, lo=float(max(bins[i], 0)), hi=float(bins[i + 1]), pixel_share=float(m.mean()),
                      bias_luma=float(dL[m].mean()), mae_luma=float(absL[m].mean() / 255),
                      mae_rgb=float(np.abs(err[m]).mean() / 255), error_share=float(absL[m].sum() / absL.sum())))
res['luma_bins'] = bstat

# ---------------------------------------------------------------- region table
REGIONS = {
    'full': (0, 0, 1727, 2428),
    'face': (445, 413, 976, 918), 'eyes_L': (455, 520, 640, 630), 'eyes_R': (800, 520, 965, 630),
    'cheek_blush': (560, 690, 850, 840), 'mouth_nose': (690, 750, 800, 820),
    'hair_top': (480, 180, 1090, 560), 'hair_left_bob': (280, 720, 640, 1150),
    'hair_right_strand': (850, 750, 1160, 1260), 'hood_white_left': (60, 200, 470, 900),
    'raised_hand': (1300, 365, 1654, 1007), 'raised_fingers': (1350, 500, 1620, 760),
    'raised_cuff': (1400, 720, 1700, 1000), 'collar_neck': (640, 880, 800, 1040),
    'chest_star': (800, 1110, 930, 1280), 'bodice_white': (500, 1250, 1000, 1680),
    'robe': (678, 1353, 1437, 1782), 'left_cuff': (107, 1162, 700, 1532),
    'lower_hand': (988, 1731, 1577, 2110), 'lower_hand_fingers': (1120, 1810, 1480, 2050),
    'lower_cuff': (1300, 1850, 1700, 2200),
    'upper_butterfly': (1243, 65, 1717, 479), 'upper_butterfly_wing': (1310, 120, 1585, 330),
    'lower_butterfly': (0, 1936, 434, 2428), 'lower_butterfly_wing': (90, 2020, 330, 2300),
    'background_top': (0, 0, 420, 300), 'background_left': (0, 450, 250, 1150),
    'background_bottom': (430, 1900, 1100, 2428), 'background_right': (1600, 950, 1727, 1800),
    'sleeve_left': (140, 1300, 500, 1720), 'arm_left': (300, 1500, 560, 1950),
    'skirt_bottom': (700, 1900, 1300, 2428),
}


def region_stats(name, box):
    x0, y0, x1, y1 = box
    sl = (slice(y0, y1), slice(x0, x1))
    aL, aE = absL[sl], np.abs(err[sl])
    ee = e_ref[sl] > 0
    rec = None
    if ee.sum() > 20:
        rec = float((d_11[sl][ee] <= 3).mean())
    # band energy 1-2 px inside the region
    hf = cv2.GaussianBlur(Lr, (0, 0), 1.0) - cv2.GaussianBlur(Lr, (0, 0), 2.0)
    hf11 = cv2.GaussianBlur(L11, (0, 0), 1.0) - cv2.GaussianBlur(L11, (0, 0), 2.0)
    r1, r2 = float(np.sqrt((hf[sl] ** 2).mean())), float(np.sqrt((hf11[sl] ** 2).mean()))
    gm = gm_ref[sl]
    gm11 = gm_11[sl]
    return dict(box=list(box),
                mae_rgb=float(aE.mean() / 255), mae_luma=float(aL.mean() / 255),
                bias_luma=float(dL[sl].mean()), bias_rgb=[float(v) for v in err[sl].mean(axis=(0, 1))],
                bias_r=float(err[sl][..., 0].mean()), bias_g=float(err[sl][..., 1].mean()), bias_b=float(err[sl][..., 2].mean()),
                error_share_global=float(aL.sum() / absL.sum()), pixel_share=float(aL.size / absL.size),
                canny_recall3=rec, hf_1_2_ratio=r2 / max(r1, 1e-6),
                grad_ratio=float(gm11.mean() / max(gm.mean(), 1e-6)),
                mean_dE76=float(dE76[sl].mean()),
                p95_abs_luma=float(np.percentile(aL, 95)))


res['regions'] = {k: region_stats(k, v) for k, v in REGIONS.items()}

# error density map on 64 px tiles, top tiles for examples
tile = 64
tiles = []
for y0 in range(0, ref.shape[0] - tile + 1, tile):
    for x0 in range(0, ref.shape[1] - tile + 1, tile):
        sl = (slice(y0, y0 + tile), slice(x0, x0 + tile))
        tiles.append((float(absL[sl].mean()), x0, y0, float(pix_abs[sl].mean()), float(dL[sl].mean())))
tiles.sort(reverse=True)
res['top_tiles_abs_luma'] = [dict(x=x, y=y, mae_luma_255=m, mae_rgb_255=mr, bias_luma=b) for m, x, y, mr, b in tiles[:30]]
# coarse 8x8 grid summary for report
gh, gw = 8, 6
grid = []
for gy in range(gh):
    row = []
    for gx in range(gw):
        y0, y1 = gy * ref.shape[0] // gh, (gy + 1) * ref.shape[0] // gh
        x0, x1 = gx * ref.shape[1] // gw, (gx + 1) * ref.shape[1] // gw
        row.append(round(float(absL[y0:y1, x0:x1].mean()), 1))
    grid.append(row)
res['grid_mae_luma_255_8x6'] = grid

(OUT / 'agent_metrics.json').write_text(json.dumps(res, indent=2, ensure_ascii=False) + '\n')

# ================================================================ visualisations
def font(sz):
    try:
        return ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', sz)
    except Exception:
        return ImageFont.load_default()


def save_rgb(arr, name):
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(OUT / name)


# 1) amplified absolute diff, gamma-ish sqrt stretch, downsampled 2x
amp = np.clip(np.abs(err) * 4.0, 0, 255)
save_rgb(amp[::2, ::2], 'agent_absdiff_x4_half.png')
# 2) signed luminance diff (diverging: red = R11 brighter, blue = R11 darker), +-48
dv = np.clip(dL / 48.0, -1, 1)
div = np.zeros_like(ref)
div[..., 0] = np.where(dv > 0, 255 * dv + 20 * (1 - np.abs(dv)), 20 * (1 - np.abs(dv)))
div[..., 1] = 20 * (1 - np.abs(dv)) + 220 * (1 - np.abs(dv))
div[..., 2] = np.where(dv < 0, 255 * (-dv) + 20 * (1 - np.abs(dv)), 20 * (1 - np.abs(dv)))
save_rgb(div[::2, ::2], 'agent_signed_luma_diverging_half.png')
# 3) edge-band error overlay: reference grayscale dim + hot where |dL| high
base = np.stack([Lr * 0.35] * 3, axis=2)
hot = np.clip((absL - 10) / 50.0, 0, 1)[..., None]
overlay = base + hot * np.array([255, 70, 20], np.float32) * 0.9
save_rgb(overlay[::2, ::2], 'agent_error_hot_overlay_half.png')
# 4) contour overlay: ref canny edges white, R11 canny edges cyan, both green
ov = np.zeros_like(ref)
ov[..., 0] = np.where(e_ref > 0, 255, 0)
ov[..., 1] = np.where(e_11 > 0, 255, 0)
ov[..., 2] = np.where(e_11 > 0, 255, 0)
save_rgb(ov[::2, ::2], 'agent_edges_ref_red_r11_cyan_half.png')

# 5) contact sheet: selected crops ref | R11 | |diff| x3
CROPS = [
    ('eyes / lashes', (455, 505, 975, 650)),
    ('raised hand fingers', (1335, 470, 1615, 800)),
    ('lower hand + flower', (1080, 1740, 1510, 2060)),
    ('upper butterfly', (1290, 100, 1600, 350)),
    ('lower butterfly', (60, 1990, 360, 2330)),
    ('collar / necklace', (630, 870, 810, 1045)),
    ('chest star + strap', (790, 1100, 980, 1320)),
    ('robe folds', (760, 1400, 1300, 1700)),
]
cw, ch = 520, 300
sheet = Image.new('RGB', (cw * 3 + 40, (ch + 54) * len(CROPS) + 10), '#10141f')
dr = ImageDraw.Draw(sheet)
fnt = font(20)
for i, (name, (x0, y0, x1, y1)) in enumerate(CROPS):
    y = 10 + i * (ch + 54)
    dr.text((10, y), f'{name}  [{x0},{y0},{x1},{y1}]   ref | R11 | |R11-ref| x3', font=fnt, fill='#e8ecf8')
    for j, im in enumerate([ref, r11, np.abs(err) * 3.0]):
        crop = Image.fromarray(np.clip(im[y0:y1, x0:x1], 0, 255).astype(np.uint8)).resize((cw, ch), Image.Resampling.LANCZOS)
        sheet.paste(crop, (10 + j * (cw + 10), y + 30))
sheet.save(OUT / 'agent_crops_sheet.png')

print('wrote', OUT / 'agent_metrics.json')
print('global', res['global']['mae_rgb'], res['global']['bias_luma'],
      res['edges']['tol3'], res['bands']['band_1_2px'], res['local_shift_probe'])
