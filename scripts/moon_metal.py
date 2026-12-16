"""Hand-authored branch studies. Produces previews only unless explicitly archived."""
import argparse, json
from moon_patch_review import ROOT,load,compile_plan,replay,compare_sheet,Image
from moon_silver_fit import nudge
from src.brush_limits import audit

OUT=ROOT/'reports/moon_metal'
ARM=(345,1760,467,1880)
RING=(1534,551,1634,651)

def patch(key,c,d,pts,opacity=1.,guide=False):
    vals=dict(color='#'+c,diameter_px=d,opacity=opacity)
    if not guide:vals['control_points']=pts
    result=[dict(op='patch',id=key,values=vals)]
    if guide:result.append(dict(op='patch',id='guide_'+key,values=dict(control_points=pts)))
    return result

def add(uid,anchor,layer,title,c,d,pts,opacity=1.):
    ev=dict(id=uid,op='stroke',layer=layer,intent=title,group='金属反光',tags=['银饰'],
            color='#'+c,preset='taper',sample_step_px=.75,flow=1.,diameter_px=d,opacity=opacity,
            control_points=pts)
    return dict(op='insert',after=anchor,event=ev,gap_ms=420)

def structure():
    # Keep one continuous inner arc, two guide-bound strokes define the bent metal rim.
    ops=[dict(op='delete',ids=['s2388','s0912'])]
    ops+=patch('s0256','706d79',5.1,[[349,1757,.12],[364,1775,.65],[393,1794,.58],[413,1802,.66],[430,1805,.78],
        [426,1816,.85],[416,1822,.84],[430,1837,.81],[442,1858,.73],[435,1865,.67],
        [418,1863,.64],[395,1852,.63],[372,1831,.56],[359,1812,.16]],guide=True)
    ops+=patch('R34_0085','272332',1.85,[[345,1740,.26],[367,1772,.62],[391,1790,.65],[410,1798,.72],[431,1801,.72],
        [431,1810,.54],[421,1823,.71],[436,1840,.67],[444,1859,.68],[436,1869,.72],
        [411,1863,.69],[382,1843,.61],[358,1818,.61],[332,1779,.31]],.96,True)
    ops+=patch('s1121','171725',1.95,[[320,1744,.17],[355,1806,.8],[371,1824,.79],[392,1844,.63],[419,1859,.67],
        [435.5,1859.5,.68],[434,1849,.77],[420,1831,.73],[408,1819,.7],[416,1816,.61],[422,1807,.65],
        [403,1802,.67],[382,1791,.72],[365,1778,.72],[349,1760,.76],[332,1731,.36]],.97)
    ops+=patch('R30_0616','55535c',3.1,[[360,1763,.12],[372,1778,.64],[390,1791,.62],[406,1798,.67],[423,1801,.51],[432,1803,.12]],.84)
    ops+=patch('R30_0462','484954',3.15,[[355,1815,.13],[379,1840,.62],[405,1859,.65],[424,1867,.67],[438,1868,.68],[445,1863,.68],[457,1876,.12]],.83)
    ops+=patch('s2578','555460',4.3,[[431,1860,.26],[412,1842,.64],[394,1823,.7],[379,1806,.67],[370,1791,.15]])
    return ops,dict(s0256=2.,R34_0085=1.8,s1121=1.55,R30_0616=1.8,R30_0462=2.25,s2578=1.9)

