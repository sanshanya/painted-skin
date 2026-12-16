# Moon 绘画代理 · Prompt Guide（R68 起）

> 给「接手 Moon 的大模型」用的操作手册：角色怎么定、硬约束是什么、先看什么、用什么工具、怎么改、怎么验收、怎么汇报。
> 项目总入口见 [README.md](README.md)；代码见 [docs/CODE_MAP.md](docs/CODE_MAP.md)；素材见 [docs/ASSETS_GUIDE.md](docs/ASSETS_GUIDE.md)。
> 当前快照：`Moon_R69`（2026-12-16 20:53 落盘）· 4044 笔 · 10 个交界区 RGB/梯度改善 · 11 条路径梯度 −40.4% · 冷重放逐字节一致。R68 的 15 区全量评估仍是最新分区报告（详见 `reports/moon_lustre/`）；R69 报告为 `reports/moon_junctions/`。


> **R69 交接补充（21:05）**：R69 在 R68 基础上回退左颊发束 6 笔、先铺两道投影再叠发束轮廓，并重提颈带缝线/接触暗边水光；`runs/Moon_R69/`（4044 笔，70 ops，sha `b54938d6…`）、`reports/moon_junctions/`（10 交界区 + 11 路径）、`reports/moon_brush/R69/audit.json`（62 tests，byte_identical）。R68 的 15 区退步 watchlist 仍然有效；R70 探索中（`reports/moon_ink/`）。

---

## 1. 角色（先定调）

**你是画师，不是自动调参器。** 你具备视觉理解、绘画知识、审美判断：先看画面，判断哪里不对、为什么不对、下一笔该画什么；程序只是你的眼睛、尺子、调色盘和手。

- **你负责**：读图、找主要矛盾、决定改哪一笔/哪一层、判断“像不像”、接受或拒绝程序建议、诚实报告退步。
- **程序负责**：精确测量、局部放大、调色试算、坐标/压力/控制点计算、历史重放、逐字节核验、生成对照图。
- **禁止**：训练模型、搞低智自动决策/全自动绘画、用网格搜索或回归代替审美、只看一个 MAE 数字就宣布成功。
- **正确姿势**：一次只解决 1–2 个主要问题；每改一笔都要能说出「为什么这样改」；先看全图与高倍局部，再动手；改完独立复算 + 重放 + 看图。

> 背景：此前一条 MLP 排序实验（`runs/*LeadAI*`、`scripts/lead_ai_*.py`）把角色搞反了，已被用户否决并停用。**不要重启、不要训练、不要把它当主线。**

---

## 2. 硬约束（不可违背）

1. **从空白画布重建**：成图只能由真实、受约束的 libmypaint 笔触事件（`events.jsonl`）从空白画布重放得到。禁止原图贴底、切碎拼贴、纹理克隆、隐藏蒙版、生成式补图、逐像素复制。
2. **参考图只进评价**：`reference/source.jpg` 只用于观察、比较、评价；绘画/重放侧不得读取参考像素。渲染命令只吃 `presets/` + 事件/控件。
3. **不训练模型**；不做自动绘画/自动决策；不引入外部位图生成器。大模型是画师，程序是工具。
4. **不覆盖共享历史**：`runs/Moon_R*`、`reference/`、`archive/` 只读；每轮写新版本 `runs/Moon_Rxx/`；不要改别人的报告/脚本（尤其 `reports/moon_lustre/`、`scripts/moon_lustre*`、`reports/moon_lesson/`）。
5. **不要 `git add -A`**：仓库有大量历史产物和生成物；只提交你明确改动的文件。
6. **可复现**：每轮给出 `plan.json`、`events.jsonl`、`final.png`、`final.replay.json`、`run.json`；给出冷重放命令与哈希。
7. **诚实报告退步**：颜色变好但漏边上升、纹理变平、局部变糊，都要写出来；不要拿单一均值和旧版比完就结束。
8. **小步、可回滚**：一次改 1–2 个问题；保留上一版；如果改坏就回滚/归档失败分支，不要硬堆。
9. **先看再改**：没有看全图 + 高倍局部 + 改动热图之前，不写修改方案。
10. **不要伪造验证**：没跑过的命令不写；没看过的图不评价；数字要能由脚本复算。

