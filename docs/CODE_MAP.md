# Moon 代码地图（R70 快照 · 2026-12-16）

> 这份文档回答三个问题：**哪些文件是当前主线？每个脚本负责什么？要改画/复核该从哪进？**
> 机器可读的完整清单（230 个文件，逐文件分类 + 一行说明 + 大小 + 修改时间）：
> [`docs/code_inventory.json`](code_inventory.json) · [`docs/code_inventory.csv`](code_inventory.csv)
> 重新生成：`python3 -B scripts/catalog_project.py`（只读扫描，不碰绘画）。
> 素材与报告见 [`docs/ASSETS_GUIDE.md`](ASSETS_GUIDE.md)；给 AI 的改画指令见 [`PROMPT_GUIDE.md`](../PROMPT_GUIDE.md)。

> **R69 更新（2026-12-16 21:05）**：仓库已收录 `runs/Moon_R69/`（4044 笔；parent R68；70 ops = 67 insert + 2 create_layer + 1 delete；新层 `junction_tips`、`junction_ribbon`）与 `reports/moon_junctions/`（「轮廓与交界 · R69」）。R69 的审计：62 tests OK、`byte_identical: true`、sha256 `b54938d6…`。下文 R68 的 15 区指标仍是最近一次全量分区评估；R69 的指标口径是 10 个交界区 + 11 条轮廓/接缝路径。


## 0. 先记结论

- **核心引擎**在 `src/`（9 个源码/原生文件）+ `presets/`（5 支预设）+ `replay/`（2 个重放入口）+ `tests/`（13 个测试文件，共 62 项）。
- **当前主线是 R63–R70**；最新 `Moon_R70`。每轮一个 `scripts/moon_*.py` 家族 + `runs/Moon_Rxx/` 归档 + `reports/moon_*/` 审查页。
- **R68 的生成/审查脚本**：`scripts/moon_lustre.py`、`moon_lustre_base.py`、`moon_lustre_finish.py`、`moon_lustre_review.py`；归档在 `runs/Moon_R68/`；审查页 `reports/moon_lustre/index.html`。
- **独立复核工具**：`scripts/moon_audit.py`（只读，输出 `audit.json` + 五列对照板）；现有独立审计在 `reports/moon_audit/`。
- **不要动**：`runs/Moon_R*`（只读归档）、`reference/`（参考只读）、别人的 `reports/moon_lustre/`、`scripts/moon_lustre*`、`reports/moon_lesson/`。改画请写新版本 `Moon_Rxx`。
- **已停用**：MLP 排序分支 `scripts/lead_ai_*.py`（21 个）、`scripts/lead_*.py`（历史 Lead 分支）、`runs/LeadAI_*`、`runs/Moon_LeadAI_*`、`reports/moon_lead_ai/`。**不要继续训练**；这些只作归档。

## 1. 数据流（一眼看懂）

```text
reference/source.jpg  ──只读──►  观察工具（moon_loupe / moon_analysis / moon_audit / moon_patch_review …）
                                        │  只产出测量、局部放大、坐标、误差与建议
                                        ▼
                              大模型/画师写 plan.json
                              （patch / insert / delete / create_layer）
                                        │
                                        ▼
                     scripts/moon_<round>.py  ──►  runs/Moon_Rxx/
                     （R68: moon_lustre*.py）        ├─ plan.json        改笔计划（145 ops）
                                                     ├─ events.jsonl    完整事件流（4016 events / 3983 strokes）
                                                     ├─ final.png       成图
                                                     ├─ preview.png     预览
                                                     ├─ run.json        元数据（笔数、备注、父版本）
                                                     └─ final.replay.json 冷重放哈希
                                        │
              ┌─────────────────────────┴─────────────────────────┐
              ▼                                                   ▼
   replay/brush_only.py 受限控件重放               reports/moon_<round>/
   （只吃 controls.jsonl，从空白画布重画）           ├─ index.html     交互审查页
   cmp → 与 final.png 逐字节一致                    ├─ full.html      全幅原尺寸
   reports/moon_brush/Rxx/{controls,audit}.json     ├─ metrics.json   分区指标
                                                     └─ *_final.png    局部对照
```

**关键事实**：参考图只在评价/观察侧读取；绘画侧只接收 `presets/` + 笔触事件。`replay/brush_only.py` 连参考图路径都不接收，只读 `controls.jsonl`。

## 2. 核心引擎（`src/` + `presets/` + `replay/` + `tests/`）

