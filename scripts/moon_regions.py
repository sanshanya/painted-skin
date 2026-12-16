"""Read-only regional review for Moon. Keep reference areas fixed across versions."""
import argparse
import json
from pathlib import Path
import sys
import cv2 as cv
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/moon_regions'
NAMES = dict(face='面部', eyes='双眼', locks='发梢与颈饰', top='指尖蓝蝶', right='抬起的手',
             hand='手背与白蝶', dress='白裙衣褶', sleeve='左袖', blue='左下蓝蝶', hat='帽檐与白蝶',
             arm='右侧手臂', ribbon='衣带与银饰')
# Screen coordinates. These windows are annotations, independent of any fitted strokes.
FOCUS = {
    '左眼与睫毛': (459, 522, 651, 621), '右眼与睫毛': (794, 536, 975, 626),
    '左侧虹膜': (537, 557, 636, 603), '右侧虹膜': (813, 560, 908, 613),
    '唇部': (717, 715, 780, 757), '颈饰宝石': (727, 916, 808, 1008),
    '抬手指环': (1537, 560, 1625, 645), '指间投影': (1397, 708, 1564, 849),
    '手背白蝶': (1121, 1759, 1374, 1968), '手背指环': (1332, 1837, 1382, 1917),
    '左下蝶翼细纹': (245, 2048, 364, 2210),
    '银带扣': (1301, 1612, 1398, 1702), '长水痕': (1133, 1370, 1167, 1530),
    '水痕末端': (1143, 1527, 1166, 1550), '两颗小水珠': (1183, 1474, 1213, 1513),
    '银带旁水痕': (1216, 1390, 1241, 1471), '前臂高光': (1534, 1340, 1563, 1437)
}


def features(im):
    gray = np.float32(im.convert('L'))
    smooth = cv.GaussianBlur(gray, (0, 0), 1.5)
    edge = cv.Canny(cv.GaussianBlur(np.uint8(gray), (5, 5), 1.1), 45, 100, L2gradient=True)
    distance = cv.distanceTransform(255-edge, cv.DIST_L2, cv.DIST_MASK_PRECISE)
    k = np.ones((11, 11), np.uint8)
    flat = (cv.dilate(smooth, k)-cv.erode(smooth, k) < 11) & (distance > 3)
    return dict(rgb=np.asarray(im.convert('RGB')), edge=edge > 0, dist=distance, flat=flat,
                tone=cv.GaussianBlur(gray, (0, 0), 6),
                band=cv.GaussianBlur(gray, (3, 3), .6)-cv.GaussianBlur(gray, (21, 21), 4.),
                texture=np.abs(cv.GaussianBlur(gray, (0, 0), 1.3)-cv.GaussianBlur(gray, (0, 0), 6)))


def difference(ref, im):
    if ref['rgb'].shape != im['rgb'].shape:
        raise ValueError('compare at reference resolution')
    return dict(rgb=cv.absdiff(ref['rgb'], im['rgb']).mean(axis=2, dtype=np.float32),
                tone=cv.absdiff(ref['tone'], im['tone']), detail=cv.absdiff(ref['band'], im['band']),
                miss=ref['edge'] & (im['dist'] > 3), extra=im['edge'] & (ref['dist'] > 3),
                noisy=ref['flat'] & (im['texture'] > ref['texture']+5),
                ref_edges=ref['edge'], image_edges=im['edge'], flat=ref['flat'])


def summarize(diff, box):
    x,y,u,v = box
    h,w = diff['rgb'].shape
    if not (0 <= x < u <= w and 0 <= y < v <= h):
        raise ValueError(box)
    view = {k: a[y:v, x:u] for k,a in diff.items()}
    result = {k: float(view[k].mean(dtype=np.float64)) for k in ['rgb','tone','detail']}
    result['p95'] = float(np.percentile(view['rgb'], 95))
    for k in ['miss','extra','noisy','ref_edges','image_edges','flat']:
        result[k] = int(view[k].sum())
    for k, total in [('miss','ref_edges'), ('extra','image_edges'), ('noisy','flat')]:
        result[k+'_pct'] = 100*result[k]/result[total] if result[total] else None
    return result


def add_trial(base):
    # Rebuild the prior 19-stroke experiment from its compact, audited brush records.
    sys.path.insert(0,str(ROOT))
    from src.brush_limits import audit, rebuild
    from src.engine import Canvas
    with (ROOT/'reports/moon_scale/detail.jsonl').open() as events:
        score, _ = audit(map(json.loads,events),compact=True)
    with Canvas(*base.size) as canvas:
        for e in score:
            canvas.apply_event(dict(e,samples=rebuild(e)) if e['op']=='stroke' else e)
        return Image.alpha_composite(base.convert('RGBA'), Image.fromarray(canvas.composite())).convert('RGB')


def windows(size):
    from moon_review import boxes
    return [('全图','全图',(0,0,*size))]+[('部位',NAMES[k],b) for k,b in boxes.items()]+[
        ('细节',n,b) for n,b in FOCUS.items()]


def compare(versions, trial=False):
    reference = Image.open(ROOT/'reference/source.jpg').convert('RGB')
    areas = windows(reference.size)
    result = [dict(group=g, name=n, box=b, data={}) for g,n,b in areas]
    ref = features(reference)
    OUT.mkdir(parents=True,exist_ok=True)
    tag = '-'.join('R'+str(v) for v in versions)+('-trial' if trial else '')
    dest = OUT/tag
    dest.mkdir(exist_ok=True)
    paths = {'原画':'../../../reference/source.jpg'}
    for version in versions+([None] if trial else []):
        if version is not None:
            name = 'R'+str(version)
            path = f'runs/Moon_{name}/final.png'
            im = Image.open(ROOT/path).convert('RGB')
            paths[name] = '../../../'+path
        else:
            name = 'R49＋19笔试画'
            im = add_trial(im)
            im.save(dest/'trial.png')
            paths[name] = 'trial.png'
        diff = difference(ref,features(im))
        for row in result:
            row['data'][name] = summarize(diff, row['box'])
        # Diagnostic overlay only. Never enters the paint stream.
        overlay = np.zeros((*diff['miss'].shape,4),np.uint8)
        for k,c in [('noisy',(224,162,255,255)),('miss',(255,178,62,255)),('extra',(39,237,245,255))]:
            overlay[diff[k]]=c
        Image.fromarray(overlay).save(dest/(name+'.png'))
    doc=dict(images=paths,regions=result)
    payload=json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False)
    (dest/'metrics.json').write_text(payload+'\n')
    html=Path(__file__).with_suffix('.html')
    (dest/'index.html').write_text(html.read_text().replace('/*REPORT*/',payload))
    print(dest/'index.html')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('versions',type=int,nargs='*',default=[45,49])
    parser.add_argument('--trial',action='store_true',help='add the R49 water-detail experiment')
    args = parser.parse_args()
    if len(set(args.versions)) != len(args.versions) or len(args.versions)+int(args.trial)<2:
        parser.error('choose at least two distinct versions including any trial')
    if args.trial and args.versions[-1]!=49:
        parser.error('the trial needs R49 as the last input')
    compare(args.versions,args.trial)
