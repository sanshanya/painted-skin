> **归档说明（2026-12-16 20:49）**：这是原根 `README.md` 在 M1.2 阶段（14:29）的完整副本，仅作历史记录。文中相对链接按**仓库根目录**解析；当前项目入口见 [README.md](../README.md)，代码/素材/Prompt 指南见 [CODE_MAP.md](CODE_MAP.md)、[ASSETS_GUIDE.md](ASSETS_GUIDE.md)、[PROMPT_GUIDE.md](../PROMPT_GUIDE.md)。

# 逐笔绘画教学系统 · 第一阶段（M0–M1 局部原型）

> **一句话**：从空白画布出发，用可执行的 libmypaint 笔触逐笔重建参考图中的一个局部（抬起的右手、腕、前臂与白色褶边袖口），
> 再把「初版 B0 → 删并笔 A → 轨迹重拟合 B → 组合 AB」做成可暂停、可复验、可对照的逐笔教学视频与双审报告。

**参考图不一致声明**：提案默认示例是 `149628477_p0.jpg`（摩天轮/天空/花束/钢架/暗草），本次实际随附的是
**`124539880_p0.jpg`**（1727×2428，深靛蓝暗场中的银蓝发少女与抬手、青蓝蝴蝶、白褶袖口）。本阶段以实际附件为准，
弃用默认场景锚点；若你的本意是摩天轮图，请换回原图，M1 画面/锚点/指标/审查**必须重做**（引擎与流程可复用）。
详见 [`reference/analysis/REBUILD_NOTES.md`](reference/analysis/REBUILD_NOTES.md)、[`docs/PHASE1_REPORT.md`](docs/PHASE1_REPORT.md)。

## M1.2 更新（H 组人类可跟画 · 锚点修复 · 4 条技巧 · 事件驱动教学）

> 完整报告：[`docs/M1_2_REPORT.md`](docs/M1_2_REPORT.md) · **勘误/口径修订：[`docs/M1_2_ERRATA.md`](docs/M1_2_ERRATA.md)** · 预注册计划：[`docs/M1_2_PLAN.md`](docs/M1_2_PLAN.md) · 验证：[`verification_report.json`](verification_report.json) · 清单：[`manifest.json`](manifest.json)。M1.1 报告/清单/验证/视频保留，旧清单与验证归档在 `archive/m1_1/`。

| 你想看 | 打开 |
|---|---|
| **H1 成图**（647×1410，手/腕/前臂局部，实际渲染画布） | [`runs/H1/final.png`](runs/H1/final.png) · 事件 [`runs/H1/events.jsonl`](runs/H1/events.jsonl) · 元数据 [`runs/H1/run.json`](runs/H1/run.json) |
| 动作审计（118 笔、0 自动填充、压感/时长/间隔、B1 对照） | [`reports/H1_ACTION_AUDIT.md`](reports/H1_ACTION_AUDIT.md) · [`reports/h1_action_audit.json`](reports/h1_action_audit.json) · [`reports/h1_strokes.csv`](reports/h1_strokes.csv) |
| 成图指标（门限 PASS/FAIL、逐行宽度、负形、明暗） | [`reports/H1_METRICS.md`](reports/H1_METRICS.md) · [`reports/h1_metrics.json`](reports/h1_metrics.json) · 锚点叠加图 [`reports/h1_anchor_overlay.png`](reports/h1_anchor_overlay.png) |
| 4 条可迁移技巧卡 + 同区对照网格 | [`reports/H1_TECHNIQUES.md`](reports/H1_TECHNIQUES.md) · [`reports/h1_techniques.json`](reports/h1_techniques.json) · [`reports/h1_technique_grid.png`](reports/h1_technique_grid.png) |
| 教学视频（完整重放 / 事件驱动教学版） | [`lesson_h1_full.mp4`](lesson_h1_full.mp4) · [`lesson_h1_teaching.mp4`](lesson_h1_teaching.mp4) · 说明 [`reports/H1_TEACHING_NOTES.md`](reports/H1_TEACHING_NOTES.md) · 清单 [`reports/h1_teaching_manifest.json`](reports/h1_teaching_manifest.json) |
| 独立双审（全新上下文，只写 reviews） | [`reviews/m1_2_compliance.json`](reviews/m1_2_compliance.json) · [`reviews/m1_2_teaching.json`](reviews/m1_2_teaching.json)（及 `.md`） |
| 生成/审计/评测/教学/验证脚本 | [`scripts/paint_h1.py`](scripts/paint_h1.py) · [`scripts/audit_actions.py`](scripts/audit_actions.py) · [`scripts/evaluate_h1.py`](scripts/evaluate_h1.py) · [`scripts/render_teaching_h1.py`](scripts/render_teaching_h1.py) · [`scripts/verify_m1_2.py`](scripts/verify_m1_2.py) |

