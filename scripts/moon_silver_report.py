"""Build review artifacts from saved full renders, without changing their history."""
from base64 import b64encode
from io import BytesIO
import json
from PIL import Image
import numpy as np
from moon_patch_review import ROOT, compare_sheet, stroke_changes, load
from moon_regions import features, difference, summarize
from moon_silver import BOX, OUT


def encode(im):
    stream=BytesIO()
    im.save(stream,format='PNG')
    return b64encode(stream.getvalue()).decode()


def main():
    source=ROOT/'reference/source.jpg'
    base=ROOT/'runs/Moon_R55/final.png'
    candidate=ROOT/'runs/Moon_R58/final.png'
    paths={'原画':source,'R55':base,'R58':candidate}
    images={k:Image.open(p).convert('RGB') for k,p in paths.items()}
    ref=images['原画']
    gt=features(ref)
    areas={'银饰':BOX,'亮面与凹口':[369,1787,430,1859],'全图':[0,0,*ref.size]}
    sample=(410,1812)
    edits=stroke_changes(load('R55')[1],load('R58')[1])
    assert edits==json.loads((OUT/'sixth/context.json').read_text())['changes']
    assert edits['after']==edits['before'] and len(edits['deleted'])==3
    stats=dict(boxes=areas,point=sample,changes=edits)
    for label,im in images.items():
        stats[label]=dict(color='#%02x%02x%02x'%im.getpixel(sample))
        if label!='原画':
            d=difference(gt,features(im))
            stats[label].update({k:summarize(d,box) for k,box in areas.items()})
    changed=np.any(np.asarray(images['R55'])!=np.asarray(images['R58']),axis=2)
    y,x=np.nonzero(changed)
    stats['changed_bounds']=[int(t) for t in [x.min(),y.min(),x.max()+1,y.max()+1]]
    (OUT/'metrics.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2)+'\n')
    views=[(label,im.crop(BOX)) for label,im in images.items()]
    compare_sheet(views,4,OUT/'comparison.png')
    template=(ROOT/'scripts/moon_compare_full.html').read_text().replace('R55','R58')
    full=template.replace('@REF@',b64encode(source.read_bytes()).decode()).replace('@ART@',b64encode(candidate.read_bytes()).decode())
    (OUT/'full.html').write_text(full)
    # Reuse the pointer and keyboard controls. Switch the left panel in place.
    w,h=views[0][1].size
    page=(template.replace('全图对比','银饰对比').replace('image/jpeg','image/png')
          .replace('1727',str(w)).replace('2428',str(h))
          .replace('area.clientHeight/h,1)','area.clientHeight/h,7)')
          .replace('<span><i></i>原画</span>','<span><i></i><strong id="label">原画</strong></span>')
          .replace('放大至 100%','左图换为 R55'))
    page=page[:page.index('zoom.onclick')] + """
const original=$('#ref').src;
zoom.onclick=()=>{
 const old=zoom.getAttribute('aria-pressed')==='false';
 zoom.setAttribute('aria-pressed',old);
 zoom.textContent=old?'左图换为原画':'左图换为 R55';
 $('#ref').src=old?'data:image/png;base64,@OLD@':original;
 $('#ref').alt=$('#label').textContent=old?'R55':'原画';
 bar.setAttribute('aria-label','左侧'+$('#ref').alt+'占比');
};
""" + page[page.index('function move'):]
    for marker,(_,im) in zip(['@REF@','@OLD@','@ART@'],views):
        page=page.replace(marker,encode(im))
    (OUT/'index.html').write_text(page)


if __name__=='__main__':
    main()
