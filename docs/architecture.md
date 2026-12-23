# 画皮架构：从可编辑笔画到可重放作品

[项目入口](../README.md) · [画稿格式](format.md) · [验证边界](verification.md)

画皮保存的是**怎样画**：有顺序、可修改的画笔事件是作品的可编辑源。PNG、影片、白模和对照页都是输出，不是重放的输入。参考图用于观察、对齐和测量，不进入画笔管线。画师（人或模型）决定要画什么；仓库提供编辑、执行和复核工具，不附带一个自动决定整幅作品的训练模型。

```mermaid
flowchart TD
    R["参考图"] --> Q["分析与对照"]
    A["画师：写笔画、改 SVG、调场景"] --> E["画稿：canvas.json + events.jsonl"]
    G["SVG 引导线 / 场景配置"] --> E
    P["按稳定 ID 的修改计划"] --> E
    E --> C["Python：审计、插值、重建时序"]
    C --> N["CPU：Canvas + 原生 libmypaint"]
    C --> D["libmypaint 笔尖记录"]
    D --> W["可选 GPU：Rust/wgpu 或浏览器 WebGPU"]
    N --> O["图像、工作台、视频、复核记录"]
    W --> O
    O --> Q
    Q --> P
```

## 哪一层拥有什么

| 层 | 保存和执行什么 | 主要入口 |
|---|---|---|
| 画稿与版本 | 格式 1 画布尺寸、依序执行的图层操作和笔画。每个事件有唯一 ID，笔画保存控制点、压力、预设和样式；`stage`、`intent` 是说明。修改计划按 ID 增删、移动或改笔，输出独立画稿，留下原输入摘要，不覆盖原稿。 | [格式](format.md)、[`project.load / revise`](../painted_skin/project.py) |
| 造型与运动 | 通用 SVG 路径、弧长绑定、运动与光位工具生成或改写控制点，再交回同一套画稿流程。引导线、图层或局部标记不是通用语义分割，更不代表能从平面成图恢复隐藏结构。 | [SVG](../painted_skin/svg.py)、[引导线](../painted_skin/guides.py)、[运动](../painted_skin/motion.py)、[光照](../painted_skin/light.py) |
| 画笔编译 | `compile_score` 从紧凑控制点重建采样和提笔时序，经参数与顺序审计输出运行笔谱。外部输入不提供预制采样或绝对时间；讲解文案不送进画笔。复现应固定画稿、编译器、预设和原生版本，不把不同机器的文件摘要默认视为相同。 | [编译](../painted_skin/project.py)、[节奏](../painted_skin/pacing.py)、[采样](../src/sampling.py)、[参数审计](../src/brush_limits.py) |
| CPU 画布 | 在透明图层依序执行笔谱，普通笔由原生 libmypaint 落墨，再合成可见性、不透明度和剪贴。橡皮、模糊与涂抹的结果取决于被编辑的表面或前序状态。CPU 是通用重放、工作台单帧和需要邻域工具的路径。 | [Canvas](../src/engine.py)、[原生适配器](../src/native/paint_adapter.c) |
| 可选 GPU | 用 libmypaint 回调记录实际笔尖；Rust/wgpu 或 WebGPU 用同一份 WGSL 按块落墨合成。支持普通颜料笔和橡皮，不接收需要邻域的模糊或涂抹。笔尖流是内部派生数据，不取代画稿；不是把位图交给着色器重绘。 | [运行与支持范围](../gpu/README.md)、[笔尖捕获](../gpu/capture.py)、[连续重画](../gpu/frames.py)、[WGSL](../gpu/src/paint.wgsl) |
| 编辑与复核 | 通用画室编辑笔序并导出画稿，SVG 画室改控制柄；本地专用动态画室另有逐帧试播和方案导出。对齐参考图上的候选、试撤笔后的局部反差、图层遮挡和全图变化分别测量，不能凭局部读数证明审美改善。 | [通用画室](../painted_skin/studio.py)、[曲线画室](../painted_skin/curve_studio.py)、[分析说明](analysis.md)、[分析工具](../painted_skin/analysis/) |

## 新能力放在哪里

- **任何画稿都离不开的规则**放进 `painted_skin/project.py` 与 `src/`；改格式先更新[画稿契约](format.md)，用通用重放验证。
- **多幅作品可共用的几何、光照或测量**放进 `painted_skin/`；Rust 与浏览器绘制、GPU 证据页放进 `gpu/`，不强加给 CPU 流程。
- **只服务一幅作品的形体、灯位、运镜或界面**留在 `examples/<作品>/`。保留可复现的源和小型校样；影片和实验包留在忽略的 `work/`。

## 关系在哪一步生效

