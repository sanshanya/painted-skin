"""Turn the eye study into an early stage with stable junctions and foreground locks."""
from moon_eyes import *
from view_moon_eyes import BOX
from moon_prune import Footprint,fit
from moon_detail import weighted_color
import numpy as np
import cv2 as cv
from copy import deepcopy

def patch(uid,**values):return dict(op='patch',id=uid,values=values)

def corrections(es):
    edits=[dict(op='delete',ids=['s0713','s0714','s0967','s0969','s2348','R30_0270','R30_0271','R30_0282','R34_0020','s2558','s2108']),
           patch('s0194',color='#dce7fa',diameter_px=26,control_points=[
              [566,379,.04],[553,457,.98],[536,506,.91],[536,546,.76],[531,585,.50],[522,617,.23],[503,660,.04]]),
           patch('s0701',control_points=[[511,631,.17],[534,662,.97],[595,681,.66]]),
           patch('s0171',control_points=[[906,329,.7],[943,403,.97],[949,490,.63],[927,540,.06]]),
           patch('s0172',control_points=[[941,412,.18],[935,492,.94],[905,543,.25],[887,564,.03]]),
           patch('eye_Liris',control_points=[[542,600,.12],[551,588,.72],[573,578,.94],[607,574,.83],[623,575,.56],[631,585,.09]]),
           patch('eye_Riris',control_points=[[820,593,.08],[830,586,.58],[852,584,.84],[878,587,.93],[890,592,.56],[898,606,.09]])]
    anchor='s0194'
    # The front hair lock crosses the eyelash band, not the reverse.
    for key,hue,d,opacity,path in [
      ('edge_a','573d62',1.95,.94,[[513,489,.06],[522,545,.61],[523,589,.60],[517,622,.5],[502,658,.06]]),
      ('edge_b','503255',2.12,.95,[[541,415,.06],[551,468,.6],[549,531,.68],[540,577,.64],[525,618,.61],[501,659,.07]]),
      ('shade','7a6185',15,.91,[[516,536,.04],[505,579,.44],[492,615,.82],[480,636,.1]]),
      ('tip','d6e1f9',14,.91,[[915,499,.29],[906,539,.91],[894,556,.48],[880,567,.06]]),
      ('tipline','43324e',1.9,.87,[[922,510,.11],[910,541,.56],[892,561,.69],[878,568,.09]])]:
        e=dict(op='stroke',id='bang_'+key,layer='fringe',group='fringe',intent='眼睫前方发束和投影',tags=['front lock'],
               color='#'+hue,preset='taper',flow=1.,opacity=opacity,control_points=path,diameter_px=d,sample_step_px=1.)
        edits.append(dict(op='insert',event=e,after=anchor))
        anchor=e['id']
    # Projection on the skin must sit beneath the lashes.
    edits.append(move(['bang_shade'],'s0727'))
    return edits

def draft(es,meta,edits):
    return compile_plan(es,meta,dict(operations=edits),'draft')

def inspect(es,meta,edits):
    a,b=draft(es,meta,edits)
    return stages(a,[b['end_event_counts'][4],len(a)])
if __name__=='__main__':
    es,m=stream(40)
    ops=corrections(es)
    imgs=inspect(es,m,ops)
    study('check',[('原画',original()),('第五阶段',imgs[0]),('终稿',imgs[-1])],scale=3)

