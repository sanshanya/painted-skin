"""Read-only multiscale scan of locally consistent colour residuals."""
import base64,json
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/moon_gloss'
def spread(x):
    return x.max(axis=-1)-x.min(axis=-1)
def scan(d,n):
    m=cv.blur(d,(n,n))
    e=spread(m)
    r=e/np.maximum(.001,cv.blur(spread(d),(n,n)))
    mask=(e>18)&(r>.8)
    count,ids,stats,centers=cv.connectedComponentsWithStats(mask.astype('uint8'))
    order=sorted(range(1,count),key=lambda j:-stats[j,4])
    selected=[]
    for j in order:
        x,y,w,h,size=map(int,stats[j])
        if size<25:break
        inside=ids[y:y+h,x:x+w]==j
        yy,xx=np.where(inside)
        cx,cy=centers[j]
        k=((xx+x-cx)**2+(yy+y-cy)**2).argmin()
        selected.append([x+int(xx[k]),y+int(yy[k]),size,x,y,w,h])
    return selected
def main():
    files=[ROOT/'reference/source.jpg',ROOT/'runs/Moon_R56/final.png']
    a,b=[np.float32(Image.open(f).convert('RGB'))for f in files]
    rows=scan(a-b,9)
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/'blocks.json').write_text(json.dumps(rows))
    doc=dict(rows=rows,images=['data:image/'+kind+';base64,'+base64.b64encode(p.read_bytes()).decode() for kind,p in zip(['jpeg','png'],files)])
    page=Path(__file__).with_suffix('.html').read_text()
    (OUT/'blocks.html').write_text(page.replace('/*DATA*/',json.dumps(doc)))
    print(len(rows),rows[14])
if __name__=='__main__':main()
