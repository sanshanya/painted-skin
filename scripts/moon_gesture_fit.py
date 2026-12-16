"""Try small edits to the existing sparse anchors. No new points, paths or brushes."""
import numpy as np
import cv2,json,time,math
from PIL import Image
import moon_fit as fit
from paint_moon_next import build,ROOT
from src.sampling import freeze_samples
from copy import deepcopy

def legal(base,pts,i):
    for j in [i-1,i+1]:
        if not 0<=j<len(pts):continue
        x,y=base[j][0]-base[i][0],base[j][1]-base[i][1]
        u,v=pts[j][0]-pts[i][0],pts[j][1]-pts[i][1]
        if math.hypot(x-u,y-v)>.28*math.hypot(x,y):return False
    return True

def refine(marks,ref,k,underpainting=None):
    diff=fit.cascade(marks,underpainting)-ref
    remain=np.ones(fit.shape,np.float32)
    for m in reversed(marks):
        trans=remain[m.area]
        z=diff[m.area]
        mass=cv2.sumElems(m.a*trans)[0]
        if m.fixed or mass<3 or m.e['layer']=='night':
            trans*=1-m.a
            continue
        before=m.e
        left=z-(m.c-m.before)*(m.a*trans)[:,:,None]
        def cost(a,c):
            pred=left+(c-m.before)*(a*trans)[:,:,None]
            return cv2.norm(pred,cv2.NORM_L1)+cv2.norm(pred,cv2.NORM_L2SQR)*.0015
        best=cost(m.a,m.c)
        if m.width<480:
            base=m.base['control_points']
            d=min(20,max(2,int(2+.13*m.width))) if underpainting is None else min(15,int(5+.15*m.width))
            for i in range(len(base)):
                for axis in range(3):
                    anchor=m.e
                    delta=([.105,.065,.035][k] if axis==2 else max(1,round(d*[.75,.42,.22][k])))
                    if axis==2 and m.width<7: continue
                    for sign in [1,-1]:
                        pts=deepcopy(anchor['control_points'])
                        pts[i][axis]=round(pts[i][axis]+sign*delta,4)
                        if axis==2:
                            if not .025<=pts[i][2]<=1 or abs(pts[i][2]-base[i][2])>.19:continue
                        elif abs(pts[i][axis]-base[i][axis])>d or not legal(base,pts,i):continue
                        e=dict(anchor,**freeze_samples(pts,anchor['preset'],anchor['sample_step_px']))
                        keep=m.e
                        m.e=e
                        a=m.render(1)
                        loss=cost(a,m.c)
                        if loss+mass*.018<best:
                            best=loss
                            m.a=a
                        else:m.e=keep
        for v in ((1,1,1),(1,0,-1),(0,1,0)):
            start=m.c
            for sign in (-1,1):
                c=np.clip(start+np.array(v,np.float32)*sign*[8,5,3][k],0,255)
                if abs(c-fit.rgb(m.base['color'])).max()>18:continue
                loss=cost(m.a,c)
                if loss+mass*.02<best:
                    best=loss
                    m.c=c
        z[:]=left+(m.c-m.before)*(m.a*trans)[:,:,None]
        trans*=1-m.a
        del m.before
    print('proxy',np.abs(diff).mean()/255,flush=True)

def main():
    import sys
    lighting="--light" in sys.argv
    finishing=lighting or "--finish" in sys.argv
    top="glints" if lighting else "polish"
    start=time.time()
    fit.S=2
    fit.shape=((fit.H+1)//2,(fit.W+1)//2)
    underpainting=None
    if finishing:
        fit.S=1
        fit.shape=(fit.H,fit.W)
        p,_=build(7 if lighting else 5)
        c=fit.Canvas(fit.W,fit.H,(0,0))
        try:
            for e in p.events:
                if e['layer']!=top:c.apply_event(e)
            underpainting=c.composite()[:,:,:3].astype(np.float32)
        finally:c.close()
    else:p,_=build(2)
    layers=[e['layer'] for e in p.events if e['op']=='layer.create' and e['layer'] not in ('sketch','tones')]
    if finishing: layers=[top]
    marks=[fit.Mark(e) for l in layers for e in p.events if e['op']=='stroke' and e['layer']==l]
    for m in marks:m.base=m.e
    ref=cv2.resize(np.asarray(Image.open(ROOT/'reference/source.jpg').convert('RGB')),fit.shape[::-1],interpolation=cv2.INTER_AREA).astype(np.float32)
    for k in range(3):
        refine(marks,ref,k,underpainting)
        edits={}
        for m in marks:
            if m.e!=m.base or fit.color(m.c)!=m.base['color']:
                edits[m.e['id']]=[fit.color(m.c),[[round(x-u,3),round(y-v,3),round(p-q,4)] for (x,y,p,t),(u,v,q,_) in zip(m.e['control_points'],m.base['control_points'])]]
        label='light' if lighting else 'finish' if finishing else 'gesture'
        (fit.dst/f'{label}{k+1}.json').write_text(json.dumps(edits)+'\n')
        print(k+1,len(edits),time.time()-start,flush=True)
if __name__=='__main__':main()