def tidy():
    return [
      move(['s0701','s0966','s2798','R30_0277','R34_0019','s0990','R34_0032'],'s0727','fringe'),
      patch('bang_shade',control_points=[[513,545,.04],[502,582,.58],[491,614,.98],[485,632,.6],[494,642,.04]],diameter_px=17),
      patch('s0194',color='#dbe5fa',diameter_px=27,control_points=[
        [566,379,.04],[553,457,.98],[536,506,.91],[536,546,.83],[531,585,.54],[522,617,.30],[503,660,.05]]),
      patch('eye_Rcorner',control_points=[[907,614,.25],[921,605,.63],[934,594,.83],[944,590,.11]]),
      patch('eye_Ltip3',control_points=[[620,589,.3],[625,591,.76],[632,595,.08]]),
      patch('eye_Lcorner',control_points=[[491,592,.36],[504,598,.69],[521,606,.53],[536,609,.14]]),
      patch('eye_Llower',control_points=[[518,608,.23],[553,604,.65],[589,595,.66],[617,590,.67],[638,587,.15]]),
      patch('eye_Lshine',diameter_px=9.7),
      patch('eye_Rshine',diameter_px=9.5),
      patch('eye_Lroot',diameter_px=3.8),patch('eye_Rroot',diameter_px=3.95),
      patch('eye_Rwing',diameter_px=5.1),patch('eye_Lwing',opacity=.75),
      patch('eye_Rlash2',diameter_px=4.1),patch('eye_Rlash1',diameter_px=3.75),
      patch('eye_Lash1',diameter_px=4.5),patch('eye_Lash2',diameter_px=3.9),
      patch('eye_Rcrest',diameter_px=2.2),patch('eye_Lcrest',diameter_px=2.25),
      ]

def guide_ops(events):
    src={e['id']:e for e in events}
    return [patch(key,control_points=src['eye_'+key[6:]]['control_points'])
            for key in src if key.startswith('guide_') and
            src[key]['control_points']!=src['eye_'+key[6:]]['control_points']]

def tune(events,step=1.15):
    """Optimize within each gesture. Lash ends and junctions stay anchored."""
    from view_moon_eyes import local
    active=[]
    frame=np.zeros((190,580,3),np.float32)
    for layer in [e['layer'] for e in events if e['op']=='layer.create' and e['layer'] not in ('sketch','tones')]:
        for e in events:
            if e['op']!='stroke' or e['layer']!=layer or not local(e):continue
            m=Footprint(e)
            x=max(420,m.x);y=max(480,m.y);u=min(1000,m.x+m.w);v=min(670,m.y+m.h)
            if x>=u or y>=v:continue
            m.roi=np.s_[y-480:v-480,x-420:u-420]
            m.crop=np.s_[y-m.y:v-m.y,x-m.x:u-m.x]
            m.a=m.a[m.crop].copy()
            assert not m.fixed
            m.before=frame[m.roi].copy()
            frame[m.roi]+=(m.c-frame[m.roi])*m.a[:,:,None]
            active.append(m)
    target=cv.GaussianBlur(np.float32(original()),(3,3),.52)
    left=np.ones(frame.shape[:2],np.float32)
    edits=[]
    for m in reversed(active):
        w=left[m.roi]
        e=m.e
        if e['id'].startswith(('eye_','bang_','iris_')) or e['id'] in (
          's0194','s0116','s0139','s0966','s2798','R30_0277','R34_0019','s0990','R34_0032','s0719','s0701','s1440','s0964'):
            img=frame[m.roi]
            r=target[m.roi]
            base=img-(m.c-m.before)*(m.a*w)[:,:,None]
            def loss(z):
                err=z-r
                return cv.norm(err,cv.NORM_L1)+.004*cv.norm(err,cv.NORM_L2SQR)
            cost=loss(img)
            def test(event):
                nonlocal cost
                m.e=event
                a=m.render(1)[m.crop]
                pred=base+(m.c-m.before)*(a*w)[:,:,None]
                score=loss(pred)
                if score+35<cost:
                    m.a=a.copy()
                    img[:]=pred
                    cost=score
                    return True
                return False
            win=e
            for ratio in [.86,1.1]:
                q=dict(e,diameter_px=round(e['diameter_px']*ratio,3))
                if test(q):win=q
            for i in range(1,len(e['control_points'])-1):
                if not 486<e['control_points'][i][1]<658:continue
                start=win
                for j in range(3):
                    # Only vary the width profile of short lashes.
                    if j!=2 and ('ash' in e['id'] or 'tip' in e['id']):continue
                    for sign in (-1,1):
                        p=deepcopy(start['control_points'])
                        p[i][j]=round(p[i][j]+sign*(.085 if j==2 else step),3)
                        q=dict(start,**freeze_samples(p,'taper',e['sample_step_px']))
                        if test(q):win=q
                    start=win
            changes={k:win[k] for k in ['diameter_px','control_points'] if win[k]!=e[k]}
            weight=w*m.a
            c=weighted_color(np.broadcast_to(m.c,img.shape),m.c+r-img,weight)
            if c is not None:
                c=m.c+np.clip(c-m.c,-18,18)
                pred=img+(c-m.c)*weight[:,:,None]
                if loss(pred)+90<cost:
                    changes['color']=fit.color(c)
                    img[:]=pred
            if changes:edits.append(patch(e['id'],**changes))
        w*=1-m.a
    return edits

