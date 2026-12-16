"""Curated strokes for areas where isolated dabs interrupt a large surface."""
from pathlib import Path
from moon_borders import Study,stroke,np,fit
def main():
    p=Study('R36','R37')
    for line in Path(__file__).with_suffix('.paint').read_text().splitlines():
        if not line or line.startswith(';'):continue
        if line.startswith('@'):
            intent=line[2:]
            continue
        b,c,d,o,*pts=line.split()
        q=np.array([[float(v) for v in pair.split(',')] for pair in pts])
        q[:,2]/=100
        e=stroke(p.layer,q,float(d),1.1 if b=='T' else 2.7,'taper' if b=='T' else 'airbrush',float(o))
        if b=='A':e['dabs_per_actual_radius']=10.
        e['color']='#'+c
        e.pop('samples')
        e.update(op='stroke',id=f'R37_{len(p.ops)+1:04d}',group=p.layer,flow=1.,intent=intent,tags=['局部整形'])
        p.ops.append(dict(op='insert',event=e,after=p.last))
        p.last=e['id']
    p.save('整理左袖负形、白裙折面、银带反光与手下裙摆')
if __name__=='__main__':main()
