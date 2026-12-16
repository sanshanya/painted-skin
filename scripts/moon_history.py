"""Local, append-only history of painting goals, independent of repository Git.
Each branch is a digest of its parent, the target, and a compact edit list.
A complete base is stored once. Checkpoints reference prefixes rather than PNGs.
"""
import argparse,hashlib,json,gzip,re
from pathlib import Path
from PIL import Image
from moon_timeline import BASE,OUT,compile_plan,Canvas
from src.engine import write_events_jsonl
from src.brush_limits import audit

def encoded(data):
    return json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()

def digest(data):
    return hashlib.sha256(encoded(data)).hexdigest()

def targets(events):
    """Index runs with a shared intent. Each endpoint is a stable bookmark."""
    sha=hashlib.sha256()
    result=[]
    def key(e):return e.get('stage'),e.get('layer'),e.get('intent')
    for i,e in enumerate(events):
        sha.update(encoded(e)+b'\n')
        if e['op']!='stroke':continue
        if i+1==len(events) or key(e)!=key(events[i+1]):
            result.append(dict(id=e['id'],stage=e['stage'],layer=e['layer'],goal=e.get('intent',''),
                               end=i+1,prefix=sha.hexdigest()))
    return result

class History:
    def __init__(self,folder):
        self.path=Path(folder)
        self.path.mkdir(parents=True,exist_ok=True)
        for sub in ('objects','refs','goals'):(self.path/sub).mkdir(exist_ok=True)

    def ref(self,name):
        if not re.fullmatch(r'[a-zA-Z0-9_-]+',name):raise ValueError('invalid name')
        return self.path/'refs'/name

    def resolve(self,name):
        if name=='HEAD':name=(self.path/'HEAD').read_text().strip()
        return self.ref(name).read_text().strip()

    def switch(self,name):
        if name=='HEAD':raise ValueError('use a named revision')
        self.snapshot(name)
        temp=self.path/'HEAD.tmp'
        temp.write_text(name+'\n')
        temp.replace(self.path/'HEAD')

    def obj(self,h):
        if not re.fullmatch('[0-9a-f]{64}',h):raise ValueError('bad digest')
        data=json.loads(gzip.decompress((self.path/'objects'/(h+'.json.gz')).read_bytes()))
        if digest(data)!=h:raise ValueError('history digest mismatch')
        return data

    def store(self,name,obj,events):
        if name=='HEAD':raise ValueError('reserved name')
        h=digest(obj)
        ref=self.ref(name)
        if ref.exists() and self.resolve(name)!=h:raise ValueError('revision exists, use a new name')
        dest=self.path/'objects'/(h+'.json.gz')
        if not dest.exists():dest.write_bytes(gzip.compress(encoded(obj),compresslevel=4,mtime=0))
        self.obj(h)
        index=self.path/'goals'/(h+'.json')
        if not index.exists():index.write_bytes(encoded(targets(events))+b'\n')
        if not ref.exists():
            with ref.open('x') as f:f.write(h+'\n')
        return h

    def init(self,path=BASE,name='R21'):
        events=[json.loads(l) for l in (path/'events.jsonl').read_text().splitlines()]
        meta=json.loads((path/'run.json').read_text())
        h=self.store(name,dict(parent=None,events=events,meta=meta),events)
        if not (self.path/'HEAD').exists():self.switch(name)
        return h

    def unpack(self,h):
        obj=self.obj(h)
        if not obj['parent']:return obj['events'],obj['meta']
        es,m=self.unpack(obj['parent'])
        if obj.get('at') and not any(e['id']==obj['at'] for e in es):raise ValueError('missing checkpoint')
        return compile_plan(es,m,obj['plan'],obj['version'])

    def snapshot(self,name='HEAD'):
        return self.unpack(self.resolve(name))

    def commit(self,name,parent,at,plan,message='',version=None):
        # Restrict explicit edits to the selected segment. Later strokes bound
        # to a changed guide inherit its geometry when the plan is compiled.
        h=self.resolve(parent)
        events,meta=self.unpack(h)
        if at:
            end=next((i for i,e in enumerate(events) if e['id']==at),None)
            if end is None or events[end]['op']!='stroke':raise ValueError('unknown target')
            begin=end
            while begin and all(events[begin-1].get(k)==events[end].get(k)
                                for k in ('layer','stage','intent')):begin-=1
            allowed={e['id'] for e in events[begin:end+1]}
            for op in plan['operations']:
                used=set(op.get('ids',[]))
                used.update(op[k] for k in ('id','after') if k in op)
                if op.get('guide'):used.add(op['guide'])
                if not used<=allowed:raise ValueError('edit outside selected goal')
                if op['op']=='insert':allowed.add(op['event']['id'])
        version=version or name
        updated,_=compile_plan(events,meta,plan,version)
        # Enforce the Moon contract on whole drawings before creating a ref.
        # Historical snapshots and other canvases retain their prior semantics.
        if meta.get('canvas') == {'width': 1727, 'height': 2428}:
            audit(updated)
        obj=dict(parent=h,at=at,version=version,plan=plan,message=message)
        return self.store(name,obj,updated)

    def render(self,name='HEAD',at=None):
        events,meta=self.snapshot(name)
        h=self.resolve(name)
        if at:
            idx=next(i for i,e in enumerate(events) if e['id']==at)
            events=events[:idx+1]
        folder=self.path/'renders'/h[:16]
        folder.mkdir(exist_ok=True,parents=True)
        if not at:
            write_events_jsonl(folder/'events.jsonl',events)
            (folder/'run.json').write_bytes(encoded(meta)+b'\n')
        width,height=(meta['canvas'][k] for k in ('width','height'))
        with Canvas(width,height,meta['viewport_xywh'][:2]) as c:
            c.apply_events(events)
            file=folder/(f"at_{len(events)}.png" if at else 'final.png')
            Image.fromarray(c.composite()).save(file)
        return file

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('action',choices=['init','goals','commit','switch','render','log'])
    ap.add_argument('revision',nargs='?',default='HEAD')
    ap.add_argument('--from',dest='parent',default='HEAD')
    ap.add_argument('--at')
    ap.add_argument('--plan',type=Path)
    ap.add_argument('--match',default='')
    ap.add_argument('--message',default='')
    a=ap.parse_args()
    repo=History(OUT/'history')
    if a.action=='init':print(repo.init())
    if a.action=='goals':
        for t in targets(repo.snapshot(a.revision)[0]):
            line='  '.join(t[k] for k in ('id','stage','layer','goal'))
            if a.match in line:print(line)
    if a.action=='switch':repo.switch(a.revision)
    if a.action=='commit':
        if not a.plan or a.revision=='HEAD':ap.error('provide a new name and --plan')
        print(repo.commit(a.revision,a.parent,a.at,json.loads(a.plan.read_text()),a.message))
    if a.action=='render':print(repo.render(a.revision,a.at))
    if a.action=='log':
        for f in sorted((repo.path/'refs').iterdir()):
            h=repo.resolve(f.name)
            obj=repo.obj(h)
            print('*' if h==repo.resolve('HEAD') else ' ',f.name,h[:12],(obj['parent'] or 'root')[:12],obj.get('at') or '',obj.get('message',''))
if __name__=='__main__':main()
