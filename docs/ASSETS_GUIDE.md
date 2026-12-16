# Moon 素材与资产指南（R70 快照 · 2026-12-16）

> 这份文档回答：**原画、成图、对照板、指标、视频、控件分别在哪？哪个是当前版本？哪些是历史/弃用？怎么打开与核验？**
> 入口：[README.md](../README.md) · 代码：[docs/CODE_MAP.md](CODE_MAP.md) · Prompt：[PROMPT_GUIDE.md](../PROMPT_GUIDE.md)
> 本轮只做整理与索引：**未删除、未移动、未覆盖**任何绘画归档或他人报告。

> **R69 更新（21:05）**：仓库已新增 `runs/Moon_R69/`（成图/事件/计划/预览/run；4044 笔；sha256 `b54938d6aa7c1b51`）与 `reports/moon_junctions/`（「轮廓与交界 · R69」：`index.html`、`full.html`、`R68.json`、`R69.json`、`results.log`、`ribbon.png`、`hair.png`）。动作核验在 `reports/moon_brush/R69/`（`controls.jsonl`、`audit.json`）。R69 的指标口径是 10 个交界区 + 11 条路径（交界区 RGB 9.433→9.178、梯度 12.331→11.682；路径梯度 10.036→5.980，−40.4%）；R68 的 15 区全量评估仍见 `reports/moon_lustre/`。


## R70 验收入口

下载 [全幅滑块](../reports/moon_ink/full.html) 和 [17 个局部](../reports/moon_ink/index.html)，在浏览器中打开。[阶段图](moon_ink.md)展示了扣头、鬓发和颈带的遮挡顺序。另见 [4,245 笔成图](../runs/Moon_R70/final.png)、[受限控件](../reports/moon_brush/R70/controls.jsonl)与[重放记录](../runs/Moon_R70/final.replay.json)。

## 0. R68 分区评估（历史）

1. 打开 R68 交互审查页：`reports/moon_lustre/index.html`（标题「发影、反光与水痕 · R68」）——看原画 / 成画 / 15 个局部。
2. 打开全幅原尺寸：`reports/moon_lustre/full.html`（可缩放）。
3. 看成图：`runs/Moon_R68/final.png`；原画：`reference/source.jpg`。
4. 看每区指标：`reports/moon_lustre/summary.log`（R67→R68 每区 RGB/细节）与 `metrics.json`。
5. 看验收：`reports/moon_lustre/verify.log`（冷重放哈希）、`tests.log`（59 项）、`reports/moon_brush/R68/audit.json`（受限动作 + 逐字节一致）。
6. 看独立复核：`reports/moon_audit/README.md`（R64→R66 的退步块、漏边定位、五列对照板）。
7. 看教学视频：`moon_R66_full_strokes_1080p.mp4`（当前已渲染的最新完整视频；R67/R68 改笔视频在 `reports/moon_lesson/` 生成中）。

> 不想翻目录？`assets/moon/` 是本次整理的**精选素材入口**（相对软链接，指向下面这些权威文件）。

## 1. 权威快照与哈希

| 资产 | 路径 | 大小 | sha256 前 16 位 |
|---|---|---:|---|
| 原画参考（只读） | `reference/source.jpg` | 643 KB | `b7a2c6a98cbfbd9a` |
| **R68 成图** | `runs/Moon_R68/final.png` | 3.99 MB | `9d25d55b6b972ea5` |
| R68 事件流 | `runs/Moon_R68/events.jsonl` | 15.3 MB | `062f251790c603c1` |
| R68 改笔计划 | `runs/Moon_R68/plan.json` | 133 KB | `0de9946b0fa93b3f` |
| R68 受限控件 | `reports/moon_brush/R68/controls.jsonl` | 1.38 MB | `897947f686dd16fb` |
| R68 动作核验 | `reports/moon_brush/R68/audit.json` | 8.6 KB | `c75e771bda740e1e` |
| 教学视频（R66 完整版） | `moon_R66_full_strokes_1080p.mp4` | 185 MB | `c61ad45ba6dc5bbd` |

