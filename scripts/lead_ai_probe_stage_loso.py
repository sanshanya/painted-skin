import sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'scripts'))
import lead_ai_model as M
rows,X,y=M.load_rows(ROOT/'reports/moon_lead_ai/trials.json'); Z=M.transform(X); yl=np.log1p(y); edit=np.array([bool(r['values']) for r in rows]); stages=np.array([int(r['features']['stage']) for r in rows]); zn=np.zeros(len(y))
for st in sorted(set(stages.tolist())):
 m=(stages==st)&edit; vals=yl[m]; zn[m]=(vals-vals.mean())/(vals.std()+1e-9)
oof=np.zeros(len(y)); mask=np.zeros(len(y),bool)
for st in sorted(set(stages.tolist())):
 va=(stages==st)&edit; tr=edit&~va
 if va.sum()<3: continue
 Ztr,Zva=Z[tr],Z[va]; mu,sd=M.fit_scaler(Ztr); Ztr=(Ztr-mu)/sd; Zva=(Zva-mu)/sd; sts=[]
 for seed in range(3):
  sp,state,ep=M.train_one(Ztr,zn[tr],Zva,zn[va],seed=seed,epochs=300); sts.append(state)
 oof[va]=M.predict_ensemble(sts,Zva); mask[va]=True; print(st,int(va.sum()),round(M.spearman(zn[va],oof[va]),3),flush=True)
print('LOSO stage-norm spearman editable',round(M.spearman(zn[mask],oof[mask]),3),'rawlog',round(M.spearman(yl[mask],oof[mask]),3))
for k in [32,64,96,128,192]:
 o=np.argsort(-np.where(mask,oof,-1e18))[:k]; print(k,round(float(y[o].mean()),0))
