# 执行日志（EXECUTION_LOG）· 第一阶段 M0–M1

> 时间均为 2026-12-16 Asia/Hong_Kong（UTC+8）。本日志记录实际做过、失败过与回退过的事；未做的项在报告「未测/边界」列出。
> 本阶段是压缩执行窗口：提议估算 5 工程人日，本次在一个连续会话内完成可复验的局部纵向切片；真实墙钟时间见下表。

## 0. 输入核对（约 11:10–11:18）
- 收到四份输入：`00_Project_Proposal.md`、`01_Painting_Guide.md`、`02_Painting_Optimizer.md`、参考图附件（标签 `124539880_p0.jpg`）。
- 校验参考图：1727×2428 RGB JPEG，SHA-256 `b7a2c6a9…e447bb39`；复制为 `reference/source.jpg`（只读原始附件未改）。
- **发现不一致**：提案默认示例为 `149628477_p0.jpg`（摩天轮/天空/花束/钢架/暗草），实际附件是深靛蓝暗场的银蓝发少女与抬手、白褶袖口。决定以实际附件为准，弃用默认锚点，写入 `PHASE1_PLAN.md` 第 1 节、`reference/analysis/REBUILD_NOTES.md`；报告首页明示。若用户本意是默认图，M1 须重做。
- 首读与视口选择：原图 `x=1080..1727, y=120..1530`（647×1410），包含抬起的右手四指、腕、前臂、白褶袖口、左侧发缘、顶部青蓝蝴蝶大部分、右侧冷白蝶饰；不含脸/眼/头顶。
- 写 `PHASE1_PLAN.md`：G0–G5 门、压缩容差（MAE 增量 ≤0.002、锚点增量 ≤1.55px）、动作成本（N/K/L/T ≤110% B0 且 N 至少少 1）、三角色协议、局部八阶段、A/B 设计、停止条件、交付清单。

## 1. 环境与 libmypaint 适配层（约 11:18–11:25）
- 安装/定位 libmypaint 1.6.1_1：`/opt/homebrew/opt/libmypaint/lib/libmypaint.0.dylib`，SHA-256 `472ad88a…41c4cb`；头文件来自 Homebrew。
- 写 `src/native/paint_adapter.c`（ctypes 桥）与 `scripts/build_adapter.sh`，clang 构建 `src/native/build/libpaint_adapter.dylib`。
- 实现 `src/adapter.py`（ctypes 绑定）、`src/sampling.py`（Catmull-Rom 采样冻结、路径长度、计时模型）、`src/engine.py`（Canvas/图层/混合/剪贴/alpha lock/事件重放）、`src/presets.py`、`src/paintlib.py`（手绘编排）。
- **失败与修复 1：颜色反预乘 bug**。libmypaint 导出缓冲是预乘 RGBA16；最初直接把 RGB 当直通色使用，导致画面偏暗/发黑、浅色变脏。修复：`inv_a = 255.0f / a15`，逐通道反预乘；此后五预设与 B0 颜色正确。此 bug 是 M0 校正页与 B0 迭代中段的主要回退点。
- **失败与修复 2：`fill_polygon` 边缘发虚/缺边**。`src/paintlib.py` 的 `fill_polygon` 依赖 taper 1.35× 带宽的 inset；修正后仍不如 ribbon 稳定，最终 B0 的皮肤大形改用 `ribbon` 实现，未使用 polygon fill。保留 fill_polygon 供其他场景使用。
- **失败与修复 3：airbrush 不可见**。早期 airbrush 单次叠加太淡（低 flow/低 opaque），校准页上几乎看不见；调整 diameter=150、opaque=0.62、hardness=0.10 后可见，校准统计 max_alpha 77。
- M0 单元测试 `tests/test_m0.py` 14 项：presets、sampling、adapter、canvas/layer/blend/clip/alpha_lock、event 校验、进程内重放、跨进程两次重放；期间修正测试预期以匹配实际合成语义（clip_to_below、layer opacity/multiply 等）。