**M1.2 结论摘要（六类分开，详见报告 §0；独立双审：审查 A `REVISE` confidence 0.94，审查 B `REVISE` confidence 0.92；双方均判 G3 NOT PASSED / 真人 0%）**
- **总体：`REVISE`**——工程与 H 组合规通过，但绘画质量 G3 NOT PASSED、真人验证 0%，不得判整轮 PASS；M2 整图暂缓。
- **H 组合规 PASS（动作/事件层；审查 A 确认 A2 9/9、A3 4/4）**：H1 118 笔全部为通用笔刷连续/分段笔；自动多边形扫描填充 **0 笔（0.0%）**、`fill_polygon`/`blob` 调用点 0；恒压 0、<100ms 0、单笔中位 549ms、笔间间隔中位 110ms、控制点 3–12；4 次擦除 + 草稿 opacity 0.58→0.32 + 隐藏草稿全部入事件。B1 保留为 D 组对照（整图 87.41% 自动填充、91.61% 恒压、60.66% <100ms；**手部同口径 96.48%**；本轮独立复算与用户审计一致）。
- **工程验证 PASS**：14 项单测；H1 冷重放 `PYTHONHASHSEED=0/1` 逐字节一致；只含引擎/预设/生成器的干净目录重建 events 与 final 逐字节一致（不复制 `reference/`）。
- **绘画质量 G3：NOT PASSED / REVISE**：腕宽 y=880 **136 vs 132（+4）**、前臂 y=1400 **168 vs 171（−3）**、剪影 IoU **0.8354**、负形 IoU **0.4509** 均过；**明暗 Pearson r=0.4018（交集；并集 0.1995）<0.45 FAIL**；上腕 y=780–830 仍偏宽 **15–42px（最大 +42）**、腕段 MAE 17.23px、前臂段 12.38px、手部 ROI IoU 0.7661；小指锚点 `not_measured`、严格四指 NOT CERTIFIED（主探针 24px 仅中指命中；index 48px 延长/ring −12° 扇回退为预注册计划外回退，little `on_correct=False` 硬编码已披露）。
- **技巧可迁移性**：4 条技巧卡（T1 指骨分段收锋、T2 腕部连续转折、T3 手指投影、T4 袖口分面辅助）文档完整；**真人跟画/学习试验 0%**，不宣称学习增益。T2 明确修正 M1.1 对 C2_landmark 的推荐。
- **教学清晰度**：事件驱动镜头（containment 100%，3,301/3,301 帧）+ 15 张六项卡 + 慢放实际 0.45–0.55× + 3 段错误示范回退 + 8 章全覆盖（教学版 6,672 帧/266.88s，完整版 1,426 帧/95.07s）；HUD 60× 缺陷已修复并三次重渲；详见教学说明与独立审查。**已知教学内容勘误**：C10/E3 把“笔内峰值 0.89–0.93”误写成“起笔”（正确：起笔 0.40–0.42 轻触→43–49% 弧长靠指根达峰→远端 0.30–0.42）；卡片按动作单元而非逐笔绑定；本轮未重渲视频，以 `docs/M1_2_ERRATA.md` 为准。
- **M2 整图暂缓**：先修明暗/上腕/小指定位，并（资源允许时）做真人小样本跟画，再讨论下一阶段。

