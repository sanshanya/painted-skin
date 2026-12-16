"""Use the linked early geometry, and give lash and fringe edges distinct values."""
from moon_eye_fit import patch,move,draft,stream,study,original,exported,inspect
from moon_clarity import save_plan
from measure_moon_eyes import scores
import sys

def accents():
    ops=[move(['s0966','R30_0277','R34_0019','s0990','R34_0032'],'iris_gap','fringe'),
         patch('s0966',opacity=.3),
         patch('R30_0277',color='#51365b',diameter_px=2.6),
         patch('R34_0019',opacity=.78,color='#48335d'),
         patch('eye_Lroot',color='#160d1e',diameter_px=3.55),
         patch('eye_Rroot',color='#140e21',diameter_px=3.45),
         patch('eye_Ltip2',diameter_px=3.4),patch('eye_Ltip1',diameter_px=3.35),
         patch('eye_Rtip1',diameter_px=3.15),patch('eye_Rtip2',diameter_px=3.4),
         patch('eye_Lbody',color='#829cbe'),patch('eye_Rbody',color='#7c95b8'),
         patch('eye_Lblue2',color='#a2b5d4'),patch('eye_Rblue2',color='#a5bbdb'),
         patch('iris_band',color='#374475',diameter_px=2.05),
         patch('iris_band2',color='#40436e',diameter_px=1.95),
         patch('eye_Lwing',color='#4a5266',opacity=.74),
         patch('eye_Lash3',color='#727792',diameter_px=3.0),
         patch('eye_Lcorner',color='#21152b',diameter_px=3.3),
         patch('eye_Rcorner',color='#221928',diameter_px=5.5),
         patch('eye_Lrim',diameter_px=5.25),
         patch('eye_RlowerInk',color='#36283e',diameter_px=2.05),
         patch('eye_RlowerLit',diameter_px=1.75),
         patch('eye_LlowerLit',diameter_px=1.55),
         patch('eye_LlowerInk',diameter_px=2.35),
         patch('eye_Lfold',color='#966777'),
         patch('eye_Rfold',color='#86566b'),
         patch('s0139',color='#bd9091'),
         patch('bang_tipline',diameter_px=1.99,opacity=.99),
         patch('guide_bang_tipline',control_points=[[924,514,.17],[914,540,.51],[901,556,.57],[885,567,.14]]),
         patch('bang_tip',diameter_px=13.55,opacity=.98),
         patch('guide_Rlash2',control_points=[[886,574,.08],[898,571,.72],[904,565,.62],[911,557,.04]])]
    return ops

def details():
    ops=[]
    for key,after,c,d,op,path in [
         ('leftLock','eye_Ltip3','593562',1.9,.94,[[514,518,.28],[510,550,.55],[494,593,.65],[473,622,.18]]),
         ('leftCorner','eye_Ltip3','efedf8',1.5,.55,[[453,589,.04],[483,594,.48],[510,604,.12]]),
         ('rightEdge','eye_Rtip3','452f62',2.1,.89,[[903,487,.1],[903,521,.54],[898,548,.68],[886,567,.15]]),
         ('rightFringe','iris_gap','40294c',2.1,.92,[[963,540,.14],[955,571,.59],[949,599,.64],[943,648,.11]]),
         ('rightCrease','eye_Rtip3','bd878a',1.55,.7,[[892,549,.14],[917,559,.51],[946,575,.08]]),
         ('leftBlue','eye_Lblue2','424874',1.45,.89,[[487,575,.09],[511,578,.65],[539,564,.5],[576,551,.12]]),
         ('rightBlue','eye_Rblue2','553e80',1.5,.83,[[900,573,.06],[919,577,.55],[942,590,.49],[955,593,.07]])]:
        e=dict(id='lid_'+key,op='stroke',layer='fringe',group='eyes',intent='发帘边缘与睑缘反光',tags=['lash accents'],
               color='#'+c,diameter_px=d,preset='taper',opacity=op,flow=1.,control_points=path,sample_step_px=.8)
        ops.append(dict(op='insert',event=e,after=after))
    return ops

if __name__=='__main__':
    es,m=stream(43)
    choices=[('原画',original()),('R43',exported(43))]
    for i,ops in enumerate([accents(),accents()+details()]):
        im=inspect(es,m,ops)[-1]
        print(i,scores(im),flush=True)
        choices.append((str(i),im))
    study('pick',choices)

def selected():
    # Keep the base iris and lash-band values. Preserve the gaps between tips.
    skip={'eye_Lbody','eye_Rbody','eye_Lwing','eye_Lrim','s0139','eye_Rlash2','eye_RlowerInk',
          'eye_Lfold','eye_Rfold','guide_Rlash2','eye_Rcorner','eye_Lcorner','eye_Lroot','eye_Rroot'}
    ops=[op for op in accents() if op.get('id') not in skip]
    ops.extend([patch('s0990',color='#51375d'),patch('eye_Lbody',color='#7795b9'),
                patch('eye_Rbody',color='#708bb0')])
    ops.extend(op for op in details() if op['event']['id'] in
               ('lid_leftLock','lid_rightEdge','lid_rightFringe','lid_leftBlue','lid_rightBlue'))
    return ops

if __name__=='__main__' and '--save' in sys.argv:
    save_plan('R44','R43',selected(),'调整前发和眼尾的覆盖顺序，在第五阶段区分睫毛根部、睫尖与睑缘反光')
