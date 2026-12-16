"""Authored R55 silver inlay study. Try a specified plan without changing saved history."""
from moon_patch_review import ROOT,inspect
import json,sys
OUT=ROOT/'reports/moon_silver'
BOX=[345,1760,467,1880]

def drawing(variant):
    ops=[]
    def line(key,after,layer,tag,c,d,points,opacity=1.):
        event=dict(id='silver_'+key,op='stroke',layer=layer,group='armlet',intent=tag,tags=['银饰'],
                   color='#'+c,preset='taper',sample_step_px=.75,flow=1.,diameter_px=d,opacity=opacity,
                   control_points=points)
        ops.append(dict(op='insert',after=after,event=event,gap_ms=450))
        return event['id']
    a=line('face','s0255','clothes','上缘下方的冷银受光面','e5ebf8',17.5,
          [[371,1784,.09],[382,1796,.46],[395,1806,.86],[407,1811,.85],[422,1809,.18]])
    a=line('tip',a,'clothes','亮面转折延伸至下尖角','e5edf8',15.5,
          [[380,1795,.16],[395,1810,.98],[409,1825,.73],[425,1843,.71],[435,1860,.08]])
    a=line('ridge',a,'clothes','凹口处的银白反射','f1f9ff',6.6,
          [[395,1803,.12],[411,1809,.73],[424,1808,.78],[421,1814,.84],[411,1820,.17]])
    if variant=='first':return ops
    def patch(key,**args):ops.append(dict(op='patch',id=key,values=args))
    patch('silver_face',diameter_px=13.4,color='#e6eaf6',control_points=[[372,1786,.07],[383,1796,.51],[395,1806,.91],[405,1812,.80],[422,1809,.14]])
    patch('silver_tip',diameter_px=10.9,color='#e6ecf7',control_points=[[378,1794,.12],[396,1812,.84],[409,1825,.75],[424,1843,.73],[435,1859,.14]])
    patch('silver_ridge',diameter_px=5.2,color='#e2f2f9',control_points=[[394,1803,.16],[406,1808,.61],[418,1810,.95],[413,1816,.73],[402,1819,.09]])
    patch('guide_s0256',control_points=[[350,1759,.08],[367,1778,.47],[394,1796,.65],[412,1803,.68],[430,1806,.8],[425,1816,.86],[416,1823,.58],[434,1843,.8],[440,1858,.79],[433,1864,.61],[408,1859,.7],[380,1840,.7],[362,1817,.12]])
    patch('s0256',color='#5a5366',diameter_px=4.1)
    patch('guide_R34_0085',control_points=[[345,1741,.1],[367,1775,.5],[390,1790,.71],[412,1798,.78],[431,1801,.6],[431,1810,.56],[420,1823,.62],[436,1841,.69],[445,1862,.68],[434,1869,.77],[408,1862,.68],[378,1843,.78],[359,1823,.6],[335,1776,.11]])
    patch('R34_0085',diameter_px=1.9,opacity=.85)
    patch('s1121',color='#312938',diameter_px=2.05,opacity=.93,control_points=[[320,1743,.12],[358,1809,.5],[369,1824,.78],[395,1844,.81],[420,1859,.73],[435,1860,.66],[433,1849,.57],[421,1831,.63],[409,1820,.63],[418,1816,.57],[422,1808,.53],[399,1804,.74],[373,1788,.66],[346,1760,.5],[329,1734,.09]])
    patch('s1974',color='#e6f6f8',diameter_px=4.1,control_points=[[427,1811,.11],[424,1816,.64],[417,1821,.81],[426,1832,.62],[438,1848,.53],[441,1857,.12]])
    patch('s2543',diameter_px=1.6,color='#343044',control_points=[[423,1809,.18],[418,1816,.68],[409,1820,.65],[421,1832,.61],[433,1849,.83],[435,1860,.12]])
    patch('R30_0646',diameter_px=9.2,color='#52505f',control_points=[[366,1786,.14],[379,1808,.87],[395,1825,.96],[410,1845,.99],[430,1860,.19]])
    patch('s2506',color='#e7f1fc',diameter_px=1.9,control_points=[[364,1818,.12],[371,1828,.67],[393,1847,.57],[418,1860,.76],[435,1863,.74],[441,1858,.6],[437,1846,.15]])
    if variant=='second':return ops
    # Retain the original outer guide. Remove later strokes already covered by the inner edge.
    ops=[o for o in ops if o.get('id') not in ('s1121','s0256','guide_s0256','guide_R34_0085','R34_0085','s2506','R30_0646','s2543')]
    ops.append(dict(op='delete',ids=['s2543','s1962','R30_0646']))
    patch('s1121',color='#302837',diameter_px=1.65,opacity=.87,control_points=[[320,1743,.1],[358,1809,.4],[369,1824,.65],[395,1844,.68],[420,1858,.79],[435,1860,.68],[433,1849,.62],[421,1831,.78],[409,1820,.66],[418,1816,.64],[422,1808,.68],[399,1804,.68],[373,1788,.49],[346,1760,.5],[329,1734,.09]])
    patch('s0256',diameter_px=2.45,color='#585164')
    patch('R34_0085',diameter_px=1.75,opacity=.85)
    patch('s2506',color='#e7f1fc',diameter_px=1.35,control_points=[[364,1818,.12],[371,1828,.46],[393,1847,.55],[418,1860,.61],[435,1863,.74],[441,1858,.53],[437,1846,.15]])
    return ops

def plan(variant):
    return dict(base='Moon_R55',operations=drawing(variant))
if __name__=='__main__':
    name=sys.argv[1]
    folder=OUT/name
    folder.mkdir(parents=True,exist_ok=True)
    data=plan(name)
    (folder/'plan.json').write_text(json.dumps(data,ensure_ascii=False,indent=1))
    inspect('R55',BOX,6,folder,data)
