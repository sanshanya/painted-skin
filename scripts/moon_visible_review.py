"""Trace the final visible contribution in review windows back to editable strokes."""
from moon_clarity import visible_basis, ROOT, fit, np, json
from src.engine import read_events_jsonl
OUT = ROOT/'reports/moon_revisions'
OUT.mkdir(parents=True, exist_ok=True)
AREAS = dict(skin=(1080,1340,1240,1540), arm=(1532,1170,1635,1480), wing=(245,2048,364,2210),
             hood=(130,60,376,515), finger=(1397,708,1564,849))

def trace(events):
    rows = {k:[] for k in AREAS}
    for e,weight,idx in visible_basis(events):
        y,x = divmod(idx,fit.W)
        for k,(l,t,r,b) in AREAS.items():
            sel = (x>=l)&(x<r)&(y>=t)&(y<b)
            mass = float(weight[sel].sum())
            if mass < 8:continue
            rows[k].append(dict(id=e['id'],stage=e['stage'],layer=e['layer'],diameter=e['diameter_px'],
                                color=e['color'],opacity=e['opacity'],role=e.get('intent',''),inside=round(mass,1),
                                outside=round(float(weight[~sel].sum()),1)))
    for items in rows.values():
        items.sort(key=lambda x:-x['inside'])
    return rows

if __name__=='__main__':
    events=read_events_jsonl(ROOT/'runs/Moon_R49/events.jsonl')
    data=trace(events)
    (OUT/'visible.json').write_text(json.dumps(data,ensure_ascii=False,indent=1))
    for name,rows in data.items():
        print(name, len(rows))
        for e in rows[:12]:
            print(e['id'],e['stage'][:2],e['color'],round(e['diameter']),e['inside'],e['outside'],e['role'][:18])
