"""Check archived paintings, swap complete water passes and expose true composited alpha."""
from base64 import b64encode
import json
import numpy as np
from PIL import Image
from moon_glaze import OUT,ROOT,DARK,AREA,FOCUS,local
from moon_water_report import AREAS,encode
from moon_water import LAYERS
from moon_patch_review import Canvas,load,near,compare_sheet,stroke_changes
from moon_regions import features,difference,summarize

VIEW=(336,1725,400,1875)

def split(events):
    cut=next(i for i,e in enumerate(events) if e['id']=='layer_stream_body')
    if any(e['layer'] not in LAYERS for e in events[cut:]):
        raise ValueError('Water is not the last pass')
    return events[:cut],events[cut:]

def render(parts):
    x,y,r,b=VIEW
    with Canvas(448,1920) as c:
        for part in parts:
            c.apply_events(e for e in part if near(e,VIEW))
        return Image.fromarray(c.composite()[y:b,x:r].copy())

def experiment():
    e0,e1=(load(v)[1] for v in ['R63','R64'])
    b0,w0=split(e0)
    b1,w1=split(e1)
    images={'ref':Image.open(ROOT/'reference/source.jpg').convert('RGB')}
    for v in ['R63','R64']:
        images[v]=Image.open(ROOT/f'runs/Moon_{v}/final.png').convert('RGB')
    stats=dict(areas=AREAS,edits=stroke_changes(e0,e1),dark={},view=VIEW)
    ref=features(images['ref'])
    for v in ('R63','R64'):
        diff=difference(ref,features(images[v]))
        stats[v]={label:summarize(diff,box) for label,box in AREAS.items()}
        del diff
    mask=np.any(np.asarray(images['R63'])!=np.asarray(images['R64']),axis=2)
    y,x=np.nonzero(mask)
    stats['changed']=int(mask.sum())
    stats['bounds']=[int(n) for n in (x.min(),y.min(),x.max()+1,y.max()+1)]
    panels={k:im.crop(VIEW) for k,im in images.items()}
    plans={'base63':[b0],'base64':[b1],'oldNew':[b0,w1],'newOld':[b1,w0]}
    for k,parts in plans.items():
        panels[k]=render(parts).convert('RGB')
    for v,w in [('63',w0),('64',w1)]:
        overlay=render([w])
        base=panels['base'+v].convert('RGBA')
        check=Image.alpha_composite(base,overlay).convert('RGB')
        drift=np.abs(np.float32(check)-np.float32(panels['R'+v]))
        stats['roundoff'+v]=dict(max=float(drift.max()),mean=float(drift.mean()))
        if drift.max()>1:raise ValueError('Water pass mismatch')
        overlay.save(OUT/('overlay'+v+'.png'))
    for k in ['water','base','return','sheen']:
        panels[k]=Image.open(OUT/k/'preview.png').convert('RGB').crop(local(VIEW))
    if not np.array_equal(panels['sheen'],panels['R64']):raise ValueError('Archived version differs from preview')
    for k,im in panels.items():
        crop=local(DARK,VIEW)
        stats['dark'][k]=float(np.abs(np.float32(im.crop(crop))-np.float32(panels['ref'].crop(crop))).mean())
        im.save(OUT/(k+'.png'))
    print('Changes',stats['changed'],stats['bounds'])
    print('Dark region',stats['dark'])
    for k in AREAS:
        print(k,*(f"{stats['R64'][k][m]:.3f}" for m in ['rgb','detail','miss','extra']))
    (OUT/'metrics.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2)+'\n')
    for label,box,scale in [('comparison',(345,1760,467,1880),3),('close',(346,1767,392,1825),8)]:
        compare_sheet([(v,images[k].crop(box)) for v,k in [('原画','ref'),('R63','R63'),('R64','R64')]],scale,OUT/(label+'.png'))
    compare_sheet([(v,panels[k].crop(local(FOCUS,VIEW))) for v,k in [
        ('原画','ref'),('R63','R63'),('仅调水色和不透明度','water'),('R64','R64')]],6,OUT/'test.png')

def publish():
    stats=json.loads((OUT/'metrics.json').read_text())
    p={key:encode(Image.open(OUT/(key+'.png'))) for key in stats['dark']}
    alpha={v:b64encode(Image.open(OUT/('overlay'+v+'.png')).tobytes()).decode() for v in ('63','64')}
    tmpl=(ROOT/'scripts/moon_glaze.html').read_text()
    (OUT/'index.html').write_text(tmpl.replace('@IMAGES@',json.dumps(p)).replace('@WATER@',json.dumps(alpha)).replace('@MAE@',json.dumps(stats['dark'])))
    full=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R64')
    for tag,path in (('@REF@','reference/source.jpg'),('@ART@','runs/Moon_R64/final.png')):
        full=full.replace(tag,b64encode((ROOT/path).read_bytes()).decode())
    (OUT/'full.html').write_text(full)

if __name__=='__main__':
    experiment()
    publish()