## 2. 五预设与 M0 校准（约 11:25–11:39）
- `scripts/make_presets.py` 重建五预设：`presets/pencil.json`、`taper.json`、`flat.json`、`airbrush.json`、`eraser.json` 与 `presets/index.json`（含 SHA-256、曲线、中文标签、响应说明）。
- `scripts/make_calibration.py` 生成 1600×1260 校准页 `calibration/calibration_sheet.png`：五预设 × 4 压力档 × 快/慢、A 弧线、B 半透明叠色、C 橡皮、D 剪贴；及 `calibration/m0_self_test.png`、`calibration/calibration_events.jsonl`。
- **失败与修复 4：校准页布局重叠/空行**。初版行标签与网格重叠；调整行距、标签列宽、eraser 行改到 `erase_bg` 层上绘制。
- **失败与修复 5：`Image.fromarray(rgba)` 直接转 RGB 错位**。RGBA 数组未转 RGB 就 `save` 成 RGB，导致颜色通道错位/发红；统一 `Image.fromarray(rgba).convert("RGB")` 后再保存。
- 实测：pencil max_alpha 216、线宽 6px；taper max_alpha 251、Ø15 时线宽 22px；flat max_alpha 255、Ø58 时 68px；airbrush max_alpha 77；eraser 正常切负形。
- 冷重放：`replay/replay.py` 从空白表面重放 B0；`PYTHONHASHSEED=0/1` 两次 RGBA SHA-256 相同、PNG 字节一致（`replay/report.json`：events `6a043633…54c10b`，RGBA `5528fe31…b81941c5`，PNG `b648e29d…61d8d66`；replay 0.72s/0.67s）。

## 3. B0 局部初稿迭代（约 11:25–11:39）
- `scripts/paint_study.py` 手绘编排 14 章、280 笔、13 图层；画布 647×1410，origin=(1080,120)；seed 20261216。
- 版本迭代（预览 `study/preview_v1..v10.png`）：
  - v1–v3：构图/暗场/大形草稿；发现背景过平、发缘弱、手偏小。
  - v4–v5：加强蓝紫光弧、白袖口与蝴蝶；**失败**：手部大形用宽笔叠得太软，v5 画面整体糊，指根粘连；回退到更明确的掌宽笔 + 四指分笔。
  - v6：尝试更多细节线，**失败**：轮廓线过粗、发丝排队、白袖口层次被线压乱；回退并改为「先大形后细节、轮廓 taper 细笔」。
  - v7–v8：皮肤大形改 ribbon 版（掌 5 条宽 ribbon，四指独立 ribbon，指根短宽笔 s0198–s0205）；前臂 `#f4dce0` Ø138 + 右侧受光 `#f8e3e5` Ø52；加强指甲拉长与指节折纹。
  - v9–v10：背景蓝光弧 7 笔、发丝提亮、袖口冷色勾边/折线/反光、掌纹/细纹、冷光尘点与星芒收束；v10 冻结为 B0。
- B0 实测：`runs/B0/events.jsonl`（293 事件 = 13 图层 + 280 笔，约 614KB）、`runs/B0/final.png`（约 863KB）、`runs/B0/run.json`（14 章起止、seed、成本）。总采样时长约 241.158s。
- 艺术自评：风格化手绘，不是照片级临摹；手仍偏「管状/柔」，指节与掌骨转折、拇指遮挡、白褶层次有简化。该自评写进报告与审查说明，不夸大。
- 锚点/保护区/调色板：`reference/analysis/anchors.json`（11 锚点，含原图/局部坐标、置信度、遮挡说明、图像检测定位与偏差）、`palette.json`、`REBUILD_NOTES.md`；`study_viewport_ref.png` 为参考图视口裁切。

## 4. A / B / AB 优化实验（约 11:38–11:46）
- 先以 `/tmp/exp_a.py` 做探索网格（B 的 eps 0.5–1.5、压力权重 12、采样步长 1.0–1.03、时间缩放 0.88–1.0），再固化到 `scripts/make_variants.py`（确定性、无随机）。
- **A**：删除 4 条完全被覆盖的满铺 bg 竖笔（`s0015/s0017/s0019/s0021`），保留的 5 条加宽 Ø360→400；删除 4 个装饰性冷光尘点（`s0280/s0282/s0284/s0285`）。N 280→272，K 1119→1103，L 58,019→52,357，T 400,425→389,253ms；ROI 最大 MAE 0.000040；锚点增量 0.007px。
  - 反例（未采用）：同层同色相接短笔（星芒十字、蝶饰扇形排笔）合并会引入 180° 回锋或破坏翼形；保留为反例，不作「A 必须合并短笔」的假象。
- **B**：每条 stroke 控制点做压力感知 RDP（点 (x, y, p·12)，容差 `eps=min(30, 0.75·(20/diameter)^0.5)` px），保留控制点时间 ×0.88，再 `freeze_samples(step×1.03)` 重采样；N=280，K 1119→1097（−2.0%），L 持平 58,019，T 400,425→372,416ms（−7.0%），ROI 最大 MAE 0.001518（手部），锚点最大增量 0.937px。
  - 未过门探索：eps=0.8/sf=1.0（K 1091，手部 MAE 0.002041 超 0.000041）；eps=1.2（K 1068，手部 0.003302）；eps=1.5（K 1043，手部 0.004952，全图 0.002095）；均记入 `frontier.csv` 拒绝。
