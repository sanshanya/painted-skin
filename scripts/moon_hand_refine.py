from moon_hand_fit import *

def extra(m):
    for line in Path(__file__).with_suffix('.paint').read_text().splitlines():
        if line.startswith('@'):
            key=line[1:]
            continue
        col,d,o,*p=line.split()
        pts=np.array([list(map(float,v.split(','))) for v in p])
        pts[:,:2]+=O
        layer='hand_'+key
        name='hand_extra_'+key+'_'+str(len(m[key]))
        e=dict(id=name,op='stroke',layer=layer,group=layer,intent='衔接指缘' if key=='structure' else '收紧蝶饰',
               tags=['手背与白蝶'],preset='taper',flow=1.,color='#'+col,opacity=float(o),diameter_px=float(d),
               **freeze_samples(pts.tolist(),'taper',.77,148))
        e['samples']=rebuild(e)
        m[key].append(e)

def clean(m,mix):
    # Match visible finger ends. Only the starts behind the wings are inferred.
    for j,(a,b) in enumerate(zip(m['program'],m['model'])):
        pts=np.array(a['control_points'])
        q=np.array(b['control_points'])
        if j>=2:
            n=min(len(q),len(pts))
            pts[:n,:2]+=(q[:n,:2]-pts[:n,:2])*np.linspace(mix,0,n)[:,None]
            m['program'][j]=reflow(a,pts)
    m['program']=m['program'][2:]
    m['structure']=[]
    extra(m)
    m['program'].extend(m.pop('structure'))
    m['wings']=[e for e in m['wings'] if e['id'] not in ('hand_wings_04','hand_wings_18')]
    return m

def run(mix=.8,tag='refined'):
    m=clean(json.loads((OUT/'initial.json').read_text()),mix)
    blank=np.float32(render([e for e in BASE if e['id'] not in BRACELET]))
    events=m['shared']+m['program']+[deepcopy(e) for e in ES if e['id'] in BRACELET]+m['shadow']+m['wings']
    improve(events,blank,6)
    current={e['id']:e for e in events}
    adj=[]
    for e in ES:
        if e['id'] in BRACELET:
            new=current[e['id']]
            values={k:new[k] for k in ('opacity','control_points','diameter_px','color') if new[k]!=e[k]}
            if values:adj.append(dict(op='patch',id=e['id'],values=values))
    (OUT/(tag+'.json')).write_text(json.dumps([m,adj]))
    ops=operations(m,'program')+adj
    es,_=compile_plan(ES,META,dict(operations=ops),'candidate')
    im=render(es)
    im.save(OUT/(tag+'.png'))
    render([e for e in es if e['layer'] not in ('hand_wings','hand_shadow')]).save(OUT/(tag+'_hand.png'))
    print(metrics(im),flush=True)
    audit(es)
if __name__=='__main__':run()
