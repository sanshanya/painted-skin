"""R45. Rebuild overlapping locks in depth order, then compare full brush strokes."""
import json
import numpy as np
import cv2 as cv
from PIL import Image
from moon_timeline import ROOT, compile_plan, move, Canvas
from view_moon_eyes import stream
from moon_eye_fit import patch
from src.sampling import freeze_samples
from moon_prune import Footprint, fit
from moon_clarity import save_plan

OUT=ROOT/'reports/moon_cleanup'
OUT.mkdir(exist_ok=True)
BOX=(416,332,1001,722)

def regroup(events):
    # Patches belong to the strand they describe, before the lock that hides it.
    src={e['id']:e for e in events}
    ops=[]
    def line(uid,color,d,pts,opacity=1.):
        ops.append(patch(src[uid].get('guide_id',uid),control_points=pts))
        ops.append(patch(uid,color='#'+color,diameter_px=d,opacity=opacity))
    def remove(names):
        ids=['s'+k if k.isdigit() else k for k in names.split()]
        assert all('guide_id' not in src[k] for k in ids)
        ops.append(dict(op='delete',ids=ids))
    remove('0744 0745 0975 0980 0982 0983 1432 1740 1822 1888 1927 1933 1937 2103 2135 2213 2341 2347 2381 2431 2527 2548 2574 2599 2633 2639 2666 2782 2882 2938 2962 R30_0406 R30_0486')
    line('s0198','594261',2.6,[[607,360,.14],[632,419,.84],[671,498,.77],[707,549,.71],[738,584,.09]])
    line('s0973','7b6278',1.8,[[646,461,.12],[679,518,.5],[711,557,.71],[740,580,.56],[767,589,.14]])
    line('s0742','fff3e8',10,[[676,500,.05],[705,542,.44],[737,574,.60],[766,588,.07]])
    line('s0741','665573',5.2,[[684,507,.03],[712,541,.76],[745,566,.86],[772,576,.13]])
    line('s0167','91748e',5.7,[[740,533,.06],[754,559,.91],[781,602,.88],[811,634,.04]])
    line('s0166','ccd5ef',27,[[765,386,.12],[763,473,.9],[764,533,.94],[779,580,.76],[798,608,.48],[826,631,.03]])
    line('R34_0027','483457',2.08,[[779,478,.14],[781,521,.58],[791,569,.73],[807,608,.6],[826,631,.28],[799,617,.74],[774,590,.76],[756,561,.74],[738,526,.16]])
    line('s0199','d4dcf6',17,[[803,284,.05],[809,375,.56],[793,440,.89],[765,496,.94],[726,552,.65],[698,584,.41],[672,601,.025]])
    line('s0200','756cc1',5.4,[[796,247,.03],[811,346,.54],[803,418,.86],[780,477,.84],[745,530,.83],[710,573,.66],[673,601,.035]])
    line('R34_0025','735184',2.45,[[733,250,.08],[751,301,.54],[757,376,.78],[755,445,.68],[740,504,.80],[719,548,.64],[692,585,.4],[672,601,.065]])
    line('R34_0026','39325b',2.18,[[783,222,.13],[803,286,.65],[814,365,.86],[805,431,.71],[780,487,.76],[742,540,.74],[705,581,.67],[672,601,.23]])
    ops.append(move(['s2285','s0742','s0198','s0973','s0741','s0167','s0166','R34_0027',
                     's0199','s0200','R34_0025','R34_0026'],'s0201','fringe'))
    return ops

def render(events,box=BOX):
    x,y,u,v=box
    with Canvas(u-x,v-y,(x,y)) as c:
        for e in events:
            if e['op']=='stroke':
                d=e['diameter_px']*2+6
                if not any(x-d<a<u+d and y-d<b<v+d for a,b,*_ in e['samples']):continue
            c.apply_event(e)
        return Image.fromarray(c.composite()).convert('RGB')

def preview(es,m,ops,name):
    a,b=compile_plan(es,m,dict(operations=ops),'trial')
    im=render(a)
    im.save(OUT/(name+'_native.png'))
    im.resize((1170,780)).save(OUT/(name+'.png'))
    ref=np.float32(Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(BOX))
    diff=np.abs(np.float32(im)-ref)/255
    print(name,b['stroke_count'],diff.mean(),diff[186:295,33:561].mean(),diff[108:315,245:414].mean(),flush=True)
    return a

