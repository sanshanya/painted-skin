"""Use named review windows to find useful revisions to already visible gestures.
The windows are for scoring only. Every candidate is rendered as one whole mark.
"""
from moon_visible_review import OUT, ROOT, AREAS, read_events_jsonl, np, fit, json
from moon_clarity import source, read_image, cv, save_plan, prepare
from moon_align import motion, shift_points
from moon_linework import align
from moon_timeline import compile_plan
from moon_regions import features, difference, summarize, windows
from src.brush_limits import audit, rebuild
from src.sampling import freeze_samples
from PIL import Image

def luminance(z):
    return cv.cvtColor(z, cv.COLOR_RGB2GRAY)

def local(g):
    return cv.GaussianBlur(g,(3,3),.6) - cv.GaussianBlur(g,(21,21),4.)

def choose(m, trans, image, goal, field, gray, focus, old):
    orig = m.e
    view = image[m.area]
    ref = goal[m.area]
    weight = focus[m.area]
    ink = m.width<13
    base = view - ((m.c-m.before)*(m.a*trans)[:,:,None])
    target = local(luminance(ref))
    ref_edges=cv.Canny(np.uint8(np.clip(luminance(ref),0,255)),45,100,L2gradient=True)
    # Emphasise local details at the target. Always measure the stroke outside it too.
    def metrics(v):
        err = np.mean(np.abs(v-ref),axis=2)
        grain = np.abs(local(luminance(v))-target)
        cost = err + grain*(1.45 if ink else .88)
        if not ink:
            cost += .55*np.abs(cv.GaussianBlur(luminance(v-ref),(25,25),5))
        if ink:
            edges = cv.Canny(np.uint8(np.clip(luminance(v),0,255)),45,100,L2gradient=True)
            cost += 40*((ref_edges>0)&(cv.distanceTransform(255-edges,cv.DIST_L2,3)>2.8))
            cost += 30*((edges>0)&(cv.distanceTransform(255-ref_edges,cv.DIST_L2,3)>2.8))
        return float((cost*weight).sum()),float((cost*(1-weight)).sum()),float(err.sum())
    initial = metrics(view)
    best,chosen,alpha=0.,orig,m.a
    def consider(e,a):
        nonlocal best,chosen,alpha
        paint = fit.rgb(e['color'])
        v = base+(paint-m.before)*(a*trans)[:,:,None]
        inside,outside,mae=metrics(v)
        gain = initial[0]-inside
        harm = outside-initial[1]
        if gain<60 or harm>max(8.,gain*.08) or mae>initial[2]+8: return
        score = gain-max(0,harm)*3
        if score>best+12:
            best,chosen,alpha=score,e,a
            view[:]=v
    def trial(e):
        m.e=e
        a=m.render(1)
        x=m.area[1].start-m.x
        y=m.area[0].start-m.y
        roi=a[y:y+m.a.shape[0],x:x+m.a.shape[1]]
        if cv.sumElems(a)[0]-cv.sumElems(roi)[0] < .1:
            consider(e,roi.copy())
    if m.width<170:
        pts,delta,dp=shift_points(m,field)
        def test_path(p):
            p=p.round(3)
            candidate=dict(orig,**freeze_samples(p.tolist(),orig['preset'],orig['sample_step_px']))
            try: rebuild(candidate)
            except ValueError: return
            trial(candidate)
        for factor in (.55,1.0):
            q=pts.copy()
            q[:,:2]+=np.clip(delta,-3,3)*factor
            if m.width>12:q[:,2]=np.clip(q[:,2]+dp*factor,.03,1.)
            test_path(q)
        if ink:
            test_path(np.array(align(orig,gray)))
            if old is not None:trial(old)
        for ratio in ((.76,1.23) if ink else (.87,1.13)):
            trial(dict(chosen,diameter_px=max(1.,round(orig['diameter_px']*ratio,3))))
        if ink or orig['opacity']<1:
            for o in sorted({round(orig['opacity']*.72,3),1.}):
                trial(dict(chosen,opacity=o))
    # Broad early marks fit the low-frequency residual to avoid encoding water glints.
    w = alpha*trans
    den = (w*w*(1+weight)).sum()
    if den>2:
        residual=ref-view
        if not ink:residual=cv.GaussianBlur(residual,(25,25),5)
        step = (residual*(w*(1+weight))[:,:,None]).sum((0,1))/den
        c=fit.rgb(chosen['color'])
        for f in (1.,.5):
            color=fit.color(np.rint(c+np.clip(step*f,-12,12)))
            consider(dict(chosen,color=color),alpha)
    m.e=chosen
    m.a=alpha
    change={k:chosen[k] for k in ('control_points','diameter_px','color','opacity') if orig[k]!=chosen[k]}
    return change,round(best,1)

def plan(events):
    earlier={e['id']:e for e in read_events_jsonl(ROOT/'runs/Moon_R45/events.jsonl')}
    trace=json.loads((OUT/'visible.json').read_text())
    # Propose edits in the owning chapter, including the original linked underdrawing.
    selected={}
    for k,rows in trace.items():
        for row in rows:
            if row['inside']<16 or row['outside']>row['inside']*4: continue
            if k=='hood' and row['layer'] in ('back','night','distant'):continue
            if k in ('skin','arm') and row['diameter']<12:continue
            selected[row['id']]=k
    focus={}
    for k,(x,y,u,v) in AREAS.items():
        arr=np.zeros(fit.shape,np.float32)
        arr[y:v,x:u]=1
        focus[k]=arr
    ref=read_image(ROOT/'reference/source.jpg')
    gray=cv.GaussianBlur(luminance(ref),(3,3),.62)
    image=source('R49')
    field=motion(image,ref)
    stack,_=prepare(events)
    above=np.ones(fit.shape,np.float32)
    ops=[]
    log=[]
    for layer,group in reversed(stack):
        remain=above.copy()
        revealed=np.zeros_like(above)
        for m in reversed(group):
            weight=remain[m.area]
            e=m.e
            uid=e['id']
            if m.fixed:
                revealed[m.area]+=weight*m.a
            elif uid in selected and m.a.size and m.a.size<620000:
                k=selected[uid]
                values,gain=choose(m,weight,image,ref,field,gray,focus[k],earlier.get(uid))
                if values:
                    log.append([k,uid,e['stage'],list(values),gain])
                    if 'control_points' in values and e.get('guide_id'):
                        ops.append(dict(op='patch',id=e['guide_id'],values={'control_points':values.pop('control_points')}))
                    if values:ops.append(dict(op='patch',id=uid,values=values))
            weight*=1-m.a
        above=remain+revealed
        print(layer,len(ops),flush=True)
    (OUT/'changes.json').write_text(json.dumps(log,ensure_ascii=False,indent=1))
    return ops

def main():
    events=read_events_jsonl(ROOT/'runs/Moon_R49/events.jsonl')
    meta=json.loads((ROOT/'runs/Moon_R49/run.json').read_text())
    ops=plan(events)
    (OUT/'proposals.json').write_text(json.dumps(ops))
    edited,_=compile_plan(events,meta,dict(operations=ops),'candidate')
    audit(edited)
    save_plan('R50','R49',ops,'按可见笔迹回溯肤色、指间投影、白蝶和翅脉。调整早期笔画并重放上层。')

if __name__=='__main__': main()
