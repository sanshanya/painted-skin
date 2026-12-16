<p align="center">
  <img src="reports/moon_ink/full.png" alt="画皮 · Painted Skin — 原画、R69 与 R70 全图对照" width="100%">
</p>

<h1 align="center">画皮 · Painted Skin</h1>

<p align="center"><b>大模型是画师，程序是工具。</b><br>从空白画布出发，只靠真实、可重放的 libmypaint 笔触事件，一轮一轮把画改近参考原画。</p>

<p align="center">
  <img alt="snapshot" src="https://img.shields.io/badge/snapshot-Moon__R70-1f6feb">
  <img alt="strokes" src="https://img.shields.io/badge/strokes-4245-5cc8ff">
  <img alt="tests" src="https://img.shields.io/badge/tests-62%20OK-2ea043">
  <img alt="replay" src="https://img.shields.io/badge/replay-byte--identical-8957e5">
  <img alt="python" src="https://img.shields.io/badge/python-3.9.6-3776ab">
  <img alt="libmypaint" src="https://img.shields.io/badge/libmypaint-1.6.1-f7a41d">
</p>

---

## 这是什么

**画皮（Painted Skin）** 是一个「让多模态大模型真的动手画画」的实验：给它参考原画、精确的测量工具、调色试算、坐标/压力计算器和逐字节冷重放器，让它像画师一样**先看、再想、再改**——而不是训练一个模型去回归像素。

每一轮，画师只写「改笔计划」（`plan.json`：插入 / 删除 / 改笔 / 新建图层），由真实 libmypaint 引擎执行，得到：

- `events.jsonl` —— 完整笔触事件流（当前 R70 共 **4245 笔**）
- `final.png` —— 从**空白画布**重放出来的成图（1727 × 2428）
- `final.replay.json` / `controls.jsonl` —— 冷重放与动作契约证据

名字取自《聊斋志异》〈画皮〉：**「画」是动作，「皮」是表面**。这里没有原图贴底、切碎拼贴、纹理克隆、隐藏蒙版或生成式补图——只有笔触、颜料、层与时间。

> **角色边界**：大模型是画师；程序是眼睛、尺子、调色盘与手。**不训练模型，不做低智自动决策/全自动绘画**。此前一条 MLP 排序分支已被否决并停用（脚本保留在 `scripts/lead_ai_*.py`，仅作历史；**不要重启、不要训练**）。

## 当前版本 · Moon_R70

