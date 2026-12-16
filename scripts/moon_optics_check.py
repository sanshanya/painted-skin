"""Separate Canny continuity changes from actual degradation at the same points."""
from moon_optics import *
from moon_regions import features,difference,summarize

def check():
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    before,after=[Image.open(ROOT/('runs/Moon_'+v+'/final.png')).convert('RGB') for v in ('R64','R66')]
    a=Study('wing','衔接左翅下的手指暗线。')
    a.start('butter_end','hand_shadow')
    a.stroke('wing_cast_line','阴影里透出细窄的指缝','4c3d5b',1.9,.78,(1126,1912,.09),(1138,1906.7,.76),(1151,1901.3,.85),(1169,1896,.16))
    meta,events=load('R66')
    trial,_=compile_plan(events,meta,dict(base=meta['version'],operations=a.ops),'preview')
    audit(trial)
    rect=REGIONS['wing']
    im=replay(trial,rect,[len(trial)],absolute=True)[0]
    extra=after.copy()
    extra.paste(im,rect)
    box=AREAS['白蝶']
    ref_f=features(ref)
    region=np.s_[box[1]:box[3],box[0]:box[2]]
    def values(img):
        diff=difference(ref_f,features(img))
        return diff['miss'][region],diff['rgb'][region],diff['detail'][region],summarize(diff,box)
    old=values(before)
    result={}
    for name,p in [('R66',after),('trial',extra)]:
        m,c,d,res=values(p)
        new=m&~old[0]
        dist=cv.distanceTransform(np.uint8(np.all(np.asarray(before)==np.asarray(p),axis=2)),cv.DIST_L2,5)[region]
        yy,xx=np.indices(m.shape)
        for title,sel in [('all',new),('far',new&(dist>5)),('near',new&(dist<=5)),('fold',new&(xx+box[0]>1230)&(yy+box[1]<1855))]:
            if sel.any():res[title]=[int(sel.sum()),*[round(float(z[sel].mean()),2) for z in (old[1],c,old[2],d)]]
        print(name,res,flush=True)
        result[name]=res
    (OUT/'continuity.json').write_text(json.dumps(result,indent=1))
    (OUT/'trial_line.json').write_text(json.dumps(a.ops,ensure_ascii=False))
    compare_sheet([(n,i.crop((1120,1885,1180,1920))) for n,i in [('原画',ref),('R64',before),('R66',after),('加线',extra)]],6,OUT/'test_line.png')
if __name__=='__main__':check()