- 原画来源说明：实际随附 `124539880_p0.jpg`（1727×2428，深靛蓝暗场中的银蓝发少女与抬手、青蓝蝴蝶、白褶袖口）；见 `reference/analysis/REBUILD_NOTES.md`。对外分享前请自行确认原图授权。
- R68 冷重放：`png_sha256 = 9d25d55b…`；`history_match = true`；`isolated_png_match = [0,1]`；受限控件 `byte_identical = true`（`reports/moon_lustre/verify.log`、`reports/moon_brush/R68/audit.json`）。
- 校验：`shasum -a 256 <file>`；完整哈希见 `runs/Moon_R68/final.replay.json` 与 `reports/moon_brush/R68/audit.json`。

## 2. 素材目录总览

| 路径 | 内容 | 当前角色 |
|---|---|---|
| `reference/source.jpg` | 原画 1727×2428 | 唯一参考；只读；仅评价/观察 |
| `reference/analysis/` | 局部裁切 `crop_*`、网格 `grid_*`、锚点 `anchors.json`、调色板 `palette.json`、重建说明 `REBUILD_NOTES.md`、早期视口 `study_viewport_*` | 观察素材；历史视口是 M1.2 局部 |
| `runs/Moon_Rxx/` | 每轮归档：`final.png`、`preview.png`、`events.jsonl`、`plan.json`、`run.json`、`final.replay.json` | **绘画状态的唯一权威**；只读 |
| `reports/moon_<topic>/` | 各轮交互审查页、指标、局部对照、日志 | 报告/素材；按轮次命名 |
| `reports/moon_brush/Rxx/` | 受限控件 `controls.jsonl` + 动作核验 `audit.json` | 冷重放/动作契约证据 |
| `reports/moon_lesson/` | 教学视频分块、预览、联系表、清单、验证 | 视频生产；**渲染中勿抢写** |
| `assets/` | 早期 M1.2 对照海报（`side_by_side*`、`hand_closeup_compare` 等） | 历史资产 |
| `assets/moon/` | 本次整理的 R68 精选素材软链接 + 说明 | 快速入口；不复制、不替代权威文件 |
| `docs/` | 历史报告、环境、代码/素材指南、M1.2 README 归档 | 文档 |
| `archive/` | M1.0/M1.1 归档清单与旧视频 | 冻结历史 |
| `checkpoints/`、`study/`、`calibration/`、`reviews/` | 早期阶段检查点/研究/校准/独立评审 | 历史阶段产物 |
| 根目录 `*.mp4` | M1.2 教学/对照视频 + Moon 视频 | 见 §5 |

## 3. R68 报告目录（`reports/moon_lustre/`，23 MB）

| 文件 | 内容 |
|---|---|
| `index.html` | **交互审查页**（2.7 MB）：原画 / 成画 / 15 个局部；标题「发影、反光与水痕 · R68」 |
| `full.html` | 全幅原尺寸可缩放对照（6.2 MB） |
| `metrics.json` | 15 区 `rgb/tone/detail/p95/miss/extra/noisy` + 每区候选点/信号；`report.R67` 与 `report.R68` |
| `summary.log` | 15 区 `R67 → R68` 的 RGB/细节速览 |
| `verify.log` | 历史链、隔离冷重放、`png_sha256`、`history_match`、`isolated_png_match` |
| `audit.log` | 受限控件/放慢节奏/逐字节一致；3983 笔、21,852 控制点 |
| `tests.log` | 59 项单测通过 |
| `*_final.png` | 8 个高倍局部对照：`face_final.png`、`arm_final.png`、`hair_final.png`、`right_final.png`、`gloss_final.png`、`trail_final.png`、`bangs_final.png`、`drop_final.png` |
| `face.png`、`arm.png`、`hair.png`、`right.png`、`gloss.png`、`trail.png`、`bangs.png`、`drop.png`、`chin.png`、`neck.png` 等 | 过程/局部素材 |
| `early.json`、`soft.json`、`plan.json`、`build.log`、`replay.log` | 过程记录（计划、早期/柔化试验） |
| `bangs/`、`chin/`、`collar/`、`drop/`、`early/`、`elbow/`、`fore/`、`gloss/`、`glow/`、`left/`、`right/`、`valley/`、`wrist/` 等 | 试验子目录/局部图 |