- **AB**：A 的删并结果再走 B 重拟合；N=272，K 1081（−3.4%），L 52,357.5（−9.8%），T 362,116ms（−9.6%），ROI 最大 MAE 0.001529，锚点最大增量 0.937px；保护门通过。
- **审查后口径修订（AL-01/F5）**：B 的 T −7.0% 中 −27,019ms（96.5%）来自 19 条笔控制点时间 ×0.88 的全局压缩，RDP 仅 −990ms（3.5%）；B 的 N=280 未减、`gates.B.action_gate=false`，单独不合格（只作 AB 组件）。AB 相对 A 无 N/L 额外收益，最大 ROI MAE 约 38 倍（0.001529 vs 0.000040），笔速均值 +13.6%、压感最大速率 +6.9%、min dt 9→8ms。**教学推荐改为 A**；AB 为时间效率研究候选；`comparison_A.mp4` 展示 B0 vs A，`comparison.mp4` 展示 B0 vs AB。
- 产出：`runs/A`、`runs/B`、`runs/AB`（events.jsonl、final.png、run.json）；`metrics.csv`、`frontier.csv`；`runs/compare/`（diff_A/B/AB.png、并排图）；`checkpoints/B0_key_{10,30,60,90}.png`。
- **失败与修复 6：frontier 的 `A_bg_only` 误带 dust 删除**。首版 `make_A` 总是删尘点，导致 `A_bg_only` 与 A 相同（N=272）；加 `drop_dust` 参数后重跑，`A_bg_only` N=276、`A_dust_only` N=276，修正记录。
- **失败与修复 7：锚点检测的初版 ROI** 把腕左缘检测到 x=360（手背左缘）而非 390；作为「图像检测诊断」保留，门限用相对 B0 增量（0.937px），不拿绝对误差当门。锚点绝对误差与风格化差异在报告中如实列。

## 5. 双审（约 11:47 启动，独立上下文）
- 启动两位独立子代理：`review-alignment`（审查对齐：构图/主次/负形/教学顺序/重放与成本）与 `review-detail`（细节：手部解剖、袖口褶面、发丝、背景、色彩、边缘/笔触）。二者均未 fork 主对话，独立上下文；不互看结论；只写各自 JSON。
- 审查材料：`reviews/README.md`（边界与字段）、`PHASE1_PLAN.md`、B0/A/B/AB、`metrics.csv`、`frontier.csv`、`calibration/`、`reference/analysis/*`、`lesson.md`、视频（渲染完成后）。
- 审查结论以 `reviews/alignment_review.json`、`reviews/detail_review.json` 为准（另存 `reviews/alignment_B0.json`、`reviews/detail_B0.json` 与计划文件名对齐）；主 Agent 不改写 verdict。收到 REVISE 的处理见第 7 节与最终报告。

## 6. 教学视频与对照视频（约 11:48–12:00）
- `scripts/render_lesson.py`：
  - `FastRenderer` 从空白图层表面开始，逐帧 `advance(t)`：到 `t0_ms` 调 `stroke_begin`，按 `samples` 时间调 `stroke_sample`，笔末 `stroke_end`；活动层实时导出，下/上静态层预合成，再合成整幅；**不读 final.png**，不是成图淡入/倒放。
  - 画布 647×1410 等比放大到 826×1800，置于 1080×1920 的 (127,70)；HUD 独立叠加：章节目录、当前笔号/总笔数、色块、图层、预设、压感条、速度、方向箭头、独立准星+圆环光标、当前笔意图、时间/进度条、章节刻度。
  - 先做 12 帧预览发现并修复：**右侧 HUD 文字被裁**（skin_base/压力值越界）→ 图层改中文简称、色块缩窄、压力改单行；**光标不可见** → 样本坐标是原图全局坐标，未减 origin 导致光标画到画布外，修为 `(x-1080)*826/647`、`(y-120)*1800/1410`；左侧章节名截断 → 加短标题表；顶部「可暂停」被装饰条压住 → 左移。
  - 全片 30fps、7,236 帧、1080×1920，libx264 veryfast crf20 yuv420p，`-g 30 -keyint_min 30 -sc_threshold 0 -movflags +faststart`；实测约 19fps 渲染，约 6–7 分钟；后台运行。
  - 末帧校验：`checkpoints/lesson_last_canvas.png` 与 `runs/B0/final.png` 逐像素比较；成片末帧由 ffmpeg 解码核对；哈希写 `manifest.json`。
