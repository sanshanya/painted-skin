"""Make a portable inspection page from archived renders. No event or history writes."""
import base64
from io import BytesIO
import json
import numpy as np
from PIL import Image
from moon_loupe import ROOT, line_rgb
from moon_patch_review import load, stroke_changes, compare_sheet
from moon_regions import features, difference, summarize

OUT=ROOT/'reports/moon_metal'
VERSIONS=('R55','R58','R60','R61','R62')
LABELS={'arm':['上沿亮线','凹口','外弧','左侧竖光','下缘'],
        'ring':['上环','下环','指缝交接']}
NAMES={'arm':'左臂银饰','ring':'抬手双环'}

def encode(im):
    stream=BytesIO()
    im.save(stream,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(stream.getvalue()).decode()

def changes(a,b,windows):
    d=np.any(np.asarray(a)!=np.asarray(b),axis=-1)
    y,x=np.nonzero(d)
    info=dict(changed=len(x),bounds=[int(t) for t in (x.min(),y.min(),x.max()+1,y.max()+1)] if len(x) else [])
    for l,t,r,h in windows:
        d[t:h,l:r]=False
    info['outside']=int(d.sum())
    return info

def main():
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    imgs={v:Image.open(ROOT/f'runs/Moon_{v}/final.png').convert('RGB') for v in VERSIONS}
    data={}
    boxes={'全图':(0,0,*ref.size),'凹口':(404,1799,436,1832),'上环':(1553,576,1584,616),
           '下环':(1549,614,1617,640),'银饰周边':(310,1700,500,1910),'指环周边':(1510,540,1650,670)}
    for key,name in NAMES.items():
        src=OUT/'R59'/key
        record=json.loads((src/'review.json').read_text())
        box=record['box']
        boxes[name]=box
        crops={'原画':ref.crop(box),**{v:im.crop(box) for v,im in imgs.items()}}
        profiles=[]
        for item,label in zip(record['profiles'],LABELS[key]):
            segment=item['line']
            profiles.append(dict(label=label,line=segment,**{v:line_rgb(im,segment) for v,im in {'原画':ref,**imgs}.items()}))
        hidden=[]
        for s in record['hidden']:
            img=src/'hide'/(s['id']+'.png')
            hidden.append(dict(id=s['id'],stage=s['stage'],intent=s['intent'],pixels=s['pixels'],image=encode(Image.open(img))))
        data[key]=dict(name=name,box=box,images={v:encode(im) for v,im in crops.items()},
                       profiles=profiles,hidden=hidden,context=encode(Image.open(src/'512.png')))
        versions=['原画','R58','R62']
        compare_sheet([(v,crops[v]) for v in versions],4,OUT/(key+'.png'))
    gt=features(ref)
    report=dict(boxes=boxes,stats={},edits={},difference={},profiles={k:v['profiles'] for k,v in data.items()})
    edge_views={k:[('原画',ref.crop(boxes[name]))] for k,name in NAMES.items()}
    last=None
    for v,im in imgs.items():
        d=difference(gt,features(im))
        report['stats'][v]={k:summarize(d,box) for k,box in boxes.items()}
        if v in ('R58','R62'):
            for key,name in NAMES.items():
                x,y,r,b=boxes[name]
                overlay=np.uint8(np.asarray(im.crop(boxes[name]))*.46)
                for which,color in [('miss',[250,130,90]),('extra',[53,245,251])]:
                    overlay[d[which][y:b,x:r]]=color
                edge_views[key].append((v+' · 橙色漏边，蓝色多边',Image.fromarray(overlay)))
        del d
        if v=='R55':continue
        meta,es=load(v)
        if last:
            report['edits'][v]=stroke_changes(prior,es)
            report['difference'][v]=changes(imgs[last],im,[boxes['指环周边' if v=='R62' else '银饰周边']])
        last,prior=v,es
    report['difference']['R58-R62']=changes(imgs['R58'],imgs['R62'],[boxes['指环周边'],boxes['银饰周边']])
    (OUT/'metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=1)+'\n')
    for key,value in data.items():
        edge_path=OUT/(key+'_edges.png')
        compare_sheet(edge_views[key],4,edge_path)
        value['overlay']=encode(Image.open(edge_path))
        value['metrics']={v:report['stats'][v][value['name']] for v in imgs}
    page=(ROOT/'scripts/moon_metal.html').read_text().replace('@DATA@',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
    (OUT/'index.html').write_text(page)
    full=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R62')
    for tag,path in (('@REF@','reference/source.jpg'),('@ART@','runs/Moon_R62/final.png')):
        full=full.replace(tag,base64.b64encode((ROOT/path).read_bytes()).decode())
    (OUT/'full.html').write_text(full)
    print(report['difference'])
    for v,stats in report['stats'].items():
        print(v,[(k,round(m['rgb'],3),round(m['detail'],3),m['miss'],m['extra']) for k,m in stats.items()])

if __name__=='__main__':
    main()
