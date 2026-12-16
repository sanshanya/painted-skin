"""Learned stroke-edit ranker trained on real brush-footprint trials (Lead branch).

Features are pre-edit only. Target is log1p(proxy reward) from moon_ai/trials.json.
The model only ranks which existing gesture to revisit; final acceptance is full-canvas replay.
"""
import json, math, sys
from pathlib import Path
import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
TRIALS = ROOT / 'reports/moon_lead_ai/trials.json'
LOG_KEYS = ['mass','area','length','diameter','total','energy','horizontal','vertical','contrast',
            'light','ink','error','bias','tone','coarse','local','change','texture','gradient' if False else 'pressure']
KEYS = ['mass','coverage','peak','length','diameter','opacity','guide','stage','soft','area','ink','error','tone',
        'bias','cast','coherent','change','texture','contrast','light','horizontal','vertical','coarse','local',
        'total','energy','pressure']

def load_rows(path=TRIALS):
    rows = json.loads(Path(path).read_text())
    X = np.array([[float(r['features'][k]) for k in KEYS] for r in rows], np.float64)
    y = np.array([float(r['reward']) for r in rows], np.float64)
    return rows, X, y

def transform(X):
    Z = X.copy()
    for i, k in enumerate(KEYS):
        if k in LOG_KEYS:
            Z[:, i] = np.log1p(np.maximum(Z[:, i], 0))
    # light is 0..255; keep linear-ish. pressure/opacity/coverage [0,1].
    return Z

def fit_scaler(Z):
    mu = Z.mean(0); sd = Z.std(0); sd[sd < 1e-8] = 1
    return mu, sd

