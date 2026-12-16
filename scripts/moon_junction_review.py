"""Junction diagnostics for the R68/R69 pressure-stroke comparison."""
from moon_patch_review import ROOT,Image,compare_sheet
from moon_junctions import review
from moon_lustre_review import encode
import json
OUT=ROOT/'reports/moon_junctions'
AREAS={'左颊发梢':(539,754,665,860),'颈部丝带':(623,899,845,1056),'臂环与皮肤':(324,1560,542,1706),'肩带与皮肤':(940,1464,1073,1677),'右侧发梢':(859,630,1022,800),'刘海':(631,379,781,511),'白蝶与手背':(1121,1759,1374,1968)}
PATHS={
'上层发束外沿':[(541,758),(552,765),(571,773),(594,780),(616,783),(631,782)],
'发束内侧折线':[(548,788),(561,793),(575,797),(590,797),(606,794),(621,788),(630,784)],
'下层发束压影':[(541,811),(553,811),(567,809),(580,806),(594,803)],
'上挑影尖下沿':[(598,808),(610,806),(620,802),(630,797),(636,792)],
'下层投影与皮肤':[(567,826),(580,823),(590,819),(600,815),(610,811)],
'下颌背光轮廓':[(539,819),(556,830),(575,841),(592,850),(605,857)],
'颈带上缘':[(645,935),(662,929),(680,925),(698,924),(716,925),(735,929),(749,936)],
'颈带中缝':[(651,955),(671,945),(692,941),(706,940),(724,942),(740,946)],
'颈带下缘':[(661,970),(678,963),(697,959),(713,959),(727,960),(741,964)],
'垂带左侧':[(740,965),(739,991),(737,1018),(734,1040),(728,1055)],
'垂带右侧':[(800,978),(811,992),(824,1008),(843,1025)]}
def run(version):
    a=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    b=Image.open(ROOT/f'runs/Moon_{version}/final.png').convert('RGB')
    data=review(a,b,AREAS,PATHS)
    for key,z in data.items():
        for n,v in z.items():
            print(n,v.get('rgb'),v.get('bands',{}).get('edge',{}).get('rgb'),v.get('bands',{}).get('field',{}).get('rgb'),v['gradient'],v['counts'],v['shift'],v['gain'])
    (OUT/(version+'.json')).write_text(json.dumps(data,ensure_ascii=False))
    return data

def build():
    from base64 import b64encode
    files={'原画':ROOT/'reference/source.jpg',**{v:ROOT/f'runs/Moon_{v}/final.png' for v in ('R68','R69')}}
    imgs={n:Image.open(p).convert('RGB') for n,p in files.items()}
    scan=OUT/'R69_scan.json'
    if scan.exists():
        for i,box in enumerate(json.loads(scan.read_text())['by_total'][:3],1):
            AREAS[f'全图扫描 {i}']=tuple(box)
    data={v:run(v) for v in ('R68','R69')}
    info={}
    for i,(name,box) in enumerate(AREAS.items()):
        cuts={n:pic.crop(box) for n,pic in imgs.items()}
        stats={}
        for v,d in data.items():
            area=d['areas'][name]
            paths={k:row for k,row in d['paths'].items() if row['points'] and all(box[0]<=x<box[2] and box[1]<=y<box[3] for x,y,_ in row['points'])}
            stats[v]=dict(area=area,paths=paths)
        info[name]=dict(box=box,imgs={n:encode(pic) for n,pic in cuts.items()},stats=stats)
        if i<2:compare_sheet(list(cuts.items()),[4,2][i],OUT/['hair.png','ribbon.png'][i])
    html=(ROOT/'scripts/moon_junction_review.html').read_text()
    (OUT/'index.html').write_text(html.replace('@DATA@',json.dumps(info,ensure_ascii=False)))
    html=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R69')
    for name,v in [('REF','原画'),('ART','R69')]:
        html=html.replace('@'+name+'@',b64encode(files[v].read_bytes()).decode())
    (OUT/'full.html').write_text(html)
if __name__=='__main__':build()
