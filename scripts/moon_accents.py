from moon_finish_detail import Smooth,freeze_samples
from paint_moon import ROOT,paint
p=Smooth(21,20,'16眼神与饰品收锋')
score,_=paint(ROOT/'scripts/moon_accents.paint')
for e in score.events:
    if e['op']!='stroke':continue
    choices=[]
    for dx,dy in [(0,0),(0,2),(0,-2),(-2,0),(2,0)]:
        pts=[[x+dx,y+dy,q,t] for x,y,q,t in e['control_points']]
        path=freeze_samples(pts,e['preset'],e['sample_step_px'])
        for scale in [1.,.68]:
            choices.append(dict(e,**path,diameter_px=e['diameter_px']*scale))
    if p.take(choices,'ink:'+e['tags'][0],cost=2600):
        p.p.events[-1]['intent']=e['intent']
        p.record[-1][-1]=e['intent']
p.write()
