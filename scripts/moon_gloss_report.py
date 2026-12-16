from pathlib import Path
from PIL import Image,ImageFont,ImageDraw
base=Path(__file__).resolve().parents[1]
dest=base/'reports/moon_gloss'
dest.mkdir(exist_ok=True,parents=True)
boxes=dict(top=(1220,50,1720,500),low=(0,1920,490,2428),hair=(509,257,1009,627),gem=(571,873,931,1163),silver=(965,985,1245,1195),eye=(450,509,660,635),arm=(270,1570,550,2090),blue=(812,1110,1032,1360),clasp=(1220,1540,1510,1800),dress=(555,1365,1005,1750),rim=(1042,824,1222,974),water=(1110,1340,1270,1550))
def sheet(keys,name,last=None,z=1):
    pics=[Image.open(base/'reference/source.jpg'),Image.open(base/'runs/Moon_R55/final.png')]
    if last:pics.append(Image.open(last))
    w=max(boxes[k][2]-boxes[k][0] for k in keys)
    W=int(w*z)+10
    out=Image.new('RGB',(len(pics)*W+10,48+sum(int((boxes[k][3]-boxes[k][1])*z)+10 for k in keys)),'#131622')
    d=ImageDraw.Draw(out)
    for i,pic in enumerate(pics):
        y=48
        d.text((10+i*W,10),['原画','R55','R56'][i],font=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',20),fill='#edf0ff')
        for k in keys:
            a=pic.crop(boxes[k])
            a=a.resize((int(a.width*z),int(a.height*z)),Image.Resampling.LANCZOS)
            out.paste(a,(10+i*W+(W-10-a.width)//2,y))
            y+=a.height+10
    out.save(dest/(name+'.png'))
if __name__=='__main__':
    sheet(['top','low'],'before1')
    sheet(['hair','gem','silver'],'before2')
    sheet(['arm','clasp'],'before3',z=1.2)

def publish():
    from base64 import b64encode
    from hashlib import sha256
    import json
    template=(base/'scripts/moon_compare_full.html').read_text()
    def original(v):
        data=(base/f'runs/Moon_{v}/final.png').read_bytes()
        info=json.loads((base/f'reports/moon_brush/{v}/audit.json').read_text())
        assert info['byte_identical'] and info['output_sha256']==sha256(data).hexdigest()
        return b64encode(data).decode()
    last=base/'runs/Moon_R56/final.png'
    html=template.replace('R55','R56').replace('@ART@',original('R56'))
    (dest/'full.html').write_text(html.replace('@REF@',b64encode((base/'reference/source.jpg').read_bytes()).decode()))
    (dest/'change.html').write_text(html.replace('原画','R55').replace('image/jpeg','image/png').replace('@REF@',original('R55')))
    boxes.update(fringe=(738,290,950,428),jewel=(695,906,883,1065),armlet=(304,1571,545,1681),focus=(570,875,930,1155))
    sheet(['fringe','eye','armlet','jewel'],'detail',last,1.76)
    sheet(['hair','gem','silver'],'face',last)
    sheet(['arm','clasp'],'metal',last,1.25)
    sheet(['top','low'],'wings',last)
