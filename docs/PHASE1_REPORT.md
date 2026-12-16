# 第一阶段报告 ｜ M0 笔刷与确定性重放 + M1 手/腕/前臂/白褶袖口局部教学实验

**阶段**：第一阶段（M0–M1 局部原型）　**日期**：2026-12-16（Asia/Hong_Kong）　**负责人**：Lead（画画 Agent / 协调者）
**计划依据**：[`PHASE1_PLAN.md`](../PHASE1_PLAN.md)　**环境**：[`docs/ENVIRONMENT.md`](ENVIRONMENT.md)　**执行日志**：[`docs/EXECUTION_LOG.md`](EXECUTION_LOG.md)
**交付索引**：[`manifest.json`](../manifest.json)（全部 SHA-256/大小/版本）　**教学视频**：[`lesson.mp4`](../lesson.mp4)　**对照视频**：[`comparison_A.mp4`](../comparison_A.mp4)（B0 vs A，教学推荐）／[`comparison.mp4`](../comparison.mp4)（B0 vs AB，时间效率候选）　**教学脚本**：[`lesson.md`](../lesson.md)

---

## 0. 首页必读：参考图与提案默认案例不一致

| 项 | 提案 / 01 的默认示例 | 本次实际随附 |
|---|---|---|
| 文件名 | `149628477_p0.jpg` | **`124539880_p0.jpg`** |
| 尺寸 / 字节 | — | **1727×2428** RGB JPEG，658,188 bytes（归一化副本） |
| SHA-256 | — | `b7a2c6a98cbfbd9a3e95fac1e6b69a3f9e1f5e5a6389c28bc6a38bb8e447bb39` |
| 场景 | 低机位、亮天空、逆光银发人物、**摩天轮**、花束、前景暗草、钢架 | **深靛蓝暗场；银蓝发人物着白色荷叶边兜帽/礼服；右手抬起伸向青蓝发光蝴蝶；左下另一只蝴蝶；右侧冷白蝶饰。无摩天轮、无天空、无花束、无钢架、无暗草。** |

**处理决定**：以实际附件为准，弃用默认场景锚点；按 `01_Painting_Guide.md`「换图时重建锚点、保护区、阶段目标」重建局部目标，
详见 [`reference/analysis/REBUILD_NOTES.md`](../reference/analysis/REBUILD_NOTES.md)、[`anchors.json`](../reference/analysis/anchors.json)、[`palette.json`](../reference/analysis/palette.json)。
**如果用户本意是 `149628477_p0.jpg`（摩天轮图），则 M1 的画面、锚点、指标、视频、审查结论全部须重做**；引擎、预设、重放、A/B 机制可复用。本报告所有 M1 结论仅对实际附件 `124539880_p0.jpg` 的局部视口负责。

**最终审查结论（先看）**：两位独立上下文审查者——**对齐审查 PASS**（confidence 0.80）、**细节审查 REVISE**（confidence 0.82）。合并：**M0 通过；M1 工程、重放、保护门、教学视频成立；G3 视觉硬门槛未通过，整体 REVISE**。细节 major 发现 F1–F4（前臂/腕透视、四指与指甲/拇指/掌比例、蝴蝶形体、袖口褶边/滚边/发丝）属结构级重画，本轮未修；F5（T 归因与推荐口径）已改：**教学推荐 A**，AB 为时间效率研究候选。逐项处置见 §6。

**本阶段范围（再次明示）**：只做 **M0–M1 局部原型**——离线画布 + libmypaint 适配 + 五预设校准 + 冷重放一致（M0）；实际参考图中「抬手、腕、前臂、白色褶边袖口」局部的 B0 初稿、A/B/AB 优化实验、双审、可暂停逐笔教学视频与并排对照（M1）。
**不做**：整图 1727×2428 八阶段成图、整图 R0/Q、全局 60 候选搜索、真人学习者试验、照片级写实重画。

---

## 1. 结论摘要（先看结果）

1. **M0 通过**：14 项单元测试通过；两个独立进程（`PYTHONHASHSEED=0/1`）冷重放 RGBA 完全一致，PNG 字节一致；`runs/B0/final.png` 与冷重放 PNG 字节一致（`replay/report.json`）。五预设校准页与自测图已生成。
2. **B0 完成（但细节审查 REVISE）**：局部 647×1410（原图 `x=1080..1727, y=120..1530`），**280 笔 / 13 图层 / 14 章**，采样时间轴 **241.158s**，由空白画布冷重放得到；事件流**仅使用 flat（106 笔）+ taper（174 笔）**。风格化手绘研究：手、腕、前臂、白褶袖口、青蓝蝴蝶、发缘、冷白蝶饰均已成形；**不是照片级临摹**。细节审查认定前臂/腕透视、四指圆柱化与甲片偏转、拇指短平、掌偏宽、蝴蝶读成蓝花、袖口褶边偏软等属 major（详见 §4.4、§6）。
3. **A/B/AB 均实跑**：
   - **A 删并笔（教学推荐）**：N 280→272，K 1119→1103，L 58,018.9→52,357.2px，T 400,425→389,253ms（−2.8%）；最大保护区 MAE 0.000040，锚点增量 0.007px；画面几乎不变、不加速，最适合作教学版。
   - **B 轨迹重拟合（单独不合格）**：N 280 不变；K→1097（−2.0%），L 58,019.1px 持平，T→372,416ms（−7.0%，其中 96.5% 来自控制点时间 ×0.88 的全局压缩，RDP 仅 −990ms/3.5%）；最大保护区 MAE 0.001518，锚点增量 0.937px；保护门通过，但 N 未减，`verification_report.json` 的 `gates.B.action_gate=false`。
   - **AB 组合（时间效率研究候选）**：N→**272**（−8 笔），K→**1081**（−3.4%），L→**52,357.5px**（−9.8%），T→**362,116ms**（−9.6%）；全图 RGB MAE 0.000911、缩略灰度 MAE 0.000954、最大保护区 MAE 0.001529（手部）、最大锚点增量 0.937px；保护门通过。相对 A 无 N/L 额外收益，笔速均值 +13.6%、压感最大速率 +6.9%、min dt 9→8ms，最大 ROI MAE 约为 A 的 38 倍；**不作教学首选**。
   - 更激进 B 候选（eps 0.8/1.2/1.5）**因 ROI MAE 0.002041/0.003302/0.004952 > 0.002 被拒**（锚点 1.503px 未超 1.55px；eps=1.5 全图 0.002095 也超），见 `frontier.csv`；`frontier.csv` 共 12 行（B0 + 11 个候选，6 个 eps 档）；**未做 60 候选全局搜索**。
4. **双审**：**对齐审查 PASS（0.80）**，**细节审查 REVISE（0.82）**；合并 **G3 未通过、整体 REVISE**（M0 通过；重放/保护门/视频成立；F1–F4 结构级艺术问题未修）。结论见 §6 与 [`reviews/alignment_review.json`](../reviews/alignment_review.json)、[`reviews/detail_review.json`](../reviews/detail_review.json)。**主 Agent 不代写、不改写 verdict**；F5 等文档/推荐口径已修，F1–F4 未修项如实列出。
5. **教学视频**：`lesson.mp4` 1080×1920@30fps、7,236 帧、约 241.2s、libx264 yuv420p faststart；每帧从空白图层表面按事件样本增量绘制，HUD 独立叠加（章名、笔号/280、色块、图层、预设、压感、速度、方向箭头、独立准星光标、当前笔意图、时间/进度）。`comparison_A.mp4`（B0 vs A，教学推荐）与 `comparison.mp4`（B0 vs AB，时间效率候选）均 1920×1080@30fps、12.4s，三栏并排（B0 | 变体 | 绝对差 ×22，面板 413×900），8.2–10.0s 腕部转折暂停 1.8s。视频规格与哈希见 [`manifest.json`](../manifest.json) 与 §7。
6. **验证**：`scripts/verify_phase1.py` 一键重跑单测、两次冷重放、变体重放、指标一致性、视频 ffprobe、末帧校验、审查索引；结果见 [`verification_report.json`](../verification_report.json) 与 §7。