## 先看什么
| 你想看 | 打开 |
|---|---|
| 阶段报告（中文，含边界/门/实测/审查） | [`docs/PHASE1_REPORT.md`](docs/PHASE1_REPORT.md) |
| 逐笔教学视频（1080×1920，30fps，约 4 分钟） | [`lesson.mp4`](lesson.mp4) |
| 初版 vs A 教学推荐并排对照（1920×1080，16.5s，同笔完成状态对齐） | [`comparison_A.mp4`](comparison_A.mp4) |
| 初版 vs AB 时间效率候选并排对照（1920×1080，16.5s，同笔完成状态对齐） | [`comparison.mp4`](comparison.mp4) |
| 教学脚本与暂停点 | [`lesson.md`](lesson.md) |
| 参考图视口 / 初版 B0 / 组合优化 AB 并排 | [`runs/compare/side_by_side_ref_B0_AB.png`](runs/compare/side_by_side_ref_B0_AB.png) |
| 五预设校准页 | [`calibration/calibration_sheet.png`](calibration/calibration_sheet.png) |
| 成本/误差表、候选前沿 | [`metrics.csv`](metrics.csv) · [`frontier.csv`](frontier.csv) |
| 交付物哈希清单 | [`manifest.json`](manifest.json) |

## M1.1 更新（结构修订 · C 类画法重构 · 教学编排 · 对照同步）

> 完整报告：[`docs/M1_1_REPORT.md`](docs/M1_1_REPORT.md) · 计划/预注册门限：[`docs/M1_1_PLAN.md`](docs/M1_1_PLAN.md) · 验证：[`verification_report.json`](verification_report.json) · 清单：[`manifest.json`](manifest.json)。M1.0 报告与旧清单归档在 `archive/m1_0/`，旧 78% 暂停对照视频归档在 `archive/legacy_comparison/`。

| 你想看 | 打开 |
|---|---|
| B1 最终成图 / 四阶段检查点 | [`runs/B1/final.png`](runs/B1/final.png) · [`01_skeleton`](runs/B1/checkpoints/01_skeleton.png) · [`02_silhouette`](runs/B1/checkpoints/02_silhouette.png) · [`03_value`](runs/B1/checkpoints/03_value.png) · [`04_final`](runs/B1/checkpoints/04_final.png) |
| 绝对结构误差（参考 vs B0/B1，含成图口径鲁棒性） | [`reports/structure_metrics.json`](reports/structure_metrics.json) · [`reports/structure_curves.csv`](reports/structure_curves.csv) · [`reports/structure_overlays/`](reports/structure_overlays/) |
| C 类画法实验（4 区域 × 3 法，12 变体） | [`reports/C_EXPERIMENTS.md`](reports/C_EXPERIMENTS.md) · [`reports/c_experiments.json`](reports/c_experiments.json) · [`reports/c_variants_grid.png`](reports/c_variants_grid.png) |
| B1 完整逐笔重放（1080×1920@12fps，约 6 分 18 秒） | [`lesson_b1_full.mp4`](lesson_b1_full.mp4) |
| B1 教学编排版（1920×1080@20fps，160s；观察/骨架→掌指前臂→明暗→袖口→蝴蝶→对照） | [`lesson_b1_teaching.mp4`](lesson_b1_teaching.mp4) |
| 同动作完成状态对齐对照（16.5s，s0217 腕部转折暂停） | [`comparison.mp4`](comparison.mp4)（AB）· [`comparison_A.mp4`](comparison_A.mp4)（A）· [`comparison_B.mp4`](comparison_B.mp4)（B）· [`reports/comparison_sync.json`](reports/comparison_sync.json) |
| 独立双审（重新审查 B1，不继承生产对话） | [`reviews/m1_1_alignment.json`](reviews/m1_1_alignment.json) · [`reviews/m1_1_detail.json`](reviews/m1_1_detail.json)（及 `.md`） |
| 文案-动作方向自动检查 | [`reports/lesson_text_check.json`](reports/lesson_text_check.json) |

