"""Build an early editable drawing. Match sparse lines to reference ridges."""
from view_moon_eyes import OUT,stream,ROOT,Canvas,Image,json,np
from moon_timeline import compile_plan
from src.sampling import freeze_samples
import cv2 as cv
from moon_prune import prepare,fit,read_image

def templates(events):
    # Exclude lighting, reflected highlights and most corrective overpainting.
    extras=set('0179 0184 0192 0206 0207 0220 0224 0256 0309 0336 0338 0352 0389 0391 0416 0443 0444 0475 0477 0479 0481 0531 0540 0542 0551 0557 0579 0603 0604 0605 0614 0616 0620 0626 0627 0628 0629 0648 0651 0652 0758 0764 0768 0783 0791 0803 0813 0816 0860 0882 0891 0964 0965 0985 1012 1013 1022 1026 1030 1062 1073 1089 1091 1113 1122 1134 1158 1160 1172 1175 1206 1208 1215 1216 1218 1219 1222 1223 1226 1227 1229 1232 1239 1255'.split())
    for e in events:
        k=e['id']
        if k.startswith('eye_') and k[5:] in ['root','crest','corner','lowerInk','edge','rim','tip1','tip2','tip3','ash1','ash2','ash3','lash1','lash2','lash3','fold','core2']:
            yield e
        elif k.startswith('R34_') and k[4:] not in ('0019','0032','0031'):
            yield e
        elif k in ['bang_edge_a','bang_edge_b','bang_tipline','R34_0019','R34_0032','R34_0031','s0116','s0139','s0729','s0108']:
            yield e
        elif k.startswith('s') and k[1:] in extras:yield e

