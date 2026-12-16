"""Select the final glazes and reject second outlines."""
from moon_clarity import save_plan,ROOT,fit,json,repo,cv,np
from moon_quiet import Fields
from moon_borders import gray
from src.sampling import freeze_samples
def main():
    p=Fields('R36','R38')
    trials=json.loads((ROOT/'runs/Moon_R37/plan.json').read_text())['operations']
    for i,op in enumerate(trials,1):
        e=op['event']
        e.update(freeze_samples(e['control_points'],e['preset'],e['sample_step_px']))
        d=e['diameter_px']
        if d<8 and i not in [16,17,18,19,49,50,51]:continue
        if i in [8,9]:continue
        win=None
        threshold=1800.
        for scale in [.75,1.,1.28]:
            for opacity in [e['opacity'],.5*e['opacity']]:
                a=dict(e,diameter_px=d*scale,opacity=opacity)
                result=p.score(a)
                if result and result[0]>threshold:
                    threshold=result[0]
                    win=result
        if win:
            score,b,area,test=win
            p.im[area]=test
        elif i in [1,2,3,7,16,17,18,19,49,50,51]:
            b=dict(e,opacity=.82)
            m=fit.Mark(b)
            z=p.im[m.area]
            z+=(m.c-z)*m.a[:,:,None]
        else:continue
        b.pop('samples')
        b['id']=f'R38_{i:04d}'
        p.ops.append(dict(op='insert',event=b,after=p.last))
        p.last=b['id']
    print([op['event']['id'] for op in p.ops],flush=True)
    p.save('保留色面整理和局部反光，去掉导致重影的二次勾线')
if __name__=='__main__':main()
