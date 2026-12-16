"""Build an offline review from a real Moon painting timeline. No writes to painting history."""
import argparse,hashlib,json,shutil
from pathlib import Path
import numpy as np
import cv2 as cv
from PIL import Image
from moon_progress import ROOT,load,replay,trace_pixel
from moon_analysis import Analyzer,phase,compare,STAGES

OUT=ROOT/'reports/moon_analyzer'
REFERENCE=ROOT/'reference/source.jpg'
def write(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=1))
def save_map(folder,stem,mode,field):
    # Diagnostic maps only. No changes to the brush renderer or checkpoint pixels.
    h,w=field.shape[:2]
    size=(min(864,w),round(min(864,w)*h/w))
    if mode=='edges':
        rgb=np.zeros((h,w,3),np.uint8)
        for i,color in enumerate([(255,176,69),(28,230,224),(207,126,255)]):
            hit=cv.dilate(np.uint8(field[:,:,i]),np.ones((3,3),'uint8'))>0
            rgb[hit]=color
        pic=cv.resize(rgb,size,interpolation=cv.INTER_AREA)[:,:,::-1]
    else:
        v=cv.resize(np.float32(field),size,interpolation=cv.INTER_AREA)
        pic=cv.applyColorMap(np.clip(255*np.sqrt(np.maximum(0,v)/48.),0,255).astype('uint8'),cv.COLORMAP_INFERNO)
    if not cv.imwrite(str(folder/f'{stem}-{mode}.png'),pic):raise OSError('Cannot save map')
def build_page(out):
    data=json.loads((out/'analysis.json').read_text())
    # Keep coordinates for every block in analysis.json, limit only the browser menu.
    for f in data['frames']:f['blocks']=f['blocks'][:60]
    data['traces']=[]
    for path in sorted(out.glob('trace-*-*.json')):
        trace=json.loads(path.read_text())
        if trace.get('sources')==[f['sha256'] for f in data['frames']]:
            data['traces'].append(trace)
    payload=json.dumps(data,separators=(',',':'),ensure_ascii=False).replace('</','<\\/')
    (out/'index.html').write_text(Path(__file__).with_suffix('.html').read_text().replace('/*DATA*/',payload))
def build(out,version,trial,cached):
    folder=out/'frames'
    if cached:
        manifest=json.loads((folder/'manifest.json').read_text())
        if (manifest['version'],manifest['trial'])!=(version,trial):raise ValueError('Different replay requested')
    else:manifest=replay(version,trial,folder)
    _,events=load(trial or version)
    (out/'maps').mkdir(exist_ok=True)
    shutil.copyfile(REFERENCE,out/'reference.jpg')
    analyzer=Analyzer(Image.open(REFERENCE))
    doc=dict(version=version,trial=trial,areas=analyzer.areas,size=analyzer.size,frames=[])
    for frame in manifest['frames']:
        path=folder/frame['path']
        if hashlib.sha256(path.read_bytes()).hexdigest()!=frame['sha256']:raise ValueError('Checkpoint changed')
        def emit(mode,field):save_map(out/'maps',path.stem,mode,field)
        report=analyzer.analyze(Image.open(path),phase(frame['name']),emit,events,frame['stop'])
        report.update(frame,block_count=len(report['blocks']))
        if doc['frames']:report['change']=compare(doc['frames'][-1],report)
        doc['frames'].append(report)
        row=report['rows']['全图']
        print(frame['name'],frame['strokes'],row['c1'],report['primary'],row.get(report['primary']),flush=True)
    write(out/'analysis.json',doc)
    if Path(__file__).with_suffix('.html').exists():build_page(out)
    return doc

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,default=OUT)
    p.add_argument('--version',default='R55')
    p.add_argument('--trial',help='Optional strict extension of the baseline, e.g. R56')
    p.add_argument('--reuse-frames',action='store_true')
    p.add_argument('--page-only',action='store_true')
    p.add_argument('--candidate',type=Path,help='Measure an aligned painting against an archived chapter')
    p.add_argument('--chapter',type=int)
    p.add_argument('--trace',nargs=2,type=int,metavar=('X','Y'))
    a=p.parse_args()
    if a.page_only:build_page(a.out)
    elif a.trace:
        data=json.loads((a.out/'analysis.json').read_text())
        x,y=a.trace
        if not (0<=x<data['size'][0] and 0<=y<data['size'][1]):p.error('Point outside canvas')
        _,events=load(data['trial'] or data['version'])
        changes=trace_pixel(events,data['frames'],a.out/'frames',x,y)
        write(a.out/f'trace-{x}-{y}.json',dict(point=[x,y],changes=changes,sources=[f['sha256'] for f in data['frames']]))
        build_page(a.out)
        for row in changes[-8:]:print(row['id'],row['stage'],row['intent'],row['rgb'])
    elif a.candidate:
        data=json.loads((a.out/'analysis.json').read_text())
        if not a.chapter or not 1<=a.chapter<=len(data['frames']):p.error('Select a recorded --chapter')
        prev=data['frames'][a.chapter-1]
        if prev['primary']=='guide':p.error('Sketch distances require stroke records. Use --version for sketch analysis.')
        analyzer=Analyzer(Image.open(a.out/'reference.jpg'),data['areas'])
        result=analyzer.analyze(Image.open(a.candidate),phase(prev['name']))
        change=compare(prev,result)
        write(a.out/'candidate.json',dict(candidate=str(a.candidate),chapter=a.chapter,analysis=result,change=change))
        print(change['primary'],change['delta'],change['regions']['全图'])
    else:build(a.out,a.version,a.trial,a.reuse_frames)
if __name__=='__main__':main()