> 每区到底改善多少，直接看 `summary.log` 或 `metrics.json`；不要只引用均值。R68 的 15 区：RGB 5.729→5.163（−9.9%）、细节 2.959→2.574（−13.0%）、miss 3667→3593、extra 418→353、noisy 750→709。

## 4. 轮次报告地图

| 轮次 | 报告目录 | 主题 | 备注 |
|---|---|---|---|
| R70 | `reports/moon_ink/` | 精细化线稿与遮挡 | 337 个扫描窗口、17 个审查区域 |
| R69 | `reports/moon_junctions/` | 交界与投影 | 10 个区域、11 条路径 |
| R68 | `reports/moon_lustre/` | 发影、反光与水痕 | 15 区评估 |
| R67 | `reports/moon_skin/` | 肤色柔化与带色笔 | 交互：`reports/moon_skin/brush/index.html`；A–E 试验、删五笔对照、`pick.png` / `lean.png` |
| R66 | `reports/moon_optics/` | 手背白蝶 + 银饰水流 | 交互：`reports/moon_optics/index.html` |
| R65 | `reports/moon_optics/` | 银饰水流高光 | 与 R66 同报告；提交 `silver/`、`polish/`、`butterfly/` |
| R64 | `reports/moon_glaze/` | 银饰水膜透色 + 底色联合优化 | 交互：`reports/moon_glaze/index.html`；`comparison.png`、`close.png`、`test.png`、`sheen.png` |
| R63 | `reports/moon_water/` | 水越过银饰（水痕分层） | 交互：`reports/moon_water/index.html` |
| 独立复核 | `reports/moon_audit/` | R64→R65→R66 审计 | `README.md` + `r64/`、`r65/`、`r66/` 的 `review_board.png`、`audit.json`、`worst_blocks.png`、`miss_change.png` |
| 动作核验 | `reports/moon_brush/R68/` | 受限控件 + 审计 | 各轮 `Rxx/` 子目录；`README.md` 解释契约 |
| 视频 | `reports/moon_lesson/` | 逐笔绘画 + 改笔逐笔 | `chunks_*`、`preview_*`、`validation.json`、`manifest.json`、`README.md` |
| 更早 | `reports/moon_metal/`、`moon_silver/`、`moon_clarity/`、`moon_water/`、`moon_regions/`、`moon_review/`、`moon_gloss/`、`moon_hand/`、`moon_eyes/`、`moon_detail/`、`moon_layers/`、`moon_lead/` 等 | R0–R62 的观察/试验/历史 | 有些目录很大（见 §7）；以 `runs/Moon_Rxx/plan.json`、`run.json` 为准 |

**版本链（`verify.log`）**：`R28 → R29 → R30 → R31 → R33 → R34 → R35 → R36 → R38 → R39 → R40 → R41 → R42 → R43 → R44 → R45 → R46 → R47 → R48 → R49 → R50 → R51 → R52 → R53 → R54 → R55 → R58 → R60 → R61 → R62 → R63 → R64 → R65 → R66 → R67 → R68`。R59 没有独立存档；R55 是保留基线。

## 5. 视频素材

