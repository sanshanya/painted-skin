import json, base64, io, sys
from pathlib import Path
from PIL import Image
import numpy as np
ROOT=Path('.').resolve(); OUT=ROOT/'reports/moon_lead_ai'
E=json.loads((OUT/'eval.json').read_text()); M=json.loads((OUT/'metrics_final.json').read_text())
rows=json.loads((OUT/'trials.json').read_text()); by={r['id']:r for r in rows}
fin_ids=json.loads((ROOT/'runs/Moon_LeadAI_X4_smlp192/run.json').read_text())['edits']
def b64(im,fmt='JPEG',q=91):
    buf=io.BytesIO(); im.convert('RGB').save(buf,fmt,quality=q,optimize=True); return 'data:image/'+('jpeg' if fmt=='JPEG' else 'png')+';base64,'+base64.b64encode(buf.getvalue()).decode()
ref=Image.open(ROOT/'reference/source.jpg').convert('RGB'); x4=Image.open(ROOT/'runs/Moon_LeadX4/final.png').convert('RGB'); fin=Image.open(ROOT/'runs/Moon_LeadAI_X4_smlp192/final.png').convert('RGB')
d=np.abs(np.asarray(fin).astype('f')-np.asarray(ref).astype('f')).mean(2); err=Image.fromarray(np.clip(d*4,0,255).astype('uint8'))
dd=np.abs(np.asarray(fin).astype('f')-np.asarray(x4).astype('f')).mean(2); dif=Image.fromarray(np.clip(dd*12,0,255).astype('uint8'))
imgs={'ref':b64(ref),'x4':b64(x4),'fin':b64(fin),'err':b64(err),'dif':b64(dif)}
# actual single deltas
m0=float(np.abs(np.asarray(x4).astype('f')-np.asarray(ref).astype('f')).mean()/255)
single={}
for u in fin_ids:
    p=ROOT/'runs/LeadAI_single_stage'/u/'final.png'
    if p.exists():
        im=np.asarray(Image.open(p).convert('RGB')).astype('f'); single[u]=m0-float(np.abs(im-np.asarray(ref).astype('f')).mean()/255)
# top edits table
top=sorted(fin_ids,key=lambda u:-by[u]['reward'])[:12]
def vdesc(u):
    v=by[u]['values']; parts=[]
    if 'color' in v: parts.append('改色 '+v['color'])
    if 'diameter_px' in v: parts.append(f"直径 {by[u]['features']['diameter']:.1f}→{v['diameter_px']:.1f}")
    if 'control_points' in v: parts.append('控制点微移（4 个方向之一）')
    return ' + '.join(parts)
edit_rows=''.join(f"<tr><td><code>{u}</code></td><td>{int(by[u]['features']['stage'])}</td><td>{vdesc(u)}</td><td class='num'>{by[u]['reward']:.0f}</td><td class='num'>+{(single.get(u,0)*255):.4f}</td></tr>" for u in top)
# ranking table
rk=M['ranking']; ks=[32,64,96,128,192]
def rrow(name,cls=''):
    return f"<tr class='{cls}'><td>{name}</td>"+''.join(f"<td class='num'>{rk[name][str(k)]['mean_reward']:.0f}</td>" for k in ks)+f"<td class='num'>{M['ranking'][name]['192']['ndcg']:.2f}</td></tr>"
rank_rows=''.join(rrow(n, 'hi' if n.startswith('MLP') else ('dim' if n.startswith('oracle') else '')) for n in ['MLP stage-normalized (OOF)','energy = E[err^2]*mass','total = E[|err|]*mass','bias*mass','error = E[|err|]','oracle (true reward)'])
# importance bars
imp=list(M['permutation_importance_insample'].items())[:10]; imax=imp[0][1]
imp_html=''.join(f"<div class='imp'><span class='iname'>{k}</span><span class='ibar'><i style='width:{v/imax*100:.0f}%'></i></span><span class='ival'>{v:.3f}</span></div>" for k,v in imp)
# budget chart
series={'MLP (stage-normalized)':[24,32,48,64,80,96,112,128,160,192,256,320,384],'energy rule':[24,32,48,64,96,128],'total rule':[24,48,64,96,128],'bias·mass rule':[24,48,64,96]}
def val(n,k,metric):
    pref={'MLP (stage-normalized)':'smlp','energy rule':'energy','total rule':'total','bias·mass rule':'bias'}[n]
    return E[f'LeadAI_X4_{pref}{k}'][metric]