- `comparison_A.mp4` / `comparison.mp4`：均 1920×1080、30fps、12.4s（373 帧）；三栏 B0 初版 | 变体 | |变体−B0| 绝对差 ×22，面板 413×900；同进度并排，8.2–10.0s 在腕部转折暂停 1.8s 并显示提示；两版均由 FastRenderer 实时渲染。首版（11:56）三栏 ×12、面板 480×1045 导致底栏文字与面板重叠，**失败与修复 8**：改小面板、底栏上移，并在 11:58 重渲染；12:06–12:07 泛化脚本后再次渲染两片（`comparison.mp4` 为 B0 vs AB，`comparison_A.mp4` 为 B0 vs A），暂停帧 `checkpoints/comparison_pause.png`、`checkpoints/comparison_A_pause.png`。
- 关键帧：`checkpoints/B0_key_{10,30,60,90}.png`（10/30/60/90% 时间点）；`checkpoints/lesson_frames/`、`checkpoints/comparison_pause.png`（渲染时保存）；`assets/` 放并排/局部对照图。

## 7. 审查后修订（约 12:03–12:12）

### 7.1 审查 verdict 原样记录
- `review-alignment`：**PASS**，confidence 0.80，`reviewed_at 2026-12-16T04:05:22Z`；文件 `reviews/alignment_review.json`（21,991B；SHA-256 `aead5737ef9dfd9eadcb47c0f8f617b43440129df9b379343d0ca125a71f5d34`）。11 条 findings（1 major、6 minor、4 note）；G0–G5 均 pass（其 G3 只就完成度与可重放性，不代细节审查结论）。
- `review-detail`：**REVISE**，confidence 0.82，`reviewed_at 2026-12-16T04:03:51Z`；文件 `reviews/detail_review.json`（28,631B；SHA-256 `d23c98c6ad32b8033cdb474bb0f860e9984baed05e6003d39d9f8f8e286fc8dd`）。F1–F5 major（F1 前臂/腕透视、F2 四指/甲/拇指/掌、F3 蝴蝶形体、F4 袖口褶边/滚边/发丝、F5 T 归因与推荐）；G3 fail，其余 G0/G1/G2/G4/G5 pass。
- 副本：`reviews/alignment_B0.json`、`reviews/detail_B0.json`（逐字节复制，SHA 相同，未改内容）；`reviews/INTEGRATION.md` 为 Lead 合并说明。
- **合并结论：M0 通过；G3 未通过；M1 交付 REVISE**（对齐 PASS 不覆盖细节 REVISE；不伪造双 PASS）。

### 7.2 已修（文档/指标/视频，不改 B0 画面）
- **AL-01/F5**：报告 §1/§5.2/§5.3/§8、README、lesson.md 改口径——B 的 T 收益 96.5% 来自 0.88× 时间压缩；B N 未减、action gate false；**教学推荐 A**，AB 为时间效率研究候选；T 拆解、AB vs A 的 MAE 38×、笔速 +13.6%、压感速率 +6.9%、min dt 9→8ms 全部写入。
- **AL-02**：lesson.md/README/报告改「B0 仅使用 flat 106 笔 + taper 174 笔；pencil/airbrush/eraser 仅 M0 校准」。
- **AL-03**：更激进 B 的拒绝理由改为 ROI MAE 0.002041/0.003302/0.004952 > 0.002（锚点 1.503px 未超 1.55px；eps=1.5 全图 0.002095 也超）。
- **AL-04**：候选计数统一为 `frontier.csv` 12 行 = B0 + 11 个候选、6 个 eps 档。
- **AL-05/F10**：`comparison*.mp4` 规格统一为 ×22、413×900；新增 `comparison_A.mp4`（B0 vs A 教学推荐）；lesson.md 注明两时间轴与 8.2–10.0s 暂停。
- **AL-06/F7**：报告 §3.1/§9 明示锚点绝对误差仅诊断、不可作保真证据（手工 original_xy 多个落在暗蓝/背景；检测器取色块极值）；门限是相对 B0 的增量，结构误差以 F1/F2 逐行量测为准。
- **AL-07**：报告 §4.2 说明 B0 教学编排「先环境（0–167s）→ 手部大形 02:47（69%）」；`stage` 是八阶段归类而非时间单调；重排留待 M2。
- **F11**：`metrics.csv` 的 version 列 B0/A/B/AB 均有值（审查时点读到旧文件；现已核）。
- **F12**：`replay/replay.py` docstring 的 `--seed 1` 改为 `PYTHONHASHSEED=1`。
- **F13**：`scripts/make_variants.py` 新增 `max_turn_deg`、`pressure_rate_max_per_100ms`、`pressure_rate_p95_per_100ms`、`min_dt_ms`、`mean_speed_px_s`、`p95_speed_px_s`；重算 `metrics.csv`（N/K/L/T 与旧值一致：B0 280/1119/58018.9/400425；A 272/1103/52357.2/389253；B 280/1097/58019.1/372416；AB 272/1081/52357.5/362116）。
- **F14/AL-11**：生成 `manifest.json`（含 reviews 索引与全部交付哈希）；重跑 `scripts/verify_phase1.py` 得 VERIFY PASS；`docs/PHASE1_REPORT.md` 占位符回填。
- **AL-09**：报告与 `verification_report.json` 如实记录 FastRenderer 末帧与 B0 `final.png` 仅 1 像素差 1/255（x=89,y=844）。
- **AL-10**：`calibration/cold_replay_check.json` 命名差异在报告 §8 说明（证据分散在 `m0_report.json cold_replay`、`replay/report.json`、`verification_report.json`）。

