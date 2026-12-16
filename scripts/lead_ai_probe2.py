import sys
from pathlib import Path
import numpy as np, torch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'scripts'))
import lead_ai_model as M
rows,X,y=M.load_rows(ROOT/'reports/moon_lead_ai/trials.json'); Z=M.transform(X); yl=np.log1p(y); edit=np.array([bool(r['values']) for r in rows]); stages=np.array([int(r['features']['stage']) for r in rows])
zn=np.zeros(len(y))
for st in sorted(set(stages.tolist())):
 m=(stages==st)&edit; vals=yl[m]; zn[m]=(vals-vals.mean())/(vals.std()+1e-9)
rng=np.random.RandomState(20261216); folds=np.zeros(len(y),int); folds[rng.permutation(len(y))]=np.arange(len(y))%5
for mode in ['editable_only','all']:
 oof=np.zeros(len(y))
 for f in range(5):
  va=folds==f; tr=~va
  if mode=='editable_only': tr=tr&edit
  Ztr,Zva=Z[tr],Z[va]; mu,sd=M.fit_scaler(Ztr); Ztr=(Ztr-mu)/sd; Zva=(Zva-mu)/sd
  sts=[]
  for seed in range(3):
   sp,state,ep=M.train_one(Ztr,zn[tr],Zva,zn[va],seed=seed,epochs=320); sts.append(state)
  oof[va]=M.predict_ensemble(sts,Zva)
 sp=M.spearman(zn[edit],oof[edit]); out={}
 for k in [16,32,64,96,128]:
  o=np.argsort(-np.where(edit,oof,-1e18))[:k]; out[k]=round(float(y[o].mean()),0)
 print(mode,'zlog editable spearman',round(sp,3),'meanreward',out)
