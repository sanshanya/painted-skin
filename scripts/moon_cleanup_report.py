"""Compare full, chronological replays of the R44 parent and the chosen revision."""
from moon_cleanup import OUT, BOX, ROOT, stream, compile_plan, save_plan, Canvas, Image, np, cv, json, sys
from measure_moon_layers import measure, edges, dt
from PIL import ImageDraw,ImageFont

def collapse(es,m,ops):
    # Only keep the final gesture, without any of the exploratory rewrites.
    final,_=compile_plan(es,m,dict(operations=ops),'trial')
    before={e['id']:e for e in es}
    after={e['id']:e for e in final}
    out=[]
    raw={o['id']:o['values']['control_points'] for o in ops if o['op']=='patch' and 'control_points' in o['values']}
    for op in ops:
        if op['op']=='patch':continue
        if op['op']=='insert':
            e=op['event']
            op=dict(op,event={k:after[e['id']][k] for k in e})
            op['event']['control_points']=raw.get(e['id'],e['control_points'])
        out.append(op)
    for k,e in before.items():
        if k not in after or e['op']!='stroke':continue
        fields=['diameter_px','color','opacity']
        if 'guide_id' not in e:fields.append('control_points')
        values={key:after[k][key] for key in fields if after[k][key]!=e[key]}
        if 'control_points' in values:values['control_points']=raw[k]
        if values:out.append(dict(op='patch',id=k,values=values))
    check,_=compile_plan(es,m,dict(operations=out),'trial')
    assert check==final
    return out

def save(which):
    es,m=stream(44)
    ops=collapse(es,m,json.loads((OUT/(which+'.json')).read_text()))
    save_plan('R45','R44',ops,'在第五阶段按前后关系重排眉心发束，清理后期穿线，调整眼角与睫毛。')

boxes={'eyes':(449,518,977,627),'crossing':(661,440,830,647),'face':BOX}
def metrics(a,b):
    x,y=edges(a),edges(b)
    p=float((dt(x)[y>0]<=2).mean())
    r=float((dt(y)[x>0]<=2).mean())
    return dict(mae=float(np.abs(np.float32(a)-np.float32(b)).mean()/255),
                precision=p,recall=r,f1=2*p*r/(p+r))

def report():
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    result={}
    images={'原画':ref}
    for v in [44,45]:
        es,m=stream(v)
        d=result[str(v)]={'whole':{k:x for k,x in measure(str(v)).items() if k in ('N','controls','mae','f1')}}
        visible={e['layer']:e['visible'] for e in es if 'visible' in e}
        d['active']=sum(e['op']=='stroke' and visible[e['layer']] for e in es)
        pos={e['id']:e for e in es}
        links=[e for e in es if e.get('guide_id')]
        assert all(pos[e['guide_id']]['control_points']==e['control_points'] for e in links)
        d['links']=len(links)
        with Canvas(1727,2428) as c:
            for e in es:
                c.apply_event(e)
                if e['seq']==m['end_event_counts'][4] or e['seq']==len(es):
                    im=Image.fromarray(c.composite()).convert('RGB')
                    name='stage05' if e['seq']<len(es) else 'final'
                    if name=='stage05':
                        im.crop(BOX).save(OUT/f'R{v}_05.png')
                    else:
                        assert np.array_equal(im,Image.open(ROOT/f'runs/Moon_R{v}/final.png').convert('RGB'))
                        images[f'R{v}']=im
                    d[name]={k:metrics(ref.crop(box),im.crop(box)) for k,box in boxes.items()}
        print(v,d,flush=True)
    (OUT/'metrics.json').write_text(json.dumps(result,indent=2)+'\n')
    sheet=Image.new('RGB',(1120,3*392+20),'#151b28')
    draw=ImageDraw.Draw(sheet)
    font=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',21)
    for i,(name,im) in enumerate(images.items()):
        y=392*i+14
        draw.text((30,y),name,font=font,fill='#e7edff')
        sheet.paste(im.crop((445,476,975,646)).resize((1060,340),Image.Resampling.LANCZOS),(30,y+36))
    sheet.save(OUT/'compare.png')

if __name__=='__main__':
    if len(sys.argv)>1:save(sys.argv[1])
    report()
