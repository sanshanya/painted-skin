"""Material pass. A continuous base with independent secondary shadows and glints."""
from moon_visible_review import ROOT, OUT, json, np, fit, read_events_jsonl
from moon_clarity import cv, save_plan, read_image, source
from moon_revise_regions import local, luminance
from moon_linework import align
from moon_timeline import compile_plan
from src.brush_limits import audit, rebuild
from src.sampling import freeze_samples

LAYERS = [('wet_shade','水痕转折与投影'),('wet_light','水珠和前臂反光')]


def adjust(e, image, ref, gray):
    # Preserve the identity, palette, and attachment of each planned gesture.
    # Try small changes to its centreline, taper width and softness.
    e = dict(e,samples=rebuild(e))
    pts=np.array(e['control_points'])
    delta=np.clip(np.array(align(e,gray))-pts,-1.6,1.6)
    best=None
    for s in (0.,.5,1.):
        p=(pts+s*delta).round(3)
        for k in (.7,1.,1.25):
            for opacity in (.65,1.,1.32):
                q=dict(e,**freeze_samples(p.tolist(),e['preset'],e['sample_step_px']))
                q.update(diameter_px=max(1.,round(k*e['diameter_px'],3)),
                         opacity=min(1.,round(opacity*e['opacity'],3)))
                try:rebuild(q)
                except ValueError:continue
                m=fit.Mark(q)
                before=image[m.area]
                target=ref[m.area]
                after=before+(m.c-before)*m.a[:,:,None]
                detail=local(luminance(target))
                def cost(z):
                    return cv.norm(z-target,cv.NORM_L1)+5*cv.norm(local(luminance(z))-detail,cv.NORM_L1)
                gain=cost(before)-cost(after)
                if best is None or gain>best[0]:
                    best=gain,q,m.area,after
    gain,q,area,after=best
    if gain<=0:return None
    image[area]=after
    del q['samples']
    return q


def material_ops(last):
    with (ROOT/'reports/moon_scale/detail.jsonl').open() as f:
        score,_=audit(map(json.loads,f),compact=True)
    im=source('R50')
    ref=read_image(ROOT/'reference/source.jpg')
    gray=cv.GaussianBlur(luminance(ref),(3,3),.65)
    ops=[]
    for dark_or_light,(key,title) in enumerate(LAYERS):
        layer_id='layer_'+key
        ops.append(dict(op='create_layer',id=layer_id,layer=key,name=title,after=last))
        last=layer_id
        for mark in score[1:]:
            if int(fit.rgb(mark['color']).mean()>225)!=dark_or_light:continue
            e=adjust(mark,im,ref,gray)
            if not e:continue
            e.pop('t0_ms')
            zone='前臂' if e['control_points'][0][0]>1400 else '银带旁皮肤'
            e.update(layer=key,group=key,intent=title,tags=[zone,title])
            ops.append(dict(op='insert',event=e,after=last,gap_ms=950))
            last=e['id']
    return ops


if __name__=='__main__':
    folder=ROOT/'runs/Moon_R50'
    events=read_events_jsonl(folder/'events.jsonl')
    meta=json.loads((folder/'run.json').read_text())
    ops=json.loads((OUT/'rollback.json').read_text())+material_ops(events[-1]['id'])
    updated,_=compile_plan(events,meta,dict(operations=ops),'test')
    audit(updated)
    print([(l,sum(e['layer']==l and e['op']=='stroke' for e in updated)) for l,_ in LAYERS],flush=True)
    save_plan('R51','R50',ops,'回退损伤轮廓的局部改动，保留连续肤色，分层叠加水痕转折与高光。')