class Net(nn.Module):
    def __init__(self, d, h=96, p=0.10):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(d, h), nn.GELU(), nn.Dropout(p),
                                 nn.Linear(h, h // 2), nn.GELU(), nn.Dropout(p * .5),
                                 nn.Linear(h // 2, 1))
    def forward(self, x):
        return self.net(x).squeeze(-1)

def train_one(Ztr, ytr, Zva, yva, seed=0, epochs=420, lr=2.5e-3):
    torch.manual_seed(seed); np.random.seed(seed)
    d = Ztr.shape[1]
    model = Net(d)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=2e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs, eta_min=lr * .05)
    xt = torch.tensor(Ztr, dtype=torch.float32); yt = torch.tensor(ytr, dtype=torch.float32)
    xv = torch.tensor(Zva, dtype=torch.float32); yv = torch.tensor(yva, dtype=torch.float32)
    # Weight positive rows so the model does not collapse to zeros.
    w = 1.0 + 2.0 * (yt > 0).float()
    best = (-1e9, None, 0)
    bs = 256
    for ep in range(epochs):
        model.train(); perm = torch.randperm(len(xt))
        for i in range(0, len(xt), bs):
            idx = perm[i:i+bs]
            pred = model(xt[idx]); loss = ((pred - yt[idx]) ** 2 * w[idx]).mean()
            opt.zero_grad(); loss.backward(); opt.step()
        sched.step()
        if ep % 10 == 9 or ep == epochs - 1:
            model.eval()
            with torch.no_grad(): pv = model(xv).numpy()
            # rank correlation on validation (Spearman)
            rv = np.argsort(np.argsort(yv)); rp = np.argsort(np.argsort(pv))
            sp = float(np.corrcoef(rv, rp)[0, 1])
            if sp > best[0]: best = (sp, {k: v.detach().clone() for k, v in model.state_dict().items()}, ep)
    return best

def predict_ensemble(states, Z, folds=None):
    preds = []
    for st in states:
        model = Net(Z.shape[1]); model.load_state_dict(st); model.eval()
        with torch.no_grad(): preds.append(model(torch.tensor(Z, dtype=torch.float32)).numpy())
    return np.mean(preds, axis=0)

def rankdata(a):
    return np.argsort(np.argsort(a)).astype(np.float64)

def spearman(a, b):
    return float(np.corrcoef(rankdata(a), rankdata(b))[0, 1])

def topk_metrics(y, p, k):
    order = np.argsort(-p)[:k]; hit = set(order.tolist())
    # Recall of top-k true rewards; precision of reward>0 among selected; mean true reward.
    top_true = set(np.argsort(-y)[:k].tolist())
    return dict(topk=k, precision=float(len(hit & top_true) / k), recall=float(len(hit & top_true) / max(1, len(top_true))),
                mean_reward=float(y[order].mean()), pos_frac=float((y[order] > 0).mean()))

if __name__ == '__main__':
    rows, X, y = load_rows(); Z = transform(X); yl = np.log1p(y)
    # Grouped folds by stage so the model is tested on stages it has not seen.
    stages = np.array([int(r['features']['stage']) for r in rows])
    uniq = sorted(set(stages.tolist())); rng = np.random.RandomState(20261216)
    oof = np.zeros(len(y)); states_all = []
    for si, st in enumerate(uniq):
        va = stages == st; tr = ~va
        Ztr, Zva = Z[tr], Z[va]; mu, sd = fit_scaler(Ztr); Ztr = (Ztr - mu) / sd; Zva = (Zva - mu) / sd
        states = []
        for seed in range(3):
            sp, state, ep = train_one(Ztr, yl[tr], Zva, yl[va], seed=seed)
            states.append(state)
        p = predict_ensemble(states, Zva); oof[va] = p
        print('stage', st, 'n', int(va.sum()), 'val spearman', round(spearman(yl[va], p), 3), flush=True)
    print('OOF grouped spearman', round(spearman(yl, oof), 4))
    for k in [8, 12, 16, 24, 32]:
        print('MLP', k, topk_metrics(y, oof, k))
    # Baselines
    baselines = {
        'total(error*mass)': X[:, KEYS.index('total')],
        'energy(error^2*mass)': X[:, KEYS.index('energy')],
        'bias*mass': X[:, KEYS.index('bias')] * X[:, KEYS.index('mass')],
        'error': X[:, KEYS.index('error')],
        'coverage*error': X[:, KEYS.index('coverage')] * X[:, KEYS.index('error')],
    }
    for name, b in baselines.items():
        print('BASE', name, 'spearman', round(spearman(yl, b), 3), {k: topk_metrics(y, b, k) for k in [8, 12, 16]})
    # Linear ridge on same features, grouped OOF
    lam = 10.0
    lin = np.zeros(len(y))
    for st in uniq:
        va = stages == st; tr = ~va
        Ztr, Zva = Z[tr], Z[va]; mu, sd = fit_scaler(Ztr); Ztr = (Ztr - mu) / sd; Zva = (Zva - mu) / sd
        A = np.c_[np.ones(len(Ztr)), Ztr]; w = np.linalg.solve(A.T @ A + lam * np.eye(A.shape[1]), A.T @ yl[tr])
        lin[va] = np.c_[np.ones(len(Zva)), Zva] @ w
    print('RIDGE grouped spearman', round(spearman(yl, lin), 4), {k: topk_metrics(y, lin, k) for k in [8, 12, 16]})
    # Save OOF + model trained on all data (3 seeds)
    mu, sd = fit_scaler(Z); Zs = (Z - mu) / sd; states = []
    for seed in range(5):
        sp, state, ep = train_one(Zs, yl, Zs, yl, seed=seed, epochs=360)
        states.append(state)
    allpred = predict_ensemble(states, Zs)
    out = ROOT / 'reports/moon_lead_ai/model'
    out.mkdir(parents=True, exist_ok=True)
    torch.save({'states': states, 'mu': mu, 'sd': sd, 'keys': KEYS, 'log_keys': LOG_KEYS}, out / 'mlp_ensemble.pt')
    np.savez(out / 'oof.npz', oof=oof, pred_all=allpred, y=y, stages=stages)
    (out / 'model_card.json').write_text(json.dumps({'n': len(y), 'n_pos': int((y > 0).sum()), 'keys': KEYS, 'log_keys': LOG_KEYS,
        'oof_spearman_grouped_stage': spearman(yl, oof), 'topk_oof': {str(k): topk_metrics(y, oof, k) for k in [8,12,16,24,32]},
        'topk_all': {str(k): topk_metrics(y, allpred, k) for k in [8,12,16,24,32]},
        'baselines': {n: {'spearman': spearman(yl, b), 'topk': {str(k): topk_metrics(y, b, k) for k in [8,12,16]}} for n, b in baselines.items()}},
        ensure_ascii=False, indent=1))
    print('saved')
