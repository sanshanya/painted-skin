"""Build the viewer only from archived paintings and brush replays."""
from base64 import b64encode
from io import BytesIO
import json
import numpy as np
from PIL import Image
from moon_optics import OUT,ROOT,AREAS,REGIONS,cut,compare_sheet
from moon_sections import measure,fringe
from moon_regions import features,difference,summarize

def png(im):
    buf=BytesIO()
    im.save(buf,'PNG')
    return 'data:image/png;base64,'+b64encode(buf.getvalue()).decode()

def render():
    source=ROOT/'reference/source.jpg'
    path=lambda v:ROOT/f'runs/Moon_{v}/final.png'
    art={label:Image.open(f).convert('RGB') for label,f in [('原画',source),('R64',path('R64')),('R66',path('R66'))]}
    mid=Image.open(path('R65')).convert('RGB')
    changes={}
    for parent,child,key in [('R64','R65','arm'),('R65','R66','wing')]:
        a,b=[mid if label=='R65' else art[label] for label in (parent,child)]
        y,x=np.nonzero(np.any(np.asarray(a)!=np.asarray(b),axis=2))
        l,t,r,d=REGIONS[key]
        changes[child]=dict(bounds=[int(x.min()),int(y.min()),int(x.max()+1),int(y.max()+1)],pixels=int(len(y)),
                            outside=int(((x<l)|(y<t)|(x>=r)|(y>=d)).sum()))
    print(changes)
    metrics={'changes':changes,'areas':{},'sections':{},'fringe':{}}
    # Canny uses connected components. Cropping first can change distant contour counts.
    ref_f=features(art['原画'])
    assets={}
    for key,region in REGIONS.items():
        arm=key=='arm'
        views={k:a.crop(region) for k,a in art.items()}
        assert np.array_equal(views['R66'],Image.open(OUT/('arm_final.png' if arm else 'finished/preview.png')))
        box=(338,1750,460,1878) if arm else AREAS['白蝶']
        compare_sheet([(k,im.crop(box)) for k,im in art.items()],4 if arm else 2,OUT/(key+'_compare.png'))
        if arm:
            compare_sheet([(k,im.crop((345,1797,386,1841))) for k,im in art.items()],11,OUT/'crossing.png')
            views['暗线对齐']=Image.open(OUT/'arm_aligned.png')
        views['新增色边转灰']=Image.open(OUT/(key+'_no_color.png'))

        for name,im in views.items():
            if arm:metrics['sections'][name]=measure(im,region)
            else:metrics['fringe'][name]={label:fringe(im,views['原画'],label) for label,area in AREAS.items() if area[0]>=region[0]}
            if name=='原画':continue
            whole=art.get(name)
            if whole is None:
                whole=art['R64'].copy()
                whole.paste(im,region)
            diff=difference(ref_f,features(whole))
            for label,area in AREAS.items():
                if region[0]<=area[0] and area[2]<=region[2]:
                    metrics['areas'].setdefault(label,{})[name]=summarize(diff,area)
        views['铺水前' if arm else '铺翅前']=Image.open(OUT/(key+'_dry.png'))
        assets[key]={k:png(im) for k,im in views.items()}
    (OUT/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=1))
    print(metrics['fringe']['R66']['白蝶'])
    for k,v in metrics['areas'].items():
        print(k,[[round(v[m][f],2) for f in ['rgb','detail','miss_pct','extra_pct']] for m in ['R64','R66']])
    full=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R66')
    (OUT/'full.html').write_text(full.replace('@REF@',b64encode(source.read_bytes()).decode()).replace('@ART@',b64encode(path('R66').read_bytes()).decode()))
    template=(ROOT/'scripts/moon_optics.html').read_text()
    data=dict(metrics=metrics,images=assets,regions=REGIONS,areas=AREAS)
    (OUT/'index.html').write_text(template.replace('@DATA@',json.dumps(data,ensure_ascii=False)))
if __name__=='__main__':render()
