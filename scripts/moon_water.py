"""Study a translucent runnel crossing the left armlet. All marks are sparse pressure paths."""
import argparse
import json
from PIL import Image
from moon_patch_review import ROOT, load, compile_plan, replay, compare_sheet
from moon_silver_fit import nudge
from src.brush_limits import audit

OUT=ROOT/'reports/moon_water'
BOX=(330,1700,402,1908)
ARM=(345,1760,467,1880)
CROSS=(342,1758,384,1832)
POOL=(341,1823,385,1894)
OLD=['s1515','s1900','s2865','seam_glint','seam_cross','seam_dark','seam_cool','seam_white']
LAYERS=['stream_body','stream_edge','stream_light']

def sketch(events):
    ops=[dict(op='delete',ids=OLD)]
    anchor='R30_0528'
    layer='detail21'
    limits={}
    def new_layer(key,name):
        nonlocal anchor,layer
        layer=key
        ops.append(dict(op='create_layer',id='layer_'+key,name=name,layer=key,after=anchor))
        anchor='layer_'+key
    def mark(key,title,color,d,alpha,pts,reach=1.65,tool='taper'):
        nonlocal anchor
        uid='stream_'+key
        e=dict(id=uid,layer=layer,op='stroke',intent=title,preset=tool,group='左臂银饰与水流',
               tags=['银饰' if layer=='detail21' else '水痕'],color='#'+color,flow=1.,opacity=alpha,
               diameter_px=d,sample_step_px=.75,control_points=[list(p) for p in pts])
        ops.append(dict(op='insert',after=anchor,event=e,gap_ms=450))
        anchor=uid
        limits[uid]=reach
    # Connect the dry armlet to its hinge, including the part later obscured by the glint.
    mark('back','臂侧阴影的收口','85819e',13,.88,[(351,1699,.12),(362,1723,.46),(365,1747,.8),(366,1768,.59),(369,1778,.1)])
    mark('link','银饰上沿灰面延伸至扣环','595966',5.8,.92,[(343,1738,.11),(354,1757,.68),(368,1774,.74),(381,1785,.11)])
    mark('deep','扣环下方的背光面','312d44',10,.78,[(342,1750,.17),(348,1778,.72),(356,1800,.89),(363,1818,.36),(368,1826,.09)])
    mark('lower','下沿暗线在水下仍连续','271834',2.6,.87,[(334,1778,.08),(345,1801,.73),(357,1817,.83),(372,1833,.13)])
    mark('ridge','金属暗面倾斜的反光','96899c',7,.36,[(362,1786,.07),(368,1807,.54),(379,1828,.76),(393,1840,.1)])
    mark('violet_ground','臂下背光与金属暗边相接','79729c',15,.9,[(344,1811,.12),(349,1826,.84),(351,1849,.83),(357,1867,.52),(368,1893,.06)])
    mark('under','扣环下方衣褶的暗紫过渡','56355e',3.1,.83,[(342,1799,.08),(349,1810,.69),(359,1820,.71),(373,1835,.12)])
    mark('hinge','侧面留出一线冷反射','677899',2.4,.49,[(343,1754,.06),(345,1774,.6),(349,1798,.68),(357,1810,.09)])
    mark('shade','袖口在银饰下方的青紫背光','494980',12,.73,[(337,1747,.1),(340,1769,.57),(343,1788,.72),(346,1801,.08)])
    mark('inner','金属内沿转入下方的冷暗边','272742',2.5,.88,[(342,1758,.08),(343,1781,.58),(347,1797,.78),(355,1813,.52),(361,1819,.06)])
    mark('fold','手臂下方转暖的阴影','9584a9',9,.46,[(333,1800,.05),(339,1816,.49),(341,1842,.8),(343,1862,.08)])
    anchor=events[-1]['id']
    new_layer('stream_body','水膜 · 罩色与透底')
    mark('cast','水膜向右侧投下的冷灰','4b5267',4.6,.4,[(360,1713,.07),(368,1733,.52),(371,1754,.68),(371,1773,.6),(370,1799,.58),(367,1818,.67),(366,1839,.48),(371,1863,.68),(382,1888,.1)])
    mark('film','跨越灰面，只薄染水色','577989',10,.19,[(357,1710,.07),(365,1733,.47),(366,1756,.73),(365,1785,.74),(363,1804,.66),(360,1823,.38),(359,1840,.09)])
    mark('bend','暗面上的窄反射带','718c91',3.4,.15,[(365,1777,.12),(364,1791,.7),(363,1805,.52),(361,1819,.12)])
    mark('skin','贴着前臂收细的水影','637391',4.6,.42,[(366,1826,.08),(366,1842,.68),(369,1860,.71),(377,1879,.69),(387,1894,.57),(397,1909,.07)])
    mark('bloom','下方扩散亮部的柔光','e7fbff',26,.92,[(356,1826,.1),(355,1842,.87),(356,1855,.99),(361,1870,.46),(366,1878,.1)],2,'airbrush')
    mark('pool','水流下段散开的冷光','ddf4f7',11.6,.37,[(353,1826,.06),(352,1843,.58),(355,1855,.8),(360,1865,.57),(365,1876,.08)])
    mark('soften','积水下段散射光','ecfaff',30,.85,[(351,1830,.08),(354,1848,.93),(358,1863,.77),(369,1877,.1)],2,'airbrush')
    mark('refraction','银饰暗面上的透光边缘','89b5a7',3.4,.37,[(372,1787,.09),(369,1797,.52),(368,1811,.8),(366,1825,.19)])
    new_layer('stream_edge','水膜 · 边缘反射')
    mark('lilac','上端偏紫的折光','a366a5',2.8,.58,[(369,1736,.08),(369,1751,.88),(368,1763,.28),(368,1775,.64),(367,1784,.08)])
    mark('cool','上缘破光的青色边','75d29b',2.6,.57,[(364,1743,.1),(364,1755,.52),(364,1771,.78),(364,1778,.1)])
    mark('dark','暗紫边穿过金属下沿','6c2e79',3.7,.78,[(366,1800,.08),(365,1813,.65),(362,1824,.73),(363,1837,.64),(367,1853,.44),(369,1862,.1)])
    mark('violet','水流右侧的紫色散光','e491e9',2.45,.56,[(365,1809,.12),(364,1817,.86),(361,1827,.5),(363,1842,.84),(366,1858,.65),(371,1870,.1)])
    mark('green','水流左侧的青绿反射','60d589',2.6,.91,[(362,1805,.11),(361,1815,.79),(358,1825,.77),(357,1837,.18)])
    mark('rim','水流在下方阴影里分出细边','9bddd0',2.1,.53,[(350,1825,.08),(349,1837,.61),(351,1852,.55),(357,1866,.11)])
    mark('lip','上缘折射到水线右侧的紫光','dc8ae5',2.45,.78,[(368,1766,.08),(368,1773,.66),(367,1779,.09)])
    mark('reflect','金属暗面折入水流的深冷边','264b54',2.35,.56,[(361,1774,.06),(361,1788,.7),(359,1804,.64),(359,1811,.08)])
    mark('soft_edge','收尾处积水内透出的粉紫','ec9aca',2.9,.46,[(359,1845,.07),(361,1858,.7),(364,1867,.58),(367,1874,.08)])
    new_layer('stream_light','水膜 · 不连续的镜面高光')
    mark('bead','凝结的短亮点','e4ffff',3.4,.89,[(365,1732,.11),(366,1736,.69),(367,1739,.18)])
    mark('start','经过背光皮肤的亮线','f3ffff',3.8,.93,[(365,1741,.09),(366,1749,.51),(367,1757,.67),(366,1763,.08)])
    mark('upper','越过金属上缘的一小段反光','ffffff',3.25,1,[(367,1766,.09),(366,1771,.76),(366,1776,.45)])
    mark('cross','金属下沿断开的白芯','ffffff',3.2,1,[(364,1804,.06),(363,1812,.52),(361,1820,.78),(359,1827,.69),(358,1839,.19)])
    mark('spray','水光在左侧分叉','f6ffff',2.9,.86,[(353,1823,.07),(353,1832,.58),(354,1843,.74),(357,1850,.16)])
    mark('fan','银饰下方反射面渐宽','ffffff',7.5,.86,[(359,1825,.14),(359,1836,.61),(358,1846,.96),(357,1858,.74),(360,1868,.12)])
    mark('trail','亮边转入皮肤后收细','fffbff',3.5,.87,[(360,1830,.12),(360,1842,.71),(363,1854,.81),(368,1867,.62),(375,1880,.11)])
    mark('end','下游的碎光','eee7fa',2.1,.72,[(375,1885,.11),(380,1894,.59),(386,1902,.1)])
    mark('thread','上段右侧的短反光','fffdfb',2.2,.85,[(382,1740,.06),(378,1751,.44),(378,1760,.73),(381,1763,.06)])
    mark('strand','积水左侧的分光','c6dbdd',1.75,.83,[(348,1827,.11),(348,1835,.76),(348,1846,.38),(352,1857,.07)])
    mark('fade','亮面转入透明区的细光','f2e7f9',2.3,.47,[(355,1847,.12),(358,1862,.59),(363,1871,.55),(368,1881,.05)])
    return ops,limits

