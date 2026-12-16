"""Evaluate both wing opacity and colour. The outline is a scoring guide only."""
from moon_hand_commit import joined
from src.engine import read_events_jsonl
from moon_hand_fit import *
from moon_clarity import save_plan
import sys

def guide():
    outline=[
     [(229,85),(243,89),(263,98),(282,103),(289,110),(295,137),(292,161),(277,156),(258,143),(244,124),(233,102)],
     [(291,163),(296,139),(305,125),(332,107),(348,99),(362,97),(387,100),(410,104),(429,109),(414,127),(396,142),(368,156),(341,164),(320,166)],
     [(292,162),(287,190),(273,204),(266,207),(226,205),(202,203),(218,186),(238,172),(254,166),(272,163)],
     [(292,162),(313,169),(333,179),(348,193),(361,211),(370,231),(376,254),(377,267),(358,264),(341,258),(322,249),(307,237),(295,220),(286,204),(287,186)]]
    a=np.zeros(G.shape[:2],np.float32)
    for poly in outline:cv.fillPoly(a,[np.int32(poly)],1)
    return cv.GaussianBlur(a,(7,7),.95)

def trial():
    m,adj=joined('B')
    strokes=m['wings']
    bg=np.float32(Image.open(OUT/'B_shadow.png').convert('RGB'))
    target=guide()
    for n,lam in enumerate([0,66,30,12]):
        if lam:improve(strokes,bg,5,target,lam)
        with Canvas(690,460,BOX[:2]) as canvas:
            canvas.create_layer('hand_wings')
            for e in strokes:canvas.draw_stroke(e)
            rgba=canvas.export_layer('hand_wings')
            err=np.abs(np.float32(rgba[:,:,3])/255-target).sum()
            Image.fromarray(rgba).save(OUT/f'wing_trial_{n}.png')
        ops=operations(m,'program')+adj
        es,_=compile_plan(ES,META,dict(operations=ops),'candidate')
        audit(es)
        im=render(es)
        im.save(OUT/f'wing_view_{n}.png')
        print(n,err,metrics(im)['butterfly'],flush=True)
        (OUT/f'wing_pass_{n}.json').write_text(json.dumps(strokes))
if __name__=='__main__':trial()

def edits(n):
    old={e['id']:e for e in joined('B')[0]['wings']}
    ops=[]
    for e in json.loads((OUT/f'wing_pass_{n}.json').read_text()):
        diff={k:e[k] for k in ('control_points','color','opacity','diameter_px') if e[k]!=old[e['id']][k]}
        if diff:ops.append(dict(op='patch',id=e['id'],values=diff))
    if str(n) in ('4','5'):
        ops.append(dict(op='move',ids=['hand_wings_02','hand_wings_05','hand_wings_14'],
                        layer='hand_shadow',after='hand_extra_shadow_5'))
    return ops

def record(n):
    save_plan('R54','R53',edits(n),'保留手部结构，调整既有笔触和受光底色归属。同时核对独立轮廓与叠画颜色。')

def refine(n):
    from moon_hand_edges import sharpen
    strokes=json.loads((OUT/f'wing_pass_{n}.json').read_text())
    sharpen(strokes,np.float32(Image.open(OUT/'B_shadow.png').convert('RGB')))
    (OUT/f'wing_pass_{n}e.json').write_text(json.dumps(strokes))
    with Canvas(690,460,BOX[:2]) as canvas:
        canvas.create_layer('hand_wings')
        for e in strokes:canvas.draw_stroke(e)
        rgba=canvas.export_layer('hand_wings')
        print('alpha gap',np.abs(np.float32(rgba[:,:,3])/255-guide()).sum())
        Image.fromarray(rgba).save(OUT/f'wing_trial_{n}e.png')

def regroup():
    from moon_hand_edges import sharpen
    strokes=json.loads((OUT/'wing_pass_3e.json').read_text())
    m,adj=joined('B')
    selected=['hand_wings_02','hand_wings_05','hand_wings_14']
    m['wings']=[]
    for e in strokes:
        if e['id'] in selected:
            e['layer']='hand_shadow'
            m['shadow'].append(e)
        else:m['wings'].append(e)
    data=[]
    with Canvas(690,460,BOX[:2]) as canvas:
        canvas.create_layer('hand_shadow')
        for e in m['shadow']:canvas.draw_stroke(e)
        a=canvas.export_layer('hand_shadow')
        bg=np.float32(Image.open(OUT/'B_bare.png').convert('RGB'))
        bg+=(a[:,:,:3]-bg)*(np.float32(a[:,:,3:4])/255)
    target=guide()
    for tag,lam in [('4',62),('5',20)]:
        improve(m['wings'],bg,4,target,lam)
        sharpen(m['wings'],bg)
        with Canvas(690,460,BOX[:2]) as c:
            c.create_layer('hand_wings')
            for e in m['wings']:c.draw_stroke(e)
            rgba=c.export_layer('hand_wings')
            print('gap',np.abs(np.float32(rgba[:,:,3])/255-target).sum())
            Image.fromarray(rgba).save(OUT/f'wing_trial_{tag}.png')
        (OUT/f'wing_pass_{tag}.json').write_text(json.dumps(m['shadow'][-3:]+m['wings']))