| 文件 | 作用 | 备注 |
|---|---|---|
| `src/engine.py` | 确定性分层画布；libmypaint 预乘 RGBA16 表面；float32 sRGB 合成；`read_events_jsonl` / `replay_events` | 不读取参考图；只接受注册预设与事件 |
| `src/adapter.py` | 编译后的 `libpaint_adapter.dylib` 的 ctypes 绑定 | 只暴露 create/clear/free、load preset、submit samples、mix 等；不接受文件路径 |
| `src/native/paint_adapter.c` | 原生适配器（libmypaint 调用 + 混色/柔化笔尖） | 改完需 `bash scripts/build_adapter.sh` |
| `src/presets.py` | 预设加载、确定性 MyPaint brush JSON 构造 | 五支冻结预设 |
| `src/sampling.py` | 控制点插值、执行采样冻结 | 事件存稀疏控制点；重放可用冻结采样或重建 |
| `src/brush_limits.py` | Moon 画笔契约：校验笔触、反推稠密采样、`audit`/`rebuild` | 当前 1727×2428 的工程边界，不是生理测量 |
| `src/mixing.py` | 无色、图层本地的 blur/smudge 混色 | 只读当前图层已画出的预乘 RGBA；不接受指定颜色/外部像素 |
| `src/paintlib.py` | 早期手绘 Phase 1 的授权辅助（多边形填充展开成 flat 笔触） | 历史；M1.2 用 |
| `presets/*.json` | `airbrush` / `eraser` / `flat` / `pencil` / `taper` + `index.json` | 冻结；附 `_UPSTREAM_LICENSE.txt`；`make_presets.py` 可重建 |
| `replay/replay.py` | 事件日志冷重放 CLI（`--events --out`） | 默认 647×1410 是 M1.2 局部；Moon 全图传 `--width 1727 --height 2428 --origin 0 0` |
| `replay/brush_only.py` | 受限 controls 冷重放，固定 1727×2428 | `python3 -B replay/brush_only.py controls.jsonl out.png` |
| `replay/B0_seed*.png` | M1.2 冷重放种子校验产物 | 历史 |
| `tests/test_m0.py` 等 12 个 | 引擎/预设/采样/混色/brush_limits + Moon 工具测试 | `python3 -B -m unittest discover -s tests` → 59 项通过 |

## 3. 当前 Moon 主线（R63–R70）

| 轮次 | 主题 | 生成/试验脚本 | 审查/报告脚本 | 归档 | 报告 |
|---|---|---|---|---|---|
| R63 | 水越过银饰（水痕分层） | `moon_water.py` | `moon_water_report.py` | `runs/Moon_R63/` | `reports/moon_water/` |
| R64 | 银饰水膜透色 + 底色联合优化 | `moon_glaze.py` | `moon_glaze_report.py` | `runs/Moon_R64/` | `reports/moon_glaze/` |
| R65 / R66 | 银饰水流高光 / 手背白蝶 | `moon_optics.py`、`moon_optics_trials.py` | `moon_optics_check.py`、`moon_optics_report.py` | `runs/Moon_R65/`、`R66/` | `reports/moon_optics/` |
| R67 | 肤色柔化与带色笔 | `moon_skin_trials.py`、`moon_skin_render.py`、`moon_skin_finish.py` | `moon_skin_review.py`、`moon_skin_report.py`、`moon_skin_probe.py`、`moon_skin_section.py` | `runs/Moon_R67/` | `reports/moon_skin/` |
| **R68** | **发影、反光与水痕** | **`moon_lustre.py`**、`moon_lustre_base.py`、`moon_lustre_finish.py` | **`moon_lustre_review.py`** | **`runs/Moon_R68/`** | **`reports/moon_lustre/`** |
| **R69** | **轮廓与交界** | `moon_junction_paint.py`、`moon_junction_scan.py`、`moon_junctions.py` | `moon_junction_review.py` | `runs/Moon_R69/` | `reports/moon_junctions/` |
| **R70** | **精细线稿与遮挡** | `moon_ink.py`、`moon_ink_marks.py`、`moon_ink_refit.py`、`moon_ink_stack.py`、`moon_ink_guard.py` | `moon_ink_check.py`、`moon_ink_process.py`、`moon_ink_review.py` | `runs/Moon_R70/` | `reports/moon_ink/` |

**R70 具体入口**

见[精细线稿与阶段重放](moon_ink.md)。从公开快照可以重放第 9、13、14、16 阶段、重建 17 个局部对照及全画滑块。历史分支核验需要完整工作目录。

**R68 具体入口**

