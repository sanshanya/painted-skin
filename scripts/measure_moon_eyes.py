"""Compare true stage renders with the original and check sketch-to-ink propagation."""
from view_moon_eyes import OUT,ROOT,Canvas,Image,stream,study,crop,original,exported,np,json
from measure_moon_layers import measure,edges,dt
from moon_timeline import compile_plan
import cv2 as cv

def checkpoints(n):
    es,m=stream(n)
    wanted={m['end_event_counts'][k-1]:k for k in (2,5)}
    out={}
    with Canvas(1727,2428) as c:
        for e in es:
            c.apply_event(e)
            if e['seq'] in wanted:
                k=wanted[e['seq']]
                file=OUT/f'R{n}_stage{k:02d}.png'
                Image.fromarray(c.composite()).save(file)
                out[k]=crop(file)
                if k==5:break
    return out
def scores(im):
    a=original().crop((29,38,557,147))
    b=im.crop((29,38,557,147))
    err=np.abs(np.float32(a)-np.float32(b)).mean()/255
    x=edges(a); y=edges(b)
    p=(dt(x)[y>0]<=2).mean()
    r=(dt(y)[x>0]<=2).mean()
    return dict(mae=float(err),precision=float(p),recall=float(r),f1=float(2*p*r/(p+r)))
def run():
    old=checkpoints(39)
    new=checkpoints(44)
    data={}
    for n in (39,40,41,42,43,44):
        es,m=stream(n)
        metrics=measure(str(n))
        visible={e['layer']:e['visible'] for e in es if 'visible' in e}
        data[str(n)]=dict(eyes=scores(exported(n)),whole={k:metrics[k] for k in ('mae','f1','N')},
                        active_layers_strokes=sum(e['op']=='stroke' and visible[e['layer']] for e in es))
    es,m=stream(44)
    from moon_linework import paper
    paper(es,'R44_lines')
    guides={e['id']:e for e in es if e['id'].startswith('guide_')}
    deps=[e for e in es if 'guide_id' in e]
    assert all(guides[e['guide_id']]['stage'].startswith('02') and guides[e['guide_id']]['control_points']==e['control_points'] for e in deps)
    pts=[p.copy() for p in guides['guide_Lash2']['control_points']]
    pts[-1][1]-=3
    ops=[dict(op='patch',id='guide_Lash2',values={'control_points':pts})]
    modified,_=compile_plan(es,m,dict(operations=ops),'test')
    changed=[e['id'] for e,f in zip(es,modified) if e.get('samples')!=f.get('samples')]
    assert changed==['guide_Lash2','eye_Lash2']
    data['guide_test']=dict(guides=len(guides),linked=len(deps),modified_in_memory=changed)
    data['stage05']=dict(R39=scores(old[5]),R44=scores(new[5]))
    (OUT/'results.json').write_text(json.dumps(data,indent=2)+'\n')
    study('eyes',[('原画',original()),('R39  ·  原先的终稿',exported(39)),('R44  ·  线稿校准后',exported(44))])
    study('process',[('R44  ·  第二阶段，定眼形与发束',new[2]),('R39  ·  第五阶段',old[5]),
                     ('R44  ·  第五阶段，睫毛、眼角和遮挡已经成立',new[5]),('R44  ·  接回后续笔触',exported(44))])
    print(data)
if __name__=='__main__':run()
