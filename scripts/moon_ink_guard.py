"""Withdraw entire brush edits touching windows with worse fixed-reference gradients."""
from moon_ink_refit import *
from collections import Counter

def rollback(files):
    boxes={tuple(q['box']) for file in files for q in json.loads((OUT/file).read_text()) if q['change']>0}
    _,events=load('R69')
    edits={op['id']:op['values'] for op in json.loads((OUT/'refit.json').read_text())}
    reject=[]
    cache=Brushes()
    try:
        for s in events:
            if s['id'] not in edits:continue
            p=np.float32(s['samples'])[:,:2]
            x,y=p.min(0)
            r,b=p.max(0)
            pad=6+s['diameter_px']
            for l,t,u,v in boxes:
                if x-pad>u or r+pad<l or y-pad>v or b+pad<t:continue
                rect=(l-4,t-4,u+4,v+4)
                q=dict(s,**edits[s['id']])
                q['samples']=rebuild(q)
                if any(cache(dict(mark,layer='test'),rect).max()>0 for mark in (q,s)):
                    reject.append(s['id'])
                    break
    finally:cache.close()
    dump('rollback.json',reject)
    print(len(boxes),len(reject))
if __name__=='__main__':
    import sys
    rollback(sys.argv[1:])
