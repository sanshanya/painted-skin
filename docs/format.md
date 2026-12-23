# 画稿格式与修改计划

[项目入口](../README.md) · [示例事件](../examples/harbor/events.jsonl) · [示例计划](../examples/harbor/finish.json)

## 画布和事件

一个最小项目只包含两个 UTF-8 文件。画布左上角为原点，横轴向右，纵轴向下。画布创建时完全透明。

**canvas.json** 保存格式版本和像素尺寸。每边取 1 至 65,535 的整数。这个范围只描述输入格式，可用内存决定实际能打开多大的多层项目。画布每层都需要分配像素缓冲。

```json
{"format":1,"width":640,"height":400}
```

**events.jsonl** 每行一个对象，按文件顺序执行。以下四行可以独立构成一个画稿。

```jsonl
{"op":"layer.create","id":"base","layer":"paint","stage":"铺色"}
{"op":"stroke","id":"ground","layer":"paint","stage":"铺色","preset":"flat","aspect_ratio":1,"diameter_px":610,"hardness":1,"color":"#152E43","control_points":[[-350,200,1],[325,202,1],[990,200,1]]}
{"op":"layer.create","id":"top","layer":"rim","stage":"反光"}
{"op":"stroke","id":"rim-1","layer":"rim","stage":"反光","intent":"窄光在转面处收细","preset":"taper","diameter_px":16,"color":"#F8CF89","control_points":[[66,264,0.1],[272,101,0.89],[546,200,0.18]]}
```

- 事件 `id` 在同一画稿中唯一。图层名由 `layer` 指定，绘制前要创建该层。后创建的图层叠在上方。可以在后期继续落笔到较早的图层。
- `stage` 记录工作阶段，省略时使用 `paint`。`intent` 可描述落笔目的。两者仅供检查，不交给画笔。连续同名阶段产生一张快照，重新进入旧阶段会再保存一张。
- `owner` 仅用于笔画，可省略。用斜线分隔物件和部件，例如 `团扇/红穗/亮面`。每段使用可打印文本，不能留空、首尾带空格或为 `.`、`..`。归属保留在画稿和笔序表，编译时从画笔输入中移除。详见[起稿拆分与遮挡检查](objects.md)。
- `layer.create`、`layer.update` 可设置 `visible`、`opacity`、`alpha_lock`、`clip_to_below`。受限重放使用普通颜料层和 normal 混合，不接收外部蒙版和图片。
- `stroke` 需要画笔、直径与控制点。颜料笔和橡皮还需要 `color`，格式为 `#RRGGBB`。橡皮的颜色不代表新涂入的颜料。

## 笔画参数

| 字段 | 范围和作用 |
|---|---|
| `preset` | pencil、flat、taper、airbrush、eraser、blur、smudge |
| `control_points` | 2 到 24 个控制点。一笔统一用 `[x,y,压力]` 或 `[x,y,压力,毫秒]`。压力 0.001 至 1。显式时间从 0 严格递增 |
| `diameter_px` | 普通笔为 1 至 800，混色工具为 2 至 200。实际宽度随压感和笔刷曲线变化 |
| `opacity`、`flow` | 普通笔为 0 至 1，默认 1 |
| `hardness` | 0 至 1，省略时沿用工具设定 |
| [`edge_profile`](linework.md#沿同一笔控制边缘) | 可选的 2 至 12 个 `[路程占比,硬度,不透明度倍率]`，各值在 0 至 1 内。占比从 0 严格递增到 1。限 pencil、flat、taper 和 airbrush |
| `sample_step_px` | 0.5 至 12，默认 2。用于从控制点还原样本 |
| `aspect_ratio`、`dab_angle_deg` | 笔尖长宽比 1 至 10，角度 0 至 180 度 |
| `dabs_per_actual_radius` | 仅 airbrush，1 至 12 |
| `strength` | blur 与 smudge 必填，0 至 1。混色工具不接受颜色、流量或不透明度 |
| `blur_radius_px` / `drag_px` | blur 半径至少 0.35，smudge 拖动至少 1，上限均为笔尖半径与 16 中较小的值 |

程序补全相对时间并重新计算笔画间隔，不接收预制采样数组或绝对时间。检查还覆盖异常密集的控制点、瞬移、重复平移图案和密集微点。详见 [brush_limits.py](../src/brush_limits.py)。这些规则用于约束动作和可复现性，不能证明作品的创作身份。

## 按稳定 ID 修改旧笔

`revise` 顺序执行 JSON 数组中的操作，验证后写入全新的项目目录。以下计划针对上面的四行画稿。

```json
[
  {"op":"patch","id":"rim-1","values":{"diameter_px":9,"opacity":0.82}},
  {"op":"insert","after":"top","event":{"op":"stroke","id":"halo","stage":"反光","layer":"rim","preset":"airbrush","diameter_px":75,"color":"#F19B68","opacity":0.4,"control_points":[[90,250,0.1],[268,106,0.9],[532,193,0.18]]}}
]
```

| 操作 | 规则 |
|---|---|
| `patch` | 用 `values` 替换所选字段，保留 ID 和操作类型。修改轨迹时替换整段控制点 |
| `insert` | 在 `after` 指定的事件之后插入完整 `event`，使用新 ID。可插入新图层 |
| `move` | 将 `id` 指向的事件移到 `after` 之后，图层与阶段保持原值 |
| `delete` | 移除 `id` 指向的事件。最终序列中每一笔仍须有已创建的图层 |

`after` 取 null 表示首位。多次紧跟同一锚点插入会把较晚插入的事件放到更靠前的位置。需要连续排列时用上一条新增 ID 作下一个锚点。

每个版本保留完整画稿、`plan.json` 和父目录两个输入文件的 SHA-256。复制画稿时无需携带父目录。要分叉就从原目录再运行一次 `revise`。只想观察中途状态可使用 `render --until`。试撤笔可使用 `--omit`，它保留其他笔画的时序，不改原稿。

## 怎样读输出

`order.csv` 列出实际执行的笔画，包括之后被隐藏或覆盖的笔。提笔距离取同阶段、同层上一次落笔的末点到这次起点的欧式距离。该组合的首笔留空。

`audit.json` 的 `rendered` 是这次执行的笔数，`full_score` 统计完整输入，即使用了 `--until` 或 `--omit` 也一样。执行笔数无法说明有多少笔各自改变最终 RGB。测量后一项需要逐笔做完整撤笔对照。