---

## 2. 范围、目标与验收门（G0–G5 对账）

| 门 | 计划要求 | 实际结果 | 状态 |
|---|---|---|---|
| G0 | 环境、后端、预设、随机源、合成冻结 | 环境/哈希见 `docs/ENVIRONMENT.md`、`manifest.json`；libmypaint 1.6.1_1 dylib SHA-256 `472ad88a…41c4cb`；五预设 + index 哈希；seed 20261216 | **通过** |
| G1 | 五预设校准与 M0 自测通过 | `calibration/calibration_sheet.png`（1600×1260）、`m0_self_test.png`、`m0_report.json`；pencil/taper/flat/airbrush/eraser 响应实测见 §3.2 | **通过** |
| G2 | 从空白冷重放两次逐字节一致 | 两进程 RGBA SHA-256 `5528fe31…b81941c5` 相同；PNG 字节相同且与 B0 `final.png` 相同；events SHA-256 `6a043633…54c10b`；replay 0.72/0.67s | **通过** |
| G3 | 局部 B0 完成并双审通过 | B0 280 笔/13 层/14 章/241.158s，冷重放通过；**对齐 PASS / 细节 REVISE → 双审未同时通过；F1–F4 结构级艺术问题未修**（§6） | **未通过（REVISE）** |
| G4 | A/B/AB 三组实跑，至少一个合格方案 N 少 ≥1 且无动作难度明显回退 | A/B/AB 均实跑；**A 与 AB 过全部门**（A：N −8、K −1.4%、L −9.8%、T −2.8%、最大 ROI MAE 0.000040；AB：N −8、K −3.4%、L −9.8%、T −9.6%、最大 ROI MAE 0.001529）；**B 单独 N 未减、仅过保护门**（`gates.B.action_gate=false`）；12 行前沿（B0 + 11 候选）与拒绝理由见 `frontier.csv` | **通过（教学推荐 A；AB 为时间效率研究候选）** |
| G5 | 教学与评审材料可播放、可复验 | `lesson.mp4`、`comparison.mp4`、`lesson.md`、关键帧/对照图、`replay/`、`manifest.json`、`verification_report.json`；视频规格与末帧校验见 §7 | **通过**（审查意见见 §6） |

**质量门（实验前冻结，见 PHASE1_PLAN §2.2）**：相对 B0 的宽 256 缩略灰度 MAE、全图 RGB MAE、各保护区 RGB MAE 增量各 ≤ **0.002**；单锚点增量 ≤ 视口对角线 0.1% = **1.55px**；N 至少少 1 笔，A/K/L/T 各 ≤ **110% B0**；sharp turns 与压感跳变不明显回退；教学可读性优先。

---

## 3. 输入核对、重建与 M0 系统

### 3.1 局部视口与锚点
- 视口：原图 `x=1080..1727, y=120..1530` → 局部 **647×1410**；`origin=(1080,120)`；本地坐标 = 原图坐标 − origin。
- 锚点 11 个（`reference/analysis/anchors.json`）：食指/中指/无名指/小指指尖、腕左缘、腕右缘、前臂中轴、袖口上缘、蝴蝶左翼尖、蝴蝶右翼尖、右侧白蝶饰中心；每个记录原图坐标、局部坐标、置信度、遮挡说明、B0 图像检测定位、绝对误差（诊断）与变体增量（门限）。
- 图像检测用蒙版：肤色（R>165 且 R>G+6 且 R>B+2 且 G>120）、冷白（R>215,G>210,B>215）、青蓝（G>150,B>160,G>R+25）；指尖/腕/前臂取极值或带内极值，袖口上缘取最上亮白，蝴蝶取青蓝极值，蝶饰取亮白质心。
- 锚点绝对误差（相对原作，仅诊断，**不可作保真证据**）：食指 25.0、中指 13.3、无名指 11.6、小指 31.1、腕左 30.4、腕右 12.1、前臂中轴 4.0、袖口上缘 10.1、蝴蝶左翼尖 72.3、蝴蝶右翼尖 37.7、右蝶饰中心 19.0px。**重要保留**（对齐审查 AL-06）：手工 `original_xy` 有多个并不落在命名解剖点上（如蝴蝶翼尖采样为暗蓝背景），检测器取的是色块极值而非解剖点，因此绝对误差主要反映「目标/检测器」偏差，**不能拿来说明 B0 多写实**；它只用于诊断与相对比较。**门限不是绝对误差**，而是「变体相对 B0 的增量」：A 最大 0.007px；B/AB 最大 0.937px（无名指指尖，RDP 保端点但重采样后蒙版极值略移）；其余 0–0.30px。**无锚点增量超 1.55px**。B0 的结构误差以细节审查的逐行量测（F1/F2）为准。
- 保护区（本地 xyxy）：手 `(230,240,590,910)`、前臂 `(390,900,647,1410)`、袖口 `(0,820,470,1410)`、上部发缘/蝴蝶 `(0,0,647,820)`、右侧蝶饰 `(530,500,647,800)`、背景 `(0,0,100,820)`。
- 调色板：`palette.json`（暗场 `#0d152d/#1c2946/#233259`、蓝光 `#2c3e8a/#34499a/#6b78bd`、发 `#8aaaea/#a8c9f6`、蝴蝶 `#56c3cd/#e3f8f3/#2d9be0`、肤 `#f7e3e1/#faecec/#fff0eb`、暗 `#c8a6b6/#b596a6`、线 `#75608f/#6f5b8c`、甲 `#5fa0c6/#90a0cd`、袖口 `#e1dde6/#faf2f7/#a293ab`、裙料 `#edd7da/#fce7e2`、滚边 `#1c223c/#20263e`）。
- 重建说明与镜头表：`reference/analysis/REBUILD_NOTES.md`（14 章 → 局部八阶段压缩映射、常见错误、边界）。

### 3.2 M0 笔刷与校准
- 架构：`src/native/paint_adapter.c`（clang → `libpaint_adapter.dylib`）经 ctypes 调 libmypaint 1.6.1_1；`src/engine.py` 管理图层（normal/multiply/screen/overlay 等 13 种）、opacity、clip_to_below、alpha_lock、eraser、可见性、事件重放与导出；`src/sampling.py` 冻结控制点→样本（Catmull-Rom 弧长重采样、压感 clamp、时间分段线性）；`src/paintlib.py` 提供 `Painter`、`ribbon`、`fill_polygon` 等手绘辅助；`src/presets.py` 载入预设。
- **颜色反预乘修复**：libmypaint 内部为预乘 RGBA16；导出后按 `inv_a=255/a15` 反预乘，修复早期画面发暗/发脏。这是 M0 关键修复，写入执行日志。
- 五预设（`presets/*.json`；实测 max_alpha / 线宽）：
  | 预设 | 角色 | 关键参数 | 实测 |
  |---|---|---|---|
  | `pencil` | 小直径硬边、压力调透明度 | hardness 0.9 左右、小半径 | max_alpha 216；线宽约 6px |
  | `taper` | 压力调半径、低压收尖 | 半径随压力显著变化 | max_alpha 251；Ø15 时约 22px |
  | `flat` | 椭圆笔尖、方向/扁比、稳定覆盖 | 扁比 3–5、hardness 0.8、opaque 高 | max_alpha 255；Ø58 时约 68px |
  | `airbrush` | 低流量柔边、可叠色 | Ø150、opaque 0.62、hardness 0.10 | max_alpha 77（可见） |
  | `eraser` | 同轨迹协议削 alpha | eraser=1、hardness 0.82 左右 | 正常切负形 |