def tips():
    strokes=json.loads((OUT/'wing_pass_5.json').read_text())
    ends={'hand_wings_15':(369,255,.14),'hand_wings_16':(372,256,.085),'hand_wings_06':(428,110,.075),'hand_extra_wings_30':(376,265,.085)}
    for e in strokes:
        if e['id'] in ends:
            xy=np.array(e['control_points'])
            x,y,p=ends[e['id']]
            xy[-1,:3]=[930+x,1690+y,p]
            e.update(reflow(e,xy))
    (OUT/'wing_pass_6.json').write_text(json.dumps(strokes))
    with Canvas(690,460,BOX[:2]) as c:
        c.create_layer('hand_wings')
        for e in strokes[3:]:c.draw_stroke(e)
        rgba=c.export_layer('hand_wings')
        print('gap',np.abs(np.float32(rgba[:,:,3])/255-guide()).sum())
        Image.fromarray(rgba).save(OUT/'wing_trial_6.png')
    change=[o for o in edits(6) if o.get('id') in ends]
    (OUT/'tips.json').write_text(json.dumps(change))
    src=ROOT/'runs/Moon_R54'
    es,_=compile_plan(read_events_jsonl(src/'events.jsonl'),json.loads((src/'run.json').read_text()),dict(operations=change),'candidate')
    audit(es)
    im=render(es)
    print(metrics(im)['butterfly'])
    im.save(OUT/'wing_view_6.png')

def final_pass():
    from moon_hand_edges import sharpen
    src=ROOT/'runs/Moon_R54'
    before=read_events_jsonl(src/'events.jsonl')
    meta=json.loads((src/'run.json').read_text())
    ops=json.loads((OUT/'tips.json').read_text())
    es,_=compile_plan(before,meta,dict(operations=ops),'candidate')
    active=[e for e in es if e.get('layer') in ['hand_shadow','hand_wings'] and e['op']=='stroke']
    observed={e['id']:deepcopy(e) for e in active}
    bg=np.float32(Image.open(OUT/'B_bare.png').convert('RGB'))
    improve(active,bg,4,locked_layer='hand_wings')
    sharpen(active,bg)
    changes=[]
    for e in active:
        if e["layer"]=="hand_wings" and e["diameter_px"]>6.5:continue
        diff={k:e[k] for k in ('control_points','color','diameter_px','opacity') if e[k]!=observed[e['id']][k]}
        if diff:changes.append(dict(op='patch',id=e['id'],values=diff))
    es,_=compile_plan(before,meta,dict(operations=ops+changes),'candidate')
    audit(es)
    im=render(es)
    print(metrics(im)['butterfly'])
    im.save(OUT/'wing_view_7.png')
    (OUT/'final_tips.json').write_text(json.dumps(ops+changes))

def bounce():
    src=ROOT/'runs/Moon_R54'
    ops=json.loads((OUT/'tips.json').read_text())
    before=read_events_jsonl(src/'events.jsonl')
    meta=json.loads((src/'run.json').read_text())
    pts=[[930+x,1690+y,p] for x,y,p in [(362,215,.09),(371,236,.51),(376,248,.75),(380,258,.24)]]
    e=dict(id='hand_reflection',op='stroke',layer='hand_shadow',group='hand_shadow',intent='蝶下指根受光',tags=['手背与白蝶'],preset='taper',flow=1.,color='#efe6e7',diameter_px=17.,opacity=.98,**freeze_samples(pts,'taper',.77,148))
    e.pop('samples',None)
    ops.append(dict(op='insert',after='hand_wings_14',event=e,gap_ms=480))
    es,_=compile_plan(before,meta,dict(operations=ops),'candidate')
    audit(es)
    im=render(es)
    print(metrics(im)['butterfly'])
    im.save(OUT/'wing_view_8.png')
    (OUT/'bounce.json').write_text(json.dumps(ops))

def publish_tips():
    save_plan('R55','R54',json.loads((OUT/'bounce.json').read_text()),'收回右侧两翼越界的笔尾，在投影层补一笔指根反光。')