def trial(name,adjust):
    m,events=load('R62')
    ops,limits=sketch(events)
    doc=dict(base=m['version'],operations=ops,notes='先接好银饰和臂侧底色，再按透色、边缘反射与断续高光叠水痕。')
    folder=OUT/name
    folder.mkdir(exist_ok=True,parents=True)
    if adjust:
        nudge(m,events,doc,(310,1680,420,1920),limits,locked=set(limits),steps=(1.,.6,.35,.18))
    es,meta=compile_plan(events,m,doc,'preview')
    audit(es)
    (folder/'plan.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1))
    cuts=[next(i for i,e in enumerate(es) if e['id']=='layer_'+key) for key in LAYERS]+[len(es)]
    views=replay(es,BOX,cuts,absolute=True)
    ref=Image.open(ROOT/'reference/source.jpg').convert('RGB').crop(BOX)
    base=Image.open(ROOT/'runs/Moon_R62/final.png').convert('RGB').crop(BOX)
    compare_sheet([('原画',ref),('R62',base),*zip(['银饰底','透色','折光','试画'],views)],3,folder/'layers.png')
    views[-1].save(folder/'preview.png')
    print(meta['stroke_count'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('name')
    p.add_argument('--adjust',action='store_true')
    a=p.parse_args()
    trial(a.name,a.adjust)
