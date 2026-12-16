"""Build a standalone side-by-side viewer from brush replays. No fitting at export."""
import base64,io
from moon_skin_trials import *
from moon_skin_section import profile,trace,BOX
from moon_skin_probe import CONTROLS,SAMPLES
from moon_patch_review import stroke_changes

CROPS={'shadow':('前臂明暗交界',(843,2017,977,2142)),
       'slope':('斜前臂',STUDIES['slope'][-1]),
       'right':('抬起的前臂',(1498,1050,1650,1360)),
       'upper':('银饰旁上臂',(347,1580,512,1830)),
       'cheek':('面颊',(537,558,747,732)),
       'chin':('下巴',(579,699,884,892)),
       'neck':('颈带下方',(651,1012,954,1250))}
FILES={'ref':ROOT/'reference/source.jpg','A':ROOT/'runs/Moon_R66/final.png',
       **{k:OUT/(k+'.png') for k in ['B','C','D','E','lean']},'final':ROOT/'runs/Moon_R67/final.png'}
def b64(im):
    buf=io.BytesIO()
    im.save(buf,'PNG')
    return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()

def publish():
    versions={k:Image.open(p).convert('RGB') for k,p in FILES.items()}
    ref=versions['ref']
    old=versions['A']
    last=versions['final']
    cut=trace(np.float32(ref.crop(BOX)))
    raw=np.float32(ref)
    a=np.float32(old)
    old_err=np.abs(a-raw)
    metrics=dict(sections={},windows={},summary={},studies={},guard={})
    assets={}
    for k,im in versions.items():
        rgb=np.float32(im)
        err=np.abs(rgb-raw)
        d=err-old_err
        metrics['sections'][k]=profile(np.float32(im.crop(BOX)),cut)
        metrics['summary'][k]=dict(changed=int(np.any(rgb!=a,axis=2).sum()),
            sum_error_change=round(float(d.sum(dtype=np.float64)/3),2))
        print(k,'section',*[round(metrics['sections'][k][j],3) for j in ['rgb','edge','steep']],metrics['summary'][k])
        for name,(title,box) in CROPS.items():
            sub=im.crop(box)
            assets.setdefault(name,dict(title=title,box=box,images={}))['images'][k]=b64(sub)
            l,t,r,b=box
            metrics['windows'].setdefault(name,{})[k]=dict(rgb=round(float(err[t:b,l:r].mean()),5),
                      changed=int(np.any(rgb[t:b,l:r]!=a[t:b,l:r],axis=2).sum()))
        for name,(*_,box) in STUDIES.items():
            l,t,r,b=box
            metrics['studies'].setdefault(name,{})[k]=score(rgb[t:b,l:r],raw[t:b,l:r])
        for name,(l,t,r,b) in {**CONTROLS,**{n:v[0] for n,v in SAMPLES.items()},
                            '白蝶':(1121,1759,1374,1968),'银饰水流':(345,1760,385,1835)}.items():
            metrics['guard'].setdefault(name,{})[k]=dict(rgb=float(err[t:b,l:r].mean()),
                          changed=int(np.any(rgb[t:b,l:r]!=a[t:b,l:r],axis=2).sum()))
    metrics['changes']=stroke_changes(load('R66')[1],load('R67')[1])
    for n,t in metrics['guard'].items():
        print(n,round(t['A']['rgb'],4),round(t['final']['rgb'],4),t['final']['changed'])
    for name,box,scale in [('shadow',(860,2029,966,2134),4),('right',(1498,1077,1647,1333),3),
                           ('face',(568,611,895,854),1)]:
        compare_sheet([('原画',ref.crop(box)),('R66',old.crop(box)),('R67',last.crop(box))],scale,OUT/(name+'.png'))
    compare_sheet([(label,versions[k].crop((860,2029,966,2134))) for label,k in
                    [('原画','ref'),('A · R66','A'),('B · 改硬度','B'),('C · 局部柔化','C'),('D · 两者结合','D'),('R67 · 选笔后','final')]],2,OUT/'variants.png')
    (OUT/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2))
    full=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R67')
    for name,key in [('REF','ref'),('ART','final')]:
        full=full.replace('@'+name+'@',base64.b64encode(FILES[key].read_bytes()).decode())
    (OUT/'full.html').write_text(full)
    page=(ROOT/'scripts/moon_skin_review.html').read_text().replace('@DATA@',json.dumps(dict(assets=assets,m=metrics),ensure_ascii=False))
    (OUT/'index.html').write_text(page)
if __name__=='__main__':publish()