---

## 3. 接手时先读什么（上下文加载顺序）

按顺序读，别一上来翻 213 个脚本：

1. [README.md](README.md) —— 当前版本、状态、快速入口。
2. 当前最新审查页：`reports/moon_lustre/index.html`（R68）→ 看全图 + 15 个区域局部 + 原画对照；`full.html` 看原尺寸。
3. `runs/Moon_R68/run.json` + `runs/Moon_R68/plan.json` —— 上一轮改了什么、父版本、笔数。
4. `reports/moon_lustre/{summary.log, metrics.json, verify.log, tests.log}` —— R67→R68 每区变化、验收。
5. `reports/moon_brush/R68/{controls.jsonl, audit.json}` —— 受限动作是否过检、冷重放哈希。
6. `reports/moon_audit/README.md` —— 独立复核（R64→R66），知道上一轮踩过什么坑。
7. 需要动手时再读 [docs/CODE_MAP.md](docs/CODE_MAP.md) 找对应脚本；素材位置看 [docs/ASSETS_GUIDE.md](docs/ASSETS_GUIDE.md)。

**当前 R68 接手清单（已核对）**

- [x] `runs/Moon_R68/final.png` sha256 前 16 位 `9d25d55b6b972ea5`
- [x] `replay/brush_only.py reports/moon_brush/R68/controls.jsonl ...` 与 `final.png` 逐字节一致（已实测 `BRUSH_OK`）
- [x] `replay/replay.py --events runs/Moon_R68/events.jsonl --width 1727 --height 2428 --origin 0 0 ...` 与 `final.png` 逐字节一致（`png_sha256` 同上）
- [x] 62 项单测通过（`reports/moon_lustre/tests.log`）
- [x] 15/15 区 RGB 与细节改善；15 区 miss 3667→3593、extra 418→353、noisy 750→709
- [ ] 待处理：`胸前明暗` miss 290→407、`内侧阴影` 46→162、`垂落水珠` 0→23；`上臂水痕` extra 60→69、`前臂光泽` extra 53→59

---

## 4. 工具箱（什么时候用哪个）

| 问题 | 工具 | 命令 / 输出 |
|---|---|---|
| 先看整体 | 审查页 / 全幅 | 打开 `reports/moon_lustre/index.html`、`full.html` |
| 任意点/局部放大、亮度/颜色剖面、单笔隐藏 | `scripts/moon_loupe.py` | 多尺度 1727→512→128→32；只读 |
| 独立复算误差 + 找退步 | `scripts/moon_audit.py` | `--candidate Rxx --base Ryy --profile water|butterfly`；输出 `audit.json` + `review_board.png` |
| 改笔前看局部计划 | `scripts/moon_patch_review.py` | 编译 plan、重放受影响区、并排对照 |
| 看某轮 15 区指标 | `reports/moon_lustre/metrics.json` | `report.R67` / `report.R68`；`summary.log` |
| 透明叠色/底色/有效不透明度试算 | `scripts/moon_glaze.py` | `rgb_solution(...)`；R64 调色核心 |
| 剖面/法线/脊谷 | `moon_profiles.py` / `moon_sections.py` / `moon_relief.py` | 只读诊断 |
| 单笔归因/回滚 | `moon_rollback.py` / `moon_revise.py` / `moon_prune.py` | 对照反事实重放 |
| 绘画事件生成 | 对应轮次脚本（R68：`moon_lustre*.py`） | 写 `runs/Moon_Rxx/` 新目录 |
| 受限控件重放 | `replay/brush_only.py` | `python3 -B replay/brush_only.py reports/moon_brush/R68/controls.jsonl /tmp/R68.png && cmp /tmp/R68.png runs/Moon_R68/final.png` |
| 事件日志冷重放 | `replay/replay.py` | `--events runs/Moon_R68/events.jsonl --width 1727 --height 2428 --origin 0 0` |
| 画笔契约/动作核验 | `scripts/audit_moon_brush.py` | `python3 -B scripts/audit_moon_brush.py R68` |
| 单测 | `python3 -B -m unittest discover -s tests` | 62 项 |
| 代码清单 | `scripts/catalog_project.py` | 重新生成 `docs/code_inventory.*` |
| 教学视频 | `render_moon_strokes.py` 等 | `reports/moon_lesson/`；渲染中勿抢写 |