- 改笔计划：`runs/Moon_R68/plan.json`（145 ops = 142 insert + 3 create_layer；新层 `lustre_planes` / `lustre_light` / `lustre_trails`；taper 128、airbrush 12、blur 2）
- 归档元数据：`runs/Moon_R68/run.json`（`parent_version: Moon_R67`，`stroke_count: 3983`）
- 成图：`runs/Moon_R68/final.png`（sha256 前 16 位 `9d25d55b6b972ea5`）
- 受限控件：`reports/moon_brush/R68/controls.jsonl`（sha256 `897947f6…`）；核验 `audit.json`（byte_identical true）
- 指标：`reports/moon_lustre/metrics.json`（15 区）；`summary.log` 是 R67→R68 每区 RGB/细节；`tests.log` 59 项；`verify.log` 冷重放
- 审查页：`reports/moon_lustre/index.html`（标题「发影、反光与水痕 · R68」）；全幅 `full.html`
- 局部对照：`face_final.png`、`arm_final.png`、`hair_final.png`、`right_final.png`、`gloss_final.png`、`trail_final.png`、`bangs_final.png`、`drop_final.png` 等
- 本轮渲染/归档命令（见 `moon_lustre_review.py` 与 R68 日志）：`python3 -B scripts/moon_lustre.py` → `moon_lustre_base.py` / `moon_lustre_finish.py` → `moon_lustre_review.py`；最早入口脚本 `moon_lustre.py` 同时含局部 study 与最终归档逻辑（以实际日志/计划为准）

## 4. 观察、测量、审计工具（大模型的眼睛）

| 脚本 | 用途 | 典型命令/输出 |
|---|---|---|
| `moon_audit.py` | **独立复核**：候选 vs 基线 vs 原画；RGB/细节/漏边/多边/杂点、lap_std、饱和度、改动掩码、16px 退步块、五列对照板 | `python3 -B scripts/moon_audit.py --candidate R65 --base R64 --profile water --out reports/moon_audit/r65` |
| `moon_analysis.py` | 阶段感知的 Moon 测量（多尺度、边缘/色块/引导、局部误差） | 被 `moon_analyzer.py` 等复用 |
| `moon_analyzer.py` | 从真实绘画时间线生成离线审查页 | `reports/moon_analyzer/index.html` |
| `moon_loupe.py` | **多尺度放大镜**：全图→512→128→32 上下文、任意亮度/颜色剖面、单笔隐藏对照 | R59 观察台；`reports/moon_metal/` 等 |
| `moon_patch_review.py` | 只读局部复核：编译 plan、重放、并排对照、near | 改笔前看局部 |
| `moon_progress.py` | 按章节真实重放、单点追溯 | 历史进度 |
| `moon_regions.py` | 固定区域指标的只读对比（`features`/`difference`/`summarize`） | 被 `moon_audit.py` 复用 |
| `moon_profiles.py` / `moon_sections.py` | 同一位置的亮度/颜色剖面、法线截面 | 轮廓/过渡诊断 |
| `moon_relief.py` | 明暗脊/谷（ridge/trough）检查 | 新增于 R68 后 |
| `moon_history.py` / `moon_timeline.py` | 追加式历史 / 把 plan 编译成时间顺序事件流 | 历史与时间线 |
| `moon_rollback.py` / `moon_revise.py` / `moon_prune.py` / `moon_select.py` | 回滚单笔、重拟合、删笔、选择 | 改笔归因 |
| `moon_glaze.py` | 透明叠色数学：`rgb_solution(under, through, over, alpha, target, …)`、有效不透明度、交叉实验取色 | R64 的调色计算核心 |
| `moon_water.py` / `moon_optics.py` / `moon_skin_*` / `moon_lustre*` | 各轮试验生成与审查 | 见 §3 |
| `audit_moon_brush.py` | 受限笔触校验：预设/字段/控制点/密度/急转/平移重复 + 放慢核验 | `python3 -B scripts/audit_moon_brush.py R68` |
| `inspect_moon_brush.py` | 单笔隔离展示（空白纸上的真实笔触） | 查笔形 |
| `moon_compare_full.py` | 打包原画与重放 PNG 的离线对比 | 可移植对照 |
| `check_moon_detail.py` / `check_moon_direct.py` | 干净目录冷重放 / 事件预算与独立重放 | 验收辅助 |
| `measure_moon_clarity.py` / `verify_moon_clarity.py` | R64 清晰度重算与校验 | R64 报告 |
| `verify_moon_history.py` | 从历史重建实验标签并校验重放 | 历史核验 |