- 校准页：`calibration/calibration_sheet.png`（五预设 × 4 压力 × 快慢；A 弧线、B 半透明叠色、C 橡皮、D 剪贴）；`calibration/m0_self_test.png`；`calibration/m0_report.json`。`calibration/calibration_replay_seed{0,1}.png/json` 为校准事件冷重放。
- 单元测试：`python3 -m unittest tests.test_m0` → 14 项 OK（presets、sampling、adapter、canvas/layer/blend/clip/alpha_lock、event 错误、in-process replay、two-process replay）。**M0 关键修复/回退**（颜色反预乘、airbrush 不可见、fill_polygon inset、RGBA→RGB 保存错位、校准页布局重叠）见 `EXECUTION_LOG.md`。

### 3.3 冷重放
- `replay/replay.py` 只读 `events.jsonl`、预设与 libmypaint；**不读参考图**，**不读 final.png**；从空白表面重建 13 层并逐事件重放。
- `replay/report.json`：events SHA-256 `6a0436339dcbc190246f7f091892062d922efeabd719a28babbc715b7454c10b`；RGBA SHA-256 `5528fe31716cc3e31a9cb5551e48fd1b62da92a16ee810e55bf39697b81941c5`；PNG SHA-256 `b648e29d3785d1d6f2a9dd26ad1bd65e097cd068067b3b0fe91de379b61d8d66`；两 seed 相同、`png_byte_identical: true`；293 事件/280 笔；replay 0.717s / 0.672s。

---

## 4. B0 局部初稿

### 4.1 规格
- 画布 **647×1410**；视口 `[1080,120,647,1410]`；seed 20261216；**13 图层 / 293 事件（13 layer.create + 280 stroke）**；`runs/B0/events.jsonl` 约 614KB；`runs/B0/final.png` 约 863KB；采样时间轴 241.158s；14 章（见 `runs/B0/run.json`）。
- 图层（底→顶）：`bg, bg_fx, hair, butterfly, ornament, cuff, hair_front, forearm_base, skin_base, skin_shade, skin_light, details, fx`。
- 实际主用预设：flat（大形/暗场/袖口/前臂）、taper（发丝/蝴蝶/轮廓/高光/细节）；pencil/airbrush/eraser 在 M0 校准中验证，B0 事件以 flat/taper 为主（这是教学可读性与稳定性的选择；五预设均已可用）。

### 4.2 14 章结构（与 `lesson.md` 一致）
| # | 章节 | 起止 (mm:ss) | 笔数 | 图层 | 教学点 |
|---|---|---|---:|---|---|
| 01 | 观察与暗场 | 00:00–00:46 | 40 | bg, bg_fx | 9 条满铺暗场 + 5 条蓝紫光弧；低明度底与舞台光 |
| 02 | 发缘与光弧 | 00:46–01:07 | 15 | hair | 先暗团后亮丝；发丝成组、中段加压 |
| 03 | 青蓝蝴蝶与光翼 | 01:07–01:52 | 60 | butterfly | 先光后形；翼根向外缘扇形排笔、亮核、翅脉、拖尾 |
| 04 | 手后的白色蝶饰 | 01:52–02:11 | 30 | ornament | 冷白紫扇形排笔；配角亮面退后 |
| 05 | 白色褶边袖口与垂褶 | 02:11–02:35 | 23 | cuff | 薄涂裙料→压冷灰紫背折→留褶脊；深色滚边 |
| 06 | 发丝压在袖口上 | 02:35–02:47 | 10 | hair_front, cuff | 中蓝铺发束→上缘高光→下缘暗线分离；袖口反光 |
| 07 | 手部大形：掌与四指 | 02:47–02:57 | 14 | skin_base | 掌 5 宽笔；四指独立 ribbon；指根加宽融合；腕部收窄 |
| 08 | 前臂：从腕到尾 | 02:57–03:01 | 2 | forearm_base | 长扫透视，由窄到宽；右侧受光面 |
| 09 | 手与腕的明暗交界 | 03:01–03:09 | 9 | skin_shade | 指根长投影、掌中斜暗面、手背右缘反暗、拇指侧窄影；冷紫暗部 |
| 10 | 前臂明暗与腕部结构 | 03:09–03:14 | 4 | skin_shade | 左侧转折暗带、右缘内侧窄暗面、腕横纹柔影、腕部短折纹；**腕部转折暂停点** |
| 11 | 高光：手指与掌丘 | 03:14–03:20 | 7 | skin_light | 四指上缘长高光、掌丘/拇指/手背右缘提亮 |
| 12 | 前臂高光与冷反光 | 03:20–03:26 | 4 | skin_light | 中轴柔光、高光脊、右侧冷粉反光、腕骨横提亮 |
| 13 | 轮廓、指甲与细线 | 03:26–03:59 | 46 | details | 蓝紫甲面→冷白甲高光；指节折纹、掌纹、戒圈、细绳交叉 |
| 14 | 收束：冷光与蝴蝶尘 | 03:59–04:01 | 16 | fx | 冷光尘点与十字星芒；A 删去 4 个尘点 |

### 4.3 关键艺术决策
- 皮肤大形改用 **ribbon 版**：掌 5 条宽 ribbon（`#f0d4da/#f1d6dc/#f3d8dd/#f2d8dd/#f3d9df`），四指独立 ribbon（`#f3d9dd` Ø46、`#f6dfe1` Ø44、`#f5dcdf` Ø45、`#f4dbde` Ø43），指根短宽笔 `s0198–s0205` 融合；前臂 `#f4dce0` Ø138 + 右侧受光 `#f8e3e5` Ø52。
- 背景：暗场 9 笔 + 蓝光弧 7 笔；发缘提亮；白袖口冷色勾边/折线/反光；蝴蝶扇形排笔 + 亮核 + 翅脉 + 拖尾；冷白蝶饰退后；指甲拉长、指节折纹 4 条、掌纹、细绳、戒圈、光尘与星芒。
- 迭代 v1–v10：`study/preview_v*.png`（历史保留）；v5/v6 曾因宽笔叠太软、轮廓线过粗而回退；v10 冻结 B0。详见 `EXECUTION_LOG.md` §3。

### 4.4 艺术自评与已知不足（不夸大）
- **是**：四指扇形展开、食指最高/中指最左/无名指次之/小指最短的关系可读；腕部收窄、前臂长斜线成立；白袖口与深色滚边、青蓝蝴蝶、冷白蝶饰、发缘与暗场层次清楚；配色与冷暖关系一致；逐笔可教学。
- **不足**：手整体偏「管状/柔」，指节（DIP/PIP）与掌骨转折、拇指在后的重叠、掌丘体积被简化；腕部与掌根连接偏直；白袖口褶面层次仍偏图案化，部分褶线靠轮廓而非体积；蝴蝶/蝶饰为概括性排笔，不是照片级细节；轮廓与高光偶有「描边」感；画面为**风格化手绘研究**，不是照片级临摹。锚点绝对误差（食指 25px、小指 31px 等）也反映这种概括。
- 这些不足已作为审查输入；审查的具体 findings 与处理见 §6。

---

## 5. 优化实验（A 删并笔 / B 轨迹重拟合 / AB 组合）

