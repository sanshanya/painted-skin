"""Restore continuous design lines in the same editable event timeline."""
from moon_borders import Study,stroke,cv,np,fit,gray
from pathlib import Path
from moon_edges import snap

def draw(p):
    g=cv.GaussianBlur(gray(p.ref),(3,3),.58)
    for line in Path(__file__).with_suffix('.paint').read_text().splitlines():
        if not line or line.startswith(';'):continue
        if line.startswith('@'):
            intent=line[2:]
            continue
        d,color,*points=line.split()
        q=np.array([[float(k) for k in a.split(',')]+[.59] for a in points])
        q[0,2]=.23
        q[-1,2]=.18
        e=stroke(p.layer,q,float(d),1.,'taper',.85)
        e['color']='#'+color
        candidates=[e,snap(e,g)]
        best=None
        for item in candidates:
            if item is None:continue
            m=fit.Mark(item)
            z=p.im[m.area]
            r=p.ref[m.area]
            g0=gray(z)
            t=gray(r)
            # A continuous ink accent can cross imperfectly positioned flats.
            # Choose a trajectory by normal contrast, keeping the intended hue.
            sign=1 if m.c.mean()>175 else -1
            dark=sign*(t-cv.GaussianBlur(t,(15,15),3.))
            score=((dark+.25*sign*(t-g0))*m.a).sum()/m.a.sum()
            if best is None or score>best[0]:best=(score,item,m)
        score,item,m=best
        if score<1:continue
        item['opacity']=float(np.clip(.5+score*.018,.5,.97).round(3))
        item.pop('samples')
        item.update(op='stroke',id=f'{p.name}_{len(p.ops)+1:04d}',flow=1.,group=p.layer,
                 intent=intent,tags=['连续轮廓'])
        p.ops.append(dict(op='insert',event=item,after=p.last))
        p.last=item['id']
    p.save('帽沿、刘海、眼睑、衣褶和指缘沿明确的控制点连续收线')

if __name__=='__main__':draw(Study('R31','R32'))
