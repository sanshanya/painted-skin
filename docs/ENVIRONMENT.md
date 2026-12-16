# 环境与复现（ENVIRONMENT）

## 机器与系统
| 项 | 值 |
|---|---|
| 主机 | macOS 26.6.2 (25G83), arm64 (Apple Silicon) |
| 工作目录 | `/path/to/painted-skin` |
| Python | 3.9.6（`/Library/Developer/CommandLineTools/.../Python.app`） |
| Pillow | 11.3.0 |
| numpy | 2.0.2 |
| OpenCV | 5.0.0（`cv2`，仅用于视频帧缩放/合成） |
| ffmpeg | 9.0.2（Apple clang 21.0.0 构建；libx264 / h264_videotoolbox / libvpx-vp9 可用） |
| 编译器 | Apple clang 21.0.0（clang-2100.1.1.101） |
| 字体 | `/System/Library/Fonts/Hiragino Sans GB.ttc`（HUD 正文）、`/System/Library/Fonts/STHeiti Medium.ttc`（标题粗体） |

## 原生依赖：libmypaint 1.6.1
- 库：`/opt/homebrew/opt/libmypaint/lib/libmypaint.0.dylib`
- SHA-256：`472ad88aee9f49863aab6909465a13d28a9f951531a25ba985905e469241c4cb`
- 头文件：`/opt/homebrew/opt/libmypaint/include/libmypaint/*.h`；pkg-config 名 `libmypaint`。
- 适配层：`src/native/paint_adapter.c` → `src/native/build/libpaint_adapter.dylib`（ctypes，`scripts/build_adapter.sh` 可重建）。
- 颜色约定：libmypaint 内部为 **premultiplied RGBA**（`mypaint_brush_color` 的 `r/g/b` 是已乘 alpha 的 0..1 值，`a` 独立），导出后必须 `rgb = premult_rgb / a` 反预乘；这是 M0 修过的关键 bug（早期 v1 画面发黑/偏暗）。
- 画布：`mypaint_fixed_tiled_surface` 64px tile；支持 `begin_atomic/end_atomic`；每笔 `stroke_begin → stroke_to/sample → stroke_end`；`Canvas` 支持 13 个图层的 normal/multiply/screen/overlay 等混合、`clip_to_below`、`alpha_lock`、可见性与 0–1 opacity。
- 五预设：`presets/index.json` 指向 `pencil.json / taper.json / flat.json / airbrush.json / eraser.json`；`scripts/make_presets.py` 可重建（含随机种子、pressure 曲线、dab 参数等）。M0 校准：`scripts/make_calibration.py`。

## 关键文件与重建命令
```bash
cd /path/to/painted-skin

# 1) 原生适配层（若需重建）
bash scripts/build_adapter.sh

# 2) 五预设 + 校准表（M0）
python3 scripts/make_presets.py
python3 scripts/make_calibration.py
# 产出 calibration/calibration_sheet.png, calibration/m0_report.json, calibration/*_replay*.png

# 3) 单元测试（14 项；含跨进程冷重放）
python3 -m unittest tests.test_m0 -v

# 4) B0 局部基线（约 0.7s 重放；生成 runs/B0/）
python3 scripts/paint_study.py --out runs/B0 --version B0
# 注意：paint_study.py 默认可能写 study/ 预览；正式基线以 --out runs/B0 为准

# 5) 冷重放两次（不同 PYTHONHASHSEED）
PYTHONHASHSEED=0 python3 replay/replay.py --events runs/B0/events.jsonl --out replay/B0_seed0.png --report replay/report.json
PYTHONHASHSEED=1 python3 replay/replay.py --events runs/B0/events.jsonl --out replay/B0_seed1.png --report /tmp/replay_seed1.json
# 也可指定 --width 647 --height 1410 --origin 1080 120 --background "#0d152d"（B0 的 bg 层为不透明满铺，默认 background=None 即可）

# 6) A / B / AB 变体、指标、差异图、锚点
python3 scripts/make_variants.py
# 产出 runs/A, runs/B, runs/AB; metrics.csv; frontier.csv; runs/compare/; checkpoints/; reference/analysis/anchors.json

# 7) 教学视频 / 对照视频
python3 scripts/render_lesson.py --mode lesson       # lesson.mp4, ~7,236 帧, 1080×1920@30fps
python3 scripts/render_lesson.py --mode comparison   # comparison.mp4 (B0 vs AB) + comparison_A.mp4 (B0 vs A), 1920×1080@30fps, 12.4s

# 8) 最终验证
python3 scripts/verify_phase1.py                    # 一键核对哈希/重放/视频/指标（见该脚本）
```