### 5.1 设计（冻结见 PHASE1_PLAN §6.4）
- **A（删并笔）**：① 删除 4 条完全被覆盖的满铺背景竖笔 `s0015/s0017/s0019/s0021`，保留的 5 条 `s0014/s0016/s0018/s0020/s0022` 笔径 Ø360→**Ø400**（9 条满铺并作 5 条更宽扁笔）；② 删除 4 个装饰性冷光尘点 `s0280/s0282/s0284/s0285`（fx flat）。**不采用**的反例：同层同色、方向相接的短笔（星芒十字、蝶饰扇形排笔）若强行合并会引入 180° 回锋或破坏翼形，记录为反例，不伪造「短笔合并」。
- **B（轨迹重拟合）**：对每条 stroke 的控制点做**压力感知 RDP**（3D 点 `(x, y, p·12)`，时间不参与距离），容差按笔径自适应：`eps = min(30, 0.75·(20/diameter_px)^0.5)`；保留控制点时间 `t×0.88`（时间重拟合）；再 `freeze_samples(newcps, preset, sample_step_px=orig_step×1.03)` 重采样。N 不变；K、T 下降；图像变化由 MAE 门约束。**不是只改时间戳**：控制点与采样均实际变化（K 1119→1097、采样时间/步长变化、有差异图）。
- **AB**：A 的删并结果再走 B 重拟合；N 最少、K/L/T 均最低。
- **停止条件**：不设 60 候选全局搜索；`frontier.csv` 共 **12 个数据行 = B0 + 11 个候选**（A_bg_only、A_dust_only、A、B_eps0.5、B_eps0.6、B_eps0.75、B_eps0.8、B_eps1.2、B_eps1.5、B、AB；其中 B 的 eps 档共 6 个：0.5/0.6/0.75/0.8/1.2/1.5）。更激进 B 被拒的原因是 **ROI MAE 0.002041/0.003302/0.004952 > 0.002**（三者的锚点增量均为 1.503px，未超 1.55px；`eps=1.5` 的全图 RGB MAE 0.002095 也超）；停止原因：继续放大 eps 的边际 K 收益以保护门为代价，且 B 本身不减少 N。**未做 60 候选全局搜索**。

### 5.2 实测成本与误差（`metrics.csv` 原值）

| 版本 | N | A_aux | K | L (px) | D (px) | S | T (ms) | sharp | 压感最大跳变 | 全图 RGB MAE | 缩略灰度 MAE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B0 | 280 | 13 | 1119 | 58018.9 | 77818.4 | 206 | 400425 | 0 | 0.5 | 0 | 0 |
| A | 272 | 13 | 1103 | 52357.2 | 70572.9 | 202 | 389253 | 0 | 0.5 | 0.000035 | 0.000042 |
| B | 280 | 13 | 1097 | 58019.1 | 77818.4 | 206 | 372416 | 0 | 0.5 | 0.000878 | 0.000918 |
| **AB** | **272** | **13** | **1081** | **52357.5** | **70572.9** | **202** | **362116** | **0** | **0.5** | **0.000911** | **0.000954** |

**相对 B0 变化**：
| 版本 | N | K | L | T | 最大保护区 MAE | 最大锚点增量 | 门 |
|---|---:|---:|---:|---:|---:|---:|---|
| A | −8 (−2.9%) | −16 (−1.4%) | −5,661.7 (−9.8%) | −11,172ms (−2.8%) | 0.000040（门限 2.0%） | 0.007px | **保护门 PASS + 动作门 PASS → 教学推荐** |
| B | 0 | −22 (−2.0%) | +0.2 (≈0%) | −28,009ms (−7.0%) | 0.001518（门限 75.9%） | 0.937px | 保护门 PASS；**N 未减、动作门 FAIL**（单独不合格，仅作 AB 组件） |
| AB | −8 (−2.9%) | −38 (−3.4%) | −5,661.4 (−9.8%) | −38,309ms (−9.6%) | 0.001529（门限 76.5%） | 0.937px | 保护门 PASS + 动作门 PASS → **时间效率研究候选** |

> 计算口径：A 的 N 减少 8/280=2.86%；K 16/1119=1.43%；L 5661.7/58018.9=9.76%；T 11,172/400,425=2.79%。B 的 K 22/1119=1.97%、T 28,009/400,425=7.00%。AB 的 K 38/1119=3.40%、L 9.76%、T 38,309/400,425=9.57%。

**各保护区 RGB MAE（相对 B0；门限 0.002）**：
| 版本 | 手 | 前臂 | 袖口 | 上/发缘/蝴蝶 | 右蝶饰 | 背景 |
|---|---:|---:|---:|---:|---:|---:|
| A | 0.000003 | 0.000035 | 0.000026 | 0.000040 | 0.000010 | 0.000019 |
| B | 0.001518 | 0.001498 | 0.000987 | 0.000743 | 0.000365 | 0.000086 |
| AB | 0.001521 | 0.001529 | 0.001011 | 0.000782 | 0.000374 | 0.000104 |

**动作门与 T 归因（审查 AL-01 / F5 后口径）**：`T = Σ样本时长 + 220·N + 45·K + 300·S`。A/K/L/T 相对 B0 比例：A 0.971/0.986/0.903/0.972；B 1.000/0.980/1.000/0.930；AB 0.971/0.966/0.902/0.904；三组均 ≤1.10。**但 N 至少少 1 的只有 A 与 AB（各少 8 笔）**；B 的 N=280 未减，`verification_report.json → gates.B.action_gate=false / pass=false`。sharp_turns 三组均 0、压感最大跳变均 0.5，但 sharp_turns 对本次重采样不敏感（最大转角三组均 34.41°）；补充难度代理（`metrics.csv` 新列）：压感最大速率 B0 3.231 → A 3.231 / B 3.454 / AB 3.454（每 100ms），p95 速率 0.236 → 0.236 / 0.267 / 0.267，min dt 9 → 9 / 8 / 8ms，**均值笔速 221.2 → 215.8 / 251.3 / 245.2 px/s（A −2.4%；B +13.6%；AB +10.9%）**。

**T 收益拆解（诚实口径）**：
- B 的 ΔT = −28,009ms 中，**−27,019ms（96.5%）来自 19 条笔的控制点时间 ×0.88 的全局压缩**（样本总时长 226,670→199,651ms）；压力感知 RDP 只减少 22 个控制点（19 条笔），贡献 −990ms（3.5%）。不缩放时间的纯几何消融 `B_eps0.75_sf1.03` 的 T=399,435ms（−0.25%）、K=1097。
- B 确实不是「只改时间戳」：280 条笔全部重采样、207 条样本减少、步长 ×1.03、最大折线偏差 1.619px（s0251）；但**它的成本收益主要是提速**，不是动作经济。
- AB 相对 A：N 同为 272、L 52,357.5 vs 52,357.2px（持平），K 1081 vs 1103（−22），T 再 −7.0% 同样来自 0.88× 压缩；而最大 ROI MAE 是 A 的约 **38 倍**（0.001529 vs 0.000040；差图 2,458 个像素 >16/255），跟画代价更高。

**结论（修订）**：**教学推荐 A（删并笔）**——N −8、L −9.8%、T −2.8%，画面几乎不变（最大 ROI MAE 0.000040），不提速，课堂跟画最容易。**AB 作为时间效率研究候选**保留（T −9.6%，但笔速 +10.9%、压感速率 +6.9%、图像偏差更大）；**B 单独不合格**，仅作为 AB 的组件。`comparison_A.mp4` 展示 B0 vs A，`comparison.mp4` 展示 B0 vs AB。若用户更看重「更快完成」而非跟画难度，可选 AB；这属于产品取舍，不是「AB 全面最优」。

