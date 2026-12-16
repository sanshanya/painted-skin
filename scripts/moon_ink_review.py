"""Publish R70 strictly from the two archived renders, never the trial canvas."""
from moon_ink_check import run
from moon_ink_refit import ROOT,OUT,Image,dump,load
from moon_lustre_review import encode
from moon_patch_review import compare_sheet
from base64 import b64encode
from collections import Counter
import json,numpy as np

def publish():
    pics,data,areas=run(True)
    base=ROOT/'runs/Moon_R69/final.png'
    new=ROOT/'runs/Moon_R70/final.png'
    src=ROOT/'reference/source.jpg'
    # Embed both alternatives without requiring any local file permissions in the browser.
    template=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R70')
    template=template.replace('<i></i>原画','''<i></i><select id="compare" aria-label="左侧对照"><option>原画</option><option>R69</option></select>''')
    template=template.replace('</style>','''select{color:inherit;background:#202532;border:1px solid #525972;border-radius:12px;padding:5px 8px;font:inherit;cursor:pointer}
    @media(max-width:420px){header span{font-size:12px}select{padding:4px 6px}}
    </style>''')
    template=template.replace("let ratio=.5", """const original=$('#ref').src,previous='data:image/png;base64,@PREV@';
    $('#compare').onchange=e=>{
      $('#ref').src=e.target.value==='原画'?original:previous;
      $('#ref').alt=e.target.value;
    };
    let ratio=.5""").replace("const d=e.shiftKey","if(e.target.tagName==='SELECT')return;const d=e.shiftKey")
    for k,p in [('ART',new),('REF',src),('PREV',base)]:template=template.replace('@'+k+'@',b64encode(p.read_bytes()).decode())
    (OUT/'full.html').write_text(template)
    info={}
    keys=['右肩扣眼','左肩扣眼','颈部丝带','左颊发梢','右侧发梢','左鬓上层发影','刘海','左肩银扣和回旋发束',
          '右肩银扣与蓝发的前后遮挡','蓝发卷梢和透过发束的细带','臂环与皮肤','肩带与皮肤','白蝶与手背',
          '暗部发梢与肩头后方的高光','蓝色菱饰与肤色','帽内折面与水光','袖缘与前臂之间的亮缝']
    for name in keys:
        box=areas[name]
        stats={}
        for v,d in data.items():
            paths={k:q for k,q in d['paths'].items() if q['points'] and all(box[0]<=x<box[2] and box[1]<=y<box[3] for x,y,_ in q['points'])}
            stats[v]=dict(area=d['areas'][name],paths=paths)
        info[name]=dict(box=box,imgs={n:encode(pic.crop(box)) for n,pic in pics.items()},stats=stats)
    dump('metrics.json',data)
    html=(ROOT/'scripts/moon_junction_review.html').read_text().replace('R69','R70').replace('R68','R69')
    a=html.index("  $('#note').textContent=")
    b=html.index("  P.replaceChildren",a)
    html=html[:a]+"""  $('#note').textContent='原画坐标 ('+data[n].box.slice(0,2).join(', ')+')。左图可切换至 R69，单独查看这一轮改动。'
"""+html[b:]
    (OUT/'index.html').write_text(html.replace('@DATA@',json.dumps(info,ensure_ascii=False)))
    compare_sheet([(n,p.resize((485,682),Image.Resampling.LANCZOS)) for n,p in pics.items()],1,OUT/'full.png')
    for k,box,scale in [('seam',(634,913,852,1058),2),('shadow',(854,641,997,792),3),('left_lock',(481,622,649,750),3)]:
        compare_sheet([(n,p.crop(box)) for n,p in pics.items()],scale,OUT/(k+'.png'))
    m,events=load('R70')
    ids={e['id']:e['stage'][:2] for e in events}
    plan=json.loads((new.parent/'plan.json').read_text())
    ops=plan['operations']
    changes=json.loads((OUT/'windows.json').read_text())
    summary=dict(windows={k:sum(fn(x['change']) for x in changes) for k,fn in [('better',lambda v:v<0),('equal',lambda v:v==0),('worse',lambda v:v>0)]},
            strokes=m['stroke_count'],mae={n:float(np.abs(np.float32(pic)-np.float32(pics['原画'])).mean()) for n,pic in pics.items()},
            patched=Counter(ids[o['id']] for o in ops if o['op']=='patch'),inserted=Counter(ids[o['event']['id']] for o in ops if o['op']=='insert'))
    dump('summary.json',summary)
    print(summary)
if __name__=='__main__':publish()