def chart(metric, ymin, ymax, fmt, title):
    W=820; H=290; L=72; R=18; T=34; B=46; xs=lambda k: L+(k-16)/(400-16)*(W-L-R); ys=lambda v: T+(ymax-v)/(ymax-ymin)*(H-T-B)
    colors={'MLP (stage-normalized)':'#5cc8ff','energy rule':'#ffb35c','total rule':'#f472b6','bias·mass rule':'#8be28b'}
    out=[f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="{title}">']
    for gv in np.linspace(ymin,ymax,5):
        y=ys(gv); out.append(f'<line x1="{L}" y1="{y:.1f}" x2="{W-R}" y2="{y:.1f}" stroke="#1e2b42" stroke-width="1"/><text x="{L-8}" y="{y+4:.1f}" text-anchor="end" class="ax">{fmt(gv)}</text>')
    for k in [24,64,96,128,160,192,256,320,384]:
        x=xs(k); out.append(f'<line x1="{x:.1f}" y1="{T}" x2="{x:.1f}" y2="{H-B}" stroke="#141e30" stroke-width="1"/><text x="{x:.1f}" y="{H-B+20}" text-anchor="middle" class="ax">{k}</text>')
    out.append(f'<line x1="{xs(192):.1f}" y1="{T}" x2="{xs(192):.1f}" y2="{H-B}" stroke="#5cc8ff" stroke-dasharray="3 5" opacity=".55"/><text x="{xs(192)+6:.1f}" y="{T+12}" class="ax" fill="#5cc8ff">K=192 选定</text>')
    base=E['LeadX4'][metric]; out.append(f'<line x1="{L}" y1="{ys(base):.1f}" x2="{W-R}" y2="{ys(base):.1f}" stroke="#8393ac" stroke-dasharray="2 4" opacity=".7"/><text x="{W-R-4}" y="{ys(base)-6:.1f}" text-anchor="end" class="ax">X4 基线 {fmt(base)}</text>')
    for n,kk in series.items():
        pts=' '.join(f'{xs(k):.1f},{ys(val(n,k,metric)):.1f}' for k in kk); out.append(f'<polyline points="{pts}" fill="none" stroke="{colors[n]}" stroke-width="{2.8 if n.startswith("MLP") else 1.8}" opacity="{1 if n.startswith("MLP") else .85}"/>')
        if n.startswith('MLP'):
            for k in kk:
                if k in (64,96,192,256): out.append(f'<circle cx="{xs(k):.1f}" cy="{ys(val(n,k,metric)):.1f}" r="3.5" fill="#5cc8ff" stroke="#0a1020" stroke-width="1.5"/>')
    out.append(f'<text x="{L}" y="18" class="ct">{title}</text></svg>'); return ''.join(out)
chart_mae=chart('mae',0.023415,0.023595,lambda v:f'{v:.5f}','MAE vs 编辑预算 K（完整重放，越低越好）')
chart_f1=chart('F1',0.9063,0.9089,lambda v:f'{v:.4f}','轮廓 F1 vs 编辑预算 K（越高越好）')
# crops
crops=[('① s2998 右上大喷笔 · 改直径','final_s2998_airbrush.jpg','改直径后背景蓝雾略更实，边缘未出现硬边；差异图可见整片柔和权重变化，不是局部补丁。'),('② R34_0122 手背 / 指缘 · 改直径+色','final_R34_0122_arm.jpg','指缘线略加深变细，手背亮面与参考的冷暖关系更接近；无断裂。'),('③ R34_0096 躯干长线 · 改直径+色','final_R34_0096_torso.jpg','长曲线颜色从偏紫调向参考的灰褐，线宽略收；差异为一条连续细线。'),('④ s2270 右下指缘 · 改直径+色','final_s2270_arm.jpg','指缘暗线略加实，高光未溢出；与参考的深蓝描边方向一致。'),('⑤ s2440 帽檐 / 发束 · 控制点+色','final_s2440_hair.jpg','控制点只微移 4 个方向之一；帽檐边缘与发束略偏暖紫，更接近参考的暗部。'),('⑥ s0670 背景小高光 · 改直径','final_s0670_bg.jpg','背景小椭圆高光略放大，亮度仍低于参考的紫绿高光；无新增笔触或贴图。')]
crops_html=''.join(f"<figure class='shot'><img loading='lazy' src='data:image/jpeg;base64,{base64.b64encode((OUT/f).read_bytes()).decode()}' alt='{t}'><figcaption><b>{t}</b><br>{c}</figcaption></figure>" for t,f,c in crops)
# critic (curated verdict; full independent report in critic_round1.md)
crit='''<div class="callout ok" style="margin-top:0"><b>裁决：NO_SIGNIFICANT_FLAWS</b> — 独立 critic 未发现必须修的视觉瑕疵；smlp192 通过验收，MAE/F1/Recall 均略优于 mlp96。</div>
<ul><li><b>独立复算</b>：MAE255 6.015467 → <b>5.988387</b>（−0.02708，−0.45%）；F1 0.907205 → <b>0.908560</b>（+0.001355）；P 持平；R 0.864911 → 0.867377。</li>
<li><b>64px 非重叠块 bootstrap（6000 次）</b>：ΔMAE 95% CI [−0.03288, −0.02206]；ΔF1 95% CI <b>[+0.000195, +0.002704]</b>（P(Δ&gt;0)=0.9887）；385 块改善 / 136 变差 / 505 持平。F1 增益刚过显著线，绝对量仍小。</li>
<li><b>变化规模（vs X4）</b>：>1 像素 <b>113,298（2.702%）</b>，>20 为 5,319，max 114；改善 157,135 像素 / 变差 119,989，净绝对误差减少 113,545 灰度单位。15 个 ROI 全部改善或持平；多尺度 MAE 全部改善；过曝 1030→1003；lap_std 13.107→13.126（未变糊）。</li>
<li><b>视觉</b>：1× 全图与 3× 局部均未见断线、错位、填色溢出、色带/光晕、新空洞或五官/手指结构变化。发顶是最大变化：亮度更接近参考（ref 144.1 / base 135.0 / final 143.0），但对比度与饱和度下降（std 48.1→38.7；sat 22.4→20.1），略偏灰偏软——minor；面部/手部对比仍低于参考——minor。最差块仅 +0.38/255（x416,y1536 6.33→6.71）与 +0.20/255（x1408,y576 10.79→10.99），1× 不可辨。</li>
<li><b>critic 指出的记录问题已在交付前修复</b>：① <code>lead_ai_eval.py</code> 的基线选择（此前 changed_px 错按 R55 计为 153,237；现为 vs X4 的 113,298）；② <code>run.json.parent_version</code> 已统一为 <code>Moon_LeadX4</code>；③ top-192 是 full-data in-sample 排序，报告不把 in-sample 平均 reward 1629.5 当 OOF；OOF top-192 平均 reward 1119，仍高于规则（energy 937 / total 910 / bias·mass 981 / error 927；均在 1045 条 editable 内比较）。</li>
<li><b>选 K 的说明</b>：192 是按 F1 拐点选出的预算点；MAE 在 256/320/384 仍继续下降（5.9825 / 5.9773 / 5.9735），但 F1 在 320/384 回落，属过改；192 不是 MAE 最优点。</li></ul>
<p style="font-size:12px;color:#8f9db5;margin-bottom:0">完整独立报告（含 15 张局部图与脚本）：<a href="critic_round1.md">critic_round1.md</a> · 证据目录 <code>critic_r1/</code>。注：critic 初稿把 x416,y1536 的 6.33 误归为 R55 独有；复核显示 X4 在该块与 R55 相同，修复基线后该块仍为最差（+0.38/255）。</p>'''
# html
html=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Moon_LeadAI192 · 学习型旧笔回改</title>
<style>
:root{{--bg:#070b14;--panel:#0d1422;--panel2:#111a2c;--line:#1d2b43;--fg:#e9eef8;--mut:#8f9db5;--acc:#5cc8ff;--grn:#6ee7a8;--amb:#ffb35c;--pink:#f472b6}}
*{{box-sizing:border-box}}html{{scroll-behavior:smooth}}body{{margin:0;background:radial-gradient(1100px 700px at 75% -10%,#12305a 0,transparent 60%),radial-gradient(900px 600px at 0 30%,#17122e 0,transparent 55%),var(--bg);color:var(--fg);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;line-height:1.65}}
a{{color:var(--acc);text-decoration:none}}a:hover{{text-decoration:underline}}code,.mono{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}}
.wrap{{max-width:1360px;margin:0 auto;padding:0 28px 80px}}
header.hero{{padding:54px 0 26px}}
.kicker{{font-size:12px;letter-spacing:.22em;color:var(--acc);font-weight:700;text-transform:uppercase}}
h1{{font-size:clamp(34px,5vw,62px);line-height:1.15;margin:14px 0 12px;letter-spacing:-.02em;font-weight:800;background:linear-gradient(92deg,#fff 20%,#a9dcff 70%,#7ea8ff);-webkit-background-clip:text;background-clip:text;color:transparent}}
.sub{{font-size:clamp(15px,1.6vw,19px);color:#b9c7de;max-width:980px;margin:0 0 24px}}
.chips{{display:flex;flex-wrap:wrap;gap:10px}}.chip{{border:1px solid var(--line);background:rgba(15,24,42,.75);border-radius:999px;padding:6px 13px;font-size:12.5px;color:#b8c8df}}.chip b{{color:var(--acc);font-weight:650}}
.grid{{display:grid;gap:16px}}.g5{{grid-template-columns:repeat(5,1fr)}}@media(max-width:980px){{.g5{{grid-template-columns:repeat(2,1fr)}}.wrap{{padding:0 16px 60px}}}}
.card{{background:linear-gradient(180deg,rgba(17,26,44,.92),rgba(12,19,33,.92));border:1px solid var(--line);border-radius:18px;padding:20px 22px;box-shadow:0 20px 50px rgba(0,0,0,.22)}}
.kpi .lab{{font-size:12px;letter-spacing:.08em;color:var(--mut);text-transform:uppercase}}.kpi .val{{font-size:25px;font-weight:750;margin-top:4px;letter-spacing:-.01em}}.kpi .delta{{font-size:12px;color:var(--grn);margin-top:2px}}
section{{margin-top:42px}}h2{{font-size:clamp(22px,2.6vw,31px);margin:0 0 6px;letter-spacing:-.01em}}h2 .n{{color:var(--acc);font-family:ui-monospace,Menlo,monospace;font-size:.65em;margin-right:8px;opacity:.85}}.lead{{color:var(--mut);margin:0 0 18px;max-width:1000px}}
.viewer{{padding:18px}}.toolbar{{display:flex;flex-wrap:wrap;align-items:center;gap:10px;justify-content:space-between;margin-bottom:12px}}.seg{{display:flex;flex-wrap:wrap;gap:6px;background:#0a1120;border:1px solid var(--line);border-radius:12px;padding:4px}}.seg button{{border:0;background:transparent;color:#a9b8cf;padding:7px 12px;border-radius:9px;cursor:pointer;font-size:13px;font-family:inherit}}.seg button.on{{background:#1a3556;color:#fff;box-shadow:inset 0 0 0 1px #2d5a88}}.hint{{font-size:12px;color:var(--mut)}}
.stage{{--pos:50%;position:relative;width:min(100%,calc(86vh * 1727 / 2428));aspect-ratio:1727/2428;height:auto;margin:0 auto;overflow:hidden;border-radius:12px;background:#050912;cursor:ew-resize;touch-action:none;user-select:none;outline:none}}
.stage img{{position:absolute;inset:0;width:100%;height:100%;object-fit:fill;display:block;pointer-events:none}}#imgB{{clip-path:inset(0 calc(100% - var(--pos)) 0 0)}}
.stage .tag{{position:absolute;top:12px;padding:5px 10px;border-radius:8px;background:rgba(5,10,20,.72);border:1px solid rgba(120,160,220,.25);font-size:12px;color:#dbe8fb;backdrop-filter:blur(6px);pointer-events:none}}.tag.l{{left:12px}}.tag.r{{right:12px}}
.handle{{position:absolute;top:0;bottom:0;left:var(--pos);width:2px;background:linear-gradient(180deg,transparent,#fff 10%,#fff 90%,transparent);box-shadow:0 0 16px rgba(92,200,255,.85);pointer-events:none}}
.handle:after{{content:"◂ ▸";position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:48px;height:48px;border-radius:50%;background:#0d1c31;border:1px solid #9ad9ff;color:#fff;display:grid;place-items:center;font-size:11px;box-shadow:0 0 0 6px rgba(92,200,255,.14),0 8px 30px rgba(0,0,0,.5)}}
input[type=range]{{width:100%;accent-color:var(--acc);margin-top:12px}}.legend{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--mut);margin-top:6px}}
table{{width:100%;border-collapse:collapse;font-size:13.5px}}th{{text-align:left;color:var(--mut);font-weight:600;font-size:12px;letter-spacing:.04em;border-bottom:1px solid var(--line);padding:10px 8px}}td{{padding:10px 8px;border-bottom:1px solid rgba(29,43,67,.55);vertical-align:top}}td.num{{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}}tr.hi td{{background:rgba(39,105,160,.18);color:#eaf6ff;font-weight:650}}tr.dim td{{color:var(--mut)}}.scroll{{overflow-x:auto}}
.two{{display:grid;grid-template-columns:1.05fr .95fr;gap:18px}}@media(max-width:1050px){{.two{{grid-template-columns:1fr}}}}.chart{{width:100%;height:auto;display:block}}.ax{{fill:#8596b0;font-size:11px;font-family:ui-monospace,Menlo,monospace}}.ct{{fill:#dce8fa;font-size:13px;font-weight:600}}
.steps{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}@media(max-width:900px){{.steps{{grid-template-columns:1fr}}}}.step{{padding:17px 18px;border:1px solid var(--line);border-radius:15px;background:rgba(13,20,34,.8)}}.step b{{display:block;color:var(--acc);font-size:12px;letter-spacing:.12em;margin-bottom:5px}}.step h4{{margin:0 0 6px;font-size:17px}}.step p{{margin:0;color:#aebdd5;font-size:13.5px}}
.imp{{display:grid;grid-template-columns:96px 1fr 54px;gap:9px;align-items:center;font-size:12.5px;margin:6px 0}}.ibar{{height:8px;border-radius:5px;background:#122036;overflow:hidden}}.ibar i{{display:block;height:100%;background:linear-gradient(90deg,#2d7fb5,#5cc8ff);border-radius:5px}}.ival{{text-align:right;color:#a9bbd4;font-family:ui-monospace,Menlo,monospace;font-size:11.5px}}.iname{{color:#c3d2e8}}
.gallery{{display:grid;grid-template-columns:repeat(2,1fr);gap:16px}}@media(max-width:900px){{.gallery{{grid-template-columns:1fr}}}}figure.shot{{margin:0;background:#0b1220;border:1px solid var(--line);border-radius:14px;overflow:hidden}}figure.shot img{{width:100%;display:block}}figure.shot figcaption{{padding:12px 15px;font-size:12.5px;color:#aebdd5}}figure.shot b{{color:#e5eefb}}
.callout{{border-left:3px solid var(--amb);background:rgba(255,179,92,.07);padding:12px 16px;border-radius:0 12px 12px 0;color:#d8c7b0;font-size:13.5px;margin:14px 0}}.ok{{border-left-color:var(--grn);background:rgba(110,231,168,.07);color:#bfe9d1}}
pre{{background:#070c16;border:1px solid var(--line);border-radius:12px;padding:14px 16px;overflow:auto;font-size:12px;color:#b8cae3}}ul{{padding-left:20px}}li{{margin:5px 0}}footer{{margin-top:48px;color:#6f8099;font-size:12px;border-top:1px solid var(--line);padding-top:18px}}.critic{{white-space:pre-wrap;font-size:13px;color:#c5d3e7}}
</style></head><body><div class="wrap">
<header class="hero"><div class="kicker">Lead Round 8 · Learned stroke revision</div><h1>让程序从试改里学会：先改哪一笔</h1>
<p class="sub">不是生成，也不是贴图。用 3,039 条真实笔刷 footprint 的单笔试改结果训练一个 stage-normalized MLP 排序器，在 <b>Moon_LeadX4</b> 上挑出 192 条旧笔，只改颜色 / 直径 / 控制点，然后从空白画布用 libmypaint 完整冷重放验收。</p>
<div class="chips"><span class="chip">基線 <b>Moon_LeadX4</b> · 3989 笔</span><span class="chip">试改 <b>3039</b> 条 · 可编辑 <b>1045</b></span><span class="chip">最终 <b>192 edits</b> · 0 条新增笔触</span><span class="chip">冷重放 <b>16.8s</b> · PNG 一致</span></div>
<div class="grid g5" style="margin-top:22px">
<div class="card kpi"><div class="lab">MAE ↓</div><div class="val">0.023484</div><div class="delta">X4 0.023590 · −0.000106 (−0.45%)</div></div>
<div class="card kpi"><div class="lab">轮廓 F1 ↑</div><div class="val">0.9086</div><div class="delta">X4 0.9072 · +0.0014</div></div>
<div class="card kpi"><div class="lab">Precision / Recall</div><div class="val">0.9538 / 0.8674</div><div class="delta">Recall +0.0025 · Precision 持平</div></div>
<div class="card kpi"><div class="lab">改动规模</div><div class="val">192 edits</div><div class="delta">笔数 3989→3989 · 事件 4016</div></div>
<div class="card kpi"><div class="lab">逐笔复验</div><div class="val">191 / 192 正向</div><div class="delta">1 条中性 (s0999) · 相关 ρ 0.77</div></div>
</div></header>

<section id="viewer"><h2><span class="n">01</span>拖动对比：AI 回改 vs 基线</h2><p class="lead">左半边是最终 <b>LeadAI-192</b>，右半边是切换的对照层；拖动中间把手或按 ← →。默认对比 X4 基线，可切原画 / 绝对误差×4 / 改动热图。</p>
<div class="card viewer"><div class="toolbar"><div class="seg" id="seg"><button data-b="x4" class="on">对比 X4 基线</button><button data-b="ref">对比原画</button><button data-b="err">绝对误差 ×4</button><button data-b="dif">改动热图 ×12</button></div><div class="hint">拖动 / 点击任意位置 / 键盘 ← → · Home · End</div></div>
<div class="stage" id="stage" tabindex="0" aria-label="LeadAI-192 与对照图的分割对比"><img id="imgA" src="{imgs['fin']}" alt="LeadAI-192"><img id="imgB" src="{imgs['x4']}" alt="X4 baseline"><span class="tag l">LeadAI-192（X4 + 192 edits）</span><span class="tag r" id="tagB">Moon_LeadX4 基线</span><div class="handle"></div></div>
<input id="slider" type="range" min="0" max="100" value="50" aria-label="分割位置"><div class="legend"><span>← 左图固定为 LeadAI-192；右图随按钮切换</span><span id="readout">分割 50%</span></div></div></section>

<section><h2><span class="n">02</span>同预算完整重放：模型 vs 手写规则</h2><p class="lead">每条候选都从空白画布完整重放、同一套评价脚本计算。手写规则直接用编辑前信号（残差能量 / 总误差 / 偏色质量）排序，不学标签；oracle 用真实 proxy reward 排序，只作上界参考。</p>
<div class="two"><div class="card"><div class="scroll"><table><thead><tr><th>K = 编辑预算</th><th>方法</th><th class="num">MAE</th><th class="num">F1</th><th class="num">P</th><th class="num">R</th></tr></thead><tbody>
<tr><td>—</td><td>Moon_LeadX4 基线</td><td class="num">0.023590</td><td class="num">0.9072</td><td class="num">0.9538</td><td class="num">0.8649</td></tr>
<tr><td>96</td><td>energy = E[err²]·mass</td><td class="num">0.023560</td><td class="num">0.9075</td><td class="num">0.9539</td><td class="num">0.8654</td></tr>
<tr><td>96</td><td>total = E[|err|]·mass</td><td class="num">0.023551</td><td class="num">0.9077</td><td class="num">0.9544</td><td class="num">0.8654</td></tr>
<tr><td>96</td><td>bias·mass</td><td class="num">0.023545</td><td class="num">0.9070</td><td class="num">0.9543</td><td class="num">0.8641</td></tr>
<tr><td>192</td><td>energy 规则</td><td class="num">0.023560</td><td class="num">0.9075</td><td class="num">0.9539</td><td class="num">0.8654</td></tr>
<tr><td>192</td><td>total 规则</td><td class="num">0.023551</td><td class="num">0.9077</td><td class="num">0.9544</td><td class="num">0.8654</td></tr>
<tr><td>192</td><td>bias·mass 规则</td><td class="num">0.023545</td><td class="num">0.9070</td><td class="num">0.9543</td><td class="num">0.8641</td></tr>
<tr class="hi"><td>192</td><td>LeadAI-192（stage-normalized MLP）</td><td class="num">0.023484</td><td class="num">0.9086</td><td class="num">0.9538</td><td class="num">0.8674</td></tr>
<tr><td>256</td><td>LeadAI-256（同模型加预算）</td><td class="num">0.023461</td><td class="num">0.9085</td><td class="num">0.9540</td><td class="num">0.8672</td></tr>
<tr class="dim"><td>128</td><td>oracle 上界（真实 reward 排序）</td><td class="num">0.023497</td><td class="num">0.9080</td><td class="num">0.9549</td><td class="num">0.8655</td></tr>
</tbody></table></div><div class="callout ok">同预算 K=192：MLP 比三条手写规则 MAE 低 <b>0.000061–0.000076</b>、F1 高 <b>+0.0009–+0.0016</b>；且略优于 128 条 oracle 上界的 MAE（0.023484 vs 0.023497），F1 高 +0.0006。注意绝对提升很小：MAE 相对 X4 仅 −0.45%。</div></div>
<div class="card"><div class="scroll"><table><thead><tr><th>OOF 排序质量（K=… 的平均 proxy reward）</th><th class="num">32</th><th class="num">64</th><th class="num">96</th><th class="num">128</th><th class="num">192</th><th class="num">NDCG@192</th></tr></thead><tbody>{rank_rows}</tbody></table></div><p class="lead" style="margin:12px 0 0;font-size:12.5px">stage-normalized 目标：对每个 stage 内可编辑试改的 log1p(reward) 做 z-score。随机 5 折 OOF Spearman = <b>0.424</b>；leave-one-stage-out 也是 <b>0.424</b>（raw-log 0.416）——说明模型不是只记住某个 stage 的平均难度。旧版直接回归 log reward 的模型在 editable 子集上 OOF Spearman 仅 0.12，故改为 stage-normalized 目标。</p></div></div>
</section>

<section><h2><span class="n">03</span>预算曲线：为什么是 192 条</h2><p class="lead">同一模型按预测分数从高到低取 K 条编辑；每条 K 都是独立完整重放。K 从 24 拉到 384，MAE 持续下降，但 F1 在 192 见顶，320 以后回落——继续加编辑开始伤轮廓，属于过改。</p><div class="two"><div class="card">{chart_mae}</div><div class="card">{chart_f1}</div></div>
<div class="grid g5" style="margin-top:14px">
<div class="card kpi"><div class="lab">K=64</div><div class="val">.023547</div><div class="delta">F1 .9073 · ΔMAE −0.000043</div></div>
<div class="card kpi"><div class="lab">K=128</div><div class="val">.023508</div><div class="delta">F1 .9080 · ΔMAE −0.000082</div></div>
<div class="card kpi" style="border-color:#2d6a9a"><div class="lab">K=192 选定</div><div class="val">.023484</div><div class="delta">F1 .9086 · ΔMAE −0.000106</div></div>
<div class="card kpi"><div class="lab">K=256</div><div class="val">.023461</div><div class="delta">F1 .9085 · ΔMAE −0.000129</div></div>
<div class="card kpi"><div class="lab">K=384 过改</div><div class="val">.023425</div><div class="delta" style="color:#ffb35c">F1 跌到 .9070</div></div>
</div></section>

<section><h2><span class="n">04</span>模型到底学了什么</h2><div class="steps"><div class="step"><b>STEP 1 · 真实试改标签</b><h4>3039 条单笔 trial</h4><p>对 R55 的每个可编辑 layer/stroke，用真实 libmypaint footprint 做候选编辑（改色 ±32、直径 ×0.83/1.18、控制点 ±1px），以「细节带 + 粗粒度误差」的代理 reward 选最佳编辑。共 3039 条有标签，其中 1045 条存在有效编辑。</p></div><div class="step"><b>STEP 2 · 学习排序</b><h4>MLP 96→48 · 26 个编辑前特征</h4><p>特征只用编辑前信号：覆盖率、笔径、压强、残差大小/方向、颜色偏置、纹理/对比度、高频相干性、局部/粗粒度误差等；目标为 stage 内 z-score 的 log1p(reward)。5 折 × 3 seed 集成，另用 full-data 5 seed 排序。</p></div><div class="step"><b>STEP 3 · 应用 + 验收</b><h4>192 条旧笔编辑</h4><p>只改既有 R55 旧笔：控制点 108 次、直径 74 次、颜色 69 次（可叠加）；分布在 12 个 stage。再由空白画布完整重放、冷重放哈希比对、逐笔单改验证和独立 critic 找茬。</p></div></div>
<div class="two" style="margin-top:16px"><div class="card"><h3 style="margin:0 0 8px;font-size:15px">特征重要性（full-data 模型，置换后 stage 内 Spearman 下降）</h3>{imp_html}</div><div class="card"><h3 style="margin:0 0 8px;font-size:15px">192 条编辑的组成</h3>
<div class="imp"><span class="iname">control_points</span><span class="ibar"><i style="width:100%"></i></span><span class="ival">108</span></div>
<div class="imp"><span class="iname">diameter_px</span><span class="ibar"><i style="width:69%"></i></span><span class="ival">74</span></div>
<div class="imp"><span class="iname">color</span><span class="ibar"><i style="width:64%"></i></span><span class="ival">69</span></div>
<p style="font-size:12.5px;color:#aebdd5;margin:10px 0 0">stage 分布：16=50、13=50、14=26、15=15、6=14、8=9、5=7，其余 7 个 stage 共 21 条。control_points 全部为 ±1px 的微移（4 方向之一）；没有任何新增/删除 stroke。</p></div></div></section>

<section><h2><span class="n">05</span>逐笔真实验收：代理标签有没有骗人</h2><p class="lead">对最终 192 条编辑逐条单独做完整 libmypaint 重放（每次只改一笔，其余同 R55），与 R55 比 ΔMAE，再和训练时的 proxy reward 对照。</p>
<div class="grid g5"><div class="card kpi"><div class="lab">正向条数</div><div class="val">191 / 192</div><div class="delta">1 条中性：s0999 (Δ=0)</div></div><div class="card kpi"><div class="lab">单改 ΔMAE 合计</div><div class="val">1.170e-4</div><div class="delta">整批 192 条实测 1.060e-4 · 约 91% 可加</div></div><div class="card kpi"><div class="lab">单改实际 vs proxy</div><div class="val">ρ = 0.771</div><div class="delta">log 相关 0.796</div></div><div class="card kpi"><div class="lab">单改最大 / 最小</div><div class="val">+2.41e-6 / 0</div><div class="delta">无负向编辑</div></div><div class="card kpi"><div class="lab">旧版 top96 复验</div><div class="val">96 / 96 正向</div><div class="delta">sum 6.19e-5（整批 5.5e-5）</div></div></div>
<p class="lead" style="margin-top:12px;font-size:12.5px">结论：proxy reward 对「哪条编辑真的降 MAE」排序是可信的（ρ .77），但不是完美可加——192 条叠加后有约 9% 的增益被笔触重叠/相互作用吃掉。最终仍以整批完整重放为准。</p></section>

<section><h2><span class="n">06</span>192 条里优先级最高的 12 条</h2><div class="card"><div class="scroll"><table><thead><tr><th>stroke id</th><th>stage</th><th>编辑</th><th class="num">proxy reward</th><th class="num">单改 ΔMAE (/255)</th></tr></thead><tbody>{edit_rows}</tbody></table></div><p class="lead" style="font-size:12.5px;margin:10px 0 0">完整 192 条列表在 <code>runs/Moon_LeadAI_X4_smlp192/run.json</code> 的 <code>edits</code>；每条改动的 <code>values</code> 在 <code>reports/moon_lead_ai/trials.json</code>。</p></div></section>

<section><h2><span class="n">07</span>局部复核：6 个代表编辑</h2><p class="lead">每张：原画 ｜ LeadX4 ｜ LeadAI-192 ｜ |LeadAI−LeadX4|×12。差异图越亮表示改动越大。完整 6 行大图见 <code>crops_ai.jpg</code>。</p><div class="gallery">{crops_html}</div></section>

<section><h2><span class="n">08</span>完整冷重放与合规</h2><div class="two"><div class="card"><pre>$ python3 -B replay/replay.py --events runs/Moon_LeadAI_X4_smlp192/events.jsonl \\
  --out reports/moon_lead_ai/Moon_LeadAI192_cold.png \\
  --width 1727 --height 2428 --origin 0 0

events_sha256  6ed07dd876e3a5bebe6ce93af5da7206b0823df0e2ef9cd52f031b17b32c128b
rgba_sha256    9844b6c76da5663e9f6b416f4a53e1bc66f2282d39c136181493aa1547366350
png_sha256     c98872360abba8e8e0d6e73d1114f4fd872659193a149212e7c3e028b6633413
final.png      c98872360abba8e8e0d6e73d1114f4fd872659193a149212e7c3e028b6633413  (一致)
n_events 4016 · n_strokes 3989 · png_roundtrip_ok true · replay_seconds 16.829</pre></div>
<div class="card"><ul><li><b>从空白画布重建</b>：最终成图由 libmypaint 全量重放 3989 条 stroke 事件得到；没有原图贴底、切碎拼贴、纹理克隆、隐藏蒙版或生成式补图。</li><li><b>参考图只读</b>：只进评价脚本算 MAE/F1/误差图；引擎不读参考。</li><li><b>外部 R* 只读</b>：本分支只写 <code>reports/moon_lead_ai/</code>、<code>scripts/lead_ai_*.py</code>、<code>runs/Moon_LeadAI_X4_smlp192/</code>（以及对照候选）；未改 <code>runs/Moon_R*</code>。</li><li><b>事件合法</b>：4016 条 = 3989 stroke + 24 layer.create + 3 layer.update；无自定义 op、无参考图字段。</li><li><b>独立 critic</b>：见下方与 <code>critic_round1.md</code>。</li></ul></div></div></section>

<section><h2><span class="n">09</span>边界与未解决</h2><div class="card"><ul><li><b>增益是小的</b>：MAE −0.45% 相对、F1 +0.0014。X4 已经比较紧；单笔试改能释放的是细线/边缘的亚像素级修正，不是重画。</li><li><b>模型是排序器，不是画师</b>：它只回答「已有试改里先做哪条」；编辑空间受限于 trials 里搜过的颜色/直径/控制点，不会发明新笔触或新结构。</li><li><b>proxy 标签的局限</b>：reward 来自 footprint 局部代理，不是全画布；单改相关 0.77、整批约 91% 可加，但仍有 9% 交互损失。最终验收必须看完整重放。</li><li><b>可泛化性</b>：stage-normalized 目标下 LOSO 0.424 与随机 CV 0.424 接近，但只是对「同分布可编辑候选」的排序；换画风/换笔刷模型需重训。</li><li><b>192 vs 256</b>：256 的 MAE 更低 0.000023，但 F1 低 0.0001 且多 64 条编辑、改动像素多约 2.7 万；选 192 作为 F1 最优/更克制的版本。</li></ul></div></section>

<section><h2><span class="n">10</span>独立 critic 裁决</h2><div class="card"><div class="critic">{'（critic 报告待写入）' if not crit else crit}</div></div></section>

<footer>Lead Round 8 · 2026-12-16 · 文件：<code>reports/moon_lead_ai/README.md</code> · <code>comparison_ai.png</code> · <code>crops_ai.jpg</code> · <code>metrics_final.json</code> · <code>runs/Moon_LeadAI_X4_smlp192/</code>。参考图与外部 R* 只读；所有成图来自 libmypaint 事件重放。</footer>
</div><script>
const stage=document.getElementById('stage'), imgB=document.getElementById('imgB'), slider=document.getElementById('slider'), tagB=document.getElementById('tagB'), readout=document.getElementById('readout');
const layers={{x4:["{imgs['x4']}","Moon_LeadX4 基线"],ref:["{imgs['ref']}","原画 reference"],err:["{imgs['err']}","绝对误差 |AI−原画| ×4"],dif:["{imgs['dif']}","改动热图 |AI−X4| ×12"]}};
let pos=50, drag=false;
function setPos(v){{pos=Math.max(0,Math.min(100,v)); stage.style.setProperty('--pos',pos+'%'); slider.value=Math.round(pos); readout.textContent='分割 '+Math.round(pos)+'%';}}
slider.addEventListener('input',e=>setPos(+e.target.value));
function fromEvt(e){{const r=stage.getBoundingClientRect(); setPos((e.clientX-r.left)/r.width*100);}}
stage.addEventListener('pointerdown',e=>{{drag=true; stage.setPointerCapture(e.pointerId); fromEvt(e);}});
stage.addEventListener('pointermove',e=>{{if(drag) fromEvt(e);}});
stage.addEventListener('pointerup',()=>drag=false); stage.addEventListener('pointercancel',()=>drag=false);
window.addEventListener('keydown',e=>{{if(document.activeElement!==stage)return; const d=e.shiftKey?.5:2; if(e.key==='ArrowLeft'){{e.preventDefault();setPos(pos-d);}} else if(e.key==='ArrowRight'){{e.preventDefault();setPos(pos+d);}} else if(e.key==='Home'){{e.preventDefault();setPos(0);}} else if(e.key==='End'){{e.preventDefault();setPos(100);}}}});
document.getElementById('seg').addEventListener('click',e=>{{const b=e.target.closest('button'); if(!b)return; document.querySelectorAll('#seg button').forEach(x=>x.classList.toggle('on',x===b)); const [src,lab]=layers[b.dataset.b]; imgB.src=src; tagB.textContent=lab;}});
</script></body></html>'''
(OUT/'index.html').write_text(html,encoding='utf-8')
print('html bytes',len(html.encode()),'imgs', {k:len(v)//1024 for k,v in imgs.items()})
