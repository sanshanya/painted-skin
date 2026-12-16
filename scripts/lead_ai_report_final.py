"""Final report metrics: stage-normalized MLP CV, permutation importance, single-edit verification."""
import json, sys, os
from pathlib import Path
import numpy as np, torch
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
import lead_ai_model as M
rows, X, y = M.load_rows(ROOT / 'reports/moon_lead_ai/trials.json'); Z = M.transform(X); yl = np.log1p(y); edit = np.array([bool(r['values']) for r in rows]); stages = np.array([int(r['features']['stage']) for r in rows])
d = np.load(ROOT / 'reports/moon_lead_ai/model_stage/oof.npz'); oof = d['oof']; pred = d['pred_all']
zn = np.zeros(len(y))
for st in sorted(set(stages.tolist())):
    m = (stages == st) & edit; vals = yl[m]; zn[m] = (vals - vals.mean()) / (vals.std() + 1e-9)
def rank(a): return np.argsort(np.argsort(a)).astype(float)
def sp(a, b): return float(np.corrcoef(rank(a), rank(b))[0, 1])
def ks(score, k):
    o = np.argsort(-np.where(edit, score, -1e18))[:k]
    return {'mean_reward': float(y[o].mean()), 'median_reward': float(np.median(y[o])), 'ndcg': float((y[o] / np.log2(np.arange(2, k + 2))).sum() / (np.sort(y[edit])[::-1][:k] / np.log2(np.arange(2, k + 2))).sum()), 'overlap': float(len(set(o.tolist()) & set(np.argsort(-np.where(edit, y, -1e18))[:k].tolist())) / k)}
res = {'n_trials': len(y), 'n_editable': int(edit.sum()), 'n_stages': len(set(stages.tolist())), 'features': M.KEYS,
       'model': 'MLP 96-48 GELU, 5-seed ensemble, target = within-stage z-score of log1p(proxy reward), trained on 1045 editable trials',
       'cv': {'scheme': 'random 5-fold, 3 seeds per fold', 'oof_spearman_stage_norm_editable': sp(zn[edit], oof[edit]), 'oof_spearman_rawlog_editable': sp(yl[edit], oof[edit])}, 'ranking': {}}
for name, sc in [('MLP stage-normalized (OOF)', oof), ('energy = E[err^2]*mass', X[:, M.KEYS.index('energy')]), ('total = E[|err|]*mass', X[:, M.KEYS.index('total')]), ('bias*mass', X[:, M.KEYS.index('bias')] * X[:, M.KEYS.index('mass')]), ('error = E[|err|]', X[:, M.KEYS.index('error')]), ('oracle (true reward)', y)]:
    res['ranking'][name] = {str(k): ks(sc, k) for k in [16, 32, 64, 96, 128, 192, 256]}
# permutation importance on full-data stage model (in-sample)
ck = torch.load(ROOT / 'reports/moon_lead_ai/model_stage/mlp_ensemble.pt', weights_only=False); mu, sd = ck['mu'], ck['sd']; Zs = (Z[edit] - mu) / sd; base = sp(zn[edit], pred[edit]); rng = np.random.RandomState(11); imp = {}
for i, k in enumerate(M.KEYS):
    drops = []
    for _ in range(8):
        Zp = Zs.copy(); Zp[:, i] = rng.permutation(Zp[:, i]); drops.append(base - sp(zn[edit], M.predict_ensemble(ck['states'], Zp)))
    imp[k] = round(float(np.mean(drops)), 4)
res['permutation_importance_insample'] = dict(sorted(imp.items(), key=lambda kv: -kv[1])); res['insample_spearman'] = base
# single edit verification (old top96 + final top192)
ref = np.asarray(Image.open(ROOT / 'reference/source.jpg').convert('RGB')).astype(np.float32); baseim = np.asarray(Image.open(ROOT / 'runs/Moon_R55/final.png').convert('RGB')).astype(np.float32); m0 = float(np.abs(baseim - ref).mean() / 255); by = {r['id']: r for r in rows}
final_ids = json.load(open(ROOT / 'runs/Moon_LeadAI_X4_smlp192/run.json'))['edits']; G = []; P = []; miss = []
for u in final_ids:
    p = ROOT / 'runs/LeadAI_single_stage' / u / 'final.png'
    if not p.exists(): miss.append(u); continue
    im = np.asarray(Image.open(p).convert('RGB')).astype(np.float32); G.append(m0 - float(np.abs(im - ref).mean() / 255)); P.append(by[u]['reward'])
G = np.array(G); P = np.array(P)
res['single_edit_verification'] = {'selected': len(final_ids), 'rendered': len(G), 'missing': miss, 'positive': int((G > 0).sum()), 'negative': int((G <= 0).sum()), 'mean_delta_mae': float(G.mean()), 'sum_delta_mae': float(G.sum()), 'min_delta_mae': float(G.min()), 'max_delta_mae': float(G.max()), 'spearman_actual_vs_proxy': sp(G, P) if len(G) > 2 else None, 'pearson_log_actual_vs_log_proxy': float(np.corrcoef(np.log1p(G * 1e6), np.log1p(P))[0, 1]) if len(G) > 2 else None}
# old top96 validation
G2 = []
for u in json.load(open(ROOT / 'runs/Moon_LeadAI_X4_mlp96/run.json'))['edits']:
    p = ROOT / 'runs/LeadAI_single' / u / 'final.png'
    if p.exists():
        im = np.asarray(Image.open(p).convert('RGB')).astype(np.float32); G2.append(m0 - float(np.abs(im - ref).mean() / 255))
res['single_edit_verification_old_mlp96'] = {'rendered': len(G2), 'positive': int((np.array(G2) > 0).sum()), 'sum_delta_mae': float(np.sum(G2))}
# final edits composition
from collections import Counter
comp = {'stages': Counter(int(by[u]['features']['stage']) for u in final_ids), 'value_types': Counter('+'.join(sorted(by[u]['values'])) for u in final_ids), 'layers': Counter(u.split('_')[0] if u.startswith('R') else 's-series' for u in final_ids)}
res['final_edit_composition'] = {k: dict(v) for k, v in comp.items()}
(ROOT / 'reports/moon_lead_ai/metrics_final.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
print('CV', res['cv']); print('single', {k: v for k, v in res['single_edit_verification'].items() if k != 'missing'}); print('old96', res['single_edit_verification_old_mlp96']); print('perm top', list(res['permutation_importance_insample'].items())[:12]);
for n, v in res['ranking'].items(): print(f"{n:32s} k64 {v['64']['mean_reward']:.0f} k96 {v['96']['mean_reward']:.0f} k192 {v['192']['mean_reward']:.0f}")