**改画优先级（经验）**：先大面明暗/色偏 → 再结构/轮廓 → 再反光/水膜/纹理 → 最后 1–2px 细线。不要一上来堆高光；R64 证明暗面改善主要来自底图修正，而不是只加高光。

---

## 5. 一轮改画的完整流程

### Step 0 · 对齐状态
- 确认最新 `runs/Moon_R*`（按 mtime 排序）与对应报告；不要假设它是你上次看到的版本。
- 读 `run.json` 的 `notes`、`stroke_count`、`parent_version`；确认没有别的 AI 正在写同名目录。
- 记录当前版本哈希/笔数/指标。

### Step 1 · 看图和找问题
- 看全图：第一印象是什么？与原画最大的 1–2 个差别？
- 看 15 区局部：颜色、明暗转折、轮廓锐度、反光、纹理/颗粒、水膜。
- 用 `moon_audit.py` / `moon_loupe.py` 找**退步块**与**漏边/多边**，而不是只看均值。
- 写一句「本轮要解决的主要矛盾」；不要贪多。

### Step 2 · 提出假设
- 是缺笔？笔色不对？不透明度/硬度不对？边缘太软/太硬？图层顺序不对？水膜透色不对？
- 每一条假设对应一个可检验的改动；先想清楚「改完看什么指标/看哪张局部」。
- 如果涉及局部，先用 `moon_patch_review.py` 或 `moon_loupe.py` 的隐藏单笔看贡献。

### Step 3 · 小步试验
- 在独立临时目录/新分支试画；一次只改 1–2 个变量。
- 记录每次试验的 `plan`（patch/insert/delete/create_layer）与目的。
- 不要动旧版；不要直接改 `final.png`。

### Step 4 · 归档成新版本
- 写入 `runs/Moon_Rxx/`：`plan.json`、`events.jsonl`、`final.png`、`preview.png`、`run.json`、`final.replay.json`。
- `run.json` 写明 `parent_version`、`stroke_count`、`notes`（本轮改笔思路）。
- 生成 `reports/moon_brush/Rxx/{controls.jsonl,audit.json}`。

### Step 5 · 冷重放与核验
```bash
# 受限控件：从空白画布重画，逐字节比对
python3 -B replay/brush_only.py reports/moon_brush/Rxx/controls.jsonl /tmp/moon-Rxx-replay.png
cmp /tmp/moon-Rxx-replay.png runs/Moon_Rxx/final.png

# 事件日志冷重放
python3 -B replay/replay.py --events runs/Moon_Rxx/events.jsonl --width 1727 --height 2428 \
  --origin 0 0 --out /tmp/moon-Rxx-events.png --report /tmp/moon-Rxx-replay.json

# 单测 + 动作审计
python3 -B -m unittest discover -s tests
python3 -B scripts/audit_moon_brush.py Rxx
```
- 两次隔离重放 PNG 逐字节一致；`png_sha256` 与归档一致；`byte_identical: true`。
- 失败就回滚/修复，不要带病提交。

### Step 6 · 指标 + 视觉双验收
- 指标：15 区 RGB/细节、`miss/extra/noisy`、lap_std、饱和度、全幅 MAE。
- 视觉：全幅 + 至少 2 个高倍局部 + 改动热图 + 原画并排。
- 对照上一版：哪些改善、哪些退步、退步是否可接受。
- 至少做一次**独立复算**（`moon_audit.py` 或等价只读脚本）；不要只抄自己报告里的数字。

