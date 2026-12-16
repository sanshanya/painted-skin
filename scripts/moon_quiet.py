"""Use the reference to choose long glazes with small lateral colour variation."""
from moon_borders import Study,stroke,cv,np,gray,contrast
from moon_glaze import points

class Fields(Study):
    def score(self,e):
        from moon_clarity import fit
        m=fit.Mark(e)
        a=m.a
        r=self.goal[m.area]
        z=self.im[m.area]
        field=self.flat[m.area]
        # A brush deposits one colour along the whole gesture. Weight the
        # more opaque core and constrain it to a plausible local value.
        w=a*a
        total=w.sum()
        avg=(r*w[:,:,None]).sum((0,1))/total
        c=avg+np.clip(((r-z)*((1-a)*a)[:,:,None]).sum((0,1))/total,-9,9)
        c=np.rint(np.clip(c,0,255))
        pred=z+(c-z)*a[:,:,None]
        gain=cv.norm(z,r,cv.NORM_L1)-cv.norm(pred,r,cv.NORM_L1)
        if gain<0:return
        low=contrast(r)
        def loss(buf):
            b=contrast(buf)
            return cv.norm((b-low)*(1.6+4*field),cv.NORM_L1)+cv.norm(field*b,cv.NORM_L1)*8
        score=gain+loss(z)-loss(pred)
        return score,dict(e,color=fit.color(c)),m.area,pred

def run():
    p=Fields('R35','R36')
    for scale,cap,threshold in [(75,42,17500),(40,68,12600),(21,82,9000)]:
        start=len(p.ops)
        for q,d in points(p,scale):
            if d<scale*.59:continue
            def trials():
                for factor in [1.38,2.45]:
                    e=stroke(p.layer,q,d*factor,2.8,'airbrush',1.)
                    yield dict(e,dabs_per_actual_radius=9.)
            p.take(trials(),'压平局部灰斑',threshold)
            if len(p.ops)-start>=cap:break
        p.status()
    p.save('处理大色块中的不均匀明暗和多余笔尖，保留有依据的材质变化')
if __name__=='__main__':run()