# Evaluate trial strokes through the layers that remain in front of them.
# Only the compact controls and brush settings of the winner go into the plan.
from moon_detail import weighted_color
from copy import deepcopy
import sys

class Search:
    def __init__(self,events):
        self.count=0
        self.edges=False
        self.box=(365,150,1060,790)
        x,y,u,v=self.box
        self.target=cv.GaussianBlur(np.float32(Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(self.box)),(3,3),.52)
        self.marks=[]
        layers={e['layer']:e['visible'] for e in events if 'visible' in e}
        for layer in layers:
            if not layers[layer]:continue
            for e in events:
                if e['op']!='stroke' or e['layer']!=layer:continue
                d=e['diameter_px']*2+6
                if not any(x-d<a<u+d and y-d<b<v+d for a,b,*_ in e['samples']):continue
                m=Footprint(e)
                l=max(x,m.x);t=max(y,m.y);r=min(u,m.x+m.w);b=min(v,m.y+m.h)
                if l>=r or t>=b:continue
                m.roi=np.s_[t-y:b-y,l-x:r-x]
                m.crop=np.s_[t-m.y:b-m.y,l-m.x:r-m.x]
                m.a=m.a[m.crop].copy()
                if not m.a.any():continue
                assert not m.fixed
                m.original=e
                m.deleted=False
                self.marks.append(m)

    def sweep(self,step,prune=False):
        z=np.zeros_like(self.target)
        for m in self.marks:
            if m.deleted:continue
            m.before=z[m.roi].copy()
            z[m.roi]+=(m.c-m.before)*m.a[:,:,None]
        w=np.ones(z.shape[:2],np.float32)
        for m in reversed(self.marks):
            if m.deleted:continue
            trans=w[m.roi]
            e=m.e
            uid=e['id']
            central=uid.startswith('comb_') or uid in ('s0166','s0167','s0198','s0199','s0200','s0741','s0742','s0973','s2285','R34_0025','R34_0026','R34_0027')
            focused=uid.startswith(('eye_','iris_','lid_','bang_')) or uid in ('s0194','s0196','s0197','s0201','s0966','s0990','s0139','s0116','R34_0019','R34_0021','R34_0022','R34_0023','R34_0024','R34_0031','s0749','s0984','R30_0277','s0960','s0109')
            if m.x>=365 and m.y>=150 and m.x+m.w<=1060 and m.y+m.h<=790 and m.width<=40 and (central or focused or
                    (prune and m.width<16 and any(450<a<955 and 376<b<635 for a,b,*_ in e['samples']))):
                self.adjust(m,z[m.roi],trans,step,central,focused,prune)
            if not m.deleted:trans*=1-m.a
        print('trials',self.count,'proxy',np.abs(z-self.target).mean(),flush=True)

    def adjust(self,m,img,w,step,central,focused,prune):
        e=m.e
        ref=self.target[m.roi]
        base=img-(m.c-m.before)*(w*m.a)[:,:,None]
        def contour(im):
            gray=cv.cvtColor(np.clip(im+.5,0,255).astype('uint8'),cv.COLOR_RGB2GRAY)
            return cv.Canny(cv.GaussianBlur(gray,(5,5),1.1),45,100,L2gradient=True)
        def nearby(b):
            return cv.dilate(b,cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5)))
        if self.edges:
            goal=contour(np.float32(self.raw[m.roi]))
            near=nearby(goal)
        def cost(im):
            diff=im-ref
            g=cv.cvtColor(diff,cv.COLOR_RGB2GRAY)
            edge=g-cv.GaussianBlur(g,(7,7),1.35)
            penalty=0
            if self.edges:
                test=contour(im)
                misses=cv.countNonZero(cv.subtract(goal,nearby(test)))
                extra=cv.countNonZero(cv.subtract(test,near))
                penalty=240*(misses+extra)
            return penalty+cv.norm(diff,cv.NORM_L1)+.004*cv.norm(diff,cv.NORM_L2SQR)+1.35*cv.norm(edge,cv.NORM_L1)
        best=cost(img)
        if prune and not (focused or central or e.get('guide_id')):
            self.count+=1
            if cost(base)<best+1450 and cv.norm(img,base,cv.NORM_L1)<30000:
                m.deleted=True
                img[:]=base
                return
        win=e
        def trial(q,c=None):
            nonlocal best,win
            self.count+=1
            if c is None:
                c=m.c
                m.e=q
                a=m.render(1)[m.crop]
            else:a=m.a
            pred=base+(c-m.before)*(w*a)[:,:,None]
            score=cost(pred)
            if score+30<best:
                best=score
                img[:]=pred
                win=q
                m.a=a
                m.c=c
        for ratio in ([.78,1.22] if step>1 else [.91,1.09]):
            d=round(e['diameter_px']*ratio,3)
            if d>=1.25:trial(dict(e,diameter_px=d))
        if central or focused:
            for i in range(1,len(e['control_points'])-1):
                start=win
                p=np.float64(start['control_points'])
                if p[i,1]<325:continue
                tangent=p[i+1,:2]-p[i-1,:2]
                n=tangent[::-1]*[-1.,1.]/max(1.,np.linalg.norm(tangent))
                shift=step*(1.9 if central else .71)
                if 'ash' in e['id'] or 'tip' in e['id']:shift*=.42
                for sign in (-1,1):
                    q=p.copy()
                    q[i,:2]+=sign*shift*n
                    trial(dict(start,**freeze_samples(q.round(3).tolist(),e['preset'],e['sample_step_px'])))
                start=win
                for sign in (-1,1):
                    q=deepcopy(start['control_points'])
                    q[i][2]=round(float(np.clip(q[i][2]+sign*.085*step,.12,1)),3)
                    trial(dict(start,**freeze_samples(q,e['preset'],e['sample_step_px'])))
        weight=m.a*w
        c=weighted_color(np.broadcast_to(m.c,img.shape),m.c+ref-img,weight)
        if c is not None and not self.edges:
            orig=fit.rgb(m.original['color'])
            limit=30 if central else 17
            c=orig+np.clip(c-orig,-limit,limit)
            trial(dict(win,color=fit.color(c)),c)
        m.e=win

    def plan(self):
        ops=[]
        deleted=[]
        for m in self.marks:
            e=m.e
            if m.deleted:
                deleted.append(e['id'])
                continue
            if e['control_points']!=m.original['control_points']:
                ops.append(patch(e.get('guide_id',e['id']),control_points=e['control_points']))
            changes={k:e[k] for k in ('color','diameter_px') if e[k]!=m.original[k]}
            if changes:ops.append(patch(e['id'],**changes))
        if deleted:ops.append(dict(op='delete',ids=deleted))
        return ops