### 7.3 未修（结构级，留待 B0 v11）
- **F1–F4（major）**：前臂/腕透视与剪影（F1）；四指圆柱化、甲片偏转、拇指短平、掌宽（F2）；蝴蝶读成蓝花/烟花（F3）；袖口褶边/滚边/发丝简化（F4）。这些需要重画 B0 的轮廓/体积/笔触，并连带重算 A/B/AB、重渲染 7,236 帧教学视频（约 6 分钟）与重审；本轮交付时点不做，**不冒称 G3 通过**。
- **F8/F9（minor）**：剪影硬边/高光收窄/冷反光层次；白蝶饰降饱和/发缘细丝——同上，属重画范围。
- **F6/F10 部分**：保护门余量已写入；差图路径已列出；comparison 底栏字号 18px；暂停 callout 未加当前笔号（留待后续）。
- **未测**：真人学习者试验、人类画师盲评、整图 1727×2428 八阶段成图、整图 R0/Q、60 候选全局搜索、提案默认摩天轮图。

### 7.4 重跑范围与未改项
- **B0 未改**：`runs/B0/events.jsonl`、`final.png`、`run.json`、`lesson.mp4` 保持不变（教学视频仍对应 B0 280 笔）；`events.jsonl` SHA-256 `6a043633…54c10b`；`final.png` SHA-256 `b648e29d…61d8d66`；`lesson.mp4` SHA-256 `aa199a3f…15ffbd`（与两位审查者抽帧/哈希一致）。
- **A/B/AB 事件与成图未改**：`scripts/make_variants.py` 重跑后哈希不变（A `431807ea…`、B `0ed81bcc…`、AB `142c49d3…` 的 final.png，由审查者独立复算）；`metrics.csv` 更新新增列。
- **重渲染**：`comparison.mp4`、`comparison_A.mp4` 及两张暂停帧；`checkpoints/lesson_last_canvas.png`、`checkpoints/lesson_render.json` 未变。**快照差异**：两位审查者核验的是 11:58 的 AB 版 `comparison.mp4`（`8c19bf86…fbd273`，2,242,007B）；12:07 泛化重渲染后当前 `comparison.mp4` 为 `92fcad9e…`（2,242,153B），布局/暂停点相同，仅标题/标签文字微调；`comparison_A.mp4`（`7081c73f…`）为审查后新增，未经两位审查者审阅；`lesson.mp4` 未变（`aa199a3f…`）。
- **重跑验证**：`python3 -m unittest tests.test_m0`（14 OK）；`python3 scripts/verify_phase1.py`（VERIFY PASS）；`python3 scripts/make_manifest.py`（全部存在、0 missing）；`scripts/make_assets.py` 生成 6 张 assets 图。

## 8. 最终验证（约 12:10–12:14 HKT）

- `python3 -m unittest tests.test_m0` → **14 tests OK**（exit 0）。
- `python3 scripts/verify_phase1.py` → **VERIFY PASS**；输出：`cold replay identical: True png==final: True`；`variants: {'A': True, 'B': True, 'AB': True}`；`lesson last frame raw ok: True decoded inner mae: 0.008079`；gates：A/AB pass=True，B action_gate=False/pass=False（保护门 True）。结果写入 `verification_report.json`。
- 冷重放：`PYTHONHASHSEED=0/1` 两次均 RGBA `5528fe31…b81941c5`、PNG `b648e29d…61d8d66` == `runs/B0/final.png`；审查者另以 seed 7 复核一致；A/B/AB 各自冷重放 == 各自 final。
- 视频：`lesson.mp4` 1080×1920@30fps、7,236 帧、241.2s、H.264 High yuv420p、28,845,492B；`comparison.mp4` 与 `comparison_A.mp4` 各 1920×1080@30fps、373 帧、12.433s、H.264 High yuv420p；具体 SHA-256 以 `manifest.json`/`verification_report.json` 为准。
- 末帧：`checkpoints/lesson_last_canvas.png` 与 B0 final 仅 1 像素差 1/255（x=89,y=844；max |Δ|=1，mean≈2.74e-7）；成片解码末帧内区 MAE **0.008079**（H.264 有损，仅作一致性证据）。
- 双审：`reviews/alignment_review.json`（PASS，0.80）与 `reviews/detail_review.json`（REVISE，0.82）存在且可解析；副本 `reviews/alignment_B0.json`、`reviews/detail_B0.json` 哈希相同；`reviews/INTEGRATION.md` 记录合并结论。**G3 未通过、M1 REVISE**。
- `manifest.json`：`python3 scripts/make_manifest.py` 输出 `wrote manifest.json with ... existing deliverables; MISSING: []`（重建后核对 reviews 全部存在）。
- 最终交付：`docs/PHASE1_REPORT.md`（含 §6 双审与逐项处置、§10 M2 优先级）、`lesson.mp4`、`comparison_A.mp4`、`comparison.mp4`、`manifest.json`、`verification_report.json`。

