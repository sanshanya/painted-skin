# 皮肤柔化与带色笔

## 读图

本轮基线是 Moon_R66。打开 [局部验收页](../reports/moon_skin/brush/index.html) 可对比原画、试验分支和 R67。[整幅画面](../reports/moon_skin/brush/full.html) 以原始尺寸提供缩放。图中颜色和亮度按 0 至 255 统计，数值反映同一幅画的局部拟合结果，不能反推原作者的笔刷设置。

## 画笔接口

沿用原有的 stroke 事件、图层、点位、压力与毫秒时间。颜料画笔可选传 hardness，范围 0 至 1，省略时完全沿用原预设。原有五支笔的预设文件与校验值保持不变。

新增工具在 src/mixing.py 注册，原生笔尖在 src/native/paint_adapter.c 内执行。混色与柔化均使用同一图层中已经画出的预乘 RGBA，沿轨迹逐点更新。两者都不接受指定颜色、外部像素或自定义蒙版。每个笔尖先读取当前区域，再写入本次结果。重复经过会继续混合。开启图层 alpha_lock 时保留原透明度。

| 参数 | 范围与作用 |
|---|---|
| preset | blur 进行局部柔化，smudge 沿轨迹从笔尖后方带入颜料 |
| diameter_px | 2 至 200，控制笔尖直径 |
| strength | 0 至 1，结合压力和行程计算每次混合量 |
| hardness | 可选，0 至 1，默认 0.15，控制笔尖中心到边缘的衰减 |
| blur_radius_px | 仅 blur 使用，单次高斯核的标准差，最小 0.35，最大为 16 与笔尖半径中的较小值 |
| drag_px | 仅 smudge 使用，沿轨迹反方向的取样距离，最小 1，最大为 16 与笔尖半径中的较小值 |

混色笔采用短距离带色，未模拟颜料储量或干湿变化。连续移动才有作用。回放速度不改变覆盖量。混色依赖先前笔触，修改前序颜料后须重放受影响的图层。只用孤立笔触透明度估算贡献的旧工具不适用于混色笔。正式验收用完整重放。

## 试验与选笔

- A 沿用 R66。
- B 仅调整早期硬度。
- C 完成后回到原图层局部柔化。
- D 修改早期硬度并在对应笔画后立即柔化，然后重放后续内容。
- E 尝试短距离顺向带色。
- 另有一次删五笔试验。用这一版本对照时注意它包含其他调整，观察删笔本身应对比同目录的 pick.png 与 lean.png。
- R67 逐区选用不同处理。斜前臂额外微调一笔颜色。下巴只改硬度，颈带附近保留原画法。未采用混色和删笔试验。

斜前臂的 66 条截线与之前模拟阶段一致。第 6 至 34 号样点量阴影，第 41 至 53 号样点量外轮廓，均从零编号。局部窗口包含相邻物体，表格与截线统计的数值不应直接比较。当前版本阴影截线更接近原画，紧邻的外轮廓有小幅退步。所有测量都来自同一参考图。

## 重现

在项目根目录运行下列命令。前两步检查原生画笔和测试，随后两步重新渲染试验，最后一步根据已归档的 R67 和试验生成报告。只想回放 R67 时可直接使用下方的独立回放命令。

```sh
bash scripts/build_adapter.sh
python3 -B -m unittest discover -s tests
python3 -B scripts/moon_skin_trials.py
python3 -B scripts/moon_skin_render.py
python3 -B scripts/moon_skin_review.py
```

```sh
python3 -B replay/brush_only.py reports/moon_brush/R67/controls.jsonl /tmp/moon-R67-replay.png
cmp /tmp/moon-R67-replay.png runs/Moon_R67/final.png
```

重放只依赖引擎、预设、原生库和画笔记录。用于初次登记实验分支的脚本是 scripts/moon_skin_finish.py。已归档计划见 [R67 笔画修改](../runs/Moon_R67/plan.json)。