## 运行时约定
- 画布坐标：`Canvas(width=647, height=1410, origin=(1080.0, 120.0))`。事件样本坐标是**原图全局像素**（`x=1080..1727, y=120..1530`）；导出/RGBA 是本地 647×1410。HUD 光标做 `origin` 减法。
- 事件文件：JSONL，一行一个事件；`layer.create` 13 条 + `stroke` 280 条（B0）。`control_points` 为 `[x, y, pressure, time_ms]`（时间相对笔首），`samples` 为 `[x, y, pressure, time_ms]`（时间相对笔首）。`t0_ms` 为该笔开始时间。
- 采样：`src/sampling.py::freeze_samples`；`paint_study.py` 的手绘笔划由 `src/paintlib.py::Painter` 生成并冻结。重放不依赖 `paint_study.py` 的随机态，只读 `events.jsonl`。
- 冷重放：`replay/replay.py` 只读事件文件、预设和 libmypaint；不读参考图、不读 `final.png`。`replay/report.json` 记录两次 seed 的 events/png 哈希。
- 视频渲染：`scripts/render_lesson.py::FastRenderer` 从**空白图层表面**开始，按时间逐样本喂给 libmypaint；每帧实时合成活动层（下/上静态层预先合成）→ 缩放 → 独立 HUD 叠加 → rawvideo 管道给 ffmpeg。**没有**读取 `final.png` 或 `study/preview_*.png`；`render_lesson.py` 中仅 `comparison` 的 diff 面板用 `FastRenderer` 的实时帧。视频末尾另存 `checkpoints/lesson_last_canvas.png` 与 `runs/B0/final.png` 比对。
- 时间：`estimate_duration_ms` 定义见 `src/sampling.py`：`Σ samples[-1].t + 220ms·N + 45ms·K + 300ms·S`。T 为模型估计，不是真人实测；B0 的 T=400,425ms，视频时长 241.158s 来自实际采样时间轴（不含 220/45/300 项）。

## 随机性与可复现性
- B0 随机种子 20261216；事件生成与渲染均无系统时间/浮点非确定性依赖（Python 3.9.6 arm64，numpy 2.0.2）。
- `PYTHONHASHSEED=0/1` 两次冷重放 PNG 字节一致；`runs/B0/final.png` 与 `replay/B0_seed0.png` 字节一致；`final.png` SHA-256 见 `replay/report.json` 与 `manifest.json`。教学视频由独立 FastRenderer 逐样本增量渲染，末帧仅 1 像素差 1/255（见 `verification_report.json`）；审查结论：对齐 PASS / 细节 REVISE，G3 未通过、M1 REVISE（见 `docs/PHASE1_REPORT.md` §6）。
- A/B/AB 从 `runs/B0/events.jsonl` 确定性推导（`scripts/make_variants.py`），无随机采样；RDP tie-break 用 `>` 取首个最大偏差，确定性。

## 已知环境限制
- 没有 GPU 加速的 libmypaint；画布 647×1410 的 13 层合成在 Python/ctypes 下较慢，故教学视频用 FastRenderer 只重合成活动层（结果与 `Canvas.composite` 全量合成一致，已断言）。
- 无音频轨（`-an`）；播放器可暂停/逐帧。
- 视频编码为有损 H.264（crf 20/19，veryfast）；末帧画布与 `final.png` 逐像素核对见 `manifest.json`，有损仅影响成片像素。
- 本机无真人学习者，未做真人计时/学习效果实验；T 仅模型估计。

---

## M1.1 复现命令（2026-12-16 增补）

```bash
# 0) 环境：macOS 26.6.2 arm64；Python 3.9.6；Pillow 11.3；numpy 2.0.2；opencv-python 5.0.0；ffmpeg 9.0.2；libmypaint 1.6.1_1（见上）
# 1) 单测
python3 -m unittest tests.test_m0 -v
# 2) B1 四阶段（真实 libmypaint 事件；约 378s）
python3 scripts/paint_b1.py --stage skeleton   --out runs/B1_skeleton
python3 scripts/paint_b1.py --stage silhouette --out runs/B1_silhouette
python3 scripts/paint_b1.py --stage value      --out runs/B1_value
python3 scripts/paint_b1.py --stage final      --out runs/B1
# 3) 冷重放（两次 seed 应一致，等于 runs/B1/final.png）
PYTHONHASHSEED=0 python3 replay/replay.py --events runs/B1/events.jsonl --out /tmp/B1_s0.png --report /tmp/B1_s0.json
PYTHONHASHSEED=1 python3 replay/replay.py --events runs/B1/events.jsonl --out /tmp/B1_s1.png --report /tmp/B1_s1.json
# 4) 绝对结构指标（作者几何 gates_B1 + 成图暖色蒙版 gates_B1_rendered）
python3 scripts/structure_metrics.py
# 5) C 类 12 变体 + 评估（约数十秒；每变体 0.5–1.2s 重放）
python3 scripts/paint_c_variants.py
python3 scripts/evaluate_c.py
# 6) 同动作完成状态对齐对照视频（AB/A/B，各 16.5s / 495 帧 / 30fps）
python3 scripts/render_comparison_sync.py --variants AB,A,B
# 7) B1 完整逐笔重放 + 教学编排版（约 6.5 + 5.5 分钟）
python3 scripts/render_teaching_b1.py --mode both
# 8) 文案-动作方向自动检查
python3 scripts/check_lesson_text.py
# 9) 四类分离验证 + 清单
python3 scripts/verify_m1_1.py
python3 scripts/make_manifest_m1_1.py
```