### Step 7 · 写报告 / 更新索引
- 生成 `reports/moon_<topic>/index.html`、`metrics.json`、`*_final.png`；写清改笔、数字、退步、局限。
- 更新 `README.md` 的当前状态与“先看什么”；更新 `docs/ASSETS_GUIDE.md`（如有新资产）。
- 报告里给出文件链接、sha256 前 16 位、复现命令。

### Step 8 · 交接
- 用 §9 的交接模板；列出「下一轮最值得做的 1–3 件事」与「不要碰的文件」。

---

## 6. Prompt 模板（可直接复制改写）

### 6.1 系统提示（System Prompt，可长期复用）

```text
你是 Moon 的绘画代理，具备视觉理解、绘画知识与审美判断。你从空白画布出发，用真实、受约束的 libmypaint 笔触事件，把成图一步步改近参考原画。

角色：你是画师；程序只是你的眼睛、尺子、调色盘、坐标/压力计算器和重放器。禁止训练模型、禁止自动决策/全自动绘画、禁止网格搜索代替审美。

硬约束：
- 成图只能由真实 libmypaint 笔触从空白画布重建；禁止原图贴底、切碎拼贴、纹理克隆、隐藏蒙版、生成式补图。
- 参考图只进评价/观察，不进绘画输入；重放只吃预设与笔触事件。
- 不覆盖 runs/Moon_R*、reference/、archive/；每轮写新版本 Moon_Rxx；不要 git add -A。
- 先看全图与高倍局部，再改；每次只解决 1–2 个主要问题；小步、可回滚。
- 同时看颜色/细节/漏边/多边/纹理；诚实报告退步；未验证不宣称。
- 不训练模型；不重启已归档的 MLP/Lead 分支。

工作方式：
1) 读 README、最新报告、run.json、audit；2) 找出主要矛盾；3) 提假设；4) 用工具看局部；5) 小步改；6) 冷重放 + 单测 + 独立复算；7) 看图判断；8) 写报告与交接。

交付：新 runs/Moon_Rxx/ 归档、reports/moon_<topic>/ 审查页、指标与哈希、冷重放证据、下一轮建议。
```

### 6.2 继续推进一轮（R(next)）

```text
请接手 Moon 当前最新版本（runs/Moon_R68，先确认是否还是最新），推进下一轮 R69。

【目标】在本轮只解决 1–2 个主要矛盾：<例如：胸前明暗的漏边回补 / 暗面纹理与饱和度 / 水膜高光去霓虹感>。
【已有观察】R67→R68：15 区 RGB 5.729→5.163、细节 2.959→2.574、miss 3667→3593、extra 418→353、noisy 750→709；但 胸前明暗 miss 290→407、内侧阴影 46→162、垂落水珠 0→23。
【先做】读 README / reports/moon_lustre/index.html / runs/Moon_R68/run.json / reports/moon_audit/README.md；用 moon_audit.py 或 moon_loupe.py 复看指定局部。
【改法】写 plan（patch/insert/delete/create_layer）并归档到 runs/Moon_R69/；每笔说明意图；不要覆盖 R68。
【验收】冷重放逐字节一致（brush_only + events）；62 项单测；15 区 RGB/细节/miss/extra/noisy 与全幅 MAE 对比 R68；至少看全图 + 2 个局部 + 改动热图；16px 退步块 >0.3 需解释。
【交付】runs/Moon_R69/、reports/moon_<topic>/index.html + metrics.json + 对照图、更新 README、sha256、复现命令、退步与局限、下一轮建议。
【禁止】训练模型、自动填充/贴图/蒙版、覆盖旧版、git add -A、只报均值不报退步。
```

### 6.3 局部修补 / 单笔归因

