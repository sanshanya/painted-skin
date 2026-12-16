"""Build R68 review from archived renders. All measurements use original coordinates."""
from base64 import b64encode
import io,json
import numpy as np
from PIL import Image
from moon_patch_review import ROOT,compare_sheet
from moon_regions import features,difference,summarize
from moon_relief import review

OUT=ROOT/'reports/moon_lustre'
FILES={'原画':ROOT/'reference/source.jpg',**{v:ROOT/f'runs/Moon_{v}/final.png' for v in ('R67','R68')}}
AREAS={
 '下颌悬滴':(788,837,846,887),
 '下巴与发梢':(540,742,868,915),
 '刘海尖影':(631,379,781,511),
 '左侧发影':(452,652,658,848),
 '右侧发影':(866,621,1020,789),
 '锁骨反光':(710,1082,1038,1278),
 '胸前明暗':(778,1280,1269,1610),
 '弧面光晕':(810,1340,957,1441),
 '内侧阴影':(1039,1389,1184,1556),
 '弧形水痕':(982,1444,1074,1552),
 '垂落水珠':(1123,1364,1180,1556),
 '上臂水痕':(346,1505,542,1890),
 '前臂光泽':(1506,1057,1724,1531),
 '分叉水痕':(636,2056,718,2262),
 '斜前臂':(625,1958,992,2264)}
def encode(im):
    buf=io.BytesIO()
    im.save(buf,'PNG')
    return 'data:image/png;base64,'+b64encode(buf.getvalue()).decode()
def main():
    imgs={name:Image.open(p).convert('RGB') for name,p in FILES.items()}
    ref=imgs['原画']
    ref_f=features(ref)
    regions={n:dict(box=b,imgs={v:encode(im.crop(b)) for v,im in imgs.items()}) for n,b in AREAS.items()}
    report={}
    for v in ['R67','R68']:
        im=imgs[v]
        d=difference(ref_f,features(im))
        signs=review(np.float32(ref.convert('L')),np.float32(im.convert('L')),AREAS)
        report[v]={name:dict(**summarize(d,box),signals=signs[name]) for name,box in AREAS.items()}
        del d
    for k in AREAS:
        print(k,[[round(report[v][k][field],3) for field in ('rgb','detail')] for v in report])
    for key,box,s in [('drop_final',AREAS['下颌悬滴'],7),('bangs_final',AREAS['刘海尖影'],3),
                      ('hair_final',AREAS['左侧发影'],2),('right_final',AREAS['右侧发影'],3),
                      ('gloss_final',AREAS['胸前明暗'],1),('arm_final',AREAS['上臂水痕'],2),
                      ('trail_final',(628,2049,797,2265),2),('face_final',(420,350,1030,930),1)]:
        compare_sheet([(v,im.crop(box)) for v,im in imgs.items()],s,OUT/(key+'.png'))
    (OUT/'metrics.json').write_text(json.dumps(dict(areas=AREAS,report=report),ensure_ascii=False,indent=1))
    full=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R68')
    for name,v in [('REF','原画'),('ART','R68')]:
        full=full.replace('@'+name+'@',b64encode(FILES[v].read_bytes()).decode())
    (OUT/'full.html').write_text(full)
    for name in AREAS:
        regions[name]['stats']={v:report[v][name] for v in report}
    html=ROOT/'scripts/moon_lustre_review.html'
    if html.exists():
        (OUT/'index.html').write_text(html.read_text().replace('@DATA@',json.dumps(regions,ensure_ascii=False)))
if __name__=='__main__':main()