def highlights():
    # Establish the inside of the return before ink. The reflection follows the metal around the bend.
    ops=patch('silver_ridge','e4ebfa',6.4,[[390,1800,.12],[407,1806,.61],[419,1810,.91],[414,1816,.93],[408,1820,.83],[424,1839,.45],[435,1857,.16]])
    ops+=patch('silver_tip','e7edf7',11.2,[[380,1794,.26],[397,1811,.86],[408,1824,.94],[424,1843,.79],[434,1858,.27]])
    ops+=patch('s1974','e7f4f3',4.5,[[425,1810,.09],[423,1816,.83],[416,1820,.95],[420,1823,.39],[431,1837,.22],[438,1848,.08]])
    ops+=patch('s2534','f6fffe',3.55,[[371,1782,.08],[385,1790,.64],[399,1798,.81],[414,1803,.47],[425,1804,.18],[431,1805,.07]])
    ops+=patch('s2506','e4e8f3',1.65,[[365,1818,.12],[373,1829,.43],[394,1847,.63],[417,1860,.76],[434,1863,.75],[438,1859,.84],[436,1847,.17]])
    # Slanted vertical glints are in front of the metal; preserve the gaps above the crossing.
    ops+=patch('s1515','f6fcff',7.9,[[352,1824,.1],[353,1837,.48],[356,1847,.82],[357,1856,.57],[361,1874,.06]],.92)
    ops+=patch('s1900','fcffff',3.65,[[364,1799,.07],[363,1811,.48],[360,1823,.75],[360,1837,.14]])
    ops+=patch('s2865','fffffe',4.1,[[374,1884,.06],[366,1864,.48],[361,1844,.84],[359,1831,.65],[360,1820,.14]])
    anchor='R34_0085'
    limits=dict(silver_tip=1.6,silver_ridge=2.,s1974=1.65,s2534=1.15,s2506=1.15,s1515=2.,s1900=1.2,s2865=1.5)
    def accent(uid,title,c,d,pts,opacity=1.):
        nonlocal anchor
        ops.append(add(uid,anchor,'detail21',title,c,d,pts,opacity))
        anchor=uid
        limits[uid]=1.3
    accent('rim_turn','弯折面冷白反光','d5ebee',3.15,[[432,1838,.08],[438,1848,.35],[441,1857,.81],[439,1864,.81],[432,1867,.09]])
    accent('rim_inside','凹口内缘向下折返','4c435b',1.55,[[423,1806,.12],[420,1813,.61],[409,1819,.83],[419,1829,.53],[428,1840,.12]],.88)
    accent('rim_cool','外弧冷色边线','70b991',1.45,[[429,1800,.09],[433,1805,.66],[429,1814,.56],[422,1823,.56],[436,1841,.75],[445,1857,.64],[442,1866,.15]],.79)
    accent('rim_mauve','凹口内弧紫色反光','b373c5',1.65,[[427,1811,.07],[425,1817,.7],[419,1822,.59],[428,1832,.12]],.74)
    accent('seam_glint','上沿断续反光','f8ffff',3.8,[[364,1737,.09],[366,1748,.52],[367,1756,.72],[366,1762,.08]])
    accent('seam_cross','跨过银边的短反光','fcffff',3.3,[[367,1766,.08],[366,1771,.71],[366,1776,.31]])
    accent('seam_dark','反光右侧窄暗面','805d8b',3.2,[[366,1803,.12],[365,1815,.76],[362,1827,.85],[364,1845,.65],[370,1862,.07]],.79)
    accent('seam_cool','反光左侧冷色','88cdb0',1.7,[[362,1806,.1],[360,1816,.73],[357,1827,.76],[357,1837,.12]],.74)
    accent('seam_white','断光衔接的白色细芯','fcffff',1.95,[[363,1809,.08],[362,1815,.58],[359,1825,.82],[358,1836,.11]],.97)
    accent('rim_return','外轮廓在折角收尖','34263e',1.55,[[428,1799,.13],[432,1803,.71],[429,1813,.64],[421,1823,.75],[431,1834,.57],[442,1850,.67],[444,1861,.73],[437,1868,.69],[426,1868,.09]],.87)
    accent('rim_bottom','下方银线在转角变细','eddafa',1.45,[[441,1854,.11],[441,1862,.8],[436,1866,.75],[430,1866,.12]],.9)
    accent('rim_tie','接入下方的细银带','63566a',1.65,[[437,1840,.08],[443,1851,.77],[454,1862,.57],[468,1876,.57],[476,1886,.06]],.9)
    return ops,limits