def revised():
    es,m=stream(40)
    ops=corrections(es)+tidy()
    a,b=draft(es,m,ops)
    ops+=finish()
    for step in [1.25,.72,.4]:
        a,b=draft(es,m,ops)
        ops+=tune(a,step)
    a,b=draft(es,m,ops)
    ops+=guide_ops(a)
    return ops

def finish():
    ops=[patch('bang_edge_a',control_points=[[516,489,.06],[523,545,.62],[523,589,.63],[517,622,.54],[502,658,.06]]),
         patch('bang_edge_b',control_points=[[541,415,.06],[552,468,.6],[551,531,.65],[541,577,.71],[525,618,.61],[501,659,.07]]),
         patch('s0194',color='#dfe8fe',diameter_px=24,control_points=[
            [566,379,.04],[553,457,.97],[536,506,.88],[537,546,.71],[531,585,.43],[522,617,.22],[503,660,.03]]),
         patch('bang_tip',control_points=[[914,506,.49],[904,539,.86],[898,553,.42],[891,562,.05]]),
         patch('bang_tipline',control_points=[[922,510,.12],[910,541,.6],[900,555,.68],[888,566,.12]]),
         patch('bang_shade',control_points=[[513,542,.06],[502,582,.53],[490,614,.97],[482,627,.64],[490,639,.14]],diameter_px=18),
         patch('eye_Ltip1',diameter_px=3.15),
         patch('eye_Rtip3',diameter_px=3.65),
         patch('eye_LlowerInk',diameter_px=2.7),
         patch('eye_RlowerInk',diameter_px=2.45),
         patch('eye_Lcrest',color='#180f28'),
         patch('eye_Rcrest',color='#1c0e25')]
    for key,after,hue,d,opacity,path in [
       ('gap','bang_shade','ffe7df',21,1.,[[510,566,.08],[519,600,.67],[506,622,.77],[493,646,.33],[509,657,.04]]),
       ('shadow','bang_shade','80618a',14,.97,[[516,505,.16],[513,546,.81],[505,569,.41],[499,586,.05]]),
       ('right','bang_shade','725b86',21,1.,[[922,510,.09],[943,546,.76],[956,568,.86],[947,618,.86],[943,650,.18]]),
       ('leftink','eye_LlowerRim','261935',1.7,1.,[[515,609,.05],[558,601,.62],[596,592,.72],[629,587,.59],[649,586,.09]]),
       ('band','eye_Lblue2','455077',1.6,.84,[[515,579,.11],[562,558,.59],[601,552,.5],[633,561,.06]]),
       ('band2','eye_Rblue2','4a517f',1.7,.85,[[825,580,.08],[859,565,.61],[889,566,.61],[924,581,.05]]),
       ('spark','eye_Rshine','edc5ff',4.3,.71,[[890,601,.1],[894,600,.61],[896,598,.05]]),
       ('reflex','eye_Lshine','ffd9ff',3.8,.68,[[624,585,.05],[628,584,.68],[628,581,.08]]),
       ('lglaze','eye_Llight','bd9dd1',15,.77,[[549,598,.12],[566,590,.63],[580,582,.27]]),
       ('rglaze','eye_Rlight','bfa6e1',17,.75,[[849,594,.16],[865,593,.78],[884,600,.16]])]:
        e=dict(op='stroke',id='iris_'+key,layer='fringe',group='eyes',intent='眼周投影' if after=='bang_shade' else ('左眼' if '_L' in after else '右眼')+'虹膜与睑缘',
               color='#'+hue,preset='taper',flow=1.,opacity=opacity,control_points=path,diameter_px=d,sample_step_px=.85,tags=['eyes'])
        if key.endswith('glaze'):e.update(preset='airbrush',dabs_per_actual_radius=10.)
        ops.append(dict(op='insert',event=e,after=after))
    return ops
