# 画皮 · 用 Rust 和 WebGPU 复查每一笔

[返回画皮](../README.md) · [输入画稿格式](../docs/format.md) · [着色器](src/paint.wgsl)

这条可选路径用原有画笔生成笔尖落点，交给 Rust 与 wgpu 或浏览器 WebGPU 从透明画布重绘。可以对一笔试墨、从成画查找造成局部明暗的笔、比较不同画法。带有绘画理由和落笔顺序的原画稿始终保留。

正式导出、历史验收和笔画审计继续使用原 CPU 引擎。预览容许浮点和量化误差。跨设备一致性需要另行验证。

## 试一笔

先按[主项目说明](../README.md#安装)装好 Python 依赖、libmypaint 和原生适配器，再准备 Rust、Cargo 和可用的 GPU。以下命令在仓库根目录执行，使用新的输出目录。

```sh
bash gpu/build.sh --release
python3 -m unittest gpu.test_preview gpu.test_studio -v
python3 -m gpu.preview examples/harbor work/gpu-harbor --probe hull
```

打开 `work/gpu-harbor/review.html`。左图是本机 GPU 画出的全图缩略图，右图可撤笔、还原或标记差异。支持 WebGPU 时，滑块调节该笔每个落点的着墨量并重放相交图块，0% 相当于撤笔，100% 保留原笔。这个试验不会写回画稿，也不等同于修改预设中的压感曲线。要正式修改请使用 [revise](../docs/format.md#按稳定-id-修改旧笔)。

省略 `--probe` 可只输出整画预览。加 `--until 事件ID` 可重放到该事件为止，仍对完整画稿进行原有审计。可以在不同阶段选同一笔，观察后续遮挡。

## 从成画查找笔画

```sh
python3 -m gpu.studio examples/harbor work/inspect --focus 178 270 --title 归帆
```

打开 `work/inspect/index.html`，点全图导航跳转，滚轮缩放，拖动平移。点击画面检查原尺寸坐标，方向键逐像素移动。输入笔号或完整 ID 回车可以回到落笔时。落笔前后的图层开关和不透明度按当时的记录重建。按住空格查看撤笔后的成画。

- **中心颜色**按试撤一笔前后该像素的最大通道差排序。**局部反差**同时考虑两侧。单独撤掉每笔，后续笔画、遮挡和剪贴仍参与重放。各笔的读数不能相加。
- 调整颜色后对照成画，或直接选择撤掉该笔。可分别下载选点测量和单笔修改计划。用 `python3 -m painted_skin revise 原画稿 计划.json 新目录` 生成独立版本，再用 `render` 和 [impact](../README.md#分析已有图片) 复核。隐藏和量化都会让某笔在局部显示为零。删笔前应检查整画。
- 浏览器需要 WebGPU。无法启动时仍可查看全图缩览。单文件含笔画和画师文字，分享前请检查内容。页面无需联网。

有扫描结果时，把原来的 `batch.jsonl` 或 `focus.jsonl` 交给程序。以下示例复用主项目[回到某一笔](../README.md#回到某一笔)的输出。

```sh
python3 -m gpu.studio examples/harbor work/points --points work/check/batch.jsonl
python3 -m gpu.studio examples/harbor work/evidence --points work/check/batch.jsonl --evidence-only
```

原生工作进程只收到采样坐标和画笔数据。Python 在绘制结束后关联检查点、测量目标与笔画说明。命令行写出 `metrics.json` 和按输入顺序排列的 `evidence.jsonl`。离线页面保留前 512 个带方向的检查点，地址尾部的 `#site=9` 选中第 9 处，`&color=484d5a` 给该处排首位的笔试色。批处理允许最多十万个不同的采样坐标，包含滤波所需的邻点。

也可传带表头 `x,y` 的 CSV，只查每个像素。可选列 `id,change` 指定要复核的笔画及预期的最大 RGB 通道差。验证列表只参与事后核对。批量检查大量坐标时用 `--evidence-only` 可跳过整图预览和网页打包。

### 读懂一次试撤

记中心亮度为 C，两侧为 L、R。亮点反差为 `min(C−L, C−R)`，暗点为 `min(L−C, R−C)`。带半径的检查点沿用扫描器的高斯滤波核和边界规则。每个支持点都要试撤，再重新计算两侧的较小差值。删掉一笔时，限制反差的那一侧可能改变。

| 记录 | 含义 |
|---|---|
| `delta_rgba`、`peak_rgb` | 中心的成画值减撤笔值，以及 RGB 的最大绝对变化 |
| `relief`、`raw_relief` | 成画的滤波反差和三个原始像素的反差 |
| `contrast`、`raw_contrast` | 成画反差减去撤笔后反差，正数表示这笔增强了反差 |
| `gain_on_omit` | 撤笔前的反差绝对误差减撤笔后的误差。正数仅表示此处更接近指定目标 |

## 从画面要求选一个版本

```sh
python3 -m examples.orrery.compose work/orrery
python3 -m gpu.series work/orrery work/light
```

打开 `work/light/index.html`。按住空格看底稿，拖动滑杆切换完整版本。在「按位置选光」中选择图层、增亮或压暗，点画面放置 A，可再用 B 限制同一效果，点比较。每个刻度都是一份已经审计过的完整改笔计划。点击柱形图预览，按住隐藏上层的按钮检查遮挡。具体操作和复核见[《潮汐仪》](../examples/orrery/README.md)。

任意作品都可用 [series.save](../painted_skin/series.py) 建立版本集。传入画布尺寸、标题和多组 `(info, events)`，每组 `info` 至少有一个非空的 `label`。各组必须有相同的事件 ID、顺序、字段、图层结构和笔数，只修改原笔参数。第一个版本写为普通的 `base/`，其他版本分别用一份相对底稿的 `plans/NN.json` 表示。编号从 0 开始。任何版本都能单独执行 `revise`。需要新增或删除笔画时请走主项目的普通修改流程。

可选的 `groups` 将每层归入恰好一组，`landmarks` 标出取样坐标。只有配置 `reflection` 和每版的 `sun` 位置时，画布才显示水面反光重心。这个专用量表假定反光层先画完，再依次绘制上方近景。普通作品可以直接按任意层比较局部增亮或压暗。

打包器支持每版不超过 1200 万像素的 2 至 64 个版本。每版重新审计、采样，在 CPU 和 GPU 各从头画一次。底稿之外只储存发生变化的笔尖序列。只换统一颜色时可复用形状。整版加载会校验落点摘要。画布上临时拼合的分组只供试验，需独立导出计划并在 CPU 复核。选区排名仅覆盖原有完整版本。进度条、试撤和暂时隐藏上层不会写进计划。

## 连续重画

[《洄》的动态实验](../examples/pond/README.md) 另有一条连续渲染路径。运行 `bash gpu/build.sh --release` 和 `python3 -m unittest gpu.test_frames` 后，可用 `python3 -m examples.pond.render work/pond-draft --draft --limit 12 --workers 2` 试画 12 帧。视频编码与复核需要 FFmpeg 和 ffprobe。

[`gpu.frames.painter`](frames.py) 在一个进程中复用 wgpu 设备和管线。每帧传入完成审计的新画笔落点，图层从空白开始。4K 分支在栅格化前把落点位置和半径放大三倍，保持原笔的着墨顺序与间距比例。私有的 `--stream` 管道仅连接本机的画稿重放器和渲染进程，不接收外部素材。

默认样片可用 `examples.pond.verify` 倒序重画，另用 `examples.pond.parity` 在画稿原尺寸比较 CPU 与 GPU。前者检查同一设备上播放顺序的影响，后者统计各级通道误差。两者均在视频编码前测量。

## 如何验证

- `preview.png` 和 `omit.png` 是原生预览与局部撤笔的全尺寸结果。指定探针后，还会执行一次全画撤笔重放，两次撤笔的 RGBA 字节必须相同。
- `metrics.json` 保存输入摘要、执行笔数、笔尖落点数、图块数量和时间。坐标框为左闭右开。图块是笔尖包围盒的保守范围，变化像素是逐像素比较结果。
- `capture_s` 含输入读取、事件编译、校验、libmypaint 采样和中间流写入。`bin_ms` 记录 Rust 的落点转换和索引时间。`full_ms`、`local_ms`、`full_omit_ms` 分别记录整画、局部撤笔和全画撤笔的调度、GPU 计算、回读与拼接。三项均不含初始化、落点预上传、图片编码、网页生成。它们不能代表端到端延迟或浏览器帧率。
- 下面的独立复核器只在绘制完成后读取四张 RGBA 图。它按每像素最大通道绝对差输出直方图，同时比较撤笔位置和逐通道有符号差值。

```sh
python3 -m painted_skin render examples/harbor work/cpu-full
python3 -m painted_skin render examples/harbor work/cpu-omit --omit hull
python3 -m gpu.parity work/gpu-harbor work/cpu-full/final.png work/cpu-omit/final.png
```

## 边界

1. 公开入口只处理原有的画布与事件。私有的 C 记录面使用 libmypaint 的 draw_dab 回调，没有像素输入。临时落点流只服务于当次进程。Rust 工作进程的内部文件无法替代经过审计的画稿。
2. 每个工作组负责 16 × 16 像素，按层内原事件顺序完成着色。图层最终的可见性、不透明度与剪贴关系用于合成，锁定透明度在落笔时生效。支持普通颜料笔及橡皮。模糊和涂抹依赖邻域像素，会明确退出。整幅含这两类工具的作品请用 CPU。
3. 浏览器与原生使用同一份 WGSL。`gpu.preview` 只携带选中图块所需的笔尖数据、静态缩略图和局部对照。浏览器复算两端，任一通道偏差超过 1 级就切回静态对照。`gpu.studio` 和 `gpu.series` 则携带整画的落点与事件。没有 WebGPU 时，前者显示导航，后者显示 CPU 底稿，另有 `stills/` 下的完整 CPU 校样。
4. 当前原型按整幅画构建一次索引，重新启动命令会重新编译。单次预览上限为一亿像素、128 MiB 笔尖记录、3200 万个图块与图层组合、6400 万个落点与图块交点。超过设备缓冲限制也会退出。已测 macOS arm64、M3 Pro、Rust 1.97.1、wgpu 27.0.1、libmypaint 1.6.1。
5. 着色器中的覆盖率和混色计算参考 libmypaint 1.6.1，见 [NOTICE](NOTICE)。[光照计算](../painted_skin/light.py)在设计笔画时使用，着色器只负责画笔与合成。没有接入外部三维渲染器。

具备 Node、Playwright 和已安装的 Chromium 时，在仓库根目录运行 `node gpu/test_web.cjs`。测试使用临时小画稿，独立比较落笔前后、改色、剪贴、按位置选版、导出和无 WebGPU 的情况。
