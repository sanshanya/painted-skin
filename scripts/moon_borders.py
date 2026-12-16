"""Long strokes following the two sides of a transition, then selected ink lines."""
import sys
from moon_clarity import read_image,source,ROOT,repo,fit,save_plan,cv,np
from moon_detail import local_name,stroke,weighted_color

def gray(img):
    return cv.cvtColor(img,cv.COLOR_RGB2GRAY)

def paths(ref):
    lum=cv.GaussianBlur(gray(ref),(5,5),1.06)
    high=cv.Canny(np.uint8(lum),23,51,L2gradient=True)
    grad=cv.magnitude(cv.Sobel(lum,-1,1,0),cv.Sobel(lum,-1,0,1))
    y,x=np.where(high)
    pool=set(zip(x.tolist(),y.tolist()))
    offsets=[(a,b,np.hypot(a,b)) for a in range(-2,3) for b in range(-2,3) if 0<a*a+b*b<=5]
    for k in np.argsort(-grad[y,x],kind='stable'):
        start=int(x[k]),int(y[k])
        if start not in pool:continue
        pool.remove(start)
        pts=[start]
        for end in range(2):
            pts.reverse()
            for _ in range(280):
                u,v=pts[-1]
                a,b=pts[max(len(pts)-10,0)]
                dx,dy=u-a,v-b
                length=max(.1,np.hypot(dx,dy))
                top=None;rank=-10
                for i,j,d in offsets:
                    p=u+i,v+j
                    if p not in pool:continue
                    agreement=(dx*i+dy*j)/(length*d)
                    if len(pts)>1 and agreement<.52:continue
                    score=agreement-1.45*d+.002*min(150,grad[v+j,u+i])
                    if score>rank:rank=score;top=p
                if not top:break
                pts.append(top);pool.remove(top)
        if len(pts)<26:continue
        raw=np.array(pts,np.float32)
        dist=np.r_[0,np.cumsum(np.linalg.norm(np.diff(raw,axis=0),axis=1))]
        for ids in np.array_split(np.arange(len(raw)),int(np.ceil(dist[-1]/190))):
            ts=np.linspace(dist[ids[0]],dist[ids[-1]],int(np.clip(len(ids)/13+2,4,13)))
            w=np.exp(-.5*((ts[:,None]-dist[None,:])/2.2)**2)
            xy=(w@raw)/w.sum(1)[:,None]+.5
            n=np.gradient(xy,axis=0)[:,::-1].copy()
            n[:,0]*=-1
            n/=np.maximum(.001,np.linalg.norm(n,axis=1,keepdims=True))
            yield xy,n

def contrast(z):
    g=gray(z)
    return cv.GaussianBlur(g,(5,5),.8)-cv.GaussianBlur(g,(15,15),3.1)

class Study:
    def __init__(self,parent,name):
        self.name=name;self.parent=parent
        self.ref=read_image(ROOT/'reference/source.jpg')
        self.goal=cv.GaussianBlur(self.ref,(3,3),.58)
        self.im=source(parent)
        self.ops=[]
        self.layer='detail21'
        self.last=repo.snapshot(parent)[0][-1]['id']
        lum=cv.GaussianBlur(gray(self.ref),(5,5),1.)
        self.flat=1/(1+(np.abs(contrast(self.ref))/5)**2)
        self.flat=cv.erode(self.flat,np.ones((5,5),np.uint8))
    def score(self,e):
        m=fit.Mark(e)
        a=m.a
        r=self.goal[m.area]
        z=self.im[m.area]
        c=weighted_color(z,r,a)
        if c is None:return
        # Keep the paint colour close to the local palette for translucent tips.
        mid=a>max(.05,.55*a.max())
        palette=np.median(r[mid],axis=0)
        c=np.clip(c,palette-30,palette+30)
        c=np.rint(c)
        pred=z+(c-z)*a[:,:,None]
        gain=cv.norm(z,r,cv.NORM_L1)-cv.norm(pred,r,cv.NORM_L1)
        if gain<0:return
        s=self.flat[m.area]
        target=contrast(r)*(1-.75*s)
        weight=1.8+4*s
        def loss(buf):
            return cv.norm((contrast(buf)-target)*weight,cv.NORM_L1)
        score=gain+loss(z)-loss(pred)
        return score,dict(e,color=fit.color(c)),m.area,pred
    def take(self,options,label,cost):
        win=None
        for e in options:
            result=self.score(e)
            if result and result[0]>cost:
                cost=result[0];win=result
        if not win:return
        _,e,area,pred=win
        self.im[area]=pred
        x,y=e['control_points'][len(e['control_points'])//2][:2]
        e.pop('samples')
        e.update(op='stroke',id=f'{self.name}_{len(self.ops)+1:04d}',flow=1.,group=self.layer,
                 intent=local_name(x,y)+' · '+label,tags=[label])
        self.ops.append(dict(op='insert',event=e,after=self.last))
        self.last=e['id']
    def status(self):
        print(self.name,len(self.ops),float(np.abs(self.im-self.ref).mean()/255),flush=True)
    def save(self,notes):save_plan(self.name,self.parent,self.ops,notes)

def paired(p):
    curves=sorted(paths(p.ref),key=lambda pair:-len(pair[0]))
    print(len(curves),'curves',flush=True)
    for diameters,limit in [([24,13,8],22600),([6,3.6],12300)]:
        for xy,n in curves:
            for side in (1,-1):
                def trials():
                    for d in diameters:
                        pr=np.full(len(xy),.64)
                        pr[[0,-1]]=.24
                        pr[[1,-2]]=.56
                        loc=xy+side*n*(d*.54+(.65 if d>7 else .25))
                        q=np.column_stack((loc,pr)).round(3)
                        yield stroke(p.layer,q,d,1.35,'taper',.83)
                        if d>7:
                            e=stroke(p.layer,q,d*1.55,2.4,'airbrush',.97)
                            yield dict(e,dabs_per_actual_radius=10.)
                p.take(trials(),'轮廓两侧的固有色',limit)
        p.status()
if __name__=='__main__':
    p=Study('R29','R30')
    paired(p)
    p.save('沿轮廓分别收齐两侧的颜色，保留真实的明暗分界')
