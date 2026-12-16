"""Stage-normalized edit ranker trained only on editable trials (Lead AI branch).

Target: z-score of log1p(proxy reward) within each drawing stage, among editable strokes.
Random 5-fold CV; final 5-seed ensemble trained on all editable trials.
"""
import json, sys
from pathlib import Path
import numpy as np, torch
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
import lead_ai_model as M
rows, X, y = M.load_rows(ROOT / 'reports/moon_lead_ai/trials.json'); Z = M.transform(X); yl = np.log1p(y)
edit = np.array([bool(r['values']) for r in rows]); stages = np.array([int(r['features']['stage']) for r in rows]); n = len(y)
zn = np.zeros(n)
for st in sorted(set(stages.tolist())):
    m = (stages == st) & edit; vals = yl[m]; zn[m] = (vals - vals.mean()) / (vals.std() + 1e-9)
rng = np.random.RandomState(20261216); folds = np.zeros(n, int); folds[rng.permutation(n)] = np.arange(n) % 5
def topk(score, ks=(8, 16, 24, 32, 48, 64, 80, 96, 112, 128)):
    out = {}
    for k in ks:
        o = np.argsort(-np.where(edit, score, -1e18))[:k]; top = set(np.argsort(-np.where(edit, y, -1e18))[:k].tolist())
        out[str(k)] = {'mean_reward': float(y[o].mean()), 'pos_frac': float((y[o] > 0).mean()), 'overlap': float(len(set(o.tolist()) & top) / k),
                       'ndcg': float((y[o] / np.log2(np.arange(2, k + 2))).sum() / (np.sort(y[edit])[::-1][:k] / np.log2(np.arange(2, k + 2))).sum())}
    return out
if __name__ == '__main__':
    oof = np.zeros(n)
    for f in range(5):
        va = folds == f; tr = edit & ~va; Ztr, Zva = Z[tr], Z[va]; mu, sd = M.fit_scaler(Ztr); Ztr = (Ztr - mu) / sd; Zva = (Zva - mu) / sd
        sts = []
        for seed in range(3):
            sp, st, ep = M.train_one(Ztr, zn[tr], Zva, zn[va], seed=seed + 10 * f, epochs=360); sts.append(st)
        oof[va] = M.predict_ensemble(sts, Zva); print('fold', f, 'sp', round(M.spearman(zn[va], oof[va]), 3), flush=True)
    print('OOF stage-normalized spearman editable', round(M.spearman(zn[edit], oof[edit]), 3), 'raw-log spearman', round(M.spearman(yl[edit], oof[edit]), 3), flush=True)
    print('MLP OOF', topk(oof), flush=True)
    Xk = M.KEYS
    for name, sc in [('energy', X[:, Xk.index('energy')]), ('total', X[:, Xk.index('total')]), ('bias*mass', X[:, Xk.index('bias')] * X[:, Xk.index('mass')]), ('error', X[:, Xk.index('error')])]:
        print(name, topk(sc), flush=True)
    mu, sd = M.fit_scaler(Z[edit]); Zs = (Z[edit] - mu) / sd; states = []
    for seed in range(5):
        sp, st, ep = M.train_one(Zs, zn[edit], Zs, zn[edit], seed=200 + seed, epochs=360); states.append(st)
    pred = np.full(n, -1e9); pred[edit] = M.predict_ensemble(states, Zs)
    out = ROOT / 'reports/moon_lead_ai/model_stage'; out.mkdir(parents=True, exist_ok=True)
    torch.save({'states': states, 'mu': mu, 'sd': sd, 'keys': M.KEYS, 'log_keys': M.LOG_KEYS}, out / 'mlp_ensemble.pt')
    np.savez(out / 'oof.npz', oof=oof, pred_all=pred, y=y, stages=stages, editable=edit)
    card = {'n_editable': int(edit.sum()), 'n_non_editable': int((~edit).sum()), 'features': M.KEYS, 'target': 'within-stage z-score of log1p(proxy reward)', 'cv': 'random 5-fold x 3-seed ensemble',
            'oof_spearman_stage_norm_editable': M.spearman(zn[edit], oof[edit]), 'oof_spearman_rawlog_editable': M.spearman(yl[edit], oof[edit]), 'mlp_oof': topk(oof),
            'baselines': {name: topk(sc) for name, sc in [('energy', X[:, M.KEYS.index('energy')]), ('total', X[:, M.KEYS.index('total')]), ('bias*mass', X[:, M.KEYS.index('bias')] * X[:, M.KEYS.index('mass')]), ('error', X[:, M.KEYS.index('error')])]},
            'top96_mean_reward_full': float(y[np.argsort(-pred)[:96]].mean())}
    (out / 'model_card.json').write_text(json.dumps(card, ensure_ascii=False, indent=1)); print('saved', flush=True)
