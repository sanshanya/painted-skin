from PIL import Image, ImageDraw, ImageFont
import numpy as np, json
ROOT='.'
ref=Image.open('reference/source.jpg').convert('RGB'); x4=Image.open('runs/Moon_LeadX4/final.png').convert('RGB'); fin=Image.open('runs/Moon_LeadAI_X4_smlp192/final.png').convert('RGB')
E=json.load(open('reports/moon_lead_ai/eval.json'))
f_big=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',46); f_mid=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',23); f_sm=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',17); f_mono=ImageFont.truetype('/System/Library/Fonts/Menlo.ttc',15)
BG=(10,14,24); FG=(232,236,245); MUT=(144,156,178); ACC=(92,200,255); GRN=(100,225,160)
def fit(im,w):
 return im.resize((w,int(im.height*w/im.width)),Image.Resampling.LANCZOS)
def err_img(im,scale=4):
 d=np.abs(np.asarray(im).astype('f')-np.asarray(ref).astype('f')).mean(2); return Image.fromarray(np.clip(d*scale,0,255).astype('uint8')).convert('RGB')
# full board
W=1800; pad=36; gap=18; cw=(W-2*pad-3*gap)//4; ih=int(2428*cw/1727)
H=232+ih+96; out=Image.new('RGB',(W,H),BG); dr=ImageDraw.Draw(out)
f_title=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',42)
f_label=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',21)
dr.text((pad,24),'Moon_LeadAI192  |  学习型旧笔回改',font=f_title,fill=FG)
dr.text((pad,82),'真实笔刷 footprint 试改  ->  stage-normalized MLP 排序  ->  192 条旧笔编辑  ->  从空白画布完整 libmypaint 冷重放',font=f_mid,fill=MUT)
chips=[('MAE',f"{E['LeadX4']['mae']:.6f} -> {E['LeadAI_X4_smlp192']['mae']:.6f}"),('F1',f"{E['LeadX4']['F1']:.4f} -> {E['LeadAI_X4_smlp192']['F1']:.4f}"),('笔数','3989 (+0)'),('192 edits','不改构图')]
x=pad
for lab,val in chips:
 dr.rounded_rectangle((x,128,x+300,196),radius=14,fill=(20,30,48),outline=(40,60,90)); dr.text((x+16,134),lab,font=f_sm,fill=MUT); dr.text((x+16,160),val,font=f_label,fill=ACC); x+=316
labels=['原画 reference','基线 Moon_LeadX4 (3989 笔)','LeadAI-192 (X4 + 192 edits)','|LeadAI-192 - 原画| x 4']
ims=[fit(ref,cw),fit(x4,cw),fit(fin,cw),fit(err_img(fin),cw)]
for i,(im,lab) in enumerate(zip(ims,labels)):
 xx=pad+i*(cw+gap); dr.text((xx,214),lab,font=f_label,fill=(FG if i<3 else MUT)); out.paste(im,(xx,250))
dr.text((pad,H-64),'同预算对照 (K=192):  LeadAI 0.023484 / F1 0.9086   |   energy 0.023560 / 0.9075   |   total 0.023551 / 0.9077   |   bias*mass 0.023545 / 0.9070   |   参考上界 oracle128 0.023497 / 0.9080',font=f_sm,fill=MUT)
dr.text((pad,H-34),'冷重放 PNG sha256 c9887236...3413   |   events sha256 6ed07dd8...128b   |   n_events=4016   |   全部为正常 stroke / layer 事件',font=f_sm,fill=(110,128,156))
out.save('reports/moon_lead_ai/comparison_ai.png')
# crop board
regs=[('① s2998 右上大喷笔（改直径）',(1180,470,1470,760)),('② R34_0122 手背/指缘（改直径+色）',(1220,1780,1590,2020)),('③ R34_0096 躯干长线（改直径+色）',(820,1270,1120,1720)),('④ s2270 右下指缘（改直径+色）',(1310,1815,1590,2010)),('⑤ s2440 帽檐/发束（控制点+色）',(420,385,570,545)),('⑥ s0670 背景小高光（改直径）',(1030,30,1140,130))]
W=1800; pad=30; gap=12; cw=(W-2*pad-3*gap)//4; rows=[]
for name,box in regs:
 w=box[2]-box[0]; h=box[3]-box[1]; ih=int(h*cw/w); ims=[fit(im.crop(box),cw) for im in (ref,x4,fin)]; d=np.abs(np.asarray(ims[2]).astype('f')-np.asarray(ims[1]).astype('f')).mean(2); dimg=Image.fromarray(np.clip(d*12,0,255).astype('uint8')).convert('RGB'); rows.append((name,ims+[dimg],ih))
H=125+sum(r[2]+56 for r in rows)+30; out=Image.new('RGB',(W,H),BG); dr=ImageDraw.Draw(out)
dr.text((pad,26),'192 条 edits 的局部复核（按模型优先级取前 6 处）',font=f_big,fill=FG); dr.text((pad,92),'每行：原画 ｜ LeadX4 ｜ LeadAI-192 ｜ |LeadAI - LeadX4| x 12（越亮改动越大）',font=f_mid,fill=MUT)
y=128
for name,ims,ih in rows:
 dr.text((pad,y),name,font=f_mid,fill=ACC); y+=34
 for i,im in enumerate(ims):
  xx=pad+i*(cw+gap); out.paste(im,(xx,y))
 y+=ih+18
out.save('reports/moon_lead_ai/crops_ai.jpg',quality=93)
print(out.size)