def experiment():
    es,m=stream(44)
    ops=regroup(es)
    a,_=compile_plan(es,m,dict(operations=ops),'test')
    search=Search(a)
    for i,step in enumerate([2.0,1.25,.7,.4]):
        search.sweep(step,i in (1,3))
        result=ops+search.plan()
        file='pass'+str(i)
        (OUT/(file+'.json')).write_text(json.dumps(result,indent=1))
        preview(es,m,result,file)

def finish():
    ops=[]
    def add(key,after,rgba,d,points,goal):
        e=dict(id='comb_'+key,op='stroke',color='#'+rgba,opacity=1.,flow=1.,diameter_px=d,
               layer='fringe',group='fringe',intent=goal,tags=['overlap'],preset='taper',
               control_points=points,sample_step_px=.93)
        ops.append(dict(op='insert',after=after,event=e))
    # Behind the crossing, the fine strand continues towards the cheek.
    add('silk','s0742','564554',1.65,[[682,520,.05],[705,549,.72],[729,575,.62],[764,589,.09]],'发束下方的细发')
    add('under','s0741','463455',1.85,[[678,503,.05],[707,529,.65],[739,556,.77],[765,572,.24]],'后发下沿')
    add('fill','s0201','cdd8f4',23,[[816,361,.2],[812,423,.77],[799,476,.69],[781,525,.17],[770,541,.06]],'逆光发束底色')
    add('fold','comb_fill','635375',2.6,[[823,372,.08],[823,433,.9],[812,476,.72],[795,511,.55],[779,536,.17]],'逆光发束暗边')
    add('rim','s0166','dfe5f8',6.6,[[781,505,.05],[785,554,.78],[800,599,.68],[825,630,.06]],'中层发束受光侧')
    add('point','R34_0026','493953',2.1,[[672,601,.32],[688,594,.72],[706,581,.51],[724,563,.08]],'前景发尖的转折')
    add('shine','s0199','e7e3fa',5,[[696,586,.08],[714,564,.8],[727,545,.71],[746,506,.04]],'前景发束左侧反光')
    add('side','eye_Ltip3','4f355b',2.6,[[504,471,.06],[515,517,.82],[512,547,.69],[484,614,.29]],'鬓角从睫毛前穿过')
    add('flick','s0194','48405b',2.45,[[448,583,.06],[471,584,.6],[494,582,.7],[517,571,.05]],'眼尾睫毛与侧发的交点')
    ops.extend([dict(op='delete',ids=['s2013','s0981']),
                patch('s0742',color='#ffefeb',diameter_px=7.4),
                patch('s0206',opacity=.52),
                patch('s0194',diameter_px=29),
                patch('eye_Rtip1',diameter_px=3.7),patch('eye_Rtip2',diameter_px=3.7),
                patch('eye_Rtip3',diameter_px=4.2)])
    return ops

