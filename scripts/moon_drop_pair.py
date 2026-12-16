"""Revisit the final glint and its contact shadow together, without new strokes."""
from moon_visible_review import OUT, ROOT, np, fit, read_events_jsonl, json
from moon_clarity import cv, save_plan, source
from src.brush_limits import rebuild
from PIL import Image

def options(e):
    for scale in (1,.8,.64,1.13):
        for opacity in sorted({e['opacity'],.32,.54,.8,1.}):
            for dx,dy in [(0,0),(-.7,0),(.7,0),(0,-.8),(0,.8)]:
                p=np.array(e['control_points'])
                p[:,:2]+=[dx,dy]
                fields=dict(opacity=opacity,diameter_px=round(e['diameter_px']*scale,3),control_points=p.round(3).tolist())
                new=dict(e,**fields)
                new['samples']=rebuild(new)
                m=fit.Mark(new)
                a=np.zeros((44,44,1),np.float32)
                x=m.area[1].start-1132
                y=m.area[0].start-1516
                h,w=m.a.shape
                x0,y0=max(0,x),max(0,y)
                x1,y1=min(44,x+w),min(44,y+h)
                a[y0:y1,x0:x1,0]=m.a[y0-y:y1-y,x0-x:x1-x]
                yield fields,a,m.c

def eval_pair():
    events={e['id']:e for e in read_events_jsonl(ROOT/'runs/Moon_R51/events.jsonl')}
    layers=[list(options(events[k])) for k in ('water_04','water_05')]
    im=source('R51')
    base=source('R50')
    area=np.s_[1516:1560,1132:1176]
    patch=im[area].copy()
    # In this small box only these two strokes touch the lower end of the drop.
    # Preserve the long underlying trails, including their taper into the glint.
    z=base[area].copy()
    for uid in ('water_02','water_03'):
        m=fit.Mark(events[uid])
        a=np.zeros(im.shape[:2],np.float32)
        a[m.area]=m.a
        z+=(m.c-z)*a[area][:,:,None]
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    goal=np.float32(ref)[area]
    def band(v):
        g=cv.cvtColor(v,cv.COLOR_RGB2GRAY)
        return cv.GaussianBlur(g,(3,3),.6)-cv.GaussianBlur(g,(21,21),4.)
    detail=band(goal)
    def cost(v):
        return float(np.abs(v-goal).mean()+1.8*np.abs(band(v)-detail).mean())
    def frame(v):
        return np.rint(.299*v[:,:,0]+.587*v[:,:,1]+.114*v[:,:,2]).astype('uint8')
    def edge(g):
        return cv.Canny(cv.GaussianBlur(g,(5,5),1.1),45,100,L2gradient=True)
    def miss(g):
        return int(((cv.distanceTransform(255-edge(g),cv.DIST_L2,cv.DIST_MASK_PRECISE)>3)&target).sum())
    region=np.s_[1250:1720,890:1370]
    crop=frame(im)[region].copy()
    target=edge(np.asarray(ref.convert('L'))[region])>0
    box=np.s_[266:310,242:286]
    baseline=miss(crop)
    print('prior',cost(patch),baseline,flush=True)
    rank=[]
    for dark,a,c in layers[0]:
        t=z+(c-z)*a
        for light,b,d in layers[1]:
            v=t+(d-t)*b
            rank.append((cost(v),dark,light,v))
    best=None
    for value,dark,light,v in sorted(rank,key=lambda r:r[0])[:1400]:
        if value>cost(patch)*1.01:break
        crop[box]=frame(v)
        n=miss(crop)
        if best is None or n<best[0]:
            best=n,value,dark,light
            if n<baseline-90:break
    print('selection',best,flush=True)
    if not best or best[0]>baseline-50:return
    ops=[dict(op='patch',id=k,values=fields) for k,fields in zip(('water_04','water_05'),best[2:])]
    save_plan('R52','R51',ops,'在整条明暗交界线上复核同一水滴的受光侧与投影，联合校准这两笔。')
if __name__=='__main__':eval_pair()
