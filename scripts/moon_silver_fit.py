"""A ruler for the specific silver study. Nudge selected handles, keep strokes and layers fixed."""
from moon_silver import OUT,BOX,plan
from moon_patch_review import inspect,load,near,compile_plan,Canvas,ROOT
from src.brush_limits import rebuild
from moon_direct import fit
import cv2 as cv
import numpy as np
from PIL import Image
import json
from copy import deepcopy

# Explicit art direction. Each stroke stays within this distance of its sketch in px.
limits={'silver_face':2.0,'silver_tip':2.4,'silver_ridge':2.0,'s0256':3.5,'s1121':3.5,
        's1974':3.0,'s2506':2.,'R34_0085':3.5,'s2534':1.5,'R30_0616':2.0}
rect=(310,1712,480,1900)
def mask(e,rect):
    x,y,r,b=rect
    with Canvas(r-x,b-y,(x,y),adapter=fit.adapter) as c:
        c.store=fit.store
        c.create_layer(e['layer'])
        c.draw_stroke(e)
        return c.export_layer(e['layer'])[:,:,3].astype('f')/255

def trial(polish=False):
    meta,orig=load('R55')
    doc=plan('second')
    ops=doc['operations']
    ops[:]=[o for o in ops if o.get('id') not in ('s2543','R30_0646')]
    ops.append(dict(op='delete',ids=['s2543','s1962','R30_0646']))
    if polish:
        limits.update(s1515=2.,s1900=2.,s2865=2.,s2157=2.,s2578=2.)
        ops.extend([
          dict(op='patch',id='s1515',values=dict(control_points=[[354,1831,.09],[355,1844,.62],[356,1854,.78],[359,1864,.15]],diameter_px=9.5)),
          dict(op='patch',id='s1900',values=dict(control_points=[[365,1801,.09],[363,1813,.62],[361,1822,.81],[361,1836,.21]],color='#f6ffff',diameter_px=3.6)),
          dict(op='patch',id='s2865',values=dict(control_points=[[371,1880,.11],[365,1863,.61],[361,1846,.79],[362,1829,.11]],color='#f2f8ff',diameter_px=3.8)),
          dict(op='patch',id='s2578',values=dict(control_points=[[431,1859,.11],[414,1843,.53],[397,1823,.72],[381,1806,.83],[372,1791,.16]],color='#4a4555',diameter_px=3.1))])
    nudge(meta,orig,doc,rect,limits)
    folder=OUT/('sixth' if polish else 'fourth')
    folder.mkdir(exist_ok=True)
    (folder/'plan.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1))
    inspect('R55',BOX,6,folder,doc)

def nudge(meta,orig,doc,rect,limits,*,locked=(),steps=(1.4,1.,.6,.35,.2)):
    """Adjust only specified brush handles. Preserve authored moves and deletions."""
    x,y,r,b=rect
    ops=doc['operations']
    es,_=compile_plan(orig,meta,doc,'silver')
    layers={}
    for e in es:
        if e['op']!='stroke':layers[e['layer']]=e['visible']
    groups={k:[] for k in layers if layers[k]}
    for e in es:
        if e['op']=='stroke' and e['layer'] in groups and near(e,rect):
            groups[e['layer']].append(e)
    stack=[]
    initial={}
    with Canvas(r-x,b-y,(x,y)) as c:
        c.create_layer('static')
        n=0
        for items in groups.values():
            for e in items:
                if e['id'] in limits:
                    rgba=c.export_layer('static'+str(n) if n else 'static').astype('f')
                    stack.append((rgba[:,:,:3],rgba[:,:,3]/255.))
                    stack.append((e,mask(e,rect)))
                    initial[e['id']]=deepcopy(e)
                    n+=1
                    c.create_layer('static'+str(n))
                else:
                    c.draw_stroke(dict(e,layer='static'+str(n) if n else 'static'))
        rgba=c.export_layer('static'+str(n)).astype('f')
        stack.append((rgba[:,:,:3],rgba[:,:,3]/255.))
    target=np.float32(Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(rect))
    def band(z):
        g=cv.cvtColor(z,cv.COLOR_RGB2GRAY)
        return cv.GaussianBlur(g,(3,3),.6)-cv.GaussianBlur(g,(19,19),3.6)
    hi=band(target)
    def objective(z):
        d=z-target
        return cv.norm(d,cv.NORM_L1)/3+cv.norm(d,cv.NORM_L2SQR)*.0015+1.6*cv.norm(band(z)-hi,cv.NORM_L1)
    if set(limits)!=set(initial):raise ValueError(set(limits)-set(initial))
    for step in steps:
        z=np.zeros_like(target)
        saved=[]
        for k,(u,a) in enumerate(stack):
            if type(u)==dict:
                saved.append((k,z.copy()))
                u=fit.rgb(u['color'])
            z+=(u-z)*a[:,:,None]
        above=np.ones_like(a)
        score=objective(z)
        for k,before in reversed(saved):
            e,a=stack[k]
            above*=1-stack[k+1][1]
            c0=fit.rgb(e['color'])
            base=z-(c0-before)*(a*above)[:,:,None]
            key=e['id']
            first=initial[key]
            def consider(q,m=None):
                nonlocal score,a,z
                if m is None:
                    try:q['samples']=rebuild(q)
                    except ValueError:return
                    m=mask(q,rect)
                test=base+(fit.rgb(q['color'])-before)*(m*above)[:,:,None]
                val=objective(test)
                if val<score-1:
                    e.update(q);a=m;z=test;score=val
            original=np.float64(first['control_points'])
            for i in range(len(original)):
                for dim in range(3):
                    center=e['control_points'][i][dim]
                    for sign in [-1,1]:
                        pts=np.float64(e['control_points'])
                        pts[i,dim]=center+sign*(step if dim<2 else step*.115)
                        if abs(pts[i,dim]-original[i,dim])>(limits[key] if dim<2 else .32):continue
                        if not .04<=pts[i,2]<=1:continue
                        consider(dict(e,control_points=pts.round(3).tolist()))
            for factor in [.87,1.12]:
                d=round(e['diameter_px']*factor,3)
                if max(1.,.65*first['diameter_px'])<=d<=1.33*first['diameter_px']:
                    consider(dict(e,diameter_px=d))
            if key not in locked and key not in ('silver_face','silver_tip','silver_ridge'):
                for op in [.66,.85,1.]:consider(dict(e,opacity=op))
                for v in (-12,12):
                    c=fit.rgb(e['color'])+v
                    if abs(c-fit.rgb(first['color'])).max()<=36:consider(dict(e,color=fit.color(c)),a)
            stack[k]=(e,a)
            above*=1-a
        print('nudge',step,round(score),flush=True)
    # Export only sparse edits against the base. Bound geometry goes back to its guide.
    base={e['id']:e for e in orig}
    final=[]
    for e,_ in stack:
        if type(e)!=dict:continue
        key=e['id']
        if key not in base:
            op=next(o for o in ops if o['op']=='insert' and o['event']['id']==key)
            for k in ('color','diameter_px','control_points','opacity'):op['event'][k]=e[k]
            final.append(op)
            continue
        vals={k:e[k] for k in ('color','diameter_px','control_points','opacity') if e[k]!=base[key][k]}
        if 'guide_id' in e and 'control_points' in vals:
            final.append(dict(op='patch',id=e['guide_id'],values=dict(control_points=vals.pop('control_points'))))
        if vals:final.append(dict(op='patch',id=key,values=vals))
    inserts={o['event']['id']:o for o in final if o['op']=='insert'}
    doc['operations']=[inserts.get(o.get('event',{}).get('id'),o) for o in ops if o['op']!='patch']
    doc['operations']+=[o for o in final if o['op']=='patch']
    rebuilt,_=compile_plan(orig,meta,doc,'silver')
    by_id={e['id']:e for e in rebuilt}
    if list(by_id)!=[e['id'] for e in es]:
        raise ValueError('Export changed the set of strokes')
    for e in es:
        if e['op']=='stroke' and e['id'] not in {q.get('guide_id') for q in initial.values()} and any(by_id[e['id']][k]!=e[k] for k in
                ('control_points','color','opacity','diameter_px')):
            raise ValueError('Export changed '+e['id'])
    return doc

if __name__=='__main__':
    import sys
    trial('polish' in sys.argv)