def refine():
    es,m=stream(44)
    ops=json.loads((OUT/'pass3.json').read_text())
    ops+=finish()
    a=preview(es,m,ops,'finish')
    search=Search(a)
    for i,step in enumerate([1.55,.85,.46]):
        search.sweep(step,i==1)
        result=ops+search.plan()
        file='refine'+str(i)
        (OUT/(file+'.json')).write_text(json.dumps(result,indent=1))
        preview(es,m,result,file)
def clean_groups():
    # Keep the dark lashes cool. Chroma fringes in the JPEG are not iris colours.
    neutral={'eye_Lrim':'1e1026','eye_Rrim':'1c1126','eye_Lcorner':'251d32','eye_Rcorner':'241d2d',
             'eye_Rwing':'271c32','eye_Rlash2':'201629','eye_Lwing':'33334a','bang_edge_a':'584264',
             'comb_under':'473454','comb_fold':'543e6a','comb_shine':'e6e5fa','eye_Lblue':'6377a0',
             'eye_Lcrest':'231329','eye_Rcrest':'211830','eye_Lshade':'9f98a4','eye_RlowerInk':'4b405e'}
    yield [patch(k,color='#'+v) for k,v in neutral.items()]
    yield [dict(op='delete',ids=['s1598','s2176','s2617','s2598','s2776','s1505']),
           patch('s2305',color='#695476',diameter_px=2.25),
           patch('guide_R34_0028',control_points=[[795,514,.24],[807,507,.68],[823,476,.74],[832,424,.69],[830,362,.14]]),
           patch('R34_0028',color='#3b2647',diameter_px=2.1,opacity=.91),
           patch('s0984',color='#564261'),patch('s0749',color='#6e607f'),patch('s0986',color='#624b70')]
    yield [patch('eye_Ltip1',diameter_px=3.6,color='#50516e'),patch('eye_Ltip2',diameter_px=3.3,color='#464966'),
           patch('eye_Ltip3',diameter_px=3.3,color='#4e4b6a'),patch('eye_Rtip1',diameter_px=3.2,color='#494461'),
           patch('eye_Rtip2',diameter_px=3.4,color='#4b4561'),patch('eye_Rtip3',diameter_px=3.79,color='#4e4762'),
           patch('guide_Rtip1',control_points=[[849,603,.18],[853,607,.68],[856,612,.05]]),
           patch('guide_Rtip2',control_points=[[861,606,.25],[865,610,.71],[872,613,.05]]),
           patch('eye_Rlash2',diameter_px=4.65),patch('eye_Lash1',diameter_px=5.28),
           patch('eye_Lash2',diameter_px=4.55),patch('eye_Lash3',diameter_px=3.1,color='#59617a'),
           patch('eye_Llower',diameter_px=5.3),patch('eye_Rlower',diameter_px=4.85)]
    yield [patch('comb_point',color='#4e354c',diameter_px=2.23),
           patch('s0742',color='#ffefee',diameter_px=5.8),patch('comb_silk',diameter_px=1.85),
           patch('s0198',color='#524060',diameter_px=1.98),patch('s0973',diameter_px=1.81),
           patch('R34_0027',diameter_px=2.02,color='#493153'),
           patch('R34_0025',diameter_px=2.35,color='#5a436c'),
           patch('s0200',color='#796abe',diameter_px=4.7),
           patch('R34_0026',diameter_px=1.82,color='#352d59')]

