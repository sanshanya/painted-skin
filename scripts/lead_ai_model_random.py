"""Random 5-fold CV for the edit-reward ranker; saves OOF and full-data ensemble."""
import json, sys
from pathlib import Path
import numpy as np, torch
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
import lead_ai_model as M
rows, X, y = M.load_rows(ROOT / 'reports/moon_lead_ai/trials.json'); Z = M.transform(X); yl = np.log1p(y)
edit = np.array([bool(r['values']) for r in rows]); n = len(y)
rng = np.random.RandomState(20261216); folds = np.zeros(n, int); idx = rng.permutation(n); folds[idx] = np.arange(n) % 5
oof = np.zeros(n); states_cv = []
for f in range(5):
    va = folds == f; tr = ~va; Ztr, Zva = Z[tr], Z[va]; mu, sd = M.fit_scaler(Ztr); Ztr = (Ztr - mu) / sd; Zva = (Zva - mu) / sd
    states = []
    for seed in range(3):
        sp, st, ep = M.train_one(Ztr, yl[tr], Zva, yl[va], seed=seed + 10 * f, epochs=360); states.append(st)
    oof[va] = M.predict_ensemble(states, Zva); print('fold', f, 'sp', round(M.spearman(yl[va], oof[va]), 3), flush=True)
def met(score):
    out = {}
    for k in [8,16,24,32,48,64,96,128]:
        o = np.argsort(-np.where(edit, score, -1e18))[:k]; top = set(np.argsort(-y)[:k].tolist())
        out[str(k)] = {'mean_reward': float(y[o].mean()), 'ndcg': float((y[o] / np.log2(np.arange(2, k + 2))).sum() / (np.sort(y)[::-1][:k] / np.log2(np.arange(2, k + 2))).sum()), 'overlap': len(set(o.tolist()) & top) / k}
    return out
print('OOF spearman all', round(M.spearman(yl, oof), 3), 'editable', round(M.spearman(yl[edit], oof[edit]), 3)); print('MLP OOF', met(oof))
# baselines
Xk = M.KEYS
for name, sc in [('energy', X[:, Xk.index('energy')]), ('total', X[:, Xk.index('total')]), ('bias*mass', X[:, Xk.index('bias')] * X[:, Xk.index('mass')])]:
    print(name, met(sc))
# full-data ensemble
mu, sd = M.fit_scaler(Z); Zs = (Z - mu) / sd; states = []
for seed in range(5):
    sp, st, ep = M.train_one(Zs, yl, Zs, yl, seed=100 + seed, epochs=360); states.append(st)
pred = M.predict_ensemble(states, Zs); print('full pred top96 mean reward', float(y[np.argsort(-np.where(edit, pred, -1e18))[:96]].mean()))
out = ROOT / 'reports/moon_lead_ai/model_random'; out.mkdir(parents=True, exist_ok=True)
torch.save({'states': states, 'mu': mu, 'sd': sd, 'keys': M.KEYS, 'log_keys': M.LOG_KEYS}, out / 'mlp_ensemble.pt')
np.savez(out / 'oof.npz', oof=oof, pred_all=pred, y=y, stages=folds, editable=edit)
(out / 'model_card.json').write_text(json.dumps({'oof_spearman_all': M.spearman(yl, oof), 'oof_spearman_editable': M.spearman(yl[edit], oof[edit]), 'mlp_oof': met(oof), 'top96_mean_reward_full': float(y[np.argsort(-np.where(edit, pred, -1e18))[:96]].mean())}, ensure_ascii=False, indent=1))
