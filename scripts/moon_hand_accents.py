from moon_hand_edges import *
def additions():
    out=[]
    for line in Path(__file__).with_suffix('.paint').read_text().splitlines():
        if line.startswith('@'):
            layer='hand_'+line[1:]
            continue
        col,d,o,*p=line.split()
        pts=np.array([list(map(float,v.split(',')))for v in p])
        pts[:,:2]+=O
        e=dict(id=f'join_{len(out):02}',op='stroke',layer=layer,group=layer,intent='连接转折与亮边',
               tags=['手背与蝶饰'],preset='taper',flow=1.,color='#'+col,opacity=float(o),diameter_px=float(d),
               **freeze_samples(pts.tolist(),'taper',.75,150))
        e['samples']=rebuild(e)
        out.append(e)
    return out

def optimize(im,over):
    roi=np.s_[40:306,154:479]
    goal=G[roi]
    target=edge(goal)
    near=dist(target)<=3
    bd=band(gray(goal))
    def cost(z):
        e=edge(z)
        return float(np.sum(abs(z-goal))/3+1.7*np.sum(abs(band(gray(z))-bd))+95*((target>0)&(dist(e)>3)).sum()+120*((e>0)&~near).sum())
    best=cost(im[roi])
    for e in additions():
        area=boxof(e)
        l,t,r,b=area
        z=im[t:b,l:r]
        initial=z.copy()
        winner=None
        lower=e['layer']=='hand_structure'
        gain=best
        for ratio in (.78,1.,1.23):
            for o in (.4,.68,.97):
                new=dict(e,diameter_px=round(e['diameter_px']*ratio,3),opacity=o)
                a=footprint(new,area)
                if lower:a*=over[t:b,l:r]
                z[:]=initial+(fit.rgb(e['color'])-initial)*a[:,:,None]
                loss=cost(im[roi])
                if loss<gain-65:
                    gain=loss
                    winner=new,z.copy()
        if winner is None or gain>=best-400:
            z[:]=initial
            continue
        new,z[:]=winner
        best=gain
        yield new
def main():
    pair=[json.loads((OUT/(k+'_edge.json')).read_text()) for k in ('A','B')]
    # Identical overlay in both arms of the comparison.
    avg=np.mean([np.float32(Image.open(OUT/(k+'_edge.png')))for k in ('A','B')],axis=0)
    over=np.ones(G.shape[:2],np.float32)
    for e in pair[0][0]['shadow']+pair[0][0]['wings']:
        roi,a=ink(e)
        over[roi]*=1-a
    for e in optimize(avg,over):
        print('accent',e['id'],flush=True)
        for m,adj in pair:m['program' if e['layer']=='hand_structure' else 'wings'].append(e)
    for name,(m,adj) in zip(('A','B'),pair):
        im=real(m,adj)
        im.save(OUT/(name+'_last.png'))
        real(m,adj,False).save(OUT/(name+'_base.png'))
        (OUT/(name+'_last.json')).write_text(json.dumps([m,adj]))
        print(name,metrics(im),flush=True)
if __name__=='__main__':main()