## 5. 教学视频 / 资产生产

| 脚本 | 作用 | 产物 |
|---|---|---|
| `render_moon_strokes.py` | 逐笔绘画视频：75% 画布 + 25% 原图/步骤讲解（无声，1080p30） | 根目录 `moon_R66_full_strokes_1080p.mp4` 等；分块 `reports/moon_lesson/chunks_*` |
| `validate_moon_lesson.py` | 用源 final PNG 校验视频渲染 | `reports/moon_lesson/validation.json` |
| `write_moon_manifest.py` | 生成 `reports/moon_lesson/{manifest.json,README.md}` | 视频清单 + 哈希 |
| `make_moon_contact_sheets.py` | 为两段 Moon 教学视频生成带标签联系表 | `reports/moon_lesson/contact_sheet_*.jpg` |
| `render_teaching_b1.py` / `render_teaching_h1.py` | M1.2 教学视频渲染（历史） | `lesson_b1_*.mp4`、`lesson_h1_*.mp4` |
| `render_comparison_sync.py` / `render_lesson.py` | M1.2 状态对齐对照视频 / 流式教学渲染（历史） | `comparison_*.mp4`、`lesson.mp4` |

## 6. 历史与已停用（不要当主线）

### 6.1 MLP 排序分支（已明确弃用）

- 脚本：`scripts/lead_ai_*.py`（21 个）
- 运行：`runs/LeadAI_*`、`runs/Moon_LeadAI_*`（约 **2.4 GB**）
- 报告：`reports/moon_lead_ai/`（95 MB，含 `DEPRECATED` 说明与 `index.html`）
- 状态：**停止、不训练、不推进**。`reports/moon_lead/README.md` 顶部有归档说明。
- 为什么弃用：用户明确「不要训练模型，工具用来辅助大模型，不是搞全自动」。MLP 排序器把角色搞反了。

### 6.2 早期 Lead 分支（历史）

- `scripts/lead_clarity.py`、`lead_manual.py`、`lead_sweep.py`、`lead_targeted*.py`、`lead_water.py`
- 归档：`runs/Moon_Lead32` … `runs/Moon_LeadS16` 等；`reports/moon_lead/`（180 MB）
- 状态：历史探索；当前主线以 `runs/Moon_R70` 为准。

### 6.3 Phase 1 / M1.2 教学原型（历史）

- 脚本：`paint_b1.py`、`paint_c_variants.py`、`paint_h1.py`、`paint_study.py`、`paint_moon*.py`、`evaluate_*.py`、`verify_m1_*.py`、`verify_phase1.py`、`make_manifest*.py`、`make_assets.py`、`make_calibration.py`、`make_variants.py`、`render_teaching_*.py`、`structure_metrics.py`、`audit_actions.py`、`check_lesson_text.py` 等
- 文档：`docs/M1_2_REPORT.md`、`docs/M1_2_ERRATA.md`、`docs/PHASE1_REPORT.md`、`docs/M1_2_README.md`
- 归档：`archive/m1_0/`、`archive/m1_1/`、`archive/legacy_comparison/`
- 状态：已冻结；仍可复现，但不是当前 Moon 主线。14 项 M1.2 测试与 59 项 Moon 测试都在 `tests/`。

### 6.4 早期 Moon 实验（R0–R62 的 one-off）

- `scripts/moon_*.py` 中大量 `moon_gesture_fit.py`、`moon_palette.py`、`moon_r12.py`、`moon_refine_ink.py` 等属于早期探索；分类为 `current_moon` 的脚本也包含 R0–R68 的共享工具与一次性实验。
- 完整逐文件分类见 `docs/code_inventory.json` 的 `category` 字段；一轮到底用了哪些脚本，以 `run.json` 的 notes 与 `reports/moon_*/`、`runs/Moon_Rxx/plan.json` 为准。

## 7. 命名与分类约定

| 前缀/后缀 | 含义 |
|---|---|
| `moon_<round>.py` | 一轮改笔/试验的入口或核心生成器（如 `moon_lustre.py`、`moon_skin_trials.py`） |
| `moon_*_report.py` / `*_review.py` | 从归档成图/重放生成审查页，不参与绘画 |
| `moon_*_probe.py` / `*_section.py` | 只读探测、剖面、假设测量 |
| `moon_*_finish.py` | 把选中的试验归档为新版本（写 `runs/` 的新目录） |
| `audit_*` / `verify_*` / `check_*` | 验收与哈希核验 |
| `lead_*` / `lead_ai_*` | 历史 Lead 分支 / 已弃用 MLP 分支 |
| `paint_*` / `make_*` / `render_*` | 早期 M1.x 或资产生产 |
| `runs/Moon_Rxx/` | 真实绘画状态归档（只读；每轮新目录） |
| `reports/moon_<topic>/` | 某轮/某主题的审查页、指标、对照图 |
| `docs/code_inventory.json` | 全量代码清单（`path/category/summary/bytes/modified`） |