| 文件 | 说明 |
|---|---|
| `moon_R66_full_strokes_1080p.mp4` | 185 MB，R66 逐笔完整回放（75% 画布 + 25% 侧栏；15 章；无声） |
| `reports/moon_lesson/chunks_full/`、`chunks_rev/` | 分块渲染（供拼接/重渲）；**生成中，勿改** |
| `reports/moon_lesson/preview_*`、`test_full_0_12.mp4` | 预览/测试片段 |
| `reports/moon_lesson/validation.json`、`full_render_info.json`、`manifest.json`、`README.md` | 视频校验/清单（由 `write_moon_manifest.py` 生成） |
| 根目录 `lesson.mp4`、`lesson_b1_*.mp4`、`lesson_h1_*.mp4`、`comparison*.mp4` | 早期 M1.2 教学/对照视频（历史） |
| 根目录 `moon_R*_revisions_1080p.mp4` | R67/R68 改笔视频（若已渲染则在此；生成中时看 `reports/moon_lesson/`） |

> 教学视频脚本：`scripts/render_moon_strokes.py`（渲染）、`validate_moon_lesson.py`（校验）、`write_moon_manifest.py`（清单）、`make_moon_contact_sheets.py`（联系表）。当前渲染进程/分块属共享工作区，改之前先看 mtime 与进程。

## 6. `assets/` 与 `assets/moon/`

- **`assets/` 旧文件**（M1.2 时代）：`side_by_side_ref_B0_AB.png`、`side_by_side_B0_AB.png`、`hand_closeup_compare.png`、`cuff_closeup_compare.png`、`diff_AB_vs_B0.png`、`lesson_poster.png`——由 `scripts/make_assets.py` 从真实渲染帧生成，保留为历史素材。
- **`assets/moon/`（本次新建）**：26 个相对软链接 + `README.md`，是 R68 的精选入口：
  - 成图/数据：`reference.jpg`、`R68_final.png`、`R68_preview.png`、`R68_events.jsonl`、`R68_plan.json`、`R68_run.json`、`R68_final.replay.json`
  - 审查/指标：`R68_viewer.html`、`R68_full.html`、`R68_metrics.json`、`R68_audit.json`、`R68_controls.jsonl`
  - 局部对照：`R68_face_final.png`、`R68_arm_final.png`、`R68_hair_final.png`、`R68_right_final.png`、`R68_gloss_final.png`、`R68_trail_final.png`、`R68_bangs_final.png`、`R68_drop_final.png`
  - 历史入口：`R67_viewer.html`、`R66_viewer.html`、`R64_board.png`、`R65_board.png`、`R66_board.png`、`R66_full_strokes_1080p.mp4`
- 软链接**指向权威文件**：不占额外磁盘、不会出现第二份过期成图；打开 `assets/moon/README.md` 有逐项说明。拷贝/压缩项目时如软链接失效，直接访问右侧目标路径即可。

## 7. 体积与清理候选（未执行删除）

| 路径 | 大小 | 说明 |
|---|---:|---|
| `runs/` | 5.4 GB | 88 个 `Moon_R*` + 大量 `Moon_Lead*` / `LeadAI_*` 实验 |
| `runs/LeadAI_single_stage/` + `runs/LeadAI_single/` + 其余 `LeadAI_*`/`Moon_LeadAI_*` | **约 2.4 GB** | **已弃用 MLP 分支**；可归档/清理候选 |
| `reports/moon_layers/` | 1.1 GB | 早期分层观察，历史 |
| `reports/moon_lead/` | 180 MB | 早期 Lead 分支报告 |
| `reports/moon_analyzer/` | 138 MB | 分析器离线缓存/页面 |
| `reports/moon_lead_ai/` | 95 MB | 已弃用 MLP 报告 |
| `reports/moon_lesson/` | 73 MB | 视频分块/预览（生成中） |
| `reports/moon_diag/` | 73 MB | 早期诊断 |
| `reports/moon_gloss/` | 59 MB | 光泽试验 |
| `reports/moon_skin/`、`moon_hand/`、`moon_review/`、`moon_detail/`、`moon_eyes/`、`moon_metal/`、`moon_direct/`、`moon_lustre/`、`moon_explore/`、`moon_brush/`、`moon_cleanup/`、`moon_optics/`、`moon_water/`、`moon_silver/`、`moon_clarity/`、`moon_glaze/`、`moon_audit/`、`moon_regions/` | 6–38 MB 各 | 各轮报告/素材；通常保留 |