def final_ops(n):
    ops=json.loads((OUT/'refine2.json').read_text())
    for group in list(clean_groups())[:n]:ops.extend(group)
    return ops

def compare():
    from measure_moon_eyes import scores
    es,m=stream(44)
    for i in range(1,5):
        a=preview(es,m,final_ops(i),'clean'+str(i))
        print(scores(Image.open(OUT/('clean%d_native.png'%i)).crop((4,148,584,338))),flush=True)

def edge_pass():
    es,m=stream(44)
    ops=final_ops(3)
    ops.extend([patch('comb_point',color='#56425b',diameter_px=1.95),patch('comb_silk',diameter_px=1.75),
                patch('s0742',color='#f7ede9',diameter_px=5.5),
                patch('R34_0025',color='#685276'),patch('R34_0026',color='#453267'),
                patch('s0108',opacity=.35),patch('s0985',color='#554665'),
                patch('s1635',opacity=.28)])
    a,_=compile_plan(es,m,dict(operations=ops),'test')
    search=Search(a)
    search.edges=True
    search.raw=np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(search.box))
    from measure_moon_eyes import scores
    for i,step in enumerate([.92,.55,.32]):
        search.sweep(step)
        result=ops+search.plan()
        file='edge'+str(i)
        (OUT/(file+'.json')).write_text(json.dumps(result,indent=1))
        preview(es,m,result,file)
        print(scores(Image.open(OUT/(file+'_native.png')).crop((4,148,584,338))),flush=True)

def settle():
    es,m=stream(44)
    ops=json.loads((OUT/'edge2.json').read_text())
    ops.extend([
        patch('guide_R34_0028',control_points=[[795,516,.12],[809,500,.5],[819,474,.61],[825,444,.68],[824,414,.57],[817,362,.12]]),
        patch('R34_0028',diameter_px=1.95,opacity=.83),
        patch('comb_fold',control_points=[[819,364,.07],[823,420,.72],[818,460,.7],[803,501,.58],[787,532,.24]],diameter_px=2.2),
        patch('s2305',opacity=.45,diameter_px=1.6),
        patch('s0973',color='#64516e'),patch('s0742',color='#fff0ed',diameter_px=4.5)])
    preview(es,m,ops,'settled')
    (OUT/'settled.json').write_text(json.dumps(ops,indent=1))

def smooth():
    es,m=stream(44)
    ops=json.load(open(OUT/'settled.json'))
    a,_=compile_plan(es,m,dict(operations=ops),'test')
    search=Search(a)
    ids=['s0166','s0167','s0198','s0199','s0200','s0741','s0742','s0973','s2285',
         'R34_0025','R34_0026','R34_0027','R34_0028','s0201','s2305','s3032']
    for step in [1.3,.7,.35]:
        search.sweep(step)
    kept=[o for o in search.plan() if o['id'].replace('guide_','') in ids or o['id'].startswith('comb_') and o['id'] not in ('comb_side','comb_flick')]
    for o in kept:
        v=o['values']
        if 'color' in v and fit.rgb(v['color'])[1]>fit.rgb(v['color'])[2]:v.pop('color')
    ops.extend(kept)
    preview(es,m,ops,'smooth')
    (OUT/'smooth.json').write_text(json.dumps(ops,indent=1))

if __name__=='__main__':
    if '--all' in sys.argv:
        experiment()
        refine()
        edge_pass()
        settle()
        smooth()
    elif '--refine' in sys.argv:refine()
    elif '--compare' in sys.argv:compare()
    elif '--edge' in sys.argv:edge_pass()
    elif '--settle' in sys.argv:settle()
    elif '--smooth' in sys.argv:smooth()
    else:experiment()