---

## M1.1 执行日志（2026-12-16，结构修订 / C 类实验 / 教学同步）

> 本节为 M1.1 增补；上方 M1.0 时间线与旧审查结论保留不改。M1.0 的 `manifest.json`、`verification_report.json` 已归档到 `archive/m1_0/`；旧 78% 暂停版对照视频归档到 `archive/legacy_comparison/`。

1. **结构指标脚本** `scripts/structure_metrics.py`：参考暖色蒙版 vs B0/B1；先算 B1 作者控制几何（`gates_B1`）。首次运行发现 B0 腕 188px/前臂 106px 与参考 132/171 的偏差；B1 经指根上移/小指下移/前臂明暗重平衡后，作者几何门 10/11 通过，**value Pearson r 0.108 未过 0.45**；`cuff_fold_count` 启发式对 B0/B1 均 0，不具区分力。
2. **C 子代理独立发现**：B1 用平笔扫描填充，作者 `PALM_FOREARM` 多边形 y=880 宽 138px，但渲染暖色蒙版实测 **185px**（参考 132），`B1_value` 亦 185px。遂新增 `B1_rendered`（同一暖色蒙版启发式作用于成图）鲁棒性检查：8 项有效门仅前臂宽度 1 项通过（腕 +53、掌右缘 29.26、前臂左/右缘 28.26/51.62、IoU 0.6904、负形 0.132、value r 0.057；回退指尖锚点 50.81/160.08、指甲 49.19° 因成图轮廓宽而失效，不具可比性，仅记录）。**G3 结论保持 NOT PASSED**，并在报告 §0/§1.1/§2/§7.2 明确“138px 只是作者几何，成图腕部仍偏宽”。
3. **B1 四阶段**：`runs/B1_skeleton`（55 笔/69 事件/5,665 样本/69.7s）→ `B1_silhouette`（185/199/12,563/84.3s）→ `B1_value`（829/843/19,759/160.3s）→ `B1`（1,454/1,468/40,235/378.2s）；带说明条检查点 `runs/B1/checkpoints/01..04_*.png`；`raw_*` 为 RGB 转换，逐像素等于对应阶段成图。
4. **C 类 12 变体**（独立上下文 `c-experiments`）：C1_long/C1_seg/C1_sil、C2_band/C2_landmark/C2_sil、C3_ribbon/C3_planes/C3_sil、C4_flat/C4_facet/C4_carve；固定 `time_scale=1.0`；12/12 确定性冷重放通过；`C_best` 未生成（JSON `null`）；`reports/C_EXPERIMENTS.md` 22KB、`reports/c_variants_grid.png` 368KB。推荐 C1_seg、C2_landmark、C3_planes（教学）/C3_ribbon（成本）、C4_facet。
5. **对照视频同步**：旧 78% 总时长暂停 → 同 `s` 笔完成时刻；主暂停 s0217 8.2–10.5s；16.5s/495 帧。三次重渲染修复标题/章节/说明重叠；最终 `comparison*.mp4` 均重出并写 `reports/comparison_sync.json`。实测 s0217 手部 MAE：A 9.046e-6（legacy 3.514e-4，约 38.9×）、B 6.708e-4（×1.58）、AB 6.782e-4（×1.57）；**未复现 393×/1.78e-6**，B/AB 残差来自重采样近似。旧视频保留在 `archive/legacy_comparison/`。
6. **教学视频**：`lesson_b1_full.mp4` 1080×1920@12fps、4,539 帧、378.25s、H.264；`lesson_b1_teaching.mp4` 1920×1080@20fps、3,200 帧、160.0s；观察/骨架 24s → 错误示范四指 4s → 掌指前臂 44s → 明暗 32s → 错误示范袖口 4s → 袖口 20s → 蝴蝶环境 16s → 对照 16s。初版发现错误示范画面被纵向拉伸、底部说明/进度条重叠、明暗段放大框与实际落笔组错位；已改 `paste_fit` 保持纵横比、主面板 404×880、章节框延到 1030/进度条移到 1062、重排底部文字，并把 value 段放大框按实际落笔组重新映射（掌/腕根 113.8–126s → 前臂左暗面 126–131s → 四指 131–163s → 指根/指节 163–184.5s → 前臂高光脊 184.5–189.7s）；仅开头拇指柱/掌根 0.32–0.57× 为慢放，其余 1.3–9.6× 快进。最终重渲染后复核。
7. **文案修正**：`lesson.md` 第七章“自指根向指尖方向铺色”与 B0 `s0198–s0201` 实际首末样本（指尖→指根）相反；改为“由指尖向指根”，preset 列改回 `flat`。新增 `scripts/check_lesson_text.py`，8 项检查全过（`reports/lesson_text_check.json`）。
8. **验证/清单**：`scripts/verify_m1_1.py` 分四类输出 `verification_report.json`；`scripts/make_manifest_m1_1.py` 重建 `manifest.json`（含 M1.0 归档 + B1/C/视频/审查）；旧 `scripts/verify_phase1.py`、`scripts/make_manifest.py` 保留作历史。
9. **独立双审**：`m11-alignment`、`m11-detail`（全新上下文，只写 `reviews/m1_1_*.json/.md`）；结论以两文件为准（见 `docs/M1_1_REPORT.md` §6 与 `verification_report.json` 的 `painting_quality_acceptance.independent_reviews`）。

