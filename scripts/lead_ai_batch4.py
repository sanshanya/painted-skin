import sys,time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'scripts'))
from lead_ai_apply import load_trials,apply_edits,render
from src.engine import read_events_jsonl
if __name__=='__main__':
 rows=load_trials(); d=np.load(ROOT/'reports/moon_lead_ai/model/oof.npz'); pred=d['pred_all']; edit=np.array([bool(r['values']) for r in rows])
 plan=[]
 for k in [160,192,256,384]:
  o=np.argsort(-np.where(edit,pred,-1e18))[:k]; plan.append((f'X4_mlp{k}',[(rows[i]['id'],rows[i]['values']) for i in o]))
 def work(it):
  name,ed=it; t0=time.time(); ev,ch=apply_edits(read_events_jsonl(ROOT/'runs/Moon_LeadX4/events.jsonl'),ed,base_version='Moon_LeadX4',version='Moon_LeadAI_'+name); render(ev,ROOT/'runs'/('Moon_LeadAI_'+name),version='Moon_LeadAI_'+name,extra_meta={'edits':[u for u,_ in ed],'base':'X4','stage':'budget sweep'}); return name,round(time.time()-t0,1)
 with ProcessPoolExecutor(max_workers=4) as ex:
  for r in ex.map(work,plan): print('done',r,flush=True)