def ring():
    # Keep the shadow mass in chapter six. Reuse the two fine late contours for the paired band.
    ops=patch('s0471','b9bacc',5.8,[[1577,580,.11],[1576,592,.61],[1569,605,.8],[1560,615,.63],[1555,617,.12]])
    ops+=patch('s0473','bab6c3',5.9,[[1553,619,.24],[1566,619,.82],[1583,619,.75],[1602,625,.7],[1617,636,.11]])
    ops+=patch('s1049','dfece6',4.6,[[1576,580,.21],[1577,590,.74],[1572,601,.81],[1560,615,.16]],.76)
    ops+=patch('R49_0024','ac7993',2.1,[[1572,576,.11],[1573,587,.65],[1568,599,.87],[1559,612,.54],[1554,616,.29]],.6)
    ops+=patch('R49_0025','8c7f94',1.75,[[1552,615,.27],[1568,615,.62],[1585,616,.61],[1602,622,.59],[1614,632,.21]],.75)
    ops+=patch('s2669','685464',1.9,[[1618,638,.17],[1605,630,.54],[1588,624,.72],[1570,622,.57],[1555,620,.71],[1552,618,.16]],.69)
    limits=dict(s0471=.85,s0473=1.2,s1049=1.5,R49_0024=1.5,R49_0025=1.5,s2669=1.55)
    ops.append(add('loop_cast','s0464','arms','银环贴指一侧的暖灰投影','c391a8',6.5,
        [[1571,580,.05],[1570,591,.52],[1563,602,.87],[1556,611,.95],[1548,614,.09]],.57))
    limits['loop_cast']=1.6
    anchor='R49_0025'
    def band(uid,title,c,d,pts,opacity):
        nonlocal anchor
        ops.append(add(uid,anchor,'detail21',title,c,d,pts,opacity))
        anchor=uid
        limits[uid]=1.7
    band('loop_light','银环上半段反射','e8ecea',3.6,[[1576,581,.09],[1576,590,.84],[1570,602,.81],[1563,611,.13]],.88)
    band('loop_inner','上环冷色内边','99b9af',1.55,[[1574,577,.08],[1575,587,.71],[1571,598,.52],[1564,608,.41],[1556,616,.09]],.73)
    band('loop_outer','上环转入指根','a2a7ad',1.55,[[1581,580,.12],[1579,593,.56],[1573,605,.53],[1561,616,.68]],.62)
    band('loop_joint','两道环带在指缝相交的暗角','603852',3.5,[[1543,610,.15],[1551,616,.48],[1555,624,.81],[1550,626,.14]],.88)
    band('loop_shadow','下环背光面','b0b0c9',4.8,[[1555,618,.18],[1564,618,.87],[1574,619,.76],[1585,620,.08]],.87)
    band('loop_shine','下环朝光面','f0edee',4.3,[[1573,619,.12],[1584,619,.83],[1595,622,.84],[1607,628,.33],[1614,634,.09]],.96)
    band('loop_under','指根暖色遮挡','926d7e',3.6,[[1547,626,.13],[1557,627,.8],[1571,627,.56],[1585,626,.13]],.78)
    band('loop_rim','下环背光段的细边','655265',1.4,[[1552,620,.13],[1565,621,.67],[1580,623,.54],[1590,625,.13]],.78)
    return ops,limits

def preview(base,name,ops,limits,box,notes):
    folder=OUT/name
    folder.mkdir(exist_ok=True,parents=True)
    meta,events=load(base)
    doc=dict(base=meta['version'],operations=ops,notes=notes)
    rect=(310,1712,480,1900) if box==ARM else (1510,540,1650,670)
    nudge(meta,events,doc,rect,limits,locked=set(limits),steps=(1.,.65,.4,.2))
    trial,m=compile_plan(events,meta,doc,'preview')
    audit(trial)
    (folder/'plan.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1))
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(box)
    old=Image.open(ROOT/'runs'/('Moon_'+base)/'final.png').convert('RGB').crop(box)
    early,shade,new=replay(trial,box,[m['end_event_counts'][5],m['end_event_counts'][9],len(trial)],absolute=True)
    compare_sheet([('原画',ref),(base,old),(name,new)],4,folder/'study.png')
    compare_sheet([('第 6 阶段',early),('第 10 阶段',shade),(name,new)],3,folder/'layers.png')
    print(name,m['stroke_count'],flush=True)

def archive(name):
    from moon_clarity import save_plan
    doc=json.loads((OUT/name/'plan.json').read_text())
    save_plan(name,doc['base'].split('_')[-1],doc['operations'],doc['notes'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=['R60','R61','R62'])
    p.add_argument('--archive',action='store_true')
    args=p.parse_args()
    if args.archive:archive(args.stage)
    elif args.stage=='R60':preview('R58','R60',*structure(),ARM,'银饰结构。重整导线和内外两道弧，撤下重复描边与尖角处交叠的亮笔。')
    elif args.stage=='R61':preview('R60','R61',*highlights(),ARM,'银饰反光。填实凹口底色，沿弧面收亮线，补跨过金属的断续反光。')
    elif args.stage=='R62':preview('R61','R62',*ring(),RING,'抬手双环。第六阶段调正灰面，收尾沿原弧分开上环两边、下环转面和指缝暗角。')
