"""Lay out side-by-side, labelled review sheets from exported comparisons."""
from pathlib import Path
from PIL import Image,ImageFont,ImageDraw
import json
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/moon_hand'
FONT='/System/Library/Fonts/Hiragino Sans GB.ttc'
def text(draw,x,y,label,size,color):
    draw.text((x,y),label,fill=color,font=ImageFont.truetype(FONT,size),anchor='lm')
def plate(name,panels,columns,box,scale):
    x,y,u,v=box
    w,h=round((u-x)*scale),round((v-y)*scale)
    rows=len(panels)//columns
    gap=12
    top=54
    sheet=Image.new('RGB',((w+gap)*columns+gap,(h+top)*rows+gap),'#111724')
    draw=ImageDraw.Draw(sheet)
    for i,(filename,title) in enumerate(panels):
        left=gap+(i%columns)*(w+gap)
        upper=(i//columns)*(h+top)
        im=Image.open(OUT/(filename+'.png'))
        if im.mode=='RGBA':
            bg=Image.new('RGBA',im.size,'#343d54')
            im=Image.alpha_composite(bg,im)
        mult=im.width/690
        roi=im.crop(tuple(round(c*mult) for c in box))
        if roi.size!=(w,h):roi=roi.resize((w,h),Image.Resampling.LANCZOS)
        sheet.paste(roi,(left,upper+top))
        text(draw,left+3,upper+27,'%02d'%(i+1),18,'#82b7de')
        text(draw,left+42,upper+27,title,21,'#e7edf7')
    sheet.save(OUT/(name+'.png'))

def sheets():
    plate('split',[('original','原画局部'),('model_hand','生图模型 · 去蝶推断'),('native','R52 · 撤去主要蝶饰笔触'),('B_bare','R55 · 画笔重建的手部底图')],2,(0,0,690,460),1)
    plate('paired',[('A_bare','A　沿现有指缘延伸'),('B_bare','B　参考生成图调整指根'),('A_full','A　覆盖相同的投影和白蝶'),('B_full','B　覆盖相同的投影和白蝶')],2,(122,47,472,302),1.85)
    plate('comparison',[('original','原画'),('old','R52　优化前'),('B_full','R55　优化后')],3,(140,52,478,301),1.47)
    plate('whole',[('original','原画'),('old','R52　优化前'),('B_full','R55　优化后')],3,(0,0,690,460),1)
    plate('sequence',[('B_bare','手部底图'),('B_shadow','加上投影与受光底色'),('B_full','加上四翼与收线')],3,(144,48,465,306),1.52)
    plate('wings',[('model_wings','模型推断的白蝶'),('hand_wings_crop','R55　画笔重画的白蝶')],2,(145,60,478,300),1.95)
    plate('isolated',[('model_wings','模型推断'),('R53/hand_wings_crop','R53 初次分层'),('hand_wings_crop','R55 调整笔触归属后')],3,(153,65,463,294),1.6)
if __name__=='__main__':
    Image.open(OUT/'hand_wings.png').crop((930,1690,1620,2150)).save(OUT/'hand_wings_crop.png')
    sheets()
