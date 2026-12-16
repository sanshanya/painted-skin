"""Hand-placed fine ink/highlight accents for critic must-fix ROIs (Lead branch)."""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from paint_moon_next import build
from moon_detail import freeze_samples
import numpy as np
from PIL import Image

STROKES = [
 # M4 right long highlight
 ('M4_right_long', '#f5f1ff', 4.2, .85, [[524,1770,.15],[527,1782,.55],[530,1798,.65],[534,1815,.55],[537,1830,.15]]),
 ('M4_right_core', '#ffffff', 2.4, .70, [[531,1786,.15],[534,1798,.55],[537,1812,.4],[539,1822,.15]]),
 ('M4_left_highlight', '#fbf8ff', 3.2, .70, [[332,1816,.15],[337,1830,.55],[342,1845,.65],[347,1858,.55],[353,1870,.15]]),
 # M1 dark lock contour + blue rim
 ('M1_dark_contour', '#1c2033', 2.4, .68, [[1100,1084,.2],[1102,1100,.6],[1104,1118,.7],[1107,1135,.65],[1112,1148,.55],[1118,1158,.25]]),
 ('M1_blue_rim', '#5f8fe6', 2.6, .74, [[1128,1088,.15],[1133,1100,.55],[1137,1116,.65],[1138,1133,.6],[1134,1148,.5],[1127,1158,.2]]),
 ('M1_blue_strand_edge', '#3a79d2', 2.8, .68, [[1086,1150,.15],[1106,1157,.55],[1130,1164,.6],[1158,1172,.55],[1184,1184,.5],[1208,1200,.2]]),
 ('M1_ring_highlight', '#eef2ff', 2.2, .62, [[1092,1158,.15],[1100,1154,.5],[1110,1154,.4],[1118,1160,.15]]),
 # M3 ring arcs
 ('M3_ring_inner', '#262b3d', 2.6, .68, [[1330,1848,.15],[1336,1858,.55],[1342,1872,.65],[1345,1888,.55],[1350,1900,.15]]),
 ('M3_ring_outer', '#2b3042', 2.4, .60, [[1360,1846,.15],[1361,1860,.55],[1361,1876,.65],[1357,1892,.55],[1350,1902,.15]]),
 ('M3_ring_band', '#7b8298', 3.8, .32, [[1347,1855,.2],[1350,1875,.55],[1351,1895,.25]]),
 # M2 left eye lower/upper lash lines
 ('M2_L_lower_lash', '#1b2330', 1.9, .60, [[505,600,.15],[522,602,.5],[542,602,.6],[565,600,.55],[590,596,.45],[612,590,.15]]),
 ('M2_L_upper_lash', '#141c26', 2.1, .58, [[516,551,.15],[540,548,.55],[565,549,.65],[590,554,.55],[612,561,.45],[632,568,.15]]),
]

def main(base, out):
    es=list(map(json.loads,(Path('runs')/('Moon_'+base)/'events.jsonl').read_text().splitlines()))
    last=es[-1]['id']
    for i,(name,c,d,op,q) in enumerate(STROKES,1):
        e=dict(id=f'LeadM_{i:03d}_{name}',op='stroke',layer='detail21',group='detail21',color=c,diameter_px=d,preset='taper',opacity=op,flow=1.,control_points=q,sample_step_px=.5,intent='critic must-fix accent '+name,tags=['critic r2 fix'])
        e.update(freeze_samples(q,'taper',.5)); es.append(e); last=e['id']
    p,st=build(9); p.events=es; p.version='Moon_'+out; p.parent_version='Moon_'+base
    dest=Path('runs')/('Moon_'+out); p.render(dest,extra_meta={'stage':'manual ink/highlight accents for critic must-fix'})
    ref=np.asarray(Image.open('reference/source.jpg').convert('RGB')).astype(np.float32); im=np.asarray(Image.open(dest/'final.png').convert('RGB')).astype(np.float32)
    print(out,'MAE',float(np.abs(im-ref).mean()/255),'n',sum(x['op']=='stroke' for x in es))
    for name,(x0,y0,x1,y1) in {'M1':(1010,1080,1260,1280),'M2L':(455,515,700,625),'M3':(1140,1780,1400,2000),'M4':(310,1770,470,1900)}.items():
        print(name,round(float(np.abs(im[y0:y1,x0:x1]-ref[y0:y1,x0:x1]).mean()/255),5))
if __name__=='__main__': main(sys.argv[1],sys.argv[2])
