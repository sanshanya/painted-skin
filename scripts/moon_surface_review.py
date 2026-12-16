"""Compare full native replays with independently disabled layers. No input image in rendering."""
from moon_visible_review import ROOT, OUT, read_events_jsonl, json, np
from moon_regions import features, difference, summarize, FOCUS
from src.engine import Canvas
from PIL import Image

PLACES = {'drops':(1072,1330,1268,1568),'arm':(1505,1220,1655,1525),
          'wing':(192,1990,393,2230),'hood':(97,52,391,461),'palm':(1362,645,1604,887)}
MODES = {'base':(False,False),'shade':(True,False),'light':(False,True),'both':(True,True)}

def record(im,mode):
    for name,box in PLACES.items():
        im.crop(box).save(OUT/f'{name}_{mode}.png')

def main():
    path=ROOT/'runs/Moon_R52'
    events=read_events_jsonl(path/'events.jsonl')
    old=Image.open(ROOT/'runs/Moon_R49/final.png').convert('RGB')
    intermediate=Image.open(ROOT/'runs/Moon_R50/final.png').convert('RGB')
    final=Image.open(path/'final.png').convert('RGB')
    reference=Image.open(ROOT/'reference/source.jpg').convert('RGB')
    record(old,'old')
    record(reference,'ref')
    report={}
    ref=features(reference)
    def assess(im,name):
        d=difference(ref,features(im))
        report[name]={k:summarize(d,box) for k,box in list(FOCUS.items())[-5:]}
    assess(old,'old')
    with Canvas(*final.size) as c:
        for e in events:
            c.apply_event(e)
        for key in ['wet_shade','wet_light']:
            Image.fromarray(c.export_layer(key)).save(OUT/f'{key}.png')
        for mode,(shade,light) in MODES.items():
            c.update_layer('wet_shade',visible=shade)
            c.update_layer('wet_light',visible=light)
            im=Image.fromarray(c.composite()).convert('RGB')
            if mode=='both':assert np.array_equal(im,final)
            if mode=='base':
                for name in ['drops','arm']:
                    box=PLACES[name]
                    assert np.array_equal(im.crop(box), intermediate.crop(box))
            record(im,mode)
            assess(im,mode)
            print(mode,flush=True)
    (OUT/'layers.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    for name in ['drops','arm','wing','hood','palm']:
        seq=['ref','base','shade','both'] if name in ('drops','arm') else ['ref','old','both']
        ims=[Image.open(OUT/f'{name}_{n}.png') for n in seq]
        w,h=ims[0].size
        factor=2 if w<250 else 1
        w,h=w*factor,h*factor
        sheet=Image.new('RGB',((w+6)*len(ims)-6,h),'#202338')
        for i,im in enumerate(ims):
            sheet.paste(im.resize((w,h),Image.Resampling.NEAREST),(i*(w+6),0))
        sheet.save(OUT/f'{name}_review.png')
    page=ROOT/'scripts/moon_surface_review.html'
    (OUT/'index.html').write_text(page.read_text().replace('/*REPORT*/',json.dumps(report,ensure_ascii=False)))

if __name__=='__main__':main()
