"""Replace the disconnected spot by the continuous background shadow."""
from moon_clarity import save_plan
if __name__=='__main__':
    ops=[dict(op='delete',ids=['s1411']),
         dict(op='patch',id='R38_0002',values=dict(
             diameter_px=93.,color='#172158',opacity=.92,
             control_points=[[-30,1711,.26],[-7,1622,.58],[39,1579,.66],
                             [69,1586,.61],[95,1650,.65],[113,1748,.44],[155,1795,.08]])),
         dict(op='patch',id='R38_0041',values=dict(opacity=.13))]
    save_plan('R39','R38',ops,'回到第十三阶段，解除左侧背景深色圆点和阴影分离，减弱裙面孤立亮斑')
