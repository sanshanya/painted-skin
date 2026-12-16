"""Paired brush trials for armlet and butterfly. No image data is emitted to the score."""
import json
from copy import deepcopy
import cv2 as cv
from PIL import Image
import numpy as np
from moon_patch_review import ROOT,load,replay,compare_sheet,compile_plan
from moon_silver_fit import mask,fit
from moon_glaze import rgb_solution
from src.brush_limits import audit,rebuild

OUT=ROOT/'reports/moon_optics'
OUT.mkdir(exist_ok=True)
REGIONS={'arm':(320,1696,474,1916),'wing':(1100,1730,1390,1980)}
START={'arm':'layer_stream_body','wing':'create_hand_shadow'}
AREAS={'银饰':(345,1760,467,1880),'上交点':(353,1760,380,1788),'下交点':(348,1801,377,1835),
       '水膜暗面':(356,1777,376,1805),'水流全段':(330,1700,402,1908),'水尾':(341,1823,385,1894),
       '白蝶':(1121,1759,1374,1968),'左前翅':(1153,1771,1229,1853),'右前翅':(1229,1781,1366,1857),
       '左后翅':(1129,1853,1220,1903),'右后翅':(1220,1857,1312,1960),'翅根':(1206,1832,1248,1881)}
def cut(box,region):
    return tuple(int(v-region[i%2]) for i,v in enumerate(box))
def cache():
    meta,events=load('R64')
    for key,region in REGIONS.items():
        end=next(i for i,e in enumerate(events) if e['id']==START[key])
        dry,art=replay(events,region,[end,len(events)],absolute=True)
        saved=Image.open(ROOT/'runs/Moon_R64/final.png').convert('RGB').crop(region)
        if not np.array_equal(art,saved):raise ValueError('Replay drift')
        dry.save(OUT/(key+'_dry.png'))
        if key=='wing':
            c=next(i for i,e in enumerate(events) if e['id']=='create_hand_wings')
            replay(events,region,[c],absolute=True)[0].save(OUT/'wing_shadow.png')
        print(key,flush=True)

