"""Archive the selected gestures. Preserve the shared structure of the sketch."""
from moon_eye_fit import draft,patch,OUT,stream,guide_ops,json
from moon_clarity import save_plan
from moon_eyes import plan
from pathlib import Path
import sys

def final_ops():
    es,m=stream(40)
    ops=json.loads((OUT/'refine.json').read_text())
    # A strong local color fringe on the reference must not turn the entire
    # clump green when fitting just one constant colour per stroke.
    palette={'bang_edge_a':'#584866','bang_tipline':'#493856','eye_Rlash2':'#1e1629',
        'eye_Rrim':'#161027','eye_Lrim':'#160e24','eye_Lash1':'#211628',
        'eye_Rlash1':'#1a1327','eye_Rcorner':'#2e253b','eye_Rwing':'#28273a',
        'eye_Lcrest':'#261b32','eye_Rcrest':'#231832','eye_LlowerInk':'#2a1b34',
        'iris_leftink':'#312336','eye_Lcorner':'#292034','eye_Ltip1':'#586076',
        'eye_Ltip2':'#576079','eye_Rtip1':'#53546c','eye_Rtip2':'#564e69'}
    ops += [patch(k,color=v) for k,v in palette.items()]
    ops += [patch('eye_Rlash2',diameter_px=4.55),patch('eye_Lash1',diameter_px=5.1),
            patch('eye_Lash2',diameter_px=4.5),patch('eye_Llower',diameter_px=5.45),
            patch('eye_Lwing',diameter_px=10.5,opacity=.69)]
    a,b=draft(es,m,ops)
    # Use final eye geometry for major clumps as well as the lid outline.
    tail='guide_RlowerInk'
    for e in a:
        if e['id'] in ('eye_Lash1','eye_Lash2','eye_Rlash1','eye_Rlash2','eye_Rlash3'):
            guide={k:v for k,v in e.items() if k not in ('samples','seq','t0_ms','stage','parent_version')}
            guide.update(layer='sketch',group='sketch',id=e['id'].replace('eye_','guide_'),
                        color='#ffbad1',diameter_px=3.1,intent='眼裂和睫毛整体轮廓')
            ops.append(dict(op='insert',event=guide,after=tail))
            tail=guide['id']
    return ops

if __name__=='__main__':
    if sys.argv[1]=='R40':
        save_plan('R40','R39',plan(stream()[0]),'以相同眼角和睑缘控制点完成第二阶段草稿与第五阶段眼部，删除后期重复描边')
    elif sys.argv[1]=='R41':
        save_plan('R41','R40',final_ops(),'第二阶段锁定眼裂、眼尾和主睫尖，第五阶段构建双眼并叠回前发，统一深色睫线')