### 5.3 前沿（`frontier.csv` 摘要）
| 候选 | 参数 | N | K | L | T (ms) | 最大 ROI MAE | 锚点增量 | 结果 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| B0 | 基线 | 280 | 1119 | 58018.9 | 400425 | 0 | 0 | 基线 |
| A_bg_only | 仅删 4 条 bg、5 条加宽 Ø400 | 276 | 1111 | 52362.9 | 391933 | 0.000039 | 0.0 | PASS |
| A_dust_only | 仅删 4 个尘点 | 276 | 1111 | 58013.2 | 397745 | 0.000012 | 0.007 | PASS |
| A | 删 bg + 删尘点 | 272 | 1103 | 52357.2 | 389253 | 0.000040 | 0.007 | PASS |
| B_eps0.5 | eps=0.5, sf=1.0 | 280 | 1109 | 58019.1 | 399975 | 0.000548 | 0.055 | PASS（太保守） |
| B_eps0.6 | eps=0.6, sf=1.0 | 280 | 1106 | 58019.1 | 399840 | 0.000603 | 0.039 | PASS（保守） |
| B_eps0.75 | eps=0.75, sf=1.03, time×1.0 | 280 | 1097 | 58019.1 | 399435 | 0.001518 | 0.937 | PASS |
| B_eps0.8 | eps=0.8, sf=1.0 | 280 | 1091 | 58019.3 | 399165 | **0.002041** | 1.503 | **拒绝**：手部 MAE 超 0.002 |
| B_eps1.2 | eps=1.2, sf=1.0 | 280 | 1068 | 58019.5 | 398130 | **0.003302** | 1.503 | **拒绝**：手部 MAE 超门 |
| B_eps1.5 | eps=1.5, sf=1.0 | 280 | 1043 | 58018.9 | 397005 | **0.004952** | 1.503 | **拒绝**：手部/全图超门 |
| B | 选定 eps=0.75, sf=1.03, time×0.88 | 280 | 1097 | 58019.1 | 372416 | 0.001518 | 0.937 | 保护门 PASS；N 未减、动作门 FAIL |
| AB | A→B | 272 | 1081 | 52357.5 | 362116 | 0.001529 | 0.937 | **保护门 + 动作门 PASS（时间效率研究候选）** |

> 说明：`B_eps0.75` 行是 time_scale=1.0 的探索点；`B` 行是 time_scale=0.88 的选定方案（K/L 图像相同、T 降至 372,416）。`frontier.csv` 共 12 行（B0 + 11 个候选，6 个 eps 档）。被拒的 B_eps0.8/1.2/1.5 是 **ROI MAE 超 0.002**，锚点 1.503px 未超 1.55px。**未做 60 候选全局搜索**；停止原因：继续放大 eps 的边际 K 收益以保护门为代价，且 B 不减少 N。**教学首选 A，而非 AB**（理由见 §5.2 结论）。

### 5.4 差异与检查点
- `runs/compare/diff_{A,B,AB}.png`：|变体 − B0| 绝对差 ×12（暗色底）；`side_by_side_ref_B0_AB.png`（参考图视口 / B0 / AB）；`side_by_side_B0_A_B_AB.png`（四版并排）。
- `checkpoints/B0_key_{10,30,60,90}.png`：B0 时间轴 10/30/60/90% 关键帧（24.1s/72.3s/144.7s/216.9s 附近）。
- 观察：A 与 B0 视觉几乎不可分（差异集中在被删的 4 个尘点与满铺边缘）；B/AB 差异集中在细线/指缘（手部 MAE 最大），无边缘撕裂或锚点漂移超门；AB 的差异图整体略高于 B，因为同时包含 A 的满铺并笔与 B 的 RDP 重采样。

---

## 6. 双审（独立上下文）与修订

**审查设置**：只启动两位独立子代理——`review-alignment`（审查对齐：构图/主次/负形/教学顺序/重放与成本）与 `review-detail`（审查细节：手部解剖、袖口褶面、发丝、背景、色彩、边缘/笔触）。二者独立上下文、不互看结论、不互签；先看画面/回放、后看成本与作者说明；只写各自 JSON。**不是人类画师盲评**。

**审查文件**：
- [`reviews/alignment_review.json`](../reviews/alignment_review.json)（计划文件名副本：`reviews/alignment_B0.json`）
- [`reviews/detail_review.json`](../reviews/detail_review.json)（计划文件名副本：`reviews/detail_B0.json`）

### 6.1 双审总览（原样纳入，不改写 verdict）

| 审查者 | 角色 | verdict | confidence | 审查文件 | 摘要 |
|---|---|---:|---:|---|---|
| `review-alignment` | 对齐：构图/主次/负形/教学顺序/重放与成本 | **PASS** | 0.80 | [`reviews/alignment_review.json`](../reviews/alignment_review.json)（21,991B；SHA-256 `aead5737…f71f5d34`；`reviewed_at 2026-12-16T04:05:22Z`） | M0–M1 核心承诺成立：冷重放确定性、A/AB 真实删并笔、逐笔增量教学视频；主要保留在 B 的 T 归因（96.5% 来自 0.88× 时间压缩）与报告口径；B0 是柔边喷枪风风格化研究，作为局部原型可接受。 |
| `review-detail` | 细节：手部解剖、袖口褶面、发丝、蝴蝶、背景、色彩、边缘/笔触 | **REVISE** | 0.82 | [`reviews/detail_review.json`](../reviews/detail_review.json)（28,631B；SHA-256 `d23c98c6…86fc8dd`；`reviewed_at 2026-12-16T04:03:51Z`） | M0 工程面扎实、视频真实；但 B0 作为「手/腕/前臂/白褶袖口」教学示范未达 G3 视觉硬门槛；F1–F4 为结构级 major；F5 成本与推荐须重述。非 BLOCKED。 |

**合并结论**：**G3 未通过；M1 交付 REVISE（细节）**。M0、G0、G1、G2、G4、G5 通过；A 与 AB 保护门/动作门通过，B 仅保护门通过；**教学推荐改为 A**。两位审查者先看画面/回放、后看成本；独立上下文、不互看结论；未做人类画师盲评或真人学习者试验。计划文件名副本见 `reviews/alignment_B0.json`、`reviews/detail_B0.json`（逐字节复制，内容不变）。

### 6.2 合并 Gate 状态

| Gate | 状态 | 依据 |
|---|---|---|
| G0 | **pass** | 环境/预设/校准/seed 齐备；libmypaint 1.6.1_1 dylib SHA-256 `472ad88a…41c4cb`；manifest 哈希复核一致；`manifest.json` 已在审查后重生成（审查时点曾缺失）。 |
| G1 | **pass** | 14 项单测通过；五预设校准页与自测；校准事件冷重放 RGBA `070214b3…d9a590` 与 `m0_report.json` 一致。 |
| G2 | **pass** | B0 冷重放 `PYTHONHASHSEED=0/1/7` → RGBA `5528fe31…b81941c5`、PNG `b648e29d…61d8d66` = `runs/B0/final.png`；A/B/AB 各自冷重放 = 各自 final；events SHA-256 `6a043633…54c10b`。 |
| G3 | **fail（REVISE）** | B0 完成、可冷重放、可教学；**细节审查 REVISE**：F1–F4 结构级 major 未修；对齐审查 PASS 不覆盖细节否决。 |
| G4 | **pass（有保留）** | A、AB 过保护门与动作门；B 仅过保护门（N=280 未减，action_gate=false）；AB 为时间效率研究候选，教学推荐 A。 |
| G5 | **pass** | 两视频规格/抽帧/HUD/逐笔增量/暂停 1.8s/末帧 1px 均核；`lesson.md` 与视频一致；细节审查抽帧 7 个时刻 + 末帧 + 全片静止段分析。 |

### 6.3 细节审查 major findings（F1–F5）与对齐审查 major（AL-01）

> 下列像素/坐标为局部 647×1410 坐标（原图 = 局部 + (1080,120)）；数字来自审查者独立量测。

