"""Probe alternative targets/architectures for the trial ranker (CV only, no rendering)."""
import sys, json
from pathlib import Path
import numpy as np, torch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'scripts'))
import lead_ai_model as M
rows,X,y=M.load_rows(ROOT/'reports/moon_lead_ai/trials.json'); Z=M.transform(X); yl=np.log1p(y); edit=np.array([bool(r['values']) for r in rows]); stages=np.array([int(r['features']['stage']) for r in rows])
# within-stage percentile target among editable rows; noneditable target 0
pct=np.zeros(len(y))
for st in sorted(set(stages.tolist())):
 m=(stages==st)&edit; vals=y[m]; pct[m]=(np.argsort(np.argsort(vals))+0.5)/len(vals)
# within-stage z-score of log reward
zn=np.zeros(len(y))
for st in sorted(set(stages.tolist())):
 m=(stages==st)&edit; vals=yl[m]; zn[m]=(vals-vals.mean())/(vals.std()+1e-9)
def evaluate(pred,name):
 sp=M.spearman(pct[edit],pred[edit]);
 out={}
 for k in [16,32,64,96,128]:
  o=np.argsort(-np.where(edit,pred,-1e18))[:k]; out[k]=round(float(y[o].mean()),0)
 print(name,'pct sp',round(sp,3),'meanreward',out)
 return sp,out
# random 5 folds
rng=np.random.RandomState(20261216); folds=np.zeros(len(y),int); folds[rng.permutation(len(y))]=np.arange(len(y))%5
for target_name,target in [('pct',pct),('zlog',zn),('logreward',yl)]:
 oof=np.zeros(len(y))
 for f in range(5):
  va=folds==f; tr=~va; Ztr,Zva=Z[tr],Z[va]; mu,sd=M.fit_scaler(Ztr); Ztr=(Ztr-mu)/sd; Zva=(Zva-mu)/sd
  sts=[]
  for seed in range(2):
   sp,state,ep=M.train_one(Ztr,target[tr],Zva,target[va],seed=seed,epochs=260); sts.append(state)
  oof[va]=M.predict_ensemble(sts,Zva)
 evaluate(oof,'MLP/'+target_name)
# energy baseline on pct
for name,sc in [('energy',X[:,M.KEYS.index('energy')]),('bias*mass',X[:,M.KEYS.index('bias')]*X[:,M.KEYS.index('mass')])]: evaluate(sc,name)
# pairwise-ish: use top-quartile classifier (within stage), BCE
for stq in [0.5,0.65,0.75]:
 t=(pct>=stq).astype(float); oof=np.zeros(len(y))
 for f in range(5):
  va=folds==f; tr=~va; Ztr,Zva=Z[tr],Z[va]; mu,sd=M.fit_scaler(Ztr); Ztr=(Ztr-mu)/sd; Zva=(Zva-mu)/sd
  torch.manual_seed(f); model=M.Net(Ztr.shape[1]); opt=torch.optim.AdamW(model.parameters(),lr=2e-3,weight_decay=2e-3); xt=torch.tensor(Ztr,dtype=torch.float32); yt=torch.tensor(t[tr],dtype=torch.float32); xv=torch.tensor(Zva,dtype=torch.float32)
  for ep in range(200):
   model.train(); perm=torch.randperm(len(xt))
   for i in range(0,len(xt),256):
    idx=perm[i:i+256]; loss=torch.nn.functional.binary_cross_entropy_with_logits(model(xt[idx]),yt[idx]); opt.zero_grad(); loss.backward(); opt.step()
  model.eval()
  with torch.no_grad(): oof[va]=model(xv).numpy()
 evaluate(oof,f'classifier pct>={stq}')
