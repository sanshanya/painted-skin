"""Reuse the R32 line study with softer accents, honoring occlusion."""
from moon_clarity import repo,save_plan,ROOT,cv,np,fit,read_image,source,json
from moon_borders import gray
from src.sampling import freeze_samples

def paths(parent,name):
    ops=json.loads((ROOT/'runs/Moon_R32/plan.json').read_text())['operations']
    last=repo.snapshot(parent)[0][-1]['id']
    im=source(parent)
    ref=read_image(ROOT/'reference/source.jpg')
    redo=[]
    for op in ops:
        e=op['event']
        pts=np.array(e['control_points'])[:,:3]
        x,y=np.rint(pts[0,:2])
        if (abs(x-1335)<7 and abs(y-1690)<7) or (abs(x-1048)<7 and abs(y-1988)<7):continue
        # Avoid drawing over a foreground hair lock, metal fitting or knuckle.
        if abs(x-443)<6 and abs(y-586)<6:pts=pts[2:]
        if abs(x-479)<6 and abs(y-584)<6:pts=pts[1:]
        if abs(x-654)<6 and abs(y-1242)<6:pts=pts[5:]
        if abs(x-575)<6 and abs(y-2426)<6:pts=pts[:5]
        if abs(x-491)<6 and abs(y-692)<6:continue
        if abs(x-870)<6 and abs(y-735)<6:pts=pts[1:]
        if abs(x-1293)<6 and abs(y-1913)<6:
            pts=np.array([[1301,1912,.1],[1385,1946,.59],[1460,1971,.59],[1519,1989,.57],[1547,1987,.54],[1541,1980,.13]])
        if abs(x-1340)<6 and abs(y-1818)<6:
            pts=np.insert(pts,6,[1338,1856,.55],axis=0)
        if abs(x-1156)<6 and abs(y-1774)<6:
            pts=np.array([[1157,1775,.18],[1199,1789,.57],[1217,1800,.55],[1228,1834,.41],[1252,1809,.55],[1299,1786,.59],[1358,1797,.56],[1318,1835,.58],[1260,1854,.57],[1200,1845,.59],[1170,1814,.54],[1157,1775,.12]])
        pts[[0,-1],2]=.13
        if len(pts)<3:continue
        e.update(freeze_samples(pts.tolist(),'taper',1.))
        e['diameter_px']=round(e['diameter_px']*.86,3)
        e['opacity']=1.
        m=fit.Mark(e)
        z=im[m.area];r=ref[m.area]
        g=gray(r)
        ink=m.c
        light=ink.mean()>190
        near=cv.GaussianBlur(g,(5,5),1)
        edge=cv.dilate(near,np.ones((7,7),np.uint8))-cv.erode(near,np.ones((7,7),np.uint8))
        density=m.a.sum()
        alignment=float((m.a*np.clip(edge/40,0,1)).sum()/density)
        if alignment<.34:continue
        # Pick a single opacity for the whole stroke. Limit where the underlying
        # value would pull away from an already continuous, smooth region.
        delta=(m.c-z)*m.a[:,:,None]
        coverage=float(np.sum(delta*(r-z))/max(1.,np.sum(delta*delta)))
        eye=(460<=x<975 and 536<y<620)
        min_opacity=(.76 if eye else .54)*alignment
        opacity=round(float(np.clip(coverage+.18,min_opacity,.98)),3)
        if coverage<-.04 and not eye and alignment<.8:continue
        e['opacity']=opacity
        z+=opacity*delta
        e.pop('samples')
        e['id']=f'{name}_{len(redo)+1:04d}'
        redo.append(dict(op='insert',event=e,after=last))
        last=e['id']
    save_plan(name,parent,redo,'修正前后遮挡，细化长线并按局部明暗控制线条浓度')
if __name__=='__main__':paths('R33','R34')
