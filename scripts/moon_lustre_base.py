"""Check softness of existing shadow strokes, before water and light."""
from moon_lustre import *
from moon_patch_review import near
from moon_skin_trials import score,cost

def test():
    box=(935,1310,1310,1645)
    l,t,r,b=box
    ox,oy=832,1216
    _,events=load('R67')
    goal=np.float32(Image.open(REF).crop(box))
    source=[e for e in events if near(e,(ox,oy,r+80,b+80))]
    layers={e['id']:e['layer'] for e in source}
    with Canvas(r+80-ox,b+80-oy,(ox,oy)) as c:
        c.apply_events(source)
        edits=[]
        def render():
            return Image.fromarray(c.composite()).convert('RGB').crop((l-ox,t-oy,r-ox,b-oy))
        a=render()
        for keys in [('s0349',),('s1648','s1659','s2187'),('R30_0607','R30_0206','R30_0158')]:
            layer=layers[keys[0]]
            active=c._get_layer(layer)
            initial=[e for e in source if e['op']=='stroke' and e['layer']==layer]
            saved={}
            def apply(selected):
                active.invalidate()
                c.adapter.surface_clear(active.surface)
                c.apply_events(dict(e,**selected.get(e['id'],{})) for e in initial)
            for key in keys:
                base=score(np.float32(render()),goal)
                best=cost(base)
                chosen=None
                for h in [.15,.4,.63,.78,.98]:
                    settings=dict(hardness=h)
                    apply({**saved,key:settings})
                    v=score(np.float32(render()),goal)
                    if cost(v)<best-.0001 and v[0]<base[0]:
                        best,chosen=cost(v),settings
                if chosen:
                    saved[key]=chosen
                    edits.append(dict(op='patch',id=key,values=chosen))
                apply(saved)
                print(key,chosen,cost(base)-best,flush=True)
        z=render()
        compare_sheet([('原画',Image.fromarray(np.uint8(goal))),('R67',a),('改硬度',z)],1,OUT/'early.png')
        (OUT/'early.json').write_text(json.dumps(edits,indent=1))

def soft():
    _,events=load('R67')
    l,t,r,b=977,1300,1305,1610
    ox,oy=896,1216
    box=(l,t,r,b)
    src=[e for e in events if near(e,(ox,oy,r+64,b+64))]
    # Compare real layer-local passes before water. Keep deliberate garment lines.
    proposed=[
        ('clothes','s0349',48,6,[(1064,1430,.1),(1091,1451,.92),(1124,1482,.87),(1150,1500,.1)]),
        ('clothes','s0349',49,7,[(1085,1431,.1),(1143,1448,.84),(1180,1464,.9),(1225,1495,.09)]),
        ('detail16','s1659',56,8,[(1053,1407,.15),(1107,1432,.86),(1154,1440,.9),(1228,1472,.08)]),
        ('detail16','s2187',24,4,[(1072,1443,.1),(1086,1456,.84),(1103,1477,.85),(1128,1501,.05)]),
        ('detail21','R30_0607',19,3,[(1086,1464,.08),(1102,1484,.72),(1126,1508,.69),(1143,1525,.06)])]
    selected=[]
    target=np.float32(Image.open(REF).crop(box))
    with Canvas(r+64-ox,b+64-oy,(ox,oy)) as c:
        c.apply_events(src)
        def render():
            return Image.fromarray(c.composite()).convert('RGB').crop((l-ox,t-oy,r-ox,b-oy))
        orig=render()
        base=score(np.float32(orig),target)
        for i,(layer,anchor,d,s,p) in enumerate(proposed):
            ev=dict(id='lustre_soft_'+str(i),op='stroke',layer=layer,preset='blur',strength=.78,
                    hardness=.15,blur_radius_px=s,diameter_px=d,sample_step_px=1.6,control_points=[list(q) for q in p],
                    intent='柔化胸前阴影接缝，给水线留出转面',group='肤色明暗交界',tags=['皮肤'])
            op=dict(op='insert',after=anchor,event=ev,gap_ms=420)
            def rebuild_layer(ops):
                a=c._get_layer(layer)
                c.adapter.surface_clear(a.surface)
                a.invalidate()
                for e in src:
                    if e['op']=='stroke' and e['layer']==layer:
                        c.draw_stroke(e)
                        for o in ops[::-1]:
                            if e['id']==o['after']:
                                q=o['event']
                                c.draw_stroke({**q,**freeze_samples(q['control_points'],'blur',1.6)})
            rebuild_layer(selected+[op])
            z=score(np.float32(render()),target)
            print(i,base[:2],z[:2],flush=True)
            if z[0]<base[0] and cost(z)<cost(base)-.001:
                selected.append(op)
                base=z
            else:rebuild_layer(selected)
        final=render()
        compare_sheet([('原画',Image.fromarray(np.uint8(target))),('R67',orig),('提前柔化',final)],1,OUT/'soft.png')
        (OUT/'soft.json').write_text(json.dumps(selected,ensure_ascii=False,indent=1))

if __name__=='__main__':
    test()
    soft()
