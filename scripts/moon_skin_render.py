"""Full canvas comparisons. Reuse unchanged layers only, never carry over a changed surface."""
from moon_skin_trials import *
from src.brush_limits import audit

def choices(tag):
    return [op for k,t in zip(STUDIES,tag) for op in json.loads((OUT/k/'best.json').read_text())[t]['ops']]

def variants():
    for tag in 'BCDE':
        yield tag,choices(tag*len(STUDIES))
    yield 'pick',choices('CDBBBD')
    yield 'lean',choices('CDBBBD')+[dict(op='delete',ids=['s3039','R36_0041','s3089','s3161','R36_0001'])]

def output():
    m,source=load('R66')
    ref=np.float32(Image.open(ROOT/'reference/source.jpg').convert('RGB'))
    old=np.float32(Image.open(ROOT/'runs/Moon_R66/final.png').convert('RGB'))
    with Canvas(1727,2428) as c:
        c.apply_events(source)
        assert np.array_equal(c.composite()[:,:,:3],old)
        changed=set()
        by_id={e['id']:e['layer'] for e in source}
        for name,ops in variants():
            plan=dict(operations=ops,base=m['version'])
            events,_=compile_plan(source,m,plan,'preview')
            audit(events)
            affected=set()
            for o in ops:
                if o['op']=='patch':affected.add(by_id[o['id']])
                if o['op']=='insert':affected.add(o['event']['layer'])
                if o['op']=='delete':affected.update(by_id[k] for k in o['ids'])
            redraw=changed|affected
            for layer in redraw:
                l=c._get_layer(layer)
                c.adapter.surface_clear(l.surface)
                l.invalidate()
            c.apply_events(e for e in events if e['op']=='stroke' and e['layer'] in redraw)
            changed=affected
            im=c.composite()
            Image.fromarray(im).save(OUT/(name+'.png'),compress_level=2)
            (OUT/(name+'.json')).write_text(json.dumps(plan,ensure_ascii=False,indent=1))
            rgb=np.float32(im[:,:,:3])
            delta=np.abs(rgb-ref).mean(2)-np.abs(old-ref).mean(2)
            print(name,round(float(delta.sum())),np.count_nonzero(delta),flush=True)
            for key,(*_,box) in STUDIES.items():
                l,t,r,b=box
                print(key,round(float(delta[t:b,l:r].sum())),end=' ')
                delta[t:b,l:r]=0
            print('outside',round(float(delta.sum())),flush=True)
if __name__=='__main__':output()