**分类（由 `scripts/catalog_project.py` 生成，230 个文件）**

| 分类 | 数量 | 说明 |
|---|---:|---|
| `current_moon` | 125 | 共享观察工具 + Moon 各轮脚本（含早期 one-off） |
| `legacy_phase1_or_lead` | 40 | M1.2 教学原型 + 早期 Lead 分支 |
| `deprecated_mlp` | 21 | `lead_ai_*.py`（已停用） |
| `core` | 10 | `src/` 9 个 + `build_adapter.sh` |
| `test` | 13 | `tests/` 13 个文件（62 项） |
| `preset` | 7 | `presets/` 5 预设 + index + 上游许可 |
| `replay` | 5 | `replay/` 2 脚本 + B0 种子/报告 |
| `moon_experiment` | 8 | 其他 Moon 实验 |
| `tooling` | 1 | `scripts/catalog_project.py` |

## 8. 运行与验收

```bash
cd /path/to/painted-skin

# 环境/原生适配器（一般不需要重编；改了 src/native 才需要）
bash scripts/build_adapter.sh
python3 -B -m unittest discover -s tests                 # 59 项

# R70 受限控件冷重放 + 逐字节比对
python3 -B replay/brush_only.py reports/moon_brush/R70/controls.jsonl /tmp/moon-R70-replay.png
cmp /tmp/moon-R70-replay.png runs/Moon_R70/final.png
shasum -a 256 runs/Moon_R70/final.png                   # 2883b1fc51c92395485cb2746e40437f1fc73fc603a0fe15b71b37661ea51cd8

# 事件日志重放
python3 -B replay/replay.py --events runs/Moon_R70/events.jsonl --width 1727 --height 2428 \
  --origin 0 0 --out /tmp/moon-R70-events.png --report /tmp/moon-R70-replay.json

# 画笔契约/动作审计
python3 -B scripts/audit_moon_brush.py R70

# 独立复核（内置 water / butterfly 两套 ROI；R68 15 区见 moon_lustre/metrics.json）
python3 -B scripts/moon_audit.py --candidate R65 --base R64 --profile water --out reports/moon_audit/r65
python3 -B scripts/moon_audit.py --candidate R66 --base R65 --profile butterfly --out reports/moon_audit/r66

# 重新生成代码清单
python3 -B scripts/catalog_project.py
```

**验收门槛（当前工程约定）**

1. 真实重放：从空白画布、冻结预设、真实笔触；两次隔离冷重放 PNG 逐字节一致；与归档 `final.png` 相同。
2. 受限控制：`reports/moon_brush/Rxx/controls.jsonl` 通过 `audit_moon_brush.py`；`events`/`controls` 哈希对应。
3. 不退步：颜色/细节改善不得以明显漏边（miss）、多边（extra）、新增杂点（noisy）或暗面纹理丢失为代价；16px 退步块 >0.3 需逐块解释。
4. 全局检查：全幅 MAE、15 区 RGB/细节、漏边/多边/杂点、lap_std、饱和度；视觉至少看全幅 + 高倍局部 + 改动热图。
5. 报告：写清改动、指标、退步、哈希、重放命令；保留旧版不覆盖。

## 9. 共享工作区注意

- **只读**：`runs/Moon_R*`、`reference/**`、`archive/**`；不要移动/覆盖。
- **他人正在写**：`reports/moon_lustre/`、`scripts/moon_lustre*`、`reports/moon_lesson/`、`moon_R66_full_strokes_1080p.mp4`、根目录 `moon_R*_revisions_*.mp4`。改这些前先看 mtime / 进程。
- **新增**：写新版本 `runs/Moon_R71/`（或你负责的新分支）与新报告目录；不要改旧报告。
- **不要 `git add -A`**：仓库里混有大量历史产物与生成物；只提交你明确改动的文件。
- **不要训练模型**、不要自动决策绘画；程序只做观察/测量/调色/坐标/压力/重放。

---

*最后更新：2026-12-16 · 对应最新 `runs/Moon_R68/` · 230 个文件清单见 `docs/code_inventory.*`。*
