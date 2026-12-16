"""Last pass. Test brush width, opacity, whole-stroke colour and tiny translations."""
from PIL import Image
import numpy as np
import cv2,json
import moon_fit as fit
from paint_moon_next import build,ROOT

def main():
    fit.S=2
    fit.shape=((fit.H+1)//2,(fit.W+1)//2)
    p,_=build(8)
    layers=[e['layer'] for e in p.events if e['op']=='layer.create' and e['layer'] not in ('sketch','tones')]
    marks=[fit.Mark(e) for l in layers for e in p.events if e['op']=='stroke' and e['layer']==l]
    ref=cv2.resize(np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB')),fit.shape[::-1],interpolation=cv2.INTER_AREA).astype(np.float32)
    for k in range(2):
        diff=fit.cascade(marks)-ref
        remain=np.ones(fit.shape,np.float32)
        for m in reversed(marks):
            trans=remain[m.area]
            z=diff[m.area]
            mass=cv2.sumElems(m.a*trans)[0]
            if m.fixed or mass<3:
                trans*=1-m.a
                continue
            left=z-(m.c-m.before)*(m.a*trans)[:,:,None]
            best=float('inf')
            def test(a,c,r,x,y,opacity):
                nonlocal best
                pred=left+(c-m.before)*(a*trans)[:,:,None]
                loss=cv2.norm(pred,cv2.NORM_L1)+cv2.norm(pred,cv2.NORM_L2SQR)*.0015
                if loss+mass*.08<best:
                    best=loss
                    m.a,m.c,m.ratio,m.dx,m.dy,m.e['opacity']=a,c,r,x,y,opacity
            test(m.a,m.c,m.ratio,m.dx,m.dy,m.e['opacity'])
            if m.width>4 and m.e['layer']!='night':
                a,x,y=m.a,m.dx,m.dy
                for dx,dy in [(1,0),(-1,0),(0,-1),(0,1)]:
                    test(m.shift(a,dx,dy),m.c,m.ratio,x+dx,y+dy,m.e['opacity'])
            if m.width<430:
                r=m.ratio
                for sign in (1,-1):
                    f=r+sign*[.09,.05][k]
                    test(m.shift(m.render(f),m.dx,m.dy),m.c,f,m.dx,m.dy,m.e['opacity'])
            if k==0 and m.e['layer'] in ('glints','polish'):
                o=m.e['opacity']
                m.e['opacity']=round(.64*o,5)
                a=m.render(m.ratio)
                m.e['opacity']=o
                test(m.shift(a,m.dx,m.dy),m.c,m.ratio,m.dx,m.dy,round(.64*o,5))
            for v in ((1,1,1),(1,0,-1),(0,1,0)):
                start=m.c
                for sign in (-1,1):
                    c=np.clip(start+np.array(v,np.float32)*sign*[7,3][k],0,255)
                    if abs(c-fit.rgb(m.e['color'])).max()<=14:test(m.a,c,m.ratio,m.dx,m.dy,m.e['opacity'])
            z[:]=left+(m.c-m.before)*(m.a*trans)[:,:,None]
            trans*=1-m.a
            del m.before
        edits={m.e['id']:m.changes()+[m.e['opacity']] for m in marks if m.changes()!=[0,0,1.,m.e['color']] or m.e['opacity']!=m.opacity}
        (fit.dst/f'balance{k+1}.json').write_text(json.dumps(edits)+'\n')
        print(k,len(edits),np.abs(diff).mean()/255,flush=True)
if __name__=='__main__':main()
