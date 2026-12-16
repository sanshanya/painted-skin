"""Cache only artwork replayed from the brush score for depth trials."""
from moon_ink_refit import *
from moon_patch_review import Canvas
# Layer and stable last event before a new line. The final entry is a fresh layer.
DEPTHS=[('polish','s1013'),('detail16','s2260'),('detail17','s2977'),('detail21','R33_0069'),
        ('detail21','glaze_facet'),('junction_ribbon','junction_ribbon_40')]
def prepared():
    meta,events=load('R69')
    ops=json.loads((OUT/'refit.json').read_text())
    f,_=compile_plan(events,meta,dict(operations=ops),'ink_test')
    return meta,events,ops,f
def cache():
    meta,_,ops,f=prepared()
    layers=[e['layer'] for e in f if e['op']=='layer.create' and e['layer'] not in ('sketch','tones')]
    order=[e for layer in layers for e in f if e['op']=='stroke' and e['layer']==layer]
    start=0
    z=np.zeros((2428,1727,3),'f')
    for i,(layer,last) in enumerate(DEPTHS):
        end=next(j for j,a in enumerate(order) if a['id']==last)+1
        with Canvas(1727,2428) as c:
            for e in order[start:end]:
                if e['layer'] not in c._by_id:c.create_layer(e['layer'])
                c.draw_stroke(e)
            rgba=c.composite()
            np.save(OUT/f'slice{i}.npy',rgba)
            z+=(np.float32(rgba[:,:,:3])-z)*(rgba[:,:,3:4].astype('f')/255)
        start=end
        print(i,last,flush=True)
    print('stack drift',np.abs(z-read_image(OUT/'base.png')).mean())
if __name__=='__main__':cache()
