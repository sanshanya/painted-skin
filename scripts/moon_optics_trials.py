"""Paired controls. Hold all other brush parameters constant for each ablation."""
from moon_optics import OUT,REGIONS,ROOT,AREAS,load,replay,compile_plan,cut
from moon_sections import measure
from PIL import Image
import numpy as np
import json,sys

def variant(key,name):
    doc=json.loads((OUT/('silver' if key=='arm' else 'finished')/'plan.json').read_text())
    for o in doc['operations']:
        if o['op']!='insert':continue
        e=o['event']
        uid=e['id']
        if uid in ('wet_cyan','wet_orchid','wet_mint'):
            e['opacity']={'wet_cyan':.32,'wet_orchid':.28,'wet_mint':.55}[uid]
        if name=='aligned' and uid in ('wet_before','wet_after'):
            for p in e['control_points']:
                if 354<p[0]<376:p[1]=round(p[0]+1452,3)
        if name=='no_color' and (uid in ('wet_mint','wet_iris','wet_cyan','wet_orchid') or uid.startswith('edge_')):
            # Hold the position and opacity of each stroke, remove only chroma.
            r,g,b=bytes.fromhex(e['color'][1:])
            e['color']='#'+('%02x'%round(.299*r+.587*g+.114*b))*3
    return doc

def test(key,name):
    rect=REGIONS[key]
    meta,events=load('R64')
    doc=variant(key,name)
    trial,_=compile_plan(events,meta,doc,'preview')
    im=replay(trial,rect,[len(trial)],absolute=True)[0]
    im.save(OUT/(key+'_'+name+'.png'))
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(rect)
    print(key,name,flush=True)
    if key=='arm':
        for v in measure(im,rect).values():print(v['medians'],flush=True)
    for label,box in AREAS.items():
        if box[0]<rect[0] or box[2]>rect[2]:continue
        s=cut(box,rect)
        print(label,round(float(np.abs(np.float32(im.crop(s))-np.float32(ref.crop(s))).mean()),4),flush=True)

def archive(key):
    from moon_clarity import save_plan
    name,parent=('R65','R64') if key=='arm' else ('R66','R65')
    rect=REGIONS[key]
    def clip(version):return Image.open(ROOT/f'runs/Moon_{version}/final.png').convert('RGB').crop(rect)
    assert np.array_equal(clip('R64'),clip(parent))
    doc=variant(key,'final')
    save_plan(name,parent,doc['operations'],doc['notes'])
    path='arm_final.png' if key=='arm' else 'finished/preview.png'
    assert np.array_equal(clip(name),Image.open(OUT/path))
if __name__=='__main__':
    key=sys.argv[1]
    for mode in sys.argv[2:]:
        if mode=='archive':archive(key)
        else:test(key,mode)
