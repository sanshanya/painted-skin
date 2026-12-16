"""Move early repairs and refit upstream brush choices through the surviving overpaint."""
from moon_prune import *
from moon_timeline import move
from moon_detail import weighted_color
from src.sampling import freeze_samples

def stage6():
    # Revisit all early object targets. Separate the 61 previously topmost repairs
    # from the upper highlight and contour passes. Keep the same relative depth
    # where later erasers would otherwise destroy the earlier work.
    ops=[move(['L0921','L1124','L1259'],'s0365'),
         move([f's{i:04d}' for i in range(1260,1271)],'s0402'),
         move([f's{i:04d}' for i in range(1271,1321)],'s1270')]
    return dict(base='Moon_R21',operations=ops)

def variants(e):
    d=e['diameter_px']
    pts=e['control_points']
    for f in (.88,1.12):
        yield dict(e,diameter_px=round(d*f,5))
    if not (12<d<250):return
    offset=min(12,max(2,round(.09*d)))
    for i in range(len(pts)):
        for x,y in [(offset,0),(-offset,0),(0,offset),(0,-offset)]:
            q=list(pts)
            a,b,p,t=q[i]
            q[i]=[a+x,b+y,p,t]
            yield dict(e,**freeze_samples(q,e['preset'],e['sample_step_px']))

def refit(plan):
    source,meta=load()
    es,_=compile_plan(source,meta,plan,'candidate')
    stack,base=prepare(es)
    ref=read_image(ROOT/'reference/source.jpg')
    diff=base-ref
    print('initial',float(np.abs(diff).mean()/255),flush=True)
    above=np.ones(fit.shape,np.float32)
    changes=[]
    for layer,group in reversed(stack):
        remain=above.copy()
        exposed=np.zeros_like(remain)
        for m in reversed(group):
            w=remain[m.area]
            if m.fixed:exposed[m.area]+=w*m.a
            elif (m.e['stage'][:2] in ('04','05','06','07','08') and
                  layer not in ('night','lights') and m.width<370 and cv.sumElems(w*m.a)[0]>18):
                z=diff[m.area]
                before=m.before.astype(np.float32)
                left=z-(m.c-before)*(w*m.a)[:,:,None]
                best=cv.norm(z,cv.NORM_L1)
                orig=m.e
                winner=orig
                def alphas():
                    yield orig,m.a
                    x=m.area[1].start-m.x
                    y=m.area[0].start-m.y
                    for e in variants(orig):
                        m.e=e
                        full=m.render(1)
                        # The optimizer needs the halo too. Skip a trial that
                        # outgrows the currently stored window.
                        a=full[y:y+m.a.shape[0],x:x+m.a.shape[1]]
                        if cv.sumElems(full)[0]-cv.sumElems(a)[0]<.01:
                            yield e,a
                for e,a in alphas():
                    u=w*a
                    if cv.sumElems(u)[0]<4:continue
                    proposal=left+(m.c-before)*u[:,:,None]
                    loss=cv.norm(proposal,cv.NORM_L1)
                    if loss<best-40:
                        winner=e;best=loss;chosen=a;solution=proposal
                if winner is orig:chosen=m.a
                # Estimate a single visible colour conditioned on all later strokes.
                u=w*chosen
                proposal=left+(m.c-before)*u[:,:,None]
                q=weighted_color(np.broadcast_to(m.c,proposal.shape),
                                 m.c-proposal,u)
                if q is not None:
                    c=m.c+np.clip(q-m.c,-18,18)
                    trial=proposal+(c-m.c)*u[:,:,None]
                    loss=cv.norm(trial,cv.NORM_L1)
                    if loss<best-50:
                        winner=dict(winner,color=fit.color(c))
                        solution=trial
                m.e=winner
                if winner is not orig:
                    z[:]=solution
                    m.a=chosen
                    patch={k:winner[k] for k in ['control_points','diameter_px','color'] if orig[k]!=winner[k]}
                    changes.append(dict(op='patch',id=orig['id'],values=patch))
            w*=1-m.a
        above=remain+exposed
        print(layer,len(changes),np.abs(diff).mean()/255,flush=True)
    return dict(base='Moon_R21',operations=plan['operations']+changes)

if __name__=='__main__':
    result=refit(stage6())
    (OUT/'refit.json').write_text(json.dumps(result,ensure_ascii=False,indent=1)+'\n')
    solve(result,[('Moon_R24',900),('Moon_R24_light',2350)])