**M1.1 环境/方法注意**
- 参考蒙版是暖色阈值启发式（±数 px）；B1 `gates_B1` 用作者控制多边形并集（预注册），`gates_B1_rendered` 用与参考/B0 相同的暖色蒙版作用于 `runs/B1/final.png`（成图口径）。两者结果不同，报告并列出：作者几何 10/11 过（value 失败），成图口径 1/11 过（腕宽 185 vs 132、IoU 0.6904 等）。原因：平笔扫描填充外溢 + 柔边光晕。
- `lesson_b1_full.mp4` 为 4,539 帧 @12fps（378.25s）；`lesson_b1_teaching.mp4` 为 3,200 帧 @20fps（160.0s）；H.264 有损，末帧/暂停帧抽取比对仅作一致性证据。
- 渲染字体：`/System/Library/Fonts/Hiragino Sans GB.ttc`、`/System/Library/Fonts/STHeiti Medium.ttc`。
- 旧 `scripts/verify_phase1.py` / `scripts/make_manifest.py` 保留为 M1.0 历史入口；M1.1 入口为 `scripts/verify_m1_1.py` / `scripts/make_manifest_m1_1.py`。
- 所有 T 为固定计时模型估计，不是真人实测；真人学习试验 0%。

**M1.2 环境/方法注意**
- 分支 `m1.2-human-followable`；Python 3.9.6 / numpy 2.0.2 / opencv 5.0.0 / Pillow 11.3.0 / ffmpeg 9.0.2。H1 生成器 `scripts/paint_h1.py` 只用 `src.paintlib.Painter` + `src.engine` + 手工控制点；无参考像素读取、无自动区域填充。
- H1 成图是 647×1410 RGBA 局部画布（参考视口 (1080,120)）；H 组只画手/腕/前臂，不含袖口/蝴蝶/头发/饰物；整图 M2 未启动。
- 冷重放：`PYTHONHASHSEED=0/1 python3 replay/replay.py --events runs/H1/events.jsonl --out /tmp/h1.png --report /tmp/h1.json`；两次 PNG 与 `runs/H1/final.png` 逐字节一致。干净目录重建只需 `src/`、`presets/`、`scripts/paint_h1.py`、`paint_b1.py`、`paint_study.py`（无需 `reference/`）。
- 暖色蒙版是 `structure_metrics.skin_mask` 启发式，不是人工分割真值；参考蒙版不含 y<359 的食指指尖（蝴蝶冷光洗白），H1 指尖到 y=248；参考蒙版含 0.65% 袖口暖色小块。B4 明暗在参考∩H1 交集上算 Pearson r=0.4018；M1.1 并集口径 0.1995、H1 自身蒙版 0.3154；三种均 <0.45，B4 FAIL 与口径无关。
- B5 锚点是“参考锚点种子 + 逐指参考轴 + 24→48px 探入 + 失败时 ±3°/±15° 扇回退”的定位探针，不是盲检；小指 `not_measured`（H1 暖色蒙版与相邻竖指粘连），严格四指定位不可认证。
- 教学视频：`lesson_h1_full.mp4` 15fps 1920×1080，1.00× 真实事件时间；`lesson_h1_teaching.mp4` 25fps 1920×1080，事件驱动 16:9 取景框（647×1410 局部画布），慢放 0.45–0.55× 实际速度并在 HUD 标注真实倍率；H.264 有损，抽帧/ffprobe 只作一致性证据。错误示范来自 M1.1 真实变体回放（C1_long、C2_band、B1 指根影），回退到 H1 检查点再重画。
- 固定计时模型 `T = Σ样本时长 + 220·N + 45·K + 300·S`（time_scale=1.0）是估计不是实测；H1 T=152.252s vs 真实事件 94.312s。人类可跟画是动作/设计资格 rubric，不是真人学习试验；真人 0%。
- 历史保护：`archive/m1_1/` 保留 M1.1 清单（sha `5f149720…`）、验证（`aa7f8e68…`）、报告、视频与审查；根 `manifest.json` / `verification_report.json` 由 M1.2 新版本取代。
