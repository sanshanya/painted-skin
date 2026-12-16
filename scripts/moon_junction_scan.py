"""Unlabelled survey before local review. No edits to brush events."""
from moon_junctions import scan
from moon_junction_review import OUT,ROOT,Image,compare_sheet
import json,sys

def survey(version):
    a=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    b=Image.open(ROOT/f'runs/Moon_{version}/final.png').convert('RGB')
    data=scan(a,b)
    (OUT/f'{version}_scan.json').write_text(json.dumps(data,ensure_ascii=False,indent=1))
    print(data['count'],data['bands'],len(data['ranked']))
    for i,z in enumerate(data['ranked'][:6]):
        print(z['box'],z['gradient'],z['counts'])
        l,t,x,y=z['box']
        compare_sheet([(f'原画 · {l}, {t}',a.crop(z['box'])),(version,b.crop(z['box']))],3,OUT/f'{version}_scan_{i+1}.png')

if __name__=='__main__':survey(sys.argv[1])