**M1.1 结论摘要（四类分开）**
- **工程验证 VERIFY PASS**（以 `verification_report.json` 的 `engineering_verification.pass` 为准）：14 项单测；B1 及三阶段各两次冷重放（`PYTHONHASHSEED=0/1`）PNG 字节一致且等于保存成图；12 个 C 变体重放等于成图；6 个视频 ffprobe；B0/A/B/AB 与旧 `lesson.mp4` 哈希相对 M1.0 未变。
- **独立双审（最终）**：`m11-alignment` **REVISE / confidence 0.86 / G3 NOT_PASSED**；`m11-detail` **REVISE / confidence 0.92 / G3 NOT_PASSED**（均独立重算，未改画稿/指标）。主要未过项：明暗相关 r=0.108（成图 0.057）< 0.45；成图腕宽 185 vs 132（+53）；作者几何 y=880 单行 +6px 是最小误差行，780–840 为 +14…+42px；成图下 B1 前臂右缘/负形 IoU 反较 B0 更差。
- **绘画质量验收 G3：NOT PASSED / REVISE**。**作者几何**口径（验收前写定、事后审计；不宣称严格预注册）11 项门中 10 项通过，明暗相关 **0.108 < 0.45 失败**；补做的**成图暖色蒙版口径**（`B1_rendered`）11 项仅 1 项通过（腕宽 **185px vs 参考 132**、剪影 IoU **0.6904**、明暗相关 0.057）——平笔扫描填充外溢/柔边光晕使成图剪影比作者多边形宽。**不得宣称 B1 腕宽已接近参考**：138px 只是作者几何，成图仍偏宽。G3 未过，新优化基准不冻结。
- **优化验收**：C 实验固定 `time_scale=1.0`；逐区推荐 **C1_seg**（指骨分段，负形 IoU 0.268→0.468、锚点 9.95→7.85px）、**C2_landmark**（腕骨+3 横纹，对比 0.137→0.173、暗谷 1→3）、**C3_planes**（教学示范，对比 0.204、边缘 0.102；成本/明暗大形优先 **C3_ribbon**，宽度 MAE 29.6px、亮度相关 0.335）、**C4_facet**（分面，对比 0.247→0.310、褶谷 74→94）；`C_best` 未生成。C 变体是区域隔离研究，不是整图质量。
- **教学验证**：`lesson_b1_teaching.mp4` 160s（15/30/20/15/10/10，含 B0 错误示范→B1 回退重画、局部放大；仅开头拇指柱/掌根 0.32–0.57× 慢放，其余 1.3–9.6× 快进）；`lesson_b1_full.mp4` 重放全部 1,454 笔；对照暂停改为同 `s` 笔完成时刻。s0217 手部 ROI MAE：A 3.514e-4→**9.046e-6（约 38.9×）**，B 1.057e-3→6.708e-4（×1.58），AB 1.065e-3→6.782e-4（×1.57）；**没有复现 393×/1.78e-6**，B/AB 残差来自重采样近似而非暂停错位。`lesson.md` 第七章方向已改为“由指尖向指根”并自动检查通过。**真人学习效果未验证（0%）**。

## 范围与结论（TL;DR）
- **M0**：libmypaint 1.6.1_1 适配层 + 自研图层画布 + 事件日志 + 五预设 + 校准页 + 冷重放。
  - 14 项单元测试通过；两次独立进程冷重放 RGBA/PNG 字节一致；`runs/B0/final.png` 与冷重放 PNG 字节一致。