class Study:
    def __init__(self,key,notes):
        self.key=key
        self.notes=notes
        self.ops=[]
        self.bounds={}
    def start(self,after,layer):
        self.after,self.layer=after,layer
    def stroke(self,uid,title,color,d,opacity,*pts,move=1.25):
        wing=self.key=='wing'
        event=dict(op='stroke',id=uid,layer=self.layer,group='蝶翅与投影' if wing else '水流穿过银饰',
                   intent=title,tags=['白蝶' if wing else '水痕'],preset='taper',flow=1.,sample_step_px=.75,
                   opacity=opacity,color='#'+color,diameter_px=d,control_points=[list(p) for p in pts])
        self.ops.append(dict(op='insert',after=self.after,event=event,gap_ms=420))
        self.after=uid
        self.bounds[uid]=(max(.12,opacity-.21),min(1.,opacity+.2),27,move)
    def run(self,name):
        meta,events=load('R64')
        rect=REGIONS[self.key]
        ref=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(rect)
        base=Image.open(OUT/(self.key+'_dry.png')).convert('RGB')
        doc=dict(base=meta['version'],operations=self.ops,notes=self.notes)
        trial,_=compile_plan(events,meta,doc,'preview')
        start=next(i for i,e in enumerate(trial) if e['id']==START[self.key])
        strokes=[s for s in trial[start:] if s['op']=='stroke' and
                 (s['layer'].startswith('stream_') if self.key=='arm' else s['layer'] in ('hand_shadow','hand_wings'))]
        old={e['id']:e for e in events}
        for s in strokes:
            if s['id'] not in self.bounds:
                if self.key=='wing' and name!='finished':
                    self.bounds[s['id']]=(max(.24,s['opacity']-.16),min(1.,s['opacity']+.15),18,2.5 if s['diameter_px']>4 else 1.55)
                elif s['id'] in ('stream_cross','stream_upper','stream_cool','stream_lip','stream_green','stream_violet',
                                 'stream_dark','stream_soften','stream_trail','stream_fan','stream_strand','stream_spray',
                                 'stream_rim','stream_fade','stream_soft_edge','stream_start','stream_pool','stream_bloom'):
                    self.bounds[s['id']]=(max(.25,s['opacity']-.18),min(1.,s['opacity']+.17),21,1.5)
        est=tune(strokes,self.bounds,rect,np.float32(base),np.float32(ref))
        inserts={o['event']['id']:o['event'] for o in self.ops if o['op']=='insert'}
        patches={o['id']:o['values'] for o in self.ops if o['op']=='patch'}
        for s in strokes:
            k=s['id']
            if k not in self.bounds:continue
            fields=('color','opacity','control_points','diameter_px')
            if k in inserts:inserts[k].update({p:s[p] for p in fields})
            else:
                delta={p:s[p] for p in fields if s[p]!=old[k][p]}
                if k in patches:patches[k].update(delta)
                elif delta:self.ops.append(dict(op='patch',id=k,values=delta))
        final,_=compile_plan(events,meta,doc,'preview')
        audit(final)
        folder=OUT/name
        folder.mkdir(exist_ok=True)
        (folder/'plan.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1))
        im=replay(final,rect,[len(final)],absolute=True)[0]
        im.save(folder/'preview.png')
        before=Image.open(ROOT/'runs/Moon_R64/final.png').convert('RGB').crop(rect)
        print('preview drift',np.abs(np.float32(im)-est).mean(),flush=True)
        for label,box in AREAS.items():
            if box[0]<rect[0] or box[2]>rect[2]:continue
            s=cut(box,rect)
            print(label,*[round(float(np.abs(np.float32(a.crop(s))-np.float32(ref.crop(s))).mean()),3) for a in (before,im)],flush=True)
        compare_sheet([('原画',ref),('R64',before),('试画',im)],3 if self.key=='arm' else 2,folder/'study.png')

def tune(strokes,bounds,rect,base,target,*,mask=mask,steps=(0,1.3,.8,.45,.25,0,.18,0)):
    # Keep the lower composite and transmission of all later marks fixed during each brush trial.
    cv.setNumThreads(1)
    original=deepcopy(strokes)
    masks=[mask(s,rect) for s in strokes]
    def band(z):
        g=cv.cvtColor(z,cv.COLOR_RGB2GRAY)
        return g-cv.GaussianBlur(g,(11,11),1.65)
    for step in steps:
        z=base
        below=[]
        for s,a in zip(strokes,masks):
            below.append(z)
            z=z+(fit.rgb(s['color'])-z)*a[...,None]
        through=np.ones(base.shape[:2],np.float32)
        over=np.zeros_like(base)
        for i in reversed(range(len(strokes))):
            s=strokes[i]
            uid=s['id']
            if uid in bounds:
                low,high,limit,move=bounds[uid]
                initial=original[i]
                prior=fit.rgb(initial['color'])
                x,y,w,h=cv.boundingRect(np.uint8(masks[i]>0))
                pad=8+int(initial['diameter_px']*.6)
                l,b=max(0,x-pad),max(0,y-pad)
                r,d=min(base.shape[1],x+w+pad),min(base.shape[0],y+h+pad)
                area=(rect[0]+l,rect[1]+b,rect[0]+r,rect[1]+d)
                sl=np.s_[b:d,l:r]
                bg,t,o,goal=below[i][sl],through[sl],over[sl],target[sl]
                edge=band(goal)
                weight=np.ones_like(t)
                def cost(a,c):
                    z=o+t[...,None]*(bg+(c-bg)*a[...,None])
                    diff=z-goal
                    return cv.norm(diff,cv.NORM_L1)/3+cv.norm(band(z)-edge,cv.NORM_L1)*.88+cv.norm(diff,cv.NORM_L2SQR)*.0014
                best=cost(masks[i][sl],fit.rgb(s['color']))
                def consider(q,solve=False):
                    nonlocal best
                    a=mask(q,area)
                    c=rgb_solution(bg,t,o,a,goal,weight,prior,limit) if solve else fit.rgb(q['color'])
                    value=cost(a,c)
                    if value<best-.08:
                        best=value
                        s.update(q,color=fit.color(c))
                        masks[i][sl]=a
                if not step:
                    for opacity in sorted(set([s['opacity'],*np.linspace(low,high,8).round(3).tolist()])):
                        consider(dict(s,opacity=opacity),True)
                elif move:
                    for j,p in enumerate(initial['control_points']):
                        for dim in range(3):
                            for sign in (-1,1):
                                pts=deepcopy(s['control_points'])
                                v=round(pts[j][dim]+sign*step*(.12 if dim==2 else 1),3)
                                if abs(v-p[dim])>(.23 if dim==2 else move) or dim==2 and not .04<=v<=1:continue
                                pts[j][dim]=v
                                q=dict(s,control_points=pts)
                                try:q['samples']=rebuild(q)
                                except ValueError:continue
                                consider(q)
                    for mult in (.9,1.1):
                        new=round(s['diameter_px']*mult,3)
                        if max(1,.74*initial['diameter_px'])<=new<=1.28*initial['diameter_px']:
                            consider(dict(s,diameter_px=new))
            over+=(through*masks[i])[...,None]*fit.rgb(s['color'])
            through*=1-masks[i]
    return over+through[...,None]*base

def silver():
    a=Study('arm','保留上沿的连续暗线，下沿在白光两侧错开收笔。分开控制青绿、紫红反光与白芯宽度。')
    line=a.stroke
    a.start('glaze_rim','stream_body')
    line('wet_ridge','上沿背光处的细暗边','100f21',1.85,.77,(350,1762,.08),(361,1773.5,.66),(368,1780.6,.76),(382,1793,.06))
    line('wet_top','上沿露出水膜的金属外缘','292238',1.7,.76,(348,1749,.12),(359,1762,.62),(367,1770,.71),(378,1780,.12))
    line('wet_before','入水前下沿的暗线','0e0b22',2.3,.88,(349,1797,.08),(356,1807,.84),(360.5,1811.5,.52),move=.45)
    line('wet_after','白芯背后重新显出的暗线','171526',2.05,.9,(363,1816.2,.4),(369,1822.2,.91),(378,1830.6,.62),(393,1842,.09),move=.5)
    line('wet_flash','窄银边从暗线下方透出','b5b2ba',1.85,.73,(363,1818,.1),(368,1823.5,.76),(374,1829,.59),(386,1839,.12))
    line('wet_foot','下缘背光压暗投影','261532',1.9,.69,(354,1812,.09),(362,1823,.76),(374,1834,.65),(390,1847,.08))
    a.start('glaze_ink','stream_edge')
    line('wet_mint','上方水珠左侧冷绿折光','21ed61',2.7,.8,(364.8,1763,.06),(364.5,1769,.81),(364,1774,.86),(364,1779,.09))
    line('wet_iris','白芯另一侧的紫红窄边','e65efe',1.95,.65,(369,1765,.06),(368,1772,.85),(367,1777,.1))
    line('wet_cyan','暗银前收窄的绿边','26ef66',2.1,.67,(362,1804,.06),(361,1812,.81),(359,1820,.78),(358,1825,.05))
    line('wet_orchid','下沿转弯的紫红反光','d44de9',2.2,.66,(366,1805,.08),(365,1812,.88),(362.5,1821,.75),(362,1826,.06))
    line('wet_tail','水尾折回的灰青暗面','7d8a99',3.4,.58,(362,1848,.08),(363,1857,.73),(368,1870,.76),(374,1881,.12))
    return a


def butterfly():
    a=Study('wing','先修手背遮光与指缝，再提翅面的反光和折面。沿受光方向交替用青绿和紫红收边，翅根留软。')
    line=a.stroke
    a.start('hand_reflection','hand_shadow')
    line('butter_inner','压住右前翅下面的深灰投影','524664',6.6,.86,(1231,1856,.09),(1254,1860,.81),(1287,1855,.77),(1325,1838,.08),move=2)
    line('butter_finger','右前翅下透出的指背亮面','fff6f0',8.3,.95,(1268,1867,.06),(1299,1857,.86),(1320,1855,.91),(1345,1859,.11),move=2)
    line('butter_crease','指缝从翅下重新出现','352f45',1.75,.94,(1254,1865,.15),(1296,1856,.86),(1327,1857,.91),(1350,1864,.08))
    line('butter_cast','左后翅紧贴手背的遮光','958596',7.9,.84,(1137,1901,.07),(1166,1896,.77),(1194,1896,.89),(1214,1880,.1))
    line('butter_end','右后翅底部影子的方折','a98192',10,.87,(1270,1948,.12),(1287,1953,.75),(1297,1958,.84),(1300,1967,.16))
    a.start('hand_wings_17','hand_wings')
    line('butter_silk','左前翅向根部渐暗的折面','e6e3ea',11,.63,(1161,1775,.15),(1180,1788,.78),(1205,1797,.89),(1224,1822,.06),move=2)
    line('butter_fold','右前翅浅面转折','dfdce9',8.6,.78,(1225,1843,.09),(1249,1818,.74),(1276,1795,.87),(1306,1789,.06),move=2)
    line('butter_high','前翅亮边收窄到翅尖','f8f6ed',3.8,.86,(1236,1824,.09),(1268,1795,.85),(1301,1789,.72),(1359,1799,.08))
    line('butter_lilac','右前翅下方薄紫折面','c7c6d9',8,.86,(1232,1851,.09),(1254,1840,.71),(1280,1840,.85),(1316,1835,.07),move=2)
    line('butter_valley','左后翅根部的浅灰折面','d8d7df',6.8,.78,(1155,1874,.09),(1179,1862,.72),(1206,1860,.81),(1225,1854,.08))
    a.start('join_10','hand_wings')
    line('butter_joint','翅根上方的浅色绒面','e5e7e5',6.1,.81,(1221,1840,.15),(1224,1851,.86),(1227,1860,.73),(1224,1874,.09))
    line('butter_root','根部右侧的微暗褶皱','9391af',3.6,.5,(1228,1855,.11),(1232,1863,.76),(1234,1875,.06))
    line('butter_tip','左翅尖接起上下轮廓','513a53',1.4,.92,(1158,1779,.4),(1159,1775,.81),(1166,1776,.87),(1180,1782,.09))
    line('butter_line','右前翅投影上方的硬边','241833',1.6,.92,(1229,1855,.17),(1258,1855,.8),(1291,1849,.83),(1317,1839,.65),(1340,1821,.06))
    line('butter_point','右后翅尖的收笔','352537',1.55,.9,(1278,1950,.1),(1298,1955,.82),(1307,1957,.77),(1306,1948,.12))
    line('butter_link','前翅交界处小转折','513447',1.45,.92,(1226,1835,.16),(1234,1817,.83),(1244,1811,.79),(1269,1794,.07))
    line('edge_left','左前翅外沿的紫色细边','9e429e',1.65,.65,(1158,1775,.18),(1164,1799,.72),(1177,1824,.81),(1199,1846,.1))
    line('edge_left_in','左前翅里侧的淡绿光','80e9a2',1.8,.62,(1160,1777,.14),(1168,1801,.78),(1182,1827,.81),(1209,1849,.09))
    line('edge_fold','前翅折口的绿色反光','6cdd81',1.7,.69,(1217,1794,.09),(1224,1807,.84),(1228,1832,.78),(1235,1819,.08))
    line('edge_tip','前翅顶缘细紫色','b94cac',1.5,.63,(1226,1834,.08),(1235,1815,.71),(1245,1810,.82),(1269,1792,.13))
    line('edge_tip_in','前翅顶缘薄绿反光','87da98',1.85,.66,(1228,1837,.07),(1238,1818,.79),(1246,1813,.71),(1270,1794,.69),(1293,1788,.1))
    line('edge_sweep','右翅下缘由紫入灰','d564c6',1.75,.73,(1239,1855,.09),(1284,1849,.78),(1318,1836,.82),(1346,1813,.68),(1360,1799,.12))
    line('edge_sweep_out','右翅投影的青色反光','74c687',2,.56,(1266,1857,.09),(1303,1847,.79),(1337,1826,.76),(1361,1801,.11))
    line('edge_west','左后翅向阳的紫色外缘','c946bd',1.6,.69,(1131,1890,.14),(1156,1866,.72),(1181,1854,.86),(1216,1851,.08))
    line('edge_west_in','左后翅淡绿色内缘','7ceb9c',1.8,.68,(1134,1892,.12),(1159,1869,.78),(1182,1856,.77),(1207,1854,.1))
    line('edge_west_low','左后翅下的紫边','b450b0',1.85,.54,(1134,1893,.14),(1168,1896,.74),(1197,1896,.73),(1215,1873,.09))
    line('edge_east','右后翅背面隐约的紫边','c749c5',1.75,.63,(1248,1861,.08),(1276,1879,.73),(1297,1911,.83),(1306,1956,.12))
    line('edge_east_out','右后翅外侧变亮的绿边','6bdc7f',2.15,.77,(1252,1860,.14),(1281,1880,.72),(1300,1912,.84),(1309,1958,.26))
    line('edge_south','右后翅内缘从翅根淡出','7bcc93',2,.67,(1217,1872,.11),(1217,1897,.77),(1237,1928,.72),(1264,1945,.09))
    return a

def finish_wing():
    doc=json.loads((OUT/'butterfly/plan.json').read_text())
    a=Study('wing',doc['notes'])
    a.ops=doc['operations']
    for op in a.ops:
        if op.get('id')=='hand_wings_20':op['values']['control_points'][-1][:3]=[1226,1835.6,.65]
        if op.get('id')=='hand_wings_21':op['values']['control_points'][0][:3]=[1226,1835.6,.73]
    a.start('edge_south','hand_wings')
    line=a.stroke
    line('butter_seam','接起两侧翅根之间的细暗线','30192c',1.55,.86,(1201,1852,.12),(1217,1853,.7),(1227,1854,.47),(1238,1855.5,.73),(1259,1855,.16))
    line('butter_white','前翅折面转角淡入亮光','fff9ed',4.5,.74,(1220,1851,.08),(1228,1836,.73),(1235,1822,.79),(1240,1815,.09))
    line('butter_shade','从翅根向外褪色的浅灰紫','9a97ba',4.2,.52,(1230,1852,.12),(1243,1847,.77),(1259,1842,.8),(1278,1842,.09))
    line('butter_light','右后翅的细亮面','fffdf4',3.2,.85,(1233,1858,.08),(1254,1865,.77),(1270,1876,.82),(1284,1892,.11))
    line('butter_pale','左后翅浅色折角','faf2ed',3.3,.77,(1188,1855,.12),(1209,1853.5,.81),(1222,1856,.68),(1225,1865,.05))
    line('butter_vein','夹在两层投影间的银灰','a090a0',2.8,.64,(1252,1859,.1),(1273,1859,.87),(1294,1854,.73),(1318,1845,.1))
    line('butter_mauve','指缝在后翅投影下露出的一小段','584356',1.65,.84,(1248,1866,.12),(1270,1860,.91),(1298,1855,.7),(1322,1856,.08))
    line('edge_pinch','前翅合拢处的深绿色','42784f',1.7,.79,(1225,1838,.09),(1228,1830,.86),(1234,1820,.73),(1240,1815,.11))
    line('edge_turn','左后翅转角的紫红','ad3893',1.75,.72,(1191,1897,.12),(1207,1887,.83),(1216,1873,.76),(1219,1864,.11))
    line('edge_cast','右后翅影子的透光边','98bb97',2.6,.55,(1301,1954,.08),(1301,1960,.87),(1301,1969,.3))
    line('edge_glint','右后翅尖上的白光','fffdfa',2.4,.84,(1278,1949,.09),(1296,1953,.73),(1306,1956,.71),(1306,1950,.08))
    return a

if __name__=='__main__':
    import sys
    if 'cache' in sys.argv:cache()
    if 'silver' in sys.argv:silver().run('silver')
    if 'butterfly' in sys.argv:butterfly().run('butterfly')
    if 'finished' in sys.argv:finish_wing().run('finished')
