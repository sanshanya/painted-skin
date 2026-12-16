"""Use continuous spray at an explicitly recorded dab spacing."""
from moon_repair import resume,save
from moon_direct import ROOT,read_image
import numpy as np
if __name__=='__main__':
    p,stops=resume('Moon_R20','Moon_R19')
    for e in p.events:
        e['parent_version']=p.parent_version
        if e.get('preset')=='airbrush':
            e['dabs_per_actual_radius']=9.
    save(p,stops[:-1])
    print(float(np.abs(read_image(ROOT/'runs/Moon_R20/final.png')-read_image(ROOT/'reference/source.jpg')).mean()/255))
