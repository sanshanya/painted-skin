"""Lock the occluded knuckles, then re-fit only butterfly strokes and contact shadows."""
from moon_hand_refine import *
from moon_clarity import save_plan

def protected(mix):
    m,adj=json.loads((OUT/'refined.json').read_text())
    init=clean(json.loads((OUT/'initial.json').read_text()),mix)
    # Keep the five finger contours continuous beneath the ornament.
    m['program'][:6]=init['program'][:6]
    for e in m['program'][:6]:
        e['opacity']=round(.70*e['opacity'],3)
        if e['id'].endswith('05'):
            # Visible end already has an ink edge in the shared pass.
            q=np.array(e['control_points'])
            q[-1,:2]=O+[359,189]
            q[-2,:2]=O+[333,179]
            q[-1,2]=.09
            e.update(reflow(e,q))
        if e['id'].endswith('04'):
            pts=np.array(e['control_points'])
            pts[-1,:2]=O+[387,200]
            e.update(reflow(e,pts))
    m['shared'][6]=init['shared'][6]
    for e in m['program']:
        if e['id']=='hand_extra_structure_7':e['color']='#f2f2ed'
        if e['id']=='hand_extra_structure_8':e['color']='#553b51'
    return m,adj

def real(m,adj,show=True):
    ops=operations(m,'program')+adj
    es,_=compile_plan(ES,META,dict(operations=ops),'candidate')
    if not show:es=[e for e in es if e['layer'] not in ('hand_wings','hand_shadow')]
    return render(es)

def run_final():
    a,adj=protected(0.)
    b,_=protected(.8)
    under=[]
    for name,m in [('A',a),('B',b)]:
        im=real(m,adj,False)
        im.save(OUT/(name+'_hand.png'))
        under.append(np.float32(im))
    improve(b['shadow']+b['wings'],np.mean(under,axis=0),4)
    for k in ('shadow','wings'):a[k]=deepcopy(b[k])
    for name,m in [('A',a),('B',b)]:
        im=real(m,adj)
        im.save(OUT/(name+'_final.png'))
        (OUT/(name+'.json')).write_text(json.dumps([m,adj]))
        print(name,metrics(im),flush=True)
if __name__=='__main__':run_final()
