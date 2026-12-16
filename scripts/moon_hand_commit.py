"""Use four connected dividers underneath the independent wing and shadow layers."""
from moon_hand_finish import *
import sys

def joined(name):
    m,adj=json.loads((OUT/(name+'_last.json')).read_text())
    p={e['id']:e for e in m['program']}
    # Match junction tangents within the area hidden by the two lower wings.
    def anchor(key,points):
        e=p[key]
        pts=np.float64(e['control_points'])
        for i,(x,y,pressure) in enumerate(points):
            pts[i,:3]=[930+x,1690+y,pressure]
        e.update(reflow(e,pts))
    if name=='B':
        anchor('hand_program_05',[(261,171,.05),(300,170,.36),(329,175,.46),(351,182,.17)])
        anchor('hand_program_04',[(249,169,.08),(304,167,.44),(350,179,.55),(386,197,.16)])
    else:
        anchor('hand_program_05',[(267,163,.05),(304,167,.36),(329,175,.46),(351,182,.17)])
        anchor('hand_program_04',[(264,160,.08),(305,164,.44),(350,179,.55),(386,197,.16)])
    anchor('join_03',[(313,171,.07),(346,180,.48),(371,194,.64),(405,212,.21)])
    anchor('hand_extra_structure_6',[(349,182,.055),(378,195,.45)])
    anchor('hand_extra_structure_2',[(337,174,.11),(362,175,.23)])
    anchor('hand_extra_structure_1',[(300,161,.09),(342,169,.29)])
    # Keep reflected edges in the local lilac palette, excluding JPEG green fringes.
    for e in m['shadow']:
        if e['id']=='hand_extra_shadow_4':e.update(color='#998392',opacity=.35)
    return m,adj

def test():
    for name in ('A','B'):
        m,adj=joined(name)
        im=real(m,adj)
        im.save(OUT/(name+'_joined.png'))
        real(m,adj,False).save(OUT/(name+'_clean.png'))
        print(name,metrics(im),flush=True)
def publish():
    m,adj=joined('B')
    ops=operations(m,'program')+adj
    ev,_=compile_plan(ES,META,dict(operations=ops),'check')
    audit(ev)
    save_plan('R53','R52',ops,'手背指根、投影和白蝶独立重画。参考图仅辅助推断遮挡下的指缝。')
if __name__=='__main__':
    if 'publish' in sys.argv:publish()
    else:test()
