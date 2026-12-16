"""Short accents with hand-set tangents and locally adjustable position."""
from pathlib import Path
import numpy as np
from moon_gloss_report import boxes
def accents(f):
    for row in Path(__file__).with_suffix('.paint').read_text().splitlines():
        if not row or row.startswith(';'):continue
        if row.startswith('@'):
            key,tag=row[1:].split()
            offset=boxes[key][:2]
            continue
        col,width,*pts=row.split()
        preset='airbrush' if width.startswith('a') else 'taper'
        d=float(width.lstrip('a'))
        q=np.array([list(map(float,k.split(','))) for k in pts])
        q[:,:2]+=offset
        q[:,2]/=100
        def choices():
            for dx,dy in [(0,0),(-1.,0),(1.,0),(0,1.),(0,-1.),(-2.5,0),(2.5,0),(0,2.5),(0,-2.5)]:
                p=q+[dx,dy,0]
                for scale,op in [(.43,.78),(.7,.62),(.96,.42)]:
                    yield p,max(1.,d*scale),op,None,preset
        f.take(choices(),tag,60 if d<10 else 155,1 if col[0] in "ef" else (-1 if col[0] in "01234" else 0))