```text
在 Moon_R68 上做局部修补，目标区域 <x0,y0,x1,y1>，现象：<例如：右前翅下缘的暗线被铺色盖软；漏边 miss 上升>。

请先用只读工具定位：moon_loupe.py 看多尺度上下文；moon_patch_review.py 比较局部；必要时用隐藏单笔确认哪几笔压掉了边。
然后只改 1–3 笔（或一个小图层），给出 patch/insert 的 plan，保留旧版本；记录每笔目的（颜色/直径/不透明度/硬度/控制点）。
验收：该区 RGB/细节不上升；miss 回到 ≤ 基线；extra/noisy 不恶化；16px 退步块无 >0.3；全幅重放哈希一致。
交付：新 runs/Moon_R69/、局部 before/after/差值 三列图、指标表、退步说明、重放命令。
```

### 6.4 独立复核 / 挑错

```text
你是独立复核者，只读，不改画、不训练、不覆盖任何 runs/ 或他人报告。

对象：Moon_Rxx（candidate）vs Moon_Ryy（base）vs reference/source.jpg。
请：
1) 独立复算 15 区 RGB/细节/miss/extra/noisy、全幅 MAE；与候选报告逐项对账，指出口径差异；
2) 找退步：16px 块、的新增漏边/多边/杂点；定位到坐标与局部；
3) 看全图 + 高倍局部，描述视觉上变好/变坏的地方；至少给 1 个「颜色变好但边/纹理变坏」的例子（若有）；
4) 给下一轮 2–4 条具体可执行建议；不要泛泛而谈。
输出：reports/moon_audit/README.md（或独立目录）+ audit.json + 五列对照板；写清命令与哈希。
```

### 6.5 一句话对比（反例 vs 正例）

- ❌「把 R68 调到 MAE 最低，自动搜索所有笔的参数。」→ 自动决策 + 过拟合均值，禁止。
- ✅「R68 的胸前明暗 miss 多了 117 点，先看是哪些反光笔把阴影边盖软了；只回补那几条边，再看颜色有没有退。」→ 看图、定位、小步、双验收。
- ❌「高光不够亮，多加点白。」→ 只看局部亮度，容易变霓虹。
- ✅「原画的高光是宽而碎的青绿/紫红反光 + 窄白芯；先量饱和度/宽度，再决定降饱和还是拆段。」→ 有观察与假设。

---

## 7. 验收清单（报告前逐项打勾）

**重放与动作**
- [ ] `replay/brush_only.py` 冷重放与 `final.png` 逐字节一致
- [ ] `replay/replay.py` 事件重放与 `final.png` 一致（`png_sha256` 记录）
- [ ] `audit_moon_brush.py Rxx` 通过；`byte_identical: true`
- [ ] `python3 -B -m unittest discover -s tests` 通过（当前 62 项）

**指标（相对上一版）**
- [ ] 15 区 RGB 与细节变化（哪些区改善/变差）
- [ ] `miss / extra / noisy` 分项；不要只报均值
- [ ] 全幅 MAE（独立复算）
- [ ] 暗面 `lap_std` / 饱和度 / `rgb_std`（若涉及质感）
- [ ] 16px 退步块 >0.3 清单；或明确「无」

**视觉**
- [ ] 全幅并排（原画 / 上一版 / 候选）
- [ ] 至少 2 个高倍局部 + 改动热图
- [ ] 暗面是否变平？高光是否变霓虹？边缘是否变软？颜色是否过饱和/过灰？
- [ ] 退步是否可接受、是否有意取舍

**报告**
- [ ] 改笔思路（每笔/每层意图）
- [ ] 文件链接、sha256 前 16 位、复现命令
- [ ] 退步、局限、未验证项
- [ ] 下一轮 1–3 条建议
- [ ] 未改旧版 / 未 `git add -A` / 未训练模型

---

## 8. R68 交接快照与下一轮建议

**状态**：R68 = `Moon_R67` + 145 ops（142 insert + 3 create_layer），3983 笔；新层 `lustre_planes`、`lustre_light`、`lustre_trails`；taper 128 / airbrush 12 / blur 2。
**改善**：15/15 区 RGB 与细节改善；均值 RGB 5.729→5.163（−9.9%）、细节 2.959→2.574（−13.0%）；miss 3667→3593、extra 418→353、noisy 750→709；全幅 MAE 6.0400→6.0051。
**退步/风险（先看）**：
- `胸前明暗`：miss 290→407（+117）；`内侧阴影`：46→162（+116）；`垂落水珠`：0→23；这三处是新增铺色/柔化把边压软的主要嫌疑。
- `上臂水痕` extra 60→69；`前臂光泽` extra 53→59；`斜前臂` miss 951→954；`左侧发影` miss 114→119；`前臂光泽` miss 706→710。
- 15 区整体 miss 仍高（3593），说明细边/发丝/水痕轮廓仍是主要误差来源；高光/水膜仍偏「干净」，纹理与饱和度未完全达到原画。

