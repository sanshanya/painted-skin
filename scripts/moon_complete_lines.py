"""Complete open silhouettes and select which guides also need a finishing mark."""
from moon_linework import *
from moon_clarity import save_plan
from pathlib import Path
from moon_borders import Study
from moon_detail import stroke

def generate():
    es,m=stream(42)
    p=Study('R42','R43')
    g=cv.GaussianBlur(cv.cvtColor(p.ref,cv.COLOR_RGB2GRAY),(5,5),.9)
    anchor=es[m['end_event_counts'][1]-1]['id']
    ops=[]
    for row in Path(__file__).with_name('moon_outline.paint').read_text().splitlines():
        if row.startswith('@'):
            intent=row[2:];continue
        if not row:continue
        q=np.array([[*map(float,s.split(',')),.61] for s in row.split()])
        q[[0,-1],2]=.13
        key='outline_%03d'%len(ops)
        guide=stroke('sketch',q,3.6,1.5,'taper',.93)
        guide.update(id='guide_'+key,op='stroke',group='linework',intent=intent,tags=['outline'],flow=1.,color='#2e284e')
        pts=align(guide,g)
        guide.update(color='#ffe4e6',control_points=pts)
        guide.pop('samples')
        ops.append(dict(op='insert',event=guide,after=anchor))
        anchor=guide['id']
        if intent=='眼尾与面部':continue
        n=len(p.ops)
        p.take([stroke(p.layer,np.array(pts),d,1.5,'taper',o) for d,o in [(1.85,.86),(2.55,.74),(3.35,.6)]],intent,4000)
        if len(p.ops)>n:p.ops[-1]['event']['guide_id']=anchor
    allops=ops+p.ops
    a,b=compile_plan(es,m,dict(operations=allops),'preview')
    paper(a,'complete')
    print(len(ops),len(p.ops),flush=True)
    save_plan('R43','R42',allops,'补足帽顶、蝶翼、手和衣料外形，按后续画面决定是否需要复用为实线')
if __name__=='__main__':generate()
