"""Repaint gradients with soft brush paths. Reject large changes near other edges."""
from moon_finish_detail import Smooth, cv,np,stroke,weighted_color,fit,local_name,gradient_norm
from moon_detail import components,curve

class Soft(Smooth):
    def prepare(self):
        self.gray=cv.cvtColor(self.ref,cv.COLOR_RGB2GRAY)
        gain=cv.dilate(gradient_norm(self.ref),np.ones((7,7),np.uint8))
        self.flat=1/(1+gain*.55)
    def run(self,sigma,threshold,area,length,cap):
        g=cv.cvtColor(self.im,cv.COLOR_RGB2GRAY)
        # Include the penumbra of an error even when the interior needs only a slight shift.
        lum=self.gray-g
        local=cv.GaussianBlur(lum,(0,0),sigma)
        residual=lum+.8*(lum-local)*self.flat
        candidates=sorted(components(residual,sigma,threshold,area,length),key=lambda a:-a[0])
        n=len(self.record)
        for group in candidates:
            if len(self.record)-n>=cap:break
            e=next(curve(group,self.layer),None)
            if e is None:continue
            pts=np.array(e['control_points'])[:,:3]
            pts[:,2]=np.maximum(pts[:,2],.53)
            diam=e['diameter_px']/.85
            # Make passes that cross the extra boundary instead of duplicating it.
            best=3500
            keep=None
            for factor in [1.5,2.45,3.4]:
                b=stroke(self.layer,pts,diam*factor,max(1.,min(4.,diam*.07)),'airbrush',.95)
                m=fit.Mark(b)
                a=m.a
                z=self.im[m.area];r=self.ref[m.area]
                c=weighted_color(z,r,a)
                if c is None:continue
                self.count+=1
                t=z+(c-z)*a[:,:,None]
                gain=cv.norm(z,r,cv.NORM_L1)-cv.norm(t,r,cv.NORM_L1)
                if gain<1200:continue
                gy=gradient_norm(z);gt=gradient_norm(t)
                flat=self.flat[m.area]
                score=gain+9*cv.sumElems((gy-gt)*flat)[0]
                if score>best:
                    best=score
                    keep=(b,c,m.area,t,gain)
            if keep:
                b,c,loc,t,gain=keep
                self.im[loc]=t
                x,y=pts[len(pts)//2,:2]
                ev=self.p.stroke(self.layer,'airbrush',fit.color(c),b['diameter_px'],b['control_points'],
                                 opacity=b['opacity'],sample_step_px=b['sample_step_px'],
                                 intent=local_name(x,y)+'柔化',group=self.layer,tags=['soft'])
                self.record.append([ev['id'],'soft',round(gain/3,1),ev['intent']])
        print(sigma,len(self.record)-n,np.abs(self.im-self.ref).mean()/255,flush=True)

if __name__=='__main__':
    p=Soft(19,18,'15柔化暗斑与反射过渡')
    p.prepare()
    p.run(6,6,450,34,175)
    p.run(3.2,10,145,23,185)
    p.write()
