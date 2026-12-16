"""Diagnostic probe: append N=40 thin 'taper' strokes along dark residual ridges to
Moon_R11's event stream, cold-replay with libmypaint, and measure MAE change.

Read-only on existing runs. Writes only reports/moon_diag/agent_probe/*.
Re-run:  python3 -B scripts/agent_probe.py
Cold replay alone:  python3 -B replay/replay.py --events reports/moon_diag/agent_probe/events.jsonl \
    --out reports/moon_diag/agent_probe/replay.png --width 1727 --height 2428 --origin 0 0
"""
from pathlib import Path
import json
import subprocess
import sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/moon_diag/agent_probe'
OUT.mkdir(parents=True, exist_ok=True)
LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def load(p):
    return np.asarray(Image.open(p).convert('RGB'), np.float32)


def hexcol(c):
    return '#%02x%02x%02x' % tuple(int(np.clip(round(v), 0, 255)) for v in c)


ref = load(ROOT / 'reference/source.jpg')
r11 = load(ROOT / 'runs/Moon_R11/final.png')
Lr, L11 = ref @ LUMA, r11 @ LUMA
dL = L11 - Lr
g_ref = cv2.cvtColor(ref.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
g11 = cv2.cvtColor(r11.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
er = cv2.Canny(cv2.GaussianBlur(g_ref.astype(np.uint8), (5, 5), 1.1), 45, 100, L2gradient=True)
e11 = cv2.Canny(cv2.GaussianBlur(g11.astype(np.uint8), (5, 5), 1.1), 45, 100, L2gradient=True)

# dark residual ridges: reference dark line where R11 is too bright
sel = (er > 0) & (Lr < 112) & (dL > 20)
grp = cv2.dilate(sel.astype(np.uint8), np.ones((5, 5), np.uint8))
n, labels, stats, cent = cv2.connectedComponentsWithStats(grp, 8)
cands = []
for i in range(1, n):
    ys, xs = np.nonzero((labels == i) & sel)
    if len(xs) < 22 or len(xs) > 900:
        continue
    pts = np.stack([xs, ys], 1).astype(np.float32)
    mu = pts.mean(0)
    u, s, vt = np.linalg.svd(pts - mu, full_matrices=False)
    if s[0] / max(s[1], 1e-3) < 2.2:      # elongated only
        continue
    axis = vt[0]
    t = (pts - mu) @ axis
    length = float(t.max() - t.min())
    if length < 14 or length > 110:
        continue
    energy = float(np.abs(dL[ys, xs]).sum())
    cands.append((energy, i, xs, ys, mu, axis, length))
cands.sort(key=lambda c: -c[0])
# spatially spread: at most one stroke per 48px cell
chosen, seen = [], set()
for c in cands:
    key = (int(c[4][0] // 48), int(c[4][1] // 48))
    if key in seen:
        continue
    seen.add(key)
    chosen.append(c)
    if len(chosen) >= 40:
        break

events = [json.loads(l) for l in (ROOT / 'runs/Moon_R11/events.jsonl').open()]
seq = max(e['seq'] for e in events)
new_events = []
for k, (energy, i, xs, ys, mu, axis, length) in enumerate(chosen):
    pts = np.stack([xs, ys], 1).astype(np.float32)
    t = (pts - mu) @ axis
    nrm = np.array([-axis[1], axis[0]], np.float32)
    nbin = max(4, int(round(length / 2.0)) + 1)
    edges = np.linspace(t.min(), t.max(), nbin + 1)
    centers = []
    for b in range(nbin):
        m = (t >= edges[b]) & (t <= edges[b + 1] if b == nbin - 1 else t < edges[b + 1])
        if m.sum() == 0:
            continue
        centers.append((pts[m].mean(0), float(t[m].mean())))
    centers = np.array([c[0] for c in centers], np.float32)
    # arc-length resample at 1.5 px
    seg = np.linalg.norm(np.diff(centers, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    L = float(cum[-1])
    ns = max(4, int(round(L / 1.5)) + 1)
    ss = np.linspace(0, L, ns)
    px = np.interp(ss, cum, centers[:, 0])
    py = np.interp(ss, cum, centers[:, 1])
    u = ss / max(L, 1e-6)
    pres = 0.52 + 0.40 * np.sin(np.pi * u) ** 0.45
    pres[0] = pres[-1] = 0.42
    samples = [[round(float(x), 3), round(float(y), 3), round(float(p), 4), int(round(s * 7.5))] for x, y, p, s in zip(px, py, pres, ss)]
    cp_idx = np.unique(np.linspace(0, ns - 1, min(4, ns)).round().astype(int))
    cps = [samples[j] for j in cp_idx]
    col = ref[ys, xs].mean(0)
    mean_res = float(np.abs(dL[ys, xs]).mean())
    diam = float(np.clip(2.2 + mean_res / 22.0, 2.4, 4.6))
    seq += 1
    ev = dict(id=f'p{k + 1:04d}', seq=seq, parent_version='Moon_R11_probe', stage='probe', group='glints',
              op='stroke', layer='glints', preset='taper', color=hexcol(col), diameter_px=round(diam, 3),
              opacity=1.0, flow=1.0, t0_ms=2000000.0 + k * 2500.0,
              intent='diagnostic: dark residual ridge, missing thin line', control_points=cps,
              sample_step_px=1.5, tags=['forensic-probe'], samples=samples)
    new_events.append(ev)

ev_path = OUT / 'events.jsonl'
with ev_path.open('w') as f:
    for e in events:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')
    for e in new_events:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')

out_png = OUT / 'replay.png'
cmd = [sys.executable, '-B', str(ROOT / 'replay/replay.py'), '--events', str(ev_path), '--out', str(out_png),
       '--width', '1727', '--height', '2428', '--origin', '0', '0', '--report', str(OUT / 'replay_report.json')]
r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
if r.returncode != 0:
    print(r.stdout[-2000:], r.stderr[-2000:])
    raise SystemExit(1)
probe = load(out_png)
changed = np.any(np.abs(probe - r11) > 0.5, axis=2)
Lp = probe @ LUMA
absL_before, absL_after = np.abs(dL), np.abs(Lp - Lr)
res = dict(
    n_strokes=len(new_events), replay_cold=True,
    replay_command='python3 -B replay/replay.py --events reports/moon_diag/agent_probe/events.jsonl --out reports/moon_diag/agent_probe/replay.png --width 1727 --height 2428 --origin 0 0',
    events_sha256=__import__('hashlib').sha256(ev_path.read_bytes()).hexdigest(),
    mae_before=float(np.abs(r11 - ref).mean() / 255), mae_after=float(np.abs(probe - ref).mean() / 255),
    mae_luma_before=float(absL_before.mean() / 255), mae_luma_after=float(absL_after.mean() / 255),
    changed_pixels=int(changed.sum()), changed_share=float(changed.mean()),
    dark_ridge_absL_before=float(absL_before[sel].mean()), dark_ridge_absL_after=float(absL_after[sel].mean()),
    dark_ridge_mae_before=float(absL_before[sel].mean() / 255), dark_ridge_mae_after=float(absL_after[sel].mean() / 255),
    footprint_absL_before=float(absL_before[changed].mean()) if changed.any() else 0.0,
    footprint_absL_after=float(absL_after[changed].mean()) if changed.any() else 0.0,
    improved_fraction_of_changed=float((absL_after[changed] < absL_before[changed] - 1).mean()) if changed.any() else 0.0,
    strokes=[dict(id=e['id'], color=e['color'], diameter_px=e['diameter_px'], n_samples=len(e['samples']),
                  x0=round(e['samples'][0][0]), y0=round(e['samples'][0][1]),
                  x1=round(e['samples'][-1][0]), y1=round(e['samples'][-1][1])) for e in new_events],
)
# oracle: restore reference high-frequency detail inside r=3 edge band
band = cv2.dilate(er, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))) > 0
detail = ref - cv2.GaussianBlur(ref, (0, 0), 1.6)
res['oracle_hf_transplant_edge_band'] = {}
for w in (0.25, 0.5, 0.75, 1.0):
    cand = np.clip(r11 + w * detail * band[..., None], 0, 255)
    res['oracle_hf_transplant_edge_band'][str(w)] = dict(mae_rgb=float(np.abs(cand - ref).mean() / 255),
                                                          mae_luma=float(np.abs(cand @ LUMA - Lr).mean() / 255))
res['oracle_note'] = 'pixel-domain upper bound, not engine replay; add w*(ref-blur(ref,1.6)) inside 3px ref-edge band'
# region deltas
boxes = {'eyes': (455, 510, 975, 645), 'upper_butterfly': (1290, 100, 1600, 350), 'lower_butterfly': (60, 1990, 360, 2330),
         'collar': (650, 870, 980, 1040), 'lower_hand_flower': (1100, 1760, 1490, 2050), 'hair_left': (280, 720, 640, 1150),
         'hair_right': (850, 750, 1160, 1260), 'raised_hand': (1330, 470, 1620, 800), 'robe': (700, 1380, 1400, 1780)}
res['region_delta'] = {}
for nm, (x0, y0, x1, y1) in boxes.items():
    sl = (slice(y0, y1), slice(x0, x1))
    res['region_delta'][nm] = dict(before=float(absL_before[sl].mean() / 255), after=float(absL_after[sl].mean() / 255),
                                   changed_px=int(changed[sl].sum()))
(OUT / 'probe.json').write_text(json.dumps(res, indent=2, ensure_ascii=False) + '\n')
print(json.dumps({k: v for k, v in res.items() if k not in ('strokes', 'region_delta')}, indent=1))
print(json.dumps(res['region_delta'], indent=1))

# crops
def font(sz):
    try:
        return ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', sz)
    except Exception:
        return ImageFont.load_default()


crops = [('eyes', (455, 505, 975, 650)), ('upper butterfly', (1290, 100, 1600, 350)),
         ('lower butterfly', (60, 1990, 360, 2330)), ('collar', (650, 870, 980, 1040)),
         ('lower hand', (1100, 1760, 1490, 2050))]
cw, ch = 440, 280
sheet = Image.new('RGB', (cw * 3 + 40, (ch + 46) * len(crops) + 8), '#10141f')
dr = ImageDraw.Draw(sheet)
fnt = font(18)
for i, (nm, (x0, y0, x1, y1)) in enumerate(crops):
    y = 6 + i * (ch + 46)
    dr.text((8, y), f'{nm}  ref | R11 | probe (40 taper strokes)', font=fnt, fill='#e8ecf8')
    for j, im in enumerate([ref, r11, probe]):
        crop = Image.fromarray(np.clip(im[y0:y1, x0:x1], 0, 255).astype(np.uint8)).resize((cw, ch), Image.Resampling.LANCZOS)
        sheet.paste(crop, (8 + j * (cw + 8), y + 26))
sheet.save(OUT / 'probe_crops.png')
print('wrote', OUT)