- **M1**：B0 局部初稿（280 笔、13 图层、14 章、采样时长 241.158s），**仅使用 flat（106 笔）+ taper（174 笔）**；pencil/airbrush/eraser 仅 M0 校准验证、未用于 B0。风格化为手绘研究，不是照片级临摹。
- **优化**：A（删并笔）N 272、K 1103、T 389.3s；B（轨迹重拟合）N 280、K 1097、T 372.4s；AB（A→B）N 272、K 1081、L 52,357.5px、T 362.1s（相对 B0：N −8、K −3.4%、L −9.8%、T −9.6%）。
  - 保护门：A 最大保护区 MAE 0.000040；AB 最大保护区 MAE 0.001529、最大锚点增量 0.937px，均在门限内（≤0.002 / ≤1.55px）。
  - **推荐口径**：**教学推荐 A**（画面几乎不变、N −8、L −9.8%、不提速）；**AB 为时间效率研究候选**（T −9.6% 主要来自 0.88× 时间压缩，笔速均值 +13.6%，跟画难度上升）；B 单独 N 未减，不满足 N 减笔门（仅作 AB 组件）。详见报告 §5。
  - 更激进 B 候选（eps 0.8/1.2/1.5）未过门，已记入 `frontier.csv` 并拒绝；未做 60 候选全局搜索。
- **双审**：两位独立上下文审查者——**对齐审查 PASS（confidence 0.80）**、**细节审查 REVISE（confidence 0.82）**；**G3 未通过、整体 REVISE**（M0 通过；M1 工程/教学视频成立；F1–F4 结构级艺术问题未修）。findings 与逐项处置见 [`reviews/`](reviews/) 与报告 §6；主 Agent 不代写、不改写 verdict。
- **教学视频**：`lesson.mp4` 1080×1920@30fps（7,236 帧），每帧由事件流逐样本增量渲染；HUD 独立叠加。`comparison_A.mp4`（B0 vs A，教学推荐）与 `comparison.mp4`（B0 vs AB，时间效率候选）均 1920×1080@30fps、12.4s，8.2–10.0s 腕部转折暂停 1.8s；三栏为 B0 | 优化稿 | 绝对差 ×22。
- **未做**：整图八阶段 R0/Q、全局 60 候选搜索、真人学习者试验、照片级写实重画；T 是固定计时模型估计不是真人实测。

## 目录结构
```
draw_heart/
├── PHASE1_PLAN.md                 # 冻结的第一阶段计划（G0–G5、门、协议、AB 设计）
├── README.md                      # 本文件
├── lesson.md / lesson.mp4         # 逐笔教学脚本 + 1080×1920 教学视频
├── comparison_A.mp4               # B0 vs A 并排对照（教学推荐；腕部转折暂停）
├── comparison.mp4                 # B0 vs AB 并排对照（时间效率研究候选；腕部转折暂停）
├── metrics.csv / frontier.csv     # 成本/误差实测 + 探索前沿与停止原因
├── manifest.json                  # 交付物 SHA-256、大小、版本、命令、审查索引
├── docs/
│   ├── ENVIRONMENT.md             # 环境、构建、复现命令、运行时约定
│   ├── EXECUTION_LOG.md           # 实际时间线、失败与回退
│   └── PHASE1_REPORT.md           # 第一阶段中文报告（对账 G0–G5）
├── src/                           # 引擎：engine.py / adapter.py / sampling.py / paintlib.py / presets.py / native/
├── presets/                       # 五预设 JSON + index.json（哈希）
├── calibration/                   # 校准页、自测图、M0 报告、冷重放记录
├── replay/                        # 冷重放 CLI、两次 seed 的 PNG/JSON、report.json
├── runs/
│   ├── B0/                        # 初版：events.jsonl / final.png / run.json
│   ├── A/  B/  AB/                # 三个优化候选（同样结构）
│   └── compare/                   # 并排图、差异图（×12）
├── reference/
│   ├── source.jpg                 # 实际参考图副本（只读原附件）
│   └── analysis/                  # anchors.json / palette.json / REBUILD_NOTES.md / 视口裁切
├── reviews/                       # 两位独立审查者的 JSON + README
├── checkpoints/                   # B0 关键帧、教学抽帧、末帧画布
├── scripts/                       # build_adapter / make_presets / make_calibration / paint_study / make_variants / render_lesson / verify_phase1
├── study/                         # B0 迭代预览 v1–v10（历史）
└── tests/test_m0.py               # M0 单元测试（14 项）
```