**清理原则**：① 先备份/归档再删；② 只清理明确标为 deprecated 的 `LeadAI*`/`Moon_LeadAI*` 与 `moon_lead_ai/`，不要动 `runs/Moon_R*`；③ 不删任何 `final.png`、`events.jsonl`、`plan.json`、`controls.jsonl`、`audit.json`、`metrics.json`；④ 本轮未执行任何删除。

## 8. 打开与复验

```bash
cd /path/to/painted-skin

# 图形界面：直接双击/浏览器打开
open reports/moon_lustre/index.html       # R68 交互审查
open reports/moon_lustre/full.html        # R68 全幅
open reports/moon_skin/brush/index.html   # R67 肤色试验
open reports/moon_optics/index.html       # R66 白蝶/银饰
open reports/moon_glaze/index.html        # R64 水膜
open reports/moon_water/index.html        # R63 水痕
open reports/moon_audit/README.md         # 独立复核

# 冷重放（逐字节核验）
python3 -B replay/brush_only.py reports/moon_brush/R68/controls.jsonl /tmp/R68.png
cmp /tmp/R68.png runs/Moon_R68/final.png

# 哈希
shasum -a 256 runs/Moon_R68/final.png reference/source.jpg
```

## 9. 命名约定

| 名称 | 含义 |
|---|---|
| `runs/Moon_R68/` | 第 68 轮归档；`final.png` 成图、`events.jsonl` 事件（4016 条含 3983 笔）、`plan.json` 改笔计划、`run.json` 元数据、`final.replay.json` 冷重放记录、`preview.png` 预览 |
| `reports/moon_lustre/` | R68 报告（“lustre”= 光泽）；R67=`moon_skin`、R66/65=`moon_optics`、R64=`moon_glaze`、R63=`moon_water` |
| `reports/moon_brush/R68/controls.jsonl` | 受限控件：每笔预设/图层/颜色/笔径/压力/时间/控制点；不含参考像素 |
| `*_final.png` | 局部高倍对照（原画 / 候选 / 差值等） |
| `index.html` / `full.html` | 交互审查页 / 全幅原尺寸页 |
| `*_replay.json` | 冷重放元数据（宽高、origin、哈希、耗时、libmypaint 版本） |
| `assets/moon/R68_*` | 本次整理的精选软链接（指向上述权威文件） |

## 10. 来源、边界与诚实声明

- 原画：`reference/source.jpg` 是用户随附图的副本（`124539880_p0.jpg`，1727×2428）；`reference/analysis/REBUILD_NOTES.md` 记录来源、视口与锚点。
- 成图：由 `runs/Moon_R68/events.jsonl` 经 libmypaint 从空白画布重放；**无原图贴底、无切碎拼贴、无纹理克隆、无隐藏蒙版、无生成式补图**。参考只进评价/观察。
- 视频：由真实重放/事件生成；无声；教学文字/镜头为后加，不改变绘画输入。
- 已知局限：15 区整体 miss 仍 3593；胸前明暗/内侧阴影/垂落水珠在 R68 中 miss 上升；高光/水膜仍偏“干净”，暗面纹理/饱和度未完全达到原画；完整视频最新只到 R66 完整版（R67/R68 改笔视频生成中）。
- 本指南只做索引；若与 `runs/Moon_R68/` 或 `reports/moon_lustre/` 的实测冲突，以后者为准，并请更新本文件。

---

*2026-12-16 更新至 Moon_R70。早期快照与本地目录清单仅供追溯。*
