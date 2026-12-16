"""Assemble ML experiment metrics: CV ranking, baselines, permutation importance, actual single-edit gains."""
import json, sys
from pathlib import Path
import numpy as np, torch
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
import lead_ai_model as M
rows, X, y = M.load_rows(ROOT / 'reports/moon_lead_ai/trials.json'); Z = M.transform(X); yl = np.log1p(y)
d = np.load(ROOT / 'reports/moon_lead_ai/model/oof.npz'); pred = d['pred_all']; oof = d['oof']
edit = np.array([bool(r['values']) for r in rows]); Xk = M.KEYS
def rank(a): return np.argsort(np.argsort(a)).astype(float)
def sp(a, b): return float(np.corrcoef(rank(a), rank(b))[0, 1])
def ndcg(y, p, k):
    order = np.argsort(-p)[:k]; rel = y[order]; disc = 1 / np.log2(np.arange(2, k + 2))
    ideal = np.sort(y)[::-1][:k]; return float((rel * disc).sum() / (ideal * disc).sum())
def metrics(score, pool=edit):
    s = np.where(pool, score, -1e18); out = {}
    for k in [8, 16, 32, 48, 64, 96, 128]:
        o = np.argsort(-s)[:k]; top = set(np.argsort(-y)[:k].tolist())
        out[str(k)] = dict(mean_reward=float(y[o].mean()), pos_frac=float((y[o] > 0).mean()), topk_overlap=float(len(set(o.tolist()) & top) / k), ndcg=ndcg(y, s, k))
    return out
res = {'n_trials': len(y), 'n_editable': int(edit.sum()), 'n_positive': int((y > 0).sum()), 'n_features': len(Xk), 'features': Xk,
       'cv': {'scheme': 'leave-one-stage-out (12 stage groups), 3-seed MLP ensemble per fold', 'spearman_oof_all': sp(yl, oof), 'spearman_oof_editable': sp(yl[edit], oof[edit])},
       'ranking': {}, 'permutation_importance': {}}
for name, sc in [('MLP (OOF, stage-held-out)', oof), ('Ridge (OOF, stage-held-out)', None), ('energy = E[err^2]*mass', X[:, Xk.index('energy')]), ('total = E[|err|]*mass', X[:, Xk.index('total')]), ('bias*mass', X[:, Xk.index('bias')] * X[:, Xk.index('mass')]), ('error = E[|err|]', X[:, Xk.index('error')]), ('oracle (true reward)', y)]:
    if sc is None: continue
    res['ranking'][name] = {'spearman_editable': sp(yl[edit], sc[edit]), **metrics(sc)}
# ridge OOF for reference
stages = np.array([int(r['features']['stage']) for r in rows]); lin = np.zeros(len(y))
for st in sorted(set(stages.tolist())):
    va = stages == st; tr = ~va; Ztr, Zva = Z[tr], Z[va]; mu, sd = M.fit_scaler(Ztr); Ztr = (Ztr - mu) / sd; Zva = (Zva - mu) / sd
    A = np.c_[np.ones(len(Ztr)), Ztr]; w = np.linalg.solve(A.T @ A + 10 * np.eye(A.shape[1]), A.T @ yl[tr]); lin[va] = np.c_[np.ones(len(Zva)), Zva] @ w
res['ranking']['Ridge (OOF, stage-held-out)'] = {'spearman_editable': sp(yl[edit], lin[edit]), **metrics(lin)}
# permutation importance on full-data model (in-sample), 8 repeats
ck = torch.load(ROOT / 'reports/moon_lead_ai/model/mlp_ensemble.pt', weights_only=False); mu, sd = ck['mu'], ck['sd']; Zs = (Z - mu) / sd
base = sp(yl, pred); rng = np.random.RandomState(7); imp = {}
for i, k in enumerate(Xk):
    drops = []
    for _ in range(8):
        Zp = Zs.copy(); Zp[:, i] = rng.permutation(Zp[:, i]); drops.append(base - sp(yl, M.predict_ensemble(ck['states'], Zp)))
    imp[k] = round(float(np.mean(drops)), 4)
res['permutation_importance'] = dict(sorted(imp.items(), key=lambda kv: -kv[1]))
res['full_model_spearman_insample'] = base
# single-edit actual gains
ref = np.asarray(Image.open(ROOT / 'reference/source.jpg').convert('RGB')).astype(np.float32); baseim = np.asarray(Image.open(ROOT / 'runs/Moon_R55/final.png').convert('RGB')).astype(np.float32)
m0 = float(np.abs(baseim - ref).mean() / 255); by = {r['id']: r for r in rows}; gain = {}
for p in (ROOT / 'runs/LeadAI_single').iterdir():
    if (p / 'final.png').exists():
        im = np.asarray(Image.open(p / 'final.png').convert('RGB')).astype(np.float32); gain[p.name] = {'actual_delta_mae': (m0 - float(np.abs(im - ref).mean() / 255)), 'proxy_reward': by[p.name]['reward'], 'stage': int(by[p.name]['features']['stage']), 'values': list(by[p.name]['values'])}
g = np.array([v['actual_delta_mae'] for v in gain.values()]); pr = np.array([v['proxy_reward'] for v in gain.values()])
res['single_edit_actual'] = {'n': len(gain), 'positive': int((g > 0).sum()), 'min': float(g.min()), 'max': float(g.max()), 'sum': float(g.sum()), 'mean': float(g.mean()), 'spearman_actual_vs_proxy': sp(g, pr), 'pearson_log_actual_vs_log_proxy': float(np.corrcoef(np.log1p(g * 1e6), np.log1p(pr))[0, 1])}
# top-96 edit composition
top = np.argsort(-np.where(edit, pred, -1e18))[:96]; comp = {'stages': {}, 'value_types': {}, 'layers': {}}
for i in top:
    r = rows[i]; comp['stages'][str(int(r['features']['stage']))] = comp['stages'].get(str(int(r['features']['stage'])), 0) + 1
    vt = '+'.join(sorted(r['values'])); comp['value_types'][vt] = comp['value_types'].get(vt, 0) + 1
    ly = r['id'].split('_')[0] if r['id'].startswith('R') else 's-series'; comp['layers'][ly] = comp['layers'].get(ly, 0) + 1
res['top96_composition'] = comp
res['top96_ids'] = [rows[i]['id'] for i in top]
(ROOT / 'reports/moon_lead_ai/metrics_ai.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
print('CV', res['cv']); print('perm top', list(res['permutation_importance'].items())[:12]); print('single', res['single_edit_actual']); print('comp', comp)
print('\nranking summary:')
for n, v in res['ranking'].items(): print(f"{n:34s} sp {v['spearman_editable']:.3f} k32 mr {v['32']['mean_reward']:.0f} ndcg {v['32']['ndcg']:.2f} k96 mr {v['96']['mean_reward']:.0f} ndcg {v['96']['ndcg']:.2f}")
