"""An archive of all eight combinations of the three real water layers."""
from base64 import b64encode
from io import BytesIO
import json
import numpy as np
from PIL import Image
from moon_water import ROOT,OUT,BOX,CROSS,ARM,POOL,LAYERS
from moon_patch_review import load,near,Canvas,stroke_changes,compare_sheet
from moon_regions import features,difference,summarize

VIEW=(320,1692,474,1912)
AREAS={'水流全段':BOX,'交界':CROSS,'下游':POOL,'臂饰':ARM,'上段亮光':(357,1732,376,1777),
       '中间暗面':(356,1777,376,1805),'全幅':(0,0,1727,2428)}

def layers(events,box):
    x,y,r,b=box
    panels={}
    with Canvas((r+63)//64*64,(b+63)//64*64) as c:
        c.apply_events(e for e in events if near(e,box))
        for bits in range(8):
            for i,key in enumerate(LAYERS):
                c.update_layer(key,visible=bool(bits & (1<<i)))
            panels[str(bits)]=Image.fromarray(c.composite()[y:b,x:r,:3].copy())
    return panels

def encode(image):
    stream=BytesIO()
    image.save(stream,format='PNG')
    return b64encode(stream.getvalue()).decode()

def report():
    _,before=load('R62')
    _,after=load('R63')
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    old=Image.open(ROOT/'runs/Moon_R62/final.png').convert('RGB')
    new=Image.open(ROOT/'runs/Moon_R63/final.png').convert('RGB')
    panels=layers(after,VIEW)
    if not np.array_equal(np.asarray(panels['7']),np.asarray(new.crop(VIEW))):
        raise ValueError('Layer replay differs from the archived painting')
    panels.update(ref=ref.crop(VIEW),old=old.crop(VIEW))
    stats=dict(boxes=AREAS,edits=stroke_changes(before,after),layers={})
    for key in LAYERS:
        stats['layers'][key]=[e['id'] for e in after if e['op']=='stroke' and e['layer']==key]
    gt=features(ref)
    for name,im in [('R62',old),('R63',new)]:
        diff=difference(gt,features(im))
        stats[name]={k:summarize(diff,box) for k,box in AREAS.items()}
        del diff
    changed=np.any(np.asarray(old)!=np.asarray(new),axis=2)
    yy,xx=np.nonzero(changed)
    stats['change_bounds']=list(map(int,[xx.min(),yy.min(),xx.max()+1,yy.max()+1]))
    stats['pixels']=len(yy)
    (OUT/'metrics.json').write_text(json.dumps(stats,indent=1,ensure_ascii=False))
    for name,box,scale in [('comparison',(330,1720,460,1895),3),('detail',ARM,4)]:
        compare_sheet([(title,im.crop(box)) for title,im in [('原画',ref),('R62',old),('R63',new)]],scale,OUT/(name+'.png'))
    cut=tuple(v-VIEW[i%2] for i,v in enumerate(BOX))
    compare_sheet([(title,panels[k].crop(cut)) for k,title in [('0','银饰底'),('1','加透色'),('3','加边缘反射'),('7','加高光'),('ref','原画')]],3,OUT/'layers.png')
    template=(ROOT/'scripts/moon_water.html').read_text()
    panel_data={k:encode(v) for k,v in panels.items()}
    (OUT/'index.html').write_text(template.replace('@PANELS@',json.dumps(panel_data)))
    full=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R63')
    for tag,path in (('@REF@','reference/source.jpg'),('@ART@','runs/Moon_R63/final.png')):
        full=full.replace(tag,b64encode((ROOT/path).read_bytes()).decode())
    (OUT/'full.html').write_text(full)
    print(stats['change_bounds'],stats['pixels'])
    for k in AREAS:
        a,b=[stats[v][k] for v in ('R62','R63')]
        print(k,[(m,round(a[m],3),round(b[m],3),round(100*(b[m]/a[m]-1),1) if a[m] else '-') for m in ['rgb','detail','miss','extra']])

if __name__=='__main__':
    report()