---

## M1.2 执行日志（2026-12-16，H 组人类可跟画 / 锚点修复 / 4 条技巧 / 事件驱动教学）

> 本节为 M1.2 增补；上方 M1.0/M1.1 时间线与结论保留不改。M1.1 的清单/验证/视频等归档在 `archive/m1_1/`；分支 `m1.2-human-followable`，基线 `0452949`（tag `m1-baseline`）。

1. **预注册**：`docs/M1_2_PLAN.md` 于 13:22:37 写定（早于 H1 任何数值落盘）：H/D/R 分组、H1 禁止自动区域填充、A/B/C/D/E 门限（腕 y=880 132±12、前臂 y=1400 171±14、IoU≥0.78、负形 IoU≥0.35、value r≥0.45、锚点 mean≤10/max≤16、≥3 技巧、8 章全覆盖、慢放真实 <1×、3 段错误回退、双审）。
2. **H1 生成器** `scripts/paint_h1.py`：单条连续事件流，8 章 126 事件 = 118 笔 + 6 layer.create + 2 layer.update；presets：taper 58 / pencil 42 / flat 13 / eraser 4 / airbrush 1；逐笔手写控制点（3–12）、压感起—中—收、intent/tags；仅 `import paint_b1` 取 3 个手工几何常量；无 `fill_polygon`/`blob`/扫描填充。冻结：`runs/H1/events.jsonl` sha `2e1a0bcf…32d79`、`final.png` sha `7c3076ac…3289f`、`run.json` sha `dcccfbed…3951c`。
3. **动作审计**（`audit-actions` 独立上下文）：`audit_actions.py` 2,019 行；`reports/h1_action_audit.json`（464,904 B）、`H1_ACTION_AUDIT.md`、`h1_strokes.csv`（118 行 × 39 列）。H1：自动填充 0（0.0%）、恒压 0（0.0%）、<100ms 0、<200ms 0、时长中位 549ms（主体 80 笔中位 528ms）、笔间间隔中位 110ms、控制点中位 4.5（3–12）、擦除 4 笔、草稿 opacity 0.58→0.32、visible=false；固定计时模型 T=152.252s vs 真实事件 94.312s（1.614×）。B1 同审计器：1,454 笔、自动填充 1,271（87.41%）、恒压 1,332（91.61%）、<100ms 882（60.66%）、手部同口径 96.48%；与用户独立审计 87.4%/91.6%/60.7% 一致。门：A2 9/9 + A3 4/4 PASS，`failed_gates=[]`。
4. **成图评测**（`evaluate-h1` 独立上下文）：`evaluate_h1.py`；`reports/h1_metrics.json`、`H1_METRICS.md`、`h1_anchor_overlay.png`（1700×2930）、`h1_anchor_probes.json`。重放 0 像素差、sha 与冻结一致。门：B1 腕宽 136 vs 132（+4）PASS；B2 前臂 168 vs 171（−3）PASS；B3a 剪影 IoU 0.8354、B3b 负形 IoU 0.4509（逐隙 0.4434/0.4656）PASS；**B4 明暗 r=0.4018（交集；并集 0.1995、自身蒙版 0.3154）<0.45 FAIL**；B5 3 个可测指（食 5px、中 3px、无名 4px[−12° 扇回退]）PASS，小指 `not_measured`（蒙版与相邻竖指粘连；目测约 15–18px），严格四指不可认证。**总 `painting_quality_pass=false`（NOT PASSED，唯一失败门 B4）**。旧固定带检测器在 B1_rendered 上 index (265,409) vs 参考 (305,254) 160.08px；在 H1 上均值 22.04/最大 54.64px 仍不过，故修复是换“参考锚点+逐指轴+逐指探针+命中指校验”，非调参。
5. **技巧卡**（`techniques` 独立上下文）：`H1_TECHNIQUES.md`（74,396 B）、`h1_techniques.json`（120,647 B）、`h1_technique_grid.png`（2400×3346）。T1 指骨分段收锋（14 笔 taper；C1_long→C1_seg 负形 IoU 0.268→0.468、锚点 7.57→4.77px）；T2 腕部连续转折（**修正 M1.1 的 C2_landmark 推荐**：C2 三法腕宽均 185 vs 132，先轮廓/骨点/连续转折再评明暗）；T3 手指投影（H1 三片 flat 46/40/34px + airbrush 128px 软场 + 拇指柱；B1 柔边 taper 对照）；T4 袖口分面（仅 M1.1 辅助；H1 未画袖口/蝴蝶；C4 指标有奖励过量纹理风险）。每条含观察/条件/步骤/真实笔号/参数/压感方向/错误/修正/失败条件/对照/证据等级。
6. **教学视频**（`teaching-video` 独立上下文）：`render_teaching_h1.py`；`lesson_h1_full.mp4`（118 笔 + 8 图层操作完整重放，1.00× 真实事件时间，15fps，1920×1080）；`lesson_h1_teaching.mp4`（25fps，事件驱动镜头、15 张六项卡、慢放 0.45–0.55× 实际速度、快进 2.0–3.0×、起稿延时 1.9×、8 章全覆盖、3 段错误示范→回退检查点→重画→对照：E1 C1_long、E2 C2_band、E3 B1 柔边 taper 指根影）；`reports/h1_teaching_manifest.json`、`h1_teaching_script.json`、`h1_teaching_frames.json`、`H1_TEACHING_NOTES.md`、`checkpoints/h1_teaching_frames/`（16 帧）。自动核对与独立审查见报告 §6。
7. **独立双审**（全新上下文，未继承生产对话，只写 `reviews/m1_2_*`）：`m12-compliance`（H 组合规/动作真实性/锚点修复/B1 披露/成图门/可复现性/诚实性）；`m12-teaching`（成图质量/技巧可迁移/教学清晰度/慢放/镜头/错误回退/跳过检查）。结论以 `reviews/m1_2_*.json` 为准。
8. **验证/清单**：`scripts/verify_m1_2.py` 输出六类分开的 `verification_report.json`（工程 PASS；H 合规 PASS；绘画质量 NOT PASSED；技巧文档完整；教学自动核对 28/28；真人 0%）；`scripts/make_manifest_m1_2.py` 生成 `manifest.json`（M1.2 新交付 221 项 + 保留的 M1.1 交付；missing 0；历史 171 项中 169 项字节不变、2 项根文件由 M1.2 取代并归档在 `archive/m1_1/`、3 项活文档追加 M1.2 章节；`historical_mismatch=[]`）。
9. **独立双审结论**：审查 A `m12-compliance` **REVISE**（confidence 0.94；H 组合规 PASS、G3 NOT PASSED、B5 严格四指 NOT CERTIFIED、human-followable 仅设计资格）；审查 B `m12-teaching` **REVISE**（confidence 0.92；G3 0.58、教学清晰度 0.84、视频真实性 0.95、诚实性 0.86；最终教学版帧序/HUD/镜头/慢放/错误回退全部独立复核通过）。两审均未发现自动填充/伪造回放/静默跳笔，均判不得宣称绘画质量通过或真人可跟画。
10. **教学视频渲染迭代与勘误**：教学版共 3 次渲染——13:54 首版 `aeb4e808…` 帧序/时间错乱作废；14:09 第二版 `a438cea7…` 输出时间正常但 HUD“真实事件”毫秒/秒 60× 错误作废；14:12 修 `draw_topbar` 为 `format_time(ev_t/1000.0, 2)` 后 14:18 落盘最终版 `fc0c06e2…`（31,879,043 B）。审查 B 独立发现 C10 卡/E3 三页把笔内峰值 0.89–0.93 误写成起笔（实测起笔 0.40–0.42→43–49% 弧长达峰→收笔 0.30–0.42）、卡片按动作单元而非逐笔绑定、T1 “54→10px”应为 49→17px、T3 标签并集/ROI 口径等；本轮不重渲视频，已在 `docs/M1_2_ERRATA.md` 与主报告 §6.2 逐条勘误并列入下一版重渲清单。自动 checks 不覆盖文案语义。
11. **README / 环境**：README 顶部新增 M1.2 入口、勘误链接与摘要；`docs/ENVIRONMENT.md` 追加 M1.2 环境/口径注意。M2 整图按用户指示暂缓；下一步先修明暗/上腕/小指定位与真人小样本跟画。