画稿保存有序事件。笔画 ID 标识画的是哪一笔，图层和顺序决定颜料覆盖。只有需要一起改动的部分才增加绑定。

- [物件归属](objects.md)通过 `owner` 跨层选笔。移动和撤笔实验沿用原来的图层与落笔顺序，避免为分离物件改变遮挡。
- [明暗与材质线稿](linework.md)在编译时把双边界转成路径和压力。白模可在编写画稿时估计光照。重放时，引擎按实际路程读取 `edge_profile`，在同一笔中改变硬度与不透明度。
- [《洄》](../examples/pond/scene.json)在场景里指定瞳孔、反光和检查用的鳍条。增添普通眼部笔画时可以保持这些关系不变。一次转向可作用于多帧，改导出画稿只影响那一帧。
- [守岸人的眼睑实验](../examples/guides/README.md#发束拨开以后)把被遮的眼睛先画完整。发束位置、闭眼程度和光位决定六条普通 SVG 引导线，[既有绑定工具](../painted_skin/guides.py)再改写需要联动的控制点。导出的 SVG 记录该状态下的几何。后续需要保留发束与投影的联动时，改[上游参数](../examples/guides/reveal.py)。
- [守岸人的转头实验](../examples/turn/README.md)把眼睑起始稿放到局部曲面上，求解几组空间关系，再把投影交还给原笔序。灯位和视角范围固定时，[二维插值](../examples/turn/inbetween.py)只读起始稿和两张端点稿。额外的发束回摆保留运动时间，同一角度在去程和回程可以有不同的落点。

这些路径都用同一套画笔审计。没有任何绑定的静态作品照常重放。检查这类关系时，先比较不应被改动的事件，再撤下前景重放，最后比较实际显露的像素。仅比较最终画面的平均误差，无法判断被遮住的内容是否已经画好。

## 走一遍《洄·月下双游》

这里的鱼、角色绑定、转向和共用水面属于 [《洄》示例](../examples/pond/README.md)，不是要求所有画稿采用的场景格式：

1. [SVG 线稿](../examples/guides/koi.svg)给出两条鱼的原始笔画，[场景配置](../examples/pond/scene.json)分配笔画部位和主光；[转向方案](../examples/pond/direction.json)只描述对已有场景的一次编辑。
2. [`Pond.frame(q)`](../examples/pond/swim.py)以周期进度生成脊线、鳍和笔画位置，再加入 [水面与游痕](../examples/pond/water.py)。它改动控制点、颜色、直径或不透明度，保留原笔 ID，并追加游痕事件。变化仍是可独立重放的普通画稿。白模只供检查空间关系，既不是底图，也不负责渲染成画。
3. [单帧入口](../examples/pond/render.py)用 CPU 画第 260 帧，并导出同一帧的原生画稿与证据。以下命令在仓库根目录、[安装并构建原生适配器](../README.md#安装)之后运行：

```sh
base="$(mktemp -d "${TMPDIR:-/tmp}/painted-skin-arch.XXXXXX")"
python3 -m examples.pond.render "$base/pose" --pose 260 --changes examples/pond/direction.json
python3 -m painted_skin render "$base/pose" "$base/replayed"
```

`pose/` 内有 `canvas.json`、`events.jsonl`、`still.png` 与 `pose.json`；后者记录场景、笔谱/像素摘要及运动测量。`replayed/` 是同一画稿走通用入口得到的 `final.png`、`order.csv` 和 `audit.json`。要验证一致性，请比较解码后的 RGBA，而不是把 PNG 编码字节相同当作唯一标准。

动态画室的单帧和画稿 ZIP 走原生 CPU；6 秒试播可使用 GPU，未构建 GPU 工具时使用 CPU。离线证据页的浏览器 WebGPU 复查和这两条本机路径不同。

《洄》的完整导出另走 [连续重画与 FFmpeg 编码](../examples/pond/render.py)，默认样片是 16 秒、60 fps。它不是通用 [逐笔讲解视频](../painted_skin/film.py)的另一档参数：前者让画的状态变化，每帧从空白重新落笔；后者展示同一画稿怎样逐步完成。16 秒样片的 M3 Pro 验证中，960 帧编码前 4K RGBA 倒序重画一致；同机在**画稿原尺寸**上比较 CPU 与 Metal，有 10,099 / 3,538,944,000 个通道值差 1 级，其余一致。它不证明 4K CPU/GPU 逐像素一致、编码后像素一致或跨设备一致。证据和复核命令见[动态画室说明](../examples/pond/README.md)。

这套架构已经能复查笔序，并让选定笔组跟随形体、光和时间变化。是否比原画表达得更好，以及这些关系能否成为新的艺术形式，是后续作品要检验的问题，不是一个已经交付的功能。