- **F1（major）前臂/腕部透视与剪影失真**：逐行亮色前景左缘，B0 相对参考 y=1000/1100/1200/1300/1400 偏差 +4/+19/+37/+55/+64px；y=1400 处宽 **109px vs 参考 173px（−37%）**；右缘 y=950–1100 偏右 +11..+16px；腕掌交界 y=880 宽 **196 vs 136px**，y≈880–900 有横向弧形亮暗接缝，读成「手套口/腕带」；B0 前臂近等宽直管、向右下斜，参考为「腕细→下段外扩」。**未修**。
- **F2（major）手部解剖**：四指为近等宽圆头管（s0198–s0201，Ø46/44/43/43px），末端无收细；每指 2–3 条平行紫线，剪影轮廓反是细单线；index 甲 s0232 长 37px、方向 18° vs 指轴 45°（偏 27°）；拇指 s0197 为竖直矩形柱 (307,452)→(326,606)、Ø37px，参考约自 y≈410 起；掌右缘 y=700–800 宽 +34..+42px（553/545/539 vs 515/507/499）；指节 s0259–s0262 几乎不可读。**未修**。
- **F3（major）蝴蝶读成「蓝花/烟花」**：s0069–s0128 共 60 笔，约 20 个 taper 圆头瓣从 (≈390,165) 放射，翼脉 s0119–s0124 仅 1.8–2.8px 被亮瓣淹没；身带 s0125 局部 (319,141)→(447,223) Ø12 斜切；拖尾 s0127 (420,208)→(628,278) Ø7；左翼尖 B0 (237.4,198.5) vs 参考≈(175,235) 偏 62px，右翼尖 (592.4,237.9) vs ≈(630,235) 偏 38px。**未修**。
- **F4（major）袖口褶边/滚边/发丝简化**：白袖口读成柔白「云朵/蛋白霜」，缺层叠扇贝褶线与褶谷；深色滚边为两条粗圆头弧带（s0176 局部 (164,1115)→(288,1410) Ø26；s0178 (246,1124)→(350,1372) Ø20），缺金属高光/分段，左侧金属边带缺失；蓝发束 s0182/s0185 为平涂粗带；前臂右缘 y=1200 的 10–90% 过渡约 11px vs 参考约 3px。**未修**。
- **F5（major）T 归因与推荐口径**：B 的 T −7.0% 中 96.5% 来自 0.88× 时间压缩，RDP 仅 −990ms/3.5%；N 未减，action_gate=false；AB 相对 A 无 N/L 额外收益，最大 ROI MAE 约 38 倍（0.001529 vs 0.000040），笔速 +13.6%、压感最大速率 +6.9%、min dt 9→8ms。**已修**：§1/§5.2/§5.3 与 README/lesson 改口径，教学推荐 A、AB 为时间效率研究候选，新增 `comparison_A.mp4`（B0 vs A）。
- **AL-01（major）**：同 F5；另指出报告 §8 曾写「A/B/AB 的 action gate 与 protection gate 全部 PASS」自相矛盾。**已修**：§8 改为「A/AB 过 action gate；A/B/AB 过 protection gate；B 单列不合格」，并补 T 拆解。

### 6.4 其余 findings 与逐项处置

| ID | 级别 | 发现 | 处置 |
|---|---|---|---|
| AL-02 | minor | lesson.md 称 pencil/airbrush/eraser 用于 B0，但 B0 实际仅 taper 174 + flat 106 | **已修**：lesson.md/README/报告改为「仅 flat+taper；其余仅 M0 校准」 |
| AL-03 | minor | 更激进 B 的拒绝理由写错（实为 ROI MAE 超 0.002，锚点 1.503 未超 1.55） | **已修**：lesson.md、§5.1/§5.3 更正 |
| AL-04 | minor | 候选/前沿计数错误（5 个 eps/10 个候选 vs 6 个 eps/12 行） | **已修**：统一为 12 行 = B0 + 11 候选、6 个 eps 档 |
| AL-05 | minor | comparison 规格文档仍写 ×12、480×1045（实际 ×22、413×900） | **已修**：§1/§7/§9 与 README 更新；`comparison_A.mp4` 同规格 |
| AL-06 | minor | 锚点绝对误差不可作保真证据：手工 original_xy 多处落在暗蓝/背景，检测器取色块极值 | **已修（文档）**：§3.1/§9 明示绝对误差仅诊断、不可作写实证据；结构误差以 F1/F2 为准 |
| AL-07 | minor | 教学顺序：手部大形 02:47（69%）才起笔，前 167s 为环境/衣饰；`stage` 非时间单调 | **已修（文档）**：§4.2 说明 B0 编排理由、stage 是八阶段归类而非时间顺序；重排留待 M2 |
| AL-08 | minor | B0 风格化局限：掌宽 y=650–800 约宽 15–30%；四指 Ø43–46 软管；中间调偏亮（中位亮度 0.558 vs 0.425）；袖口偏软；腕部收窄成立 | **已披露**：与细节 F1–F4 合并；不冒称写实；腕宽 1.5× 未复现，报告未作此声称 |
| AL-09 | note | 末帧 canvas 与 B0 仅 1 像素差 1/255（x=89,y=844） | **已披露**：verification_report 记录 raw_max_abs_diff_8bit=1、raw_nonzero_values=1 |
| AL-10 | note | replay `--seed` 文档、`calibration/cold_replay_check.json` 命名 | **已修**：replay.py docstring 改 `PYTHONHASHSEED=1`；命名分散说明在 §8 |
| AL-11 | note | 审查落盘时 manifest 缺失、`VERIFY_TIME` 占位 | **已修**：manifest 重建、§8 回填实际验证时间 |
| F6 | minor | 保护门余量（B 75.9%、AB 76.5%）与差图路径 | **已修**：§5.2 表补余量；差图见 `runs/compare/diff_*.png`、`assets/diff_AB_vs_B0.png` |
| F7 | minor | 锚点绝对值与绝对上限 | **部分**：§3.1 并列绝对误差并加保留；未设绝对上限（门限是增量）；**未修**结构误差 |
| F8 | minor | 剪影硬边、高光收窄、冷紫/青反光层次 | **未修**（结构重画范围） |
| F9 | minor | 白蝶饰降饱和/压暗、发缘细丝 | **未修**（结构重画范围） |
| F10 | minor | comparison 底栏字号偏小、暂停 callout 加笔号、lesson.md 注明两时间轴 | **部分**：新渲染底栏字号 18px、callout 保留；未加笔号；lesson.md 已注明各自时间轴与暂停 8.2–10.0s |
| F11 | minor | `metrics.csv` 的 version 列空 | **已修**：当前 version 列 B0/A/B/AB 均有值（审查时点可能读到旧文件） |
| F12 | minor | replay.py docstring `--seed 1` 与实现不符 | **已修**：改为 `PYTHONHASHSEED=1 python3 ...` |
| F13 | minor | `sharp_turns=0` 不敏感；缺 max turn/压感速率/min dt/笔速 | **已修**：`metrics.csv` 新增 `max_turn_deg`（34.41 三组同）、`pressure_rate_max_per_100ms`、`pressure_rate_p95_per_100ms`、`min_dt_ms`、`mean_speed_px_s`、`p95_speed_px_s`；§5.2 补拆解 |
| F14 | minor | manifest 缺失、alignment 未出 | **已修**：两份审查落盘并复制 `_B0` 副本；manifest 重建；`verify_phase1.py` 重跑通过 |

### 6.5 修订范围、未修原因与结论

