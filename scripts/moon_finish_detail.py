"""Prefer continuous light transitions and penalize extraneous edges."""
from moon_detail import Trial,weighted_color,fit,cv,np,local_name,sweep,stroke,freeze_samples
import sys

def highpass(im,scale):
    y=cv.cvtColor(im,cv.COLOR_RGB2GRAY)
    return y-cv.GaussianBlur(y,(0,0),scale)

def gradient_norm(im):
    g=cv.GaussianBlur(cv.cvtColor(im,cv.COLOR_RGB2GRAY),(5,5),.95)
    return cv.magnitude(cv.Sobel(g,-1,1,0,scale=.125),cv.Sobel(g,-1,0,1,scale=.125))

def difference(z,r):
    return (cv.norm(z,r,cv.NORM_L1)+
            2.3*cv.norm(highpass(z,3.2),highpass(r,3.2),cv.NORM_L1)+
            3.4*cv.norm(gradient_norm(z),gradient_norm(r),cv.NORM_L1))

class Smooth(Trial):
    def take(self,opts,tag,cost=0):
        opts=list(opts)
        if not opts:return False
        if tag.startswith('ink'):
            choices=opts
        else:
            # Most medium/wide value corrections are transitions, not new silhouettes.
            first=opts[0]
            d=first['diameter_px']/.85
            choices=opts[:2]
            if d>4:
                pts=np.array(first['control_points'])[:,:3]
                pts[:,2]=np.maximum(pts[:,2],.38)
                choices.append(stroke(self.layer,pts,d*1.68,first['sample_step_px'],'airbrush',.88))
                choices.append(dict(first,diameter_px=d*1.12,opacity=.29))
            if d>13:
                choices.append(stroke(self.layer,pts,d*2.3,first['sample_step_px'],'airbrush',.65))
        best=None
        gain=cost
        for e in choices:
            m=fit.Mark(e)
            z=self.im[m.area];r=self.ref[m.area]
            c=weighted_color(z,r,m.a)
            if c is None:continue
            test=z+(c-z)*m.a[:,:,None]
            if cv.norm(z,r,cv.NORM_L1)-cv.norm(test,r,cv.NORM_L1)<.18*cost:continue
            improvement=difference(z,r)-difference(test,r)
            if e['preset']=='taper' and e['diameter_px']>6:
                improvement*=.70 if e['opacity']>.6 else .87
            self.count+=1
            if improvement>gain:
                best=(e,c,m.area,test)
                gain=improvement
        if not best:return False
        e,c,area,test=best
        self.im[area]=test
        pts=e['control_points']
        x,y=pts[len(pts)//2][:2]
        ev=self.p.stroke(self.layer,e['preset'],fit.color(c),e['diameter_px'],pts,
                         opacity=e['opacity'],sample_step_px=e['sample_step_px'],
                         intent=local_name(x,y),group=self.layer,tags=[tag])
        self.record.append([ev['id'],tag,round(gain/3,1),ev['intent']])
        return True

if __name__=='__main__' and sys.argv[1]=='16':
    p=Smooth(16,13,'13柔光与结构修复')
    for cfg in [(8,9,850,52,170,8600),(4,16,230,32,200,5500),
                (2,26,90,26,250,3400),(3,11,230,41,160,4000),
                (1,43,42,19,300,2400),(1.5,20,65,24,180,2000)]:
        sweep(p,*cfg)
    p.write()

def line_groups(source,side):
    # Find elongated local extrema across four orientations. Follow continuous
    # ridges, splitting near forks and rejecting short fragments.
    g=cv.GaussianBlur(source,(5,5),.84)*side
    best=np.zeros_like(g)
    for dx,dy in [(1,0),(0,1),(1,1),(-1,1)]:
        def offset(k):return np.roll(g,(dy*k,dx*k),axis=(0,1))
        peak=(g>offset(1))&(g>=offset(-1))
        dist=3 if dx*dy else 4
        strength=np.minimum(g-offset(dist),g-offset(-dist))
        best=np.maximum(best,peak*strength)
    best[:6]=best[-6:]=0
    best[:,:6]=best[:,-6:]=0
    y,x=np.nonzero(best>16)
    h,w=g.shape
    lookup=set((y*w+x).tolist())
    steps=[(i,j,(i*i+j*j)**.5) for i in range(-2,3) for j in range(-2,3) if 0<i*i+j*j<=5]
    for index in np.argsort(-best[y,x],kind='stable'):
        seed=int(y[index])*w+int(x[index])
        if seed not in lookup:continue
        lookup.remove(seed)
        path=[(int(x[index]),int(y[index]))]
        for direction in range(2):
            path.reverse()
            for _ in range(230):
                u,v=path[-1]
                a,b=path[max(0,len(path)-6)]
                dx,dy=u-a,v-b
                d=max(.01,(dx*dx+dy*dy)**.5)
                found=None
                score=-10
                for i,j,length in steps:
                    key=(v+j)*w+u+i
                    if key not in lookup:continue
                    corr=(i*dx+j*dy)/(length*d)
                    if len(path)>1 and corr<.43:continue
                    quality=3*corr-.61*length+min(float(best[v+j,u+i]),140)/100
                    if quality>score:
                        found=(u+i,v+j,key)
                        score=quality
                if not found:break
                u,v,key=found
                path.append((u,v))
                lookup.remove(key)
        if len(path)<13:continue
        raw=np.array(path,float)
        dist=np.r_[0,np.cumsum(np.linalg.norm(np.diff(raw,axis=0),axis=1))]
        if dist[-1]<19:continue
        arr=raw.astype(int)
        strength=best[arr[:,1],arr[:,0]]
        size=int(np.clip(np.ceil(dist[-1]/14)+1,3,13))
        ts=np.linspace(0,dist[-1],size)
        weights=np.exp(-.5*((dist[None,:]-ts[:,None])/2.3)**2)
        weights/=weights.sum(1)[:,None]
        xy=weights@raw
        pressure=np.clip(.49+(weights@strength)*.0027,.5,.9)
        pressure[[0,-1]]*=.48
        yield float(strength.sum()),np.column_stack([xy,pressure]).round(3)

def ink(p):
    lum=cv.cvtColor(p.ref,cv.COLOR_RGB2GRAY)
    groups=[]
    for side in [-1,1]:
        for value,q in line_groups(lum,side):groups.append((value,side,q))
    for merit,side,q in sorted(groups,key=lambda g:-g[0]):
        if merit<500:break
        opts=[stroke(p.layer,q,d,1.,'taper',1.) for d in [1.45,2.45,3.9]]
        p.take(opts,'ink'+('反光' if side>0 else '轮廓'),cost=3500)
    print('line groups',len(groups),len(p.record),flush=True)

if __name__=='__main__' and sys.argv[1]=='17':
    p=Smooth(17,16,'14细线与反光')
    ink(p)
    p.write()