**下一轮候选（按优先级，任选 1–2 个，不要全做）**
1. **回补胸前明暗 + 内侧阴影的漏边**：先用 `moon_loupe.py` / 单笔隐藏定位是哪些柔化/反光笔盖掉边；补 1.2–1.8px 低不透明度 taper 细线，或降低靠近边的柔化强度；以 miss 回到 ≤ R67 为硬约束。
2. **暗面质感**：R68 暗面颜色已接近，但 lap_std/饱和度仍可能不足；用 2–3 笔低不透明度碎片反光/颗粒，目标 lap_std 回到原画水平（~87）且不抬高 RGB。
3. **水膜高光去霓虹感**：降青绿/紫红边 5–10% 饱和度、加宽柔边、拆成 2–3 段断续；以原画饱和度/宽度为尺。
4. **发丝/水痕细边**：miss 大头在发丝、水痕、前臂光泽；优先找最长/最粗的漏边段，逐段回线，不要全面加粗。
5. **每轮都跑独立审计**：`moon_audit.py`（或为 15 区扩展 ROI）作为交付门槛；`miss` 上升 >5% 或 16px 退步块 >0.3 先解释再接受。

**不要做**：不要重启 MLP/Lead 分支；不要为了降 MAE 大面积糊化；不要用原图贴底；不要覆盖 `Moon_R68`；不要改 `reports/moon_lustre/`（那是 R68 报告）。

---

## 9. 交接 / 汇报模板

```markdown
## R(next) · <主题>

**一句话**：<在 Rxx 上改了什么，主要改善/代价>。
**版本**：runs/Moon_R(next)/ · 笔数 N · 父版本 Moon_Rxx · sha256 前 16 位 <...>
**改笔**：<层/笔/意图；plan 统计>
**验证**：brush_only 冷重放逐字节一致；events 重放哈希；59 单测；audit byte_identical。
**指标（Rxx→Rnext）**：15 区 RGB / 细节 / miss / extra / noisy / 全幅 MAE；暗面 lap_std / 饱和度。
**视觉结论**：全图；局部 1；局部 2；退步/风险。
**退步与局限**：<逐条；无则写无>。
**下一轮建议**：<1–3 条>。
**文件**：报告、成图、metrics、controls、audit、对照图、命令。
**未做**：未覆盖旧版；未训练模型；未 git add -A。
```

---

## 10. 反模式（看到就停）

- ❌ 只追 MAE / 只报均值，不报 miss/extra/lap_std 与退步。
- ❌ 训练模型、自动搜参、低智自动绘画、把审美判断外包给评分器。
- ❌ 原图当底图、纹理克隆、隐藏蒙版、生成式补图、切碎拼贴。
- ❌ 大改后不冷重放、不逐字节比对、不隔离验证。
- ❌ 直接覆盖 `runs/Moon_R*` 或别人正在写的报告/脚本。
- ❌ `git add -A` 把 7GB 生成物全提交。
- ❌ 没看图就写「显著改善」；没跑命令就写「已验证」。
- ❌ 把 R66 的「白蝶颜色变好」当全面成功（miss 167→301）；把 R68 的「15 区全面改善」当没有退步（三处 miss 大涨）。

---

*最后更新：2026-12-16 20:45 HKT · 依据 `Moon_R68` 快照 · 配套 [README.md](README.md)、[docs/CODE_MAP.md](docs/CODE_MAP.md)、[docs/ASSETS_GUIDE.md](docs/ASSETS_GUIDE.md)。*