- **本轮实际修改**：文档口径与推荐（报告、README、lesson.md、本 §6、EXECUTION_LOG/ENVIRONMENT 收尾）；`scripts/make_variants.py` 增补难度指标并重算 `metrics.csv`；`replay/replay.py` docstring；`scripts/render_lesson.py` 泛化并重渲染 `comparison.mp4`、新增 `comparison_A.mp4` 与两张暂停帧；`scripts/verify_phase1.py`/`make_manifest.py` 更新并重跑；`assets/` 对照图。
- **B0 画面未改**：B0 的 280 笔、事件流、`final.png`、`lesson.mp4`、A/B/AB 事件与成图均保持不变（`make_variants.py` 重跑后哈希一致；教学视频仍对应 B0）。
- **F1–F4 未修原因**：均为结构级重画（前臂轮廓与腕掌比例、四指/甲/拇指/掌、蝴蝶翼膜与翼尖、袖口褶边/滚边/发丝），需要 B0 v11 重画 → 冷重放 → A/B/AB 重算 → `lesson.mp4` 重渲染（约 6 分钟）→ 两位审查者重审；在本轮交付时点无法保证改后仍过门，且任何重画都会使现有两份审查对旧 B0 的 verdict 失效。按计划「若审查为 REVISE 且时间不足以完成结构重画，保留 REVISE 结论与未修项，按最佳部分 + 明确阻塞交付」，**不伪造通过、不把 PASS/REVISE 平均成 PASS**。
- **结论**：**M0 通过；M1 工程/确定性/视频/保护门成立；G3 视觉硬门槛未通过（REVISE）**。下一轮 M2 首件事是按 §6.3 的 F1–F4 做 B0 v11 结构修订并重审（见 §10）。



---

## 7. 教学视频与对照

### 7.1 `lesson.mp4`（逐笔教学）
- 规格：**1080×1920，30fps，7,236 帧，约 241.2s**，H.264 yuv420p，libx264 veryfast crf20，`-g 30 -keyint_min 30 -sc_threshold 0 -movflags +faststart`，无音轨。ffprobe 实际值见 `verification_report.json` / `manifest.json`。
- 画布区：647×1410 等比放大到 826×1800，置于 (127,70)；四周为深色背景与 HUD 条。
- 逐帧增量：`scripts/render_lesson.py::FastRenderer` 从空白 libmypaint 图层表面开始；每帧按事件时间 `stroke_begin → stroke_sample(s) → stroke_end`，活动层实时导出，下/上静态层预合成；**不读取 final.png / 成图**，无淡入、无倒放。`checkpoints/lesson_last_canvas.png` 与 `runs/B0/final.png` 逐像素相等（见 `verification_report.json`）。
- HUD 独立叠加：章节目录（14 章，当前高亮）；当前笔号/280；色块+图层中文简称；预设；压力条（0–1）；速度 px/s；方向箭头；独立准星+圆环光标（跟随样本，不写入画布）；当前笔意图；章名、时间、进度条与章节刻度；顶部「可暂停」。
- 暂停：H.264 关键帧间隔 1s，播放器可暂停/逐帧；建议暂停点见 `lesson.md` §5（00:20、00:42、01:28、01:47、02:18、02:31、02:50、02:55、**03:09 腕部转折**、03:17、03:23、03:49）。
- 抽帧：`checkpoints/lesson_frames/lesson_{start,10,30,55,78_wrist_turn,last}.png`。
- 末帧校验：`checkpoints/lesson_last_canvas.png` == `runs/B0/final.png`（raw RGBA 逐像素）；H.264 解码末帧与「B0 成图 + HUD」合成帧比较（避开 HUD 的内区 MAE 见 verification_report；有损编码仅影响成片像素）。

### 7.2 `comparison_A.mp4`（B0 vs A 教学推荐）与 `comparison.mp4`（B0 vs AB 时间效率候选）
- 规格（两片相同）：**1920×1080，30fps，12.4s（373 帧）**，libx264 veryfast crf19 yuv420p faststart，无音轨；H.264 High。ffprobe/SHA-256 见 `verification_report.json` 与 `manifest.json`。
- 布局：三栏 **B0 初版（280 笔）| 优化版（272 笔）| |变体 − B0| 绝对差 ×22**；面板 **413×900**，底栏字号 18px；两版按同一进度（0→78%→暂停→100%）由 FastRenderer 实时渲染；章名与各自时间显示在底部。
  - `comparison_A.mp4`：B0 vs **A 删并笔（教学推荐）**；暂停时底栏 `B0 03:08 / 04:01 · A 03:16 / 04:11`；`checkpoints/comparison_A_pause.png` 为暂停帧。
  - `comparison.mp4`：B0 vs **AB 组合（时间效率研究候选）**；暂停时底栏 `B0 03:08 / 04:01 · AB 02:55 / 03:45`；`checkpoints/comparison_pause.png` 为暂停帧。
- **腕部转折暂停**：8.2–10.0s（1.8s）；AB 版画面显示「腕部转折 · 暂停观察：指节负形 / 腕部收窄 / 冷反光」，A 版显示「A 与 B0 同进度（差异见右栏）」。审查者抽帧确认 8.23–9.97s 静止约 1.8s，callout 与底栏一致。
- 抽帧：`checkpoints/comparison_{A_,}pause.png` 与 `checkpoints/lesson_frames/`；ffprobe 实际值见 `verification_report.json`。**注**：两片底栏的 B0/AB 时间是各自时间轴，不是同一绝对时刻；暂停对应 B0 约 78% 进度。
- **审查快照说明**：两位审查者核验的 `comparison.mp4` 是 11:58 渲染的 AB 版（SHA-256 `8c19bf86…fbd273`，2,242,007B）；12:07 泛化脚本重渲染后当前 `comparison.mp4` 为 `92fcad9e…`（2,242,153B），布局/面板/暂停点相同，仅标题与标签文字微调；`comparison_A.mp4` 为审查后新增（`7081c73f…`，1,703,944B），两位审查者未审该片。`lesson.mp4` 自 11:56 起未变（`aa199a3f…`，28,845,492B），审查者核验的即此文件。

### 7.3 关键帧/对照图
- `runs/compare/side_by_side_ref_B0_AB.png`、`side_by_side_B0_A_B_AB.png`、`diff_{A,B,AB}.png`；`checkpoints/B0_key_{10,30,60,90}.png`；`checkpoints/B0_final.png`、`comparison_pause.png`、`comparison_A_pause.png`；`assets/` 下 6 张对照/海报图。

---

## 8. 验证记录

`scripts/verify_phase1.py` 于 **2026-12-16 12:10 HKT 左右（最终重跑）** 通过，结果写入 [`verification_report.json`](../verification_report.json)（详细时间戳/SHA 以 JSON 与 `manifest.json` 为准）：
- 单元测试：`python3 -m unittest tests.test_m0` → **exit 0**（14 项 OK）。
- 冷重放两进程：`PYTHONHASHSEED=0/1` → RGBA 一致，PNG 字节一致，且与 `runs/B0/final.png` 字节一致（冷重放路径为引擎全量合成，逐像素相等；教学视频 FastRenderer 末帧仅 1 个像素差 1/255：x=89,y=844）。
- 变体重放：A/B/AB 由各自 `events.jsonl` 从空白重放，与各自 `final.png` 逐像素相等（A `431807ea…`、B `0ed81bcc…`、AB `142c49d3…`，由审查者独立复算）。
- 指标一致性：`metrics.csv` 的 N/K/T 与事件重算一致（T 误差 <0.2ms）；新增难度代理列（max_turn、压感速率、min dt、笔速）已由 `scripts/make_variants.py` 重算。
- 门：**A、AB 过 action gate + protection gate；B 仅过 protection gate（N 未减，action_gate=false）**；教学推荐 A；AB 为时间效率研究候选。
- 视频：ffprobe 规格；`lesson.mp4` 1080×1920@30fps/7,236 帧/241.2s；`comparison.mp4` 与 `comparison_A.mp4` 均 1920×1080@30fps/373 帧/12.433s；`lesson_last_canvas.png` 与 B0 final 核对（仅 1 像素差 1/255）；解码末帧内区 MAE **0.008079**（H.264 有损）；`comparison_pause.png`、`comparison_A_pause.png` 存在。
- 审查：`alignment_review.json` / `detail_review.json` 存在且可解析；verdict 对齐 PASS（0.80）/ 细节 REVISE（0.82）；合并 G3 fail、M1 REVISE。**验证脚本的 PASS 只表示工程可复验项通过，不等于视觉审查通过。**

