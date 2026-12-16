"""Compare every R69 inspection window after a full brush replay."""
from collections import Counter
from moon_ink_refit import *
from moon_junctions import review,scan
from moon_junction_review import PATHS,AREAS
from moon_ink_marks import groups
from moon_patch_review import compare_sheet
import sys

def run(archive=False):
    files={'原画':ROOT/'reference/source.jpg','R69':ROOT/'runs/Moon_R69/final.png',
           'R70':ROOT/'runs/Moon_R70/final.png' if archive else OUT/'trial.png'}
    pics={n:Image.open(p).convert('RGB') for n,p in files.items()}
    areas={g.title:g.box for g in groups()}
    areas={**areas,**AREAS,'右肩扣眼':(1070,1143,1151,1201),'左肩扣眼':(620,1233,693,1281)}
    prior=json.loads((ROOT/'reports/moon_junctions/R69_scan.json').read_text())
    later=scan(pics['原画'],pics['R70'])
    dump('scan.json',later)
    rows={tuple(p['box']):p for p in later['ranked']}
    changes=[]
    for i,q in enumerate(prior['ranked']):
        box=tuple(q['box'])
        r=rows[box]
        changes.append(dict(box=box,before=q['gradient'],after=r['gradient'],change=round(r['gradient']-q['gradient'],3),
                       good_before=q['counts'][0],good_after=r['counts'][0]))
    dump('windows.json',changes)
    print('better/equal/worse',Counter(np.sign(p['change']) for p in changes))
    print('worst',[(p['box'],p['change']) for p in sorted(changes,key=lambda x:-x['change'])[:12]])
    for s in [prior,later]:print(s['bands'],s['counts'])
    print('top6',changes[:6])
    data={n:review(pics['原画'],pics[n],areas,PATHS) for n in ('R69','R70')}
    for k in ('areas','paths'):
        for name,u in data['R69'][k].items():
            v=data['R70'][k][name]
            print(name,*[z.get('bands',{}).get('edge',{}).get('rgb') for z in (u,v)],u['gradient'],v['gradient'],u['counts'],v['counts'])
    for key,box,s in [('pin',(1056,1128,1215,1236),3),('loop',(595,1213,800,1404),2),('hair',(855,613,1058,806),2),('neck',(622,905,873,1073),2),('both',(515,979,1322,1441),1)]:
        compare_sheet([(n,im.crop(box)) for n,im in pics.items()],s,OUT/(key+'_result.png'))
    return pics,data,areas
if __name__=='__main__':
    run('archive' in sys.argv)