[查看完整成画](runs/Moon_R70/final.png) · [下载全画对比页](https://raw.githubusercontent.com/sanshanya/painted-skin/main/reports/moon_ink/full.html) · [下载 17 区审查页](https://raw.githubusercontent.com/sanshanya/painted-skin/main/reports/moon_ink/index.html) · [分阶段改笔记录](docs/moon_ink.md)

把 HTML 保存到本地后用浏览器打开。全画对比页左侧可切换原画和 R69，右侧为 R70。放大到 100% 后拖动画面平移，拖动圆钮查看交界。

本轮重画了发梢投影、颈带和皮肤的接缝，以及银扣前方的蓝色发束。以 R69 为底稿，在原图层调整 1,642 笔，另加 201 笔和一个前景层。新增笔画中，109 笔放在第 9 阶段，43 笔放在第 13 阶段，10 笔放在第 14 阶段，39 笔用于第 16 阶段收锋。

![右肩银扣与发束，从左至右为原画、R69、R70](reports/moon_ink/pin_result.png)

| 检查项 | R69 | R70 |
|---|---:|---:|
| 全画 RGB 平均绝对误差 | 5.992 | 5.858 |
| 距强边缘 2 px 内的 RGB 平均绝对误差 | 16.548 | 15.720 |
| 未匹配的原画强边缘点 | 9,293 | 7,899 |
| 偏弱点 | 23,154 | 18,852 |
| 偏强点 | 1,333 | 1,376 |
| 笔数 | 4,044 | 4,245 |

[固定扫描窗口](reports/moon_ink/windows.json)中，303 个窗口的平均梯度差下降，34 个按三位小数计持平。窗口参与过改笔筛选，结果只描述这张图。局部仍有退步，例如下颌背光轮廓的梯度差从 4.063 增至 4.132。可在[逐段指标](reports/moon_ink/metrics.json)中查阅。

**重放检查**　[事件日志](runs/Moon_R70/final.replay.json)和[受限控件](reports/moon_brush/R70/audit.json)各自从空白画布重建出与归档逐字节一致的 PNG。[完整工作目录的历史核验](reports/moon_clarity/R70_verification.json)另记录了两个隔离环境的结果。仓库只收录精选版本，下面的快速复现无需完整实验历史。

<details>
<summary>上一轮 R69 的改笔、指标和验证</summary>

**R69 改笔说明**：*「左颊发束回退六笔，先铺两道投影，露出肤色再叠发束轮廓。颈带缝线和接触暗边上重提水光。」*
父版本 `Moon_R68` · 4044 笔（+61）· 70 个操作（67 insert + 2 create_layer + 1 delete）· 新层 `junction_tips` / `junction_ribbon` · 62 项单测通过。

| 指标 | R68 | R69 | 变化 |
|---|---:|---:|---:|
| 10 个交界区 RGB 误差均值 | 9.433 | **9.178** | −2.7% |
| 10 个交界区梯度均值 | 12.331 | **11.682** | −5.3% |
| 10 区 edge 带 RGB 均值 | 18.538 | **17.853** | −3.7% |
| 11 条轮廓/接缝路径梯度均值 | 10.036 | **5.980** | **−40.4%** |
| 笔数 | 3983 | **4044** | +61 |

**R68（最近一次 15 区全量评估）**：15/15 区 RGB 与细节同时改善；15 区 RGB 均值 5.729 → **5.163**（−9.9%），细节 2.959 → **2.574**（−13.0%），miss 3667 → **3593**，extra 418 → **353**，noisy 750 → **709**；全幅 MAE 6.0400 → **6.0051**。

**R69 验证（已实测）**

- 受限控件冷重放：`python3 -B replay/brush_only.py reports/moon_brush/R69/controls.jsonl /tmp/R69.png && cmp /tmp/R69.png runs/Moon_R69/final.png` → 逐字节一致（`byte_identical: true`）。
- 事件日志冷重放：`history_match: true`，`isolated_png_match: [0, 1]`。
- `runs/Moon_R69/final.png` sha256 前 16 位：`b54938d6aa7c1b51`；`events.jsonl`：`c2d2fe66b656cd2e`；`controls.jsonl`：`eac3a5eed0f95620`。
- `python3 -B -m unittest discover -s tests` → **62 tests OK**（`reports/moon_junctions/tests.log`）。
- 独立复核（R64→R66 退步定位）：[`reports/moon_audit/README.md`](reports/moon_audit/README.md)。

**仍在盯的问题**

- R68 的 15 区里，`胸前明暗` miss 290→407、`内侧阴影` 46→162、`垂落水珠` 0→23；`上臂水痕` extra 60→69、`前臂光泽` extra 53→59。R69 主要处理发束与颈带交界，没有改变这一组全量口径；下一轮仍应回补这些漏边。
- 高光/水膜仍偏「干净」，暗面纹理与饱和度未完全达到原画；15 区整体 miss 仍高（3593），细边/发丝/水痕轮廓是主要误差来源。

</details>

## 先看什么

| 想看 | 打开 |
|---|---|
| R70 全幅与局部 | [完整滑块](reports/moon_ink/full.html) · [17 区审查](reports/moon_ink/index.html) · [成画](runs/Moon_R70/final.png) |
| R70 绘画数据 | [计划](runs/Moon_R70/plan.json) · [事件](runs/Moon_R70/events.jsonl) · [控件](reports/moon_brush/R70/controls.jsonl) · [摘要](reports/moon_ink/summary.json) |
| **R69 交互审查页**（轮廓与交界：10 区 + 11 条路径 + 原画/成画） | [`reports/moon_junctions/index.html`](reports/moon_junctions/index.html) |
| **R69 全幅原尺寸** | [`reports/moon_junctions/full.html`](reports/moon_junctions/full.html) |
| **R69 成图** | [`runs/Moon_R69/final.png`](runs/Moon_R69/final.png) |
| 原画参考（只读） | [`reference/source.jpg`](reference/source.jpg) |
| R68 15 区交互审查页（最近一次分区全量指标） | [`reports/moon_lustre/index.html`](reports/moon_lustre/index.html) · [`metrics.json`](reports/moon_lustre/metrics.json) |
| R69 验证 | [`reports/moon_junctions/verify.log`](reports/moon_junctions/verify.log) · [`R69.json`](reports/moon_junctions/R69.json) · [`R68.json`](reports/moon_junctions/R68.json) |
| R69 动作契约 | [`reports/moon_brush/R69/audit.json`](reports/moon_brush/R69/audit.json) · [`controls.jsonl`](reports/moon_brush/R69/controls.jsonl) |
| **Prompt Guide**（给接手 AI 的操作手册） | [`PROMPT_GUIDE.md`](PROMPT_GUIDE.md) |
| **作画技巧总览**（R63–R70：顺序、笔刷、颜色、材质、试画与回退） | [`docs/PAINTING_TECHNIQUES.md`](docs/PAINTING_TECHNIQUES.md) |
| 代码地图（230 个文件） | [`docs/CODE_MAP.md`](docs/CODE_MAP.md) · [`docs/code_inventory.json`](docs/code_inventory.json) |
| 素材与资产指南 | [`docs/ASSETS_GUIDE.md`](docs/ASSETS_GUIDE.md) · [`assets/moon/README.md`](assets/moon/README.md) |
| 教学视频（Release 资产） | [`v0.69` Releases](https://github.com/sanshanya/painted-skin/releases/tag/v0.69) |

## 仓库里有什么

| 路径 | 内容 |
|---|---|
| `src/` | 核心引擎：确定性分层画布、libmypaint ctypes 绑定与原生适配器、预设、采样、`brush_limits`、无色混色（blur/smudge） |
| `presets/` | 5 支冻结预设：`airbrush` / `eraser` / `flat` / `pencil` / `taper` + 上游许可 |
| `replay/` | 两个冷重放入口：`replay.py`（事件日志）与 `brush_only.py`（受限控件，固定 1727×2428） |
| `tests/` | 62 项单测（引擎、混色、Moon 工具、审计） |
| `scripts/` | 改画/观察/测量/审计/教学视频脚本与 `catalog_project.py`；分类见 `docs/code_inventory.json` |
| `runs/B0/` · `runs/Moon_R55, R58, R63–R70/` | 早期 B0 基线 + 精选归档：`plan.json`、`events.jsonl`、`final.png`、`preview.png`、`run.json`（R68、R70 含 `final.replay.json`） |
| `reports/moon_lustre/` | R68 15 区报告（`index.html`、`full.html`、`metrics.json`、局部对照） |
| `reports/moon_junctions/` | R69 轮廓与交界报告（`index.html`、`full.html`、`R68.json`、`R69.json`、`results.log`） |
| `reports/moon_water/` · `moon_glaze/` · `moon_optics/` · `moon_skin/` | R63 / R64 / R65–R66 / R67 的审查页与素材 |
| `reports/moon_audit/` | 独立复核（R64→R65→R66）：`README.md`、`audit.json`、五列对照板、退步块/漏边图 |
| `reports/moon_brush/` | 各轮受限控件 + 动作契约审计 |
| `reference/` | 原画 + 局部/网格/锚点/调色板分析（只读） |
| `assets/readme/` · `assets/moon/` | README 封面；35 个 R68/R69 精选素材软链接（指向权威归档） |
| `docs/` | 代码地图、素材指南、环境与历史报告、代码清单 |

**未收录**：完整 7 GB 级历史运行目录、`reports/moon_lesson/` 分块渲染、`reports/moon_layers/`（1.1 GB）等中间产物、MLP/Lead 的 2.4 GB 运行归档。教学视频以 Release 资产提供；其余历史保留在作者本地。

## 快速开始（复现 R70）

环境：macOS arm64（本机 macOS 26.6.2）· Python 3.9.6 · Pillow 11.3.0 · numpy 2.0.2 · OpenCV 5.0.0 · libmypaint 1.6.1（Homebrew，`/opt/homebrew/opt/libmypaint`）。仓库自带编译好的 `src/native/build/libpaint_adapter.dylib`；改了 `src/native/` 再重建。

```bash
git clone https://github.com/sanshanya/painted-skin.git
cd painted-skin

# 1) 依赖（若使用 Homebrew 的 Python，请用对应的 python3）
python3 -m pip install -r requirements.txt
brew install libmypaint                 # 提供 libmypaint.0.dylib；仅 macOS 需
bash scripts/build_adapter.sh           # 可选：重编原生适配器

# 2) 62 项单测
python3 -B -m unittest discover -s tests

# 3) 受限控件冷重放：从空白画布只吃 controls.jsonl，逐字节比对
python3 -B replay/brush_only.py reports/moon_brush/R70/controls.jsonl /tmp/moon-R70.png
cmp /tmp/moon-R70.png runs/Moon_R70/final.png
shasum -a 256 runs/Moon_R70/final.png    # 2883b1fc51c92395485cb2746e40437f1fc73fc603a0fe15b71b37661ea51cd8

# 4) 事件日志冷重放（全幅 1727×2428；默认 647×1410 是早期 M1.2 局部视口）
python3 -B replay/replay.py --events runs/Moon_R70/events.jsonl --width 1727 --height 2428 \
  --origin 0 0 --out /tmp/moon-R70-events.png --report /tmp/moon-R70-replay.json
cmp /tmp/moon-R70-events.png runs/Moon_R70/final.png

# 5) 再生代码清单（只读）
python3 -B scripts/catalog_project.py
```

> 说明：`libmypaint` 在 macOS 上由 Homebrew 提供；Linux 上需自行安装 libmypaint 1.6.x 并调整 `src/adapter.py` 的库搜索路径。**没有 GPU 加速**；全幅事件重放约 9 秒（R68 实测 9.1 s）。

## 一轮怎么改

1. **看**：打开最新交互审查页 + 全幅 + 高倍局部；用 `moon_audit.py` / `moon_loupe.py` 找退步与漏边。
2. **想**：只定 1–2 个主要矛盾；提出可检验假设（缺笔？笔色？硬度？图层？水膜透色？）。
3. **改**：写 `plan.json`（insert / delete / patch / create_layer），在独立目录小步试验；每笔说明意图。
4. **归档**：写入新 `runs/Moon_Rxx/`，生成 `reports/moon_brush/Rxx/controls.jsonl` 与 `audit.json`。
5. **验**：`brush_only.py` + `replay.py` 两次冷重放逐字节一致；62 项单测；15 区/交界区指标 + 视觉对照；独立复算；退步逐条报告。
6. **交接**：更新报告与 README；不覆盖旧版、不 `git add -A`、不训练模型。

更细的角色定位、硬约束、上下文加载顺序、5 套可复制 Prompt、验收清单：见 **[`PROMPT_GUIDE.md`](PROMPT_GUIDE.md)**。

## 项目原则（硬约束）

- **真实笔触**：成图只能由真实、受约束的 libmypaint 笔触从空白画布重建；禁止原图贴底、切碎拼贴、纹理克隆、隐藏蒙版、生成式补图。
- **参考图只进评价**：参考图只用于观察/比较；绘画与重放侧只吃注册预设 + 事件/控件。`replay/brush_only.py` 连参考图路径都不接收。
- **不训练模型**：大模型是画师；程序是观察、测量、调色试算、坐标/压力计算与重放器。**禁止**训练模型、自动搜索参数代替审美、低智自动决策。
- **不覆盖历史**：`runs/Moon_R*` 只读；每轮新版本；不要 `git add -A`。
- **诚实报告退步**：颜色变好但漏边上升、纹理变平、局部变糊，都要写；不做只报均值的「全面改善」。
- **可复现**：计划、事件、成图、冷重放记录、控件与哈希齐全；两次隔离重放逐字节一致。

## 已知边界与声明

- **参考原画版权**：`reference/source.jpg` 是用户随附的参考图（`124539880_p0.jpg`，1727×2428，sha256 `b7a2c6a9…`），仅用于技术研究、观察与对比；其版权归原作者/权利方所有。**公开再分发或商用前请自行确认授权。** 若你是权利人并希望移除，请开 issue。
- **代码许可**：本仓库暂未声明开源许可证；默认保留所有权利。如需开源许可，请先与作者确认。
- **平台**：在 macOS 26.6.2 arm64、Python 3.9.6、libmypaint 1.6.1 上验证；其它平台需自行重建原生适配器。
- **教学视频**：无声，H.264；由真实事件重放 + 后加 HUD 生成，不改变绘画输入。当前 Release 附：最新完整版 `moon_R68_full_strokes_1080p.mp4`（513 s，15,398 帧；本次更新不包含新视频）与 `moon_R58_to_R68_revisions_1080p.mp4`（改笔逐笔）。见 [Releases · v0.69](https://github.com/sanshanya/painted-skin/releases/tag/v0.69)。
- **当前局限**：15 区整体 miss 仍 3593；R69 主要改善了交界/轮廓梯度，并不代表全幅所有指标都同步改善；R68 的 15 区退步项（胸前明暗/内侧阴影/垂落水珠）仍在 watchlist。独立审计目前覆盖 R64→R66，尚未对 R68 至 R70 做同口径 15 区独立复算。

## 名字与致谢

- **画皮 / Painted Skin** —— 取自蒲松龄《聊斋志异》〈画皮〉；英文通行译名 *The Painted Skin*。这里借「画」与「皮相」谈一件事：**一幅画是一笔一笔画出来的**。
- [libmypaint](https://github.com/mypaint/libmypaint) / MyPaint —— 真实笔刷引擎与上游预设。
- 参考原画作者 —— 感谢作品提供的视觉目标；版权归原作者所有。
- 所有给这个项目提供过观察、测量、审计、视频与反例的协作者。

---

<p align="center"><i>画皮 · Painted Skin — 从空白画布出发，一笔一笔，把皮相画出来。</i></p>