def align(e,gray):
    # Fit a smooth displacement field normal to the original spline.
    # The ends have a much stronger prior to keep attached lash tips intact.
    pt=np.array(e['control_points'],float)
    s=np.array(e['samples'],np.float32)
    norm=np.gradient(s[:,:2],axis=0)[:,::-1].copy()
    norm[:,0]*=-1
    norm/=np.maximum(.01,np.linalg.norm(norm,axis=1,keepdims=True))
    eye=e['id'].startswith(('eye_','bang_'))
    delta=np.arange(-3 if eye else -6,3.1 if eye else 6.1,.5,dtype=np.float32)
    at=s[:,None,:2]-.5+norm[:,None,:]*delta[None,:,None]
    def probe(d):
        return cv.remap(gray,at+norm[:,None,:]*d,None,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
    g=probe(0.)
    a,b=probe(-2.8),probe(2.8)
    sign=1 if fit.rgb(e['color']).mean()>175 else -1
    ridge=sign*(g-.5*(a+b))
    strength=ridge+.14*np.abs(a-b)-(1.7 if eye else .56)*delta**2
    peaks=np.argmax(strength,axis=1)
    offset=delta[peaks]
    confidence=np.clip(strength.max(1)-6,0,75)
    if confidence.sum()<35:return pt.tolist()
    bas=np.eye(len(pt))
    mat=np.stack([np.interp(s[:,3],pt[:,3],v) for v in bas],axis=1)
    A=(mat[:,:,None]*norm[:,None,:]).reshape(len(s),-1)
    D=np.diff(bas,axis=0)
    reg=12*bas+56*D.T@D
    reg[0,0]+=135;reg[-1,-1]+=135
    W=A.T*confidence
    off=np.linalg.solve(W@A+np.kron(reg,np.eye(2)),W@offset).reshape(-1,2)
    if eye:off[[0,-1]]=0
    pt[:,:2]+=np.clip(off,-2.2 if eye else -5,2.2 if eye else 5)
    return pt.round(3).tolist()

def choose(events,lines):
    # Accept only changes with useful visible contribution after all layers.
    lookup={e['id']:e for e in lines}
    ref=read_image(ROOT/'reference/source.jpg')
    gray=cv.GaussianBlur(cv.cvtColor(ref,cv.COLOR_RGB2GRAY),(5,5),.8)
    stack,base=prepare(events)
    error=base-ref
    above=np.ones(fit.shape,np.float32)
    chosen={}
    for layer,group in reversed(stack):
        remain=above.copy()
        reveal=np.zeros_like(remain)
        for m in reversed(group):
            w=remain[m.area]
            if m.fixed:reveal[m.area]+=w*m.a
            if m.e['id'] in lookup:
                e=m.e
                start=np.array(e['control_points'])
                shift=np.array(align(e,gray))-start
                z=error[m.area]
                def cost(img):
                    g=cv.cvtColor(img,cv.COLOR_RGB2GRAY)
                    hi=g-cv.GaussianBlur(g,(7,7),1.2)
                    return cv.norm(img,cv.NORM_L1)+.003*cv.norm(img,cv.NORM_L2SQR)+1.4*cv.norm(hi,cv.NORM_L1)
                best=cost(z)
                winning=None
                before=(m.c-m.before)*w[:,:,None]
                for amount in (1.,.5):
                    pts=(start+amount*shift).round(3).tolist()
                    if np.max(abs(start-pts))<.05:continue
                    m.e=dict(e,**freeze_samples(pts,e['preset'],e['sample_step_px']))
                    full=m.render(1)
                    x=m.area[1].start-m.x;y=m.area[0].start-m.y
                    a=full[y:y+m.a.shape[0],x:x+m.a.shape[1]]
                    if cv.sumElems(full)[0]-cv.sumElems(a)[0]>.1:continue
                    trial=z+before*(a-m.a)[:,:,None]
                    score=cost(trial)
                    if score+20<best:
                        best=score
                        winning=(a,trial,pts)
                if winning:
                    m.a,trial,pts=winning
                    z[:]=trial
                    chosen[e['id']]=pts
            w*=1-m.a
        above=remain+reveal
    return chosen

def build(events,adjust):
    ops=[]
    anchor='s0046'
    guides={e['id'] for e in events if e['id'].startswith('guide_')}
    line_ids=[]
    # Lower the opacity of broad construction axes now that final forms exist.
    for e in events:
        if e['op']=='stroke' and e['layer']=='sketch' and e['id'] not in guides:
            ops.append(dict(op='patch',id=e['id'],values=dict(opacity=.16)))
    for e in templates(events):
        uid=e['id']
        gid='guide_'+(uid[4:] if uid.startswith('eye_') else uid)
        pts=adjust.get(uid,e['control_points'])
        vals=dict(control_points=pts,color='#ffe4e6',diameter_px=2.85 if uid.startswith('eye_') else 3.8)
        if gid in guides:
            ops.append(dict(op='patch',id=gid,values=vals))
        else:
            guide=dict(op='stroke',id=gid,layer='sketch',group='linework',intent=e['intent'],preset='taper',
                       opacity=1.,flow=1.,tags=['linework',uid],sample_step_px=e['sample_step_px'],**vals)
            ops.append(dict(op='insert',after=anchor,event=guide))
            anchor=gid
        ops.append(dict(op='bind',id=uid,guide=gid))
        line_ids.append(gid)
    assert guides<=set(line_ids)
    return ops

def paper(events,name):
    with Canvas(1727,2428) as c:
        c.create_layer('sketch')
        for e in events:
            if not e['id'].startswith('guide_'):continue
            c.draw_stroke(dict(e,color='#242136',diameter_px=e['diameter_px']*.85))
        ink=Image.fromarray(c.export_layer('sketch'))
        out=Image.new('RGB',ink.size,'#fffdf9')
        out.paste(ink,mask=ink.getchannel('A'))
        out.save(OUT/(name+'.png'))
        out.thumbnail((850,1196),Image.Resampling.LANCZOS)
        out.save(OUT/(name+'_small.png'))

if __name__=='__main__':
    import sys
    es,m=stream(41)
    lines=list(templates(es))
    adjust=choose(es,lines) if '--fit' in sys.argv else {}
    print('lines',len(lines),'adjusted',len(adjust),flush=True)
    ops=build(es,adjust)
    a,b=compile_plan(es,m,dict(operations=ops),'study')
    paper(a,'lines' if adjust else 'rough')
    if adjust:
        (OUT/'aligned.json').write_text(json.dumps(adjust,indent=1))
        from moon_clarity import save_plan
        save_plan('R42','R41',ops,'第二阶段建立全图结构线，自动沿法向校准，后续勾线继承早期几何')