**手工复核**：
- `runs/B0/final.png` 与 `replay/B0_seed0.png` 的 SHA-256 均为 `b648e29d…61d8d66`（字节一致）。
- `lesson.mp4` 7,236 帧 ≈ 30fps × 241.2s；`comparison.mp4`、`comparison_A.mp4` 均 373 帧 ≈ 30fps × 12.43s（以 ffprobe 为准）。
- `manifest.json` 记录全部交付物 SHA-256/大小；`README.md` 的复现命令与 `docs/ENVIRONMENT.md` 一致。

---

## 9. 未测项、边界与诚实声明

1. **参考图不一致**：本报告针对实际附件 `124539880_p0.jpg`；若用户本意为 `149628477_p0.jpg`（摩天轮），M1 全部重做。P0。
2. **仅局部**：只覆盖右手/腕/前臂/白褶袖口局部 647×1410；未做整图八阶段成图、未做整图 R0/Q、未做全局 60 候选搜索、未做真人学习者试验；不将局部结论外推到整图或其他作品。
3. **风格化而非写实**：B0 是风格化手绘研究；手部偏管状/柔，指节、掌骨、拇指遮挡、白褶层次简化；锚点绝对误差（4–72px）反映概括程度；不声称照片级临摹或复原作者真实笔触。
4. **优化范围**：只测本轮 11 个候选（B0 之外：A 两消融 + 6 个 eps 探索档 + B + AB；`frontier.csv` 共 12 行）；T 是固定计时模型估计（样本末时间 + 220ms·N + 45ms·K + 300ms·S），非真人计时；未测真人可跟画性/学习效果；未做交互式播放器/跨图技法库/湿画混合。
5. **教学视频**：无声 H.264 有损成片；逐帧画布由事件流增量渲染并校验末帧（FastRenderer 与引擎全量合成仅 1 像素差 1/255 的浮点舍入）；成片解码末帧仅作一致性证据（内区 MAE≈0.008 见 verification_report）；关键帧间隔 1s，播放器支持任意暂停；未做字幕轨（HUD 已含章名/意图）。
6. **双审**：仅两位独立上下文子代理（同模型环境），不是人类画师盲评；审查结论原样记录，主 Agent 不修改 verdict。**实际：对齐 PASS / 细节 REVISE；G3 未通过、M1 交付 REVISE**；F1–F4 结构级 major 未修，F5 及文档类已修；逐项见 §6。
7. **随机/确定性**：固定 seed 20261216、无时间/随机源依赖；两次冷重放字节一致；但确定性仅限本机本环境（macOS 26.6.2 arm64、Python 3.9.6、numpy 2.0.2、libmypaint 1.6.1_1 dylib 哈希如上）。
8. **视频与成图**：`comparison.mp4`/`comparison_A.mp4` 的 diff 面板基于实时渲染帧（非成图），有损编码与缩放（647×1410→413×900，×22 增益）会改变像素；仅用于观察对照，不用于定量 MAE（定量以 `metrics.csv` 的全尺寸 RGBA 为准）。
9. **教学顺序**：B0 先环境后主体，手部大形 02:47 才起笔（69%），`stage` 是八阶段归类而非时间单调；是否重排留待 M2（见 §4.2）。
10. **锚点绝对误差**：手工锚点仅作诊断，检测目标不一定落在解剖点；不可作保真证据；相对增量门与 MAE 门只约束「变体相对 B0 的变化」，不衡量 B0 自身的结构误差（后者以细节审查 F1/F2 为准）。

---

## 10. 后续（若进入 M2）

- **M2 首件事（B0 v11 结构修订，对应 G3/F1–F4）**：
  1. **F1 前臂/腕**：重画左缘（y=1000→1400 由参考 x≈408→474 外扩）、y=1400 宽由 109 恢复到 ≈173px；腕掌交界 y=880 宽由 196 收到 ≈136px；去掉 y≈880–900 的横向「腕带」接缝；右缘 y=950–1100 回收 11–16px。
  2. **F2 手部**：四指改「指根宽→中段微鼓→指尖收细」（指尖 ≈28–32px），加 1–2 个指节转折与背光面；index 甲顺指轴约 45°、长 45–55px；拇指柱上移约 40px 并右倾入掌根；掌右缘 y=700–820 收 25–40px；剪影轮廓加粗、压掉平行内线。
  3. **F3 蝴蝶**：先铺 4 片翼膜剪影（左翼尖 local≈(175,235)、右翼尖≈(630,235)），再叠翼脉与亮核；减少圆头花瓣排笔；身带收细、拖尾减到 1–2 条细弧。
  4. **F4 袖口**：明确 3–4 层扇贝褶片与褶谷暗面，上卷高光改窄亮带；滚边压扁拉直并加金属高光/分段，补左侧金属边带；发束改细丝渐变。
  5. 重画后：冷重放 → A/B/AB 重算 → `lesson.mp4` 重渲染 → 两位审查者重审；在此之前不声称 G3 通过。
- 若用户本意为摩天轮图（`149628477_p0.jpg`）：换回默认图，重做 M1 首读/锚点/调色板/保护区与 B0；引擎、预设、冷重放、A/B 机制可复用。
- 其他后续：真人学习者试验与教学效果评估（本阶段未测）；`comparison` 底栏可再加当前笔号；交互式播放器/逐笔跳转；整图分块与检查点；更多预设作为主笔。

---

## 11. 交付物索引（完整哈希见 `manifest.json`）

| 类别 | 路径 |
|---|---|
| 计划/入口 | `PHASE1_PLAN.md`、`README.md`、`manifest.json`、`verification_report.json` |
| 报告/环境/日志 | `docs/PHASE1_REPORT.md`、`docs/ENVIRONMENT.md`、`docs/EXECUTION_LOG.md` |
| 教学 | `lesson.md`、`lesson.mp4`、`checkpoints/lesson_frames/*` |
| 事件/成图 | `runs/B0/`、`runs/A/`、`runs/B/`、`runs/AB/`（`events.jsonl`、`final.png`、`run.json`） |
| 指标/差异 | `metrics.csv`、`frontier.csv`、`runs/compare/*`、`checkpoints/B0_key_*.png` |
| 引擎/测试 | `src/`、`presets/`、`tests/test_m0.py`、`replay/`、`scripts/` |
| M0 校准 | `calibration/`（`calibration_sheet.png`、`m0_self_test.png`、`m0_report.json`、`calibration_events.jsonl`、seed 重放） |
| 参考分析 | `reference/source.jpg`、`reference/analysis/{anchors.json,palette.json,REBUILD_NOTES.md,study_viewport_ref.png}` |
| 审查 | `reviews/alignment_review.json`、`reviews/detail_review.json`、`reviews/alignment_B0.json`、`reviews/detail_B0.json`、`reviews/README.md` |
| 视频对照 | `comparison_A.mp4`、`comparison.mp4`、`checkpoints/comparison_A_pause.png`、`checkpoints/comparison_pause.png`、`assets/*` |
| 迭代历史 | `study/preview_v1..v10.png`、`study/events.jsonl`、`study/run.json` |

> 本报告所有「通过」仅指在固定环境、固定预设、固定视口与 PHASE1_PLAN §2.2 门限下的本次实验结论；不构成对整幅画、其他作品或真人学习效果的普遍保证。