## 快速复现
```bash
cd /path/to/painted-skin

# 0) 环境：见 docs/ENVIRONMENT.md（macOS arm64, Python 3.9.6, libmypaint 1.6.1_1, ffmpeg 9.0.2）

# 1) 单元测试（14 项）
python3 -m unittest tests.test_m0 -v

# 2) 冷重放（两次 seed 哈希应一致）
PYTHONHASHSEED=0 python3 replay/replay.py --events runs/B0/events.jsonl --out replay/B0_seed0.png --report /tmp/r0.json
PYTHONHASHSEED=1 python3 replay/replay.py --events runs/B0/events.jsonl --out replay/B0_seed1.png --report /tmp/r1.json

# 3) 变体 + 指标 + 差异图 + 锚点
python3 scripts/make_variants.py

# 4) 视频（约 6–7 分钟；可先 --preview 看 12 帧）
python3 scripts/render_lesson.py --mode lesson
python3 scripts/render_lesson.py --mode comparison   # comparison.mp4 (B0 vs AB) + comparison_A.mp4 (B0 vs A)

# 5) 一键核对（测试/重放/视频/哈希/指标）
python3 scripts/verify_phase1.py
```

## 关键门限（来自 PHASE1_PLAN.md）
- 压缩容差（相对 B0）：宽 256 缩略灰度 MAE、全图 RGB MAE、各保护区 RGB MAE 的增量均 ≤ **0.002**；单锚点偏差增量 ≤ **1.55px**（画面对角线 0.1%）。
- 动作成本：N 至少少 1 笔；A/K/L/T 各 ≤ B0 的 **110%**；不得靠只改时间戳或破坏急转/压感/教学可读性。
- 审查：只启动两位独立审查者（对齐 / 细节），先看画面与回放、后看成本；各自 JSON，不互签；主 Agent 不自签 PASS。**实际：对齐 PASS / 细节 REVISE → G3 未通过、整体 REVISE；未修项见报告 §6。**
- 诚实：参考图不一致、局部范围、未测项、风格化局限、任何 REVISE 未修项都必须明示。

## 边界（不做/未测）
- 只做 M0–M1 **局部**（手/腕/前臂/白褶袖口），不是整幅 1727×2428 成图，不做整图 R0/Q、全局 60 候选搜索、真人学习者试验。
- 参考图若本应为 `149628477_p0.jpg`（摩天轮），M1 需重做；本仓库结论仅对实际附件负责。
- 作品为风格化手绘研究；手部解剖、白褶层次、蝴蝶形体是概括的，不是照片级临摹。
- 时间 T 为固定计时模型估计（样本末时间 + 220ms·N + 45ms·K + 300ms·S），非真人学习/作画实测；教学效果未做真人验证。
- 视频为无声 H.264 有损成片；画布末帧与 `final.png` 逐像素核对、成片末帧解码核对见 `manifest.json`。
- 审查为「单模型环境下的独立上下文审查」，不冒称人类画师盲评。

## 许可与来源
- 参考图来自用户随附附件，仅用于本次研究/审查；未外传。
- libmypaint 为开源库（Homebrew 安装）；本仓库自研代码为本次任务产物。
