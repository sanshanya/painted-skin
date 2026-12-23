# 画皮 · 一条线能带动多少笔

[画皮](../../README.md) · [三笔示例](nib.svg) · [明暗与材质线稿](../../docs/linework.md) · [完整源稿](koi.svg) · [画稿格式](../../docs/format.md) · [GPU 重放](../../gpu/README.md)

![《洄》原位。两条锦鲤环绕水中月影](koi.png)

《洄》有 471 笔。要让丹鲤转身，改 `gold` 的第一个控制柄就够了。脊背沿着弧线弯，鳞纹按弧长重新分布，胸鳍围绕鳍根转向。每一笔依然有自己的颜色、直径、笔压、图层和阶段。

**设计决定**　用 SVG 交换可编辑的几何结构，在文件的 `metadata` 里可选地保存画皮笔画。完整执行记录仍用 `canvas.json` 和 `events.jsonl`。因此已有作品可以只挑几处建立联系，也能完全跳过 SVG。引导线可以从画布外开始，可以是画到一半就被衣服盖住的手臂中轴。它本身不必在成画中出现。

## 先拖一笔

按[安装说明](../../README.md#安装)构建原生适配器。命令从仓库根目录运行，输出请使用新目录。这里无需 Rust。

```sh
python3 -m painted_skin curves examples/guides/koi.svg --port 0
```

1. 启动后选中 `gold` 的第 2 个点。把 X 从 252 改成 360，按回车。也可以拖动手柄，松手后查看重画结果。锚点会带着相邻控制柄一起移动。
2. 关掉「引导线」，切换「看原稿」。在「关联笔触」选一笔，查看笔压和控制点。红色连线连接控制点，实际笔迹由采样和笔刷执行。点画布上的点后用方向键微调，Shift 加方向键每次移动 10 个像素。左右小按钮可选中画幅外的点。
3. 「导出线稿」只带走坐标和预览样式。「读入线稿」检查画幅、ID、路径方向和控制点结构，保留原来的笔画。当前编辑存在浏览器内存中。刷新或关闭前请下载需要的文件。Ctrl+C 关闭本机服务。
4. 「保存 SVG」对《洄》会保存带笔画的完整源稿。若打开的是已绑定的旧画，「保存 SVG」保存单独的引导线。「画稿 ZIP」在两种情况下都能从空白重放。「改笔计划」相对本次打开的画稿生成。

## 一份 SVG 的两种用法

普通浏览器按 [SVG 路径](https://www.w3.org/TR/SVG2/paths.html) 展示引导线。[SVG 2 的 metadata 元素](https://www.w3.org/TR/SVG2/struct.html#MetadataElement)允许其他命名空间携带元数据。`urn:painted-skin:1` 中的 `ps:score` 由画皮解释。通用 SVG 查看器只画出它理解的线。把完成图给观众时请导出 PNG 或使用对照页。

### 从线稿起笔

```sh
python3 -m painted_skin sketch examples/guides/nib.svg work/three
python3 -m painted_skin render work/three work/three-proof
python3 -m painted_skin sketch examples/guides/koi.svg work/koi
python3 -m painted_skin render work/koi work/koi-proof --stages
```

打开 [nib.svg](nib.svg) 可以读完一个例子。根元素指定 `viewBox`，每条引导线带稳定的 `id`。在 `<metadata><ps:score>` 中写一个 JSON 对象，`size` 是像素宽高，`events` 是有序图层和画笔。每笔用 `guide` 选线，用 `profile` 替代绝对控制点。

| 写法 | 每个控制点 | 适用部位 |
|---|---|---|
| 省略 `anchor` | 弧长比例，法向偏移，压力 | 轮廓、沿脊线分布的鳞纹 |
| `"anchor": 0.52` | 切向偏移，法向偏移，压力 | 只在一处取方向，整个小形状随根部转动 |
| `"anchor": "center"` | 椭圆局部 X、Y 偏移，压力 | 圆心附近的形体，随椭圆旋转 |

偏移量单位为画布像素。弧长比例取 0 至 1。屏幕 Y 轴向下，正法向指向前进方向的右侧。每笔 2 至 24 个控制点，压力为 0.001 至 1。可在整笔每个点后附上相对毫秒数，或全部省略，由画皮推算。坐标输出保留三位小数。程序仍会检查连续性、速度、过密点阵和重复扫描。改变几何后，自动推算的用时与提笔时间可能变化。

### 只给协作者 618 字节

```sh
sed 's/C252 306/C360 306/' work/koi/guides.svg > work/new-lines.svg
python3 -m painted_skin sketch examples/guides/koi.svg work/turned --guides work/new-lines.svg
python3 -m painted_skin render work/turned work/turned-proof
```

`work/koi/guides.svg` 只有五条线。编辑它可以避开第三方软件另存时丢弃私有元数据的问题。交回的文件需要符合下方的几何约定。`work/turned/drawing.svg` 重新结合了线和笔，`sketch.json` 列出每笔的归属。完整源稿 190,202 字节，普通笔画文件 188,951 字节。节省的是协作时需要查看和修改的数据量。

若画师已在普通画稿中调色、加笔或修改压力，用 `--onto` 把坐标修改应用到这个版本。以下用已转身的画稿模拟当前版本，保留原始模板作为共同起点。

```sh
sed 's/C252 306/C144 306/' work/koi/guides.svg > work/other-lines.svg
python3 -m painted_skin sketch examples/guides/koi.svg work/again \
  --onto work/turned --previous work/new-lines.svg --guides work/other-lines.svg
python3 -m painted_skin sketch examples/guides/koi.svg work/undo-lines \
  --onto work/again --previous work/other-lines.svg
```

两次编辑都从原始弧线计算。每个点只合并 XY，保留本地的颜色、压力、相对时间、笔序、图层和另外添加的笔。若同一点的本地位置与旧、新位置都不同，命令报告冲突，保留输入目录。重复应用已生效的改动会得到空计划。合并时以新目录里的普通画稿为准，保留 `guides.svg` 和 `parent.json`，有变化时输出 `plan.json`。本地手改可能无法用原始曲线表达，合并模式不会另存一份与合并画稿不符的完整 SVG。

## 已有几千笔的画怎么改

[eyes.svg](eyes.svg) 是两条上睑线和一条发束中线。[eyes.json](eyes.json) 指名哪些旧笔跟随。作者或大模型做这个选择。

- 默认把每个原有控制点投到最近的弧线位置，保留局部切向和法向偏移。可用 `weight` 为整笔加权，或用 `weights` 逐点指定 0 至 1 的权重。0 固定，1 完全跟随。
- 旧笔绑定文件里的 `anchor` 是原笔控制点的整数下标。0 指起笔，−1 指收笔。它选出一个根部，整笔随之刚性移动，适合细睫毛。它和新稿中表示弧长比例的 `anchor` 分属两种文件。
- 一笔只绑定一条线。每条线至少绑定一笔。先确认方向和闭合曲线起点。方向检查以开放路径首尾向量或闭合路径有向面积为依据。开放路径整体转动 90 度以上需要重新绑定。起缝移动、自交与局部折返仍需画师检查。

```sh
python3 -m painted_skin revise examples/moon examples/guides/iris-layers.json work/eye-base
python3 -m painted_skin curves examples/guides/eyes.svg --base work/eye-base \
  --links examples/guides/eyes.json --port 0
```

保存为 `work/eyes-new.svg` 后，或使用下文实验的 `eyes/guides/05.svg`，即可提交一次几何修改。

```sh
python3 -m painted_skin guide work/eye-base examples/guides/eyes.svg \
  examples/guides/eyes.json work/eyes-new.svg work/eye-edit
python3 -m painted_skin occlusion work/eye-edit examples/guides/iris-check.json work/eye-test
```

`guide` 同样可以带 `--onto` 和 `--previous`。给旧笔绑定时，始终从绑定时的画稿和线稿计算。导出的 `plan.json` 可以独立交给 `revise`。

## 三组对照各自说明了什么

### 洄 · 改动是否集中

只改变丹鲤脊线的第一个贝塞尔控制柄的横坐标，测试 9 个位置。252 改到 360 时，改动 140 笔的 687 个控制点，分布在尾鳍和鳞光两层。另 331 笔的原始事件逐项相等。只交付纯几何修改和直接改完整 SVG 的重放结果逐像素一致。画面相交处仍可能遮住其他物体，即使那些物体自身的笔没有改。

在 `gold_096` 上先改色并把第三个控制点的压力从 0.74 调到 0.91。再让横坐标从 252 经 144 到 360。所得笔画与直接改到 360 逐项相同。撤销几何修改后仍保留调色和笔压。故意再把同一点的 X 改 1 像素，命令会报告位置冲突。

### 潮汐仪 · 同一投影能解释多少空间关系

把 [斜环](../orrery/rings.svg) 的短半轴从 102.34 改到 38。画面中 1,542 笔有 142 笔联动，近弧和远弧各 71 笔。固定笔的路径、直径和压力，将原色与按新姿态算出的颜色对比。70 笔的颜色有变化，影响 7,618 个像素。单通道最大差值为 86。

单看投影，无法确定哪半圈在前。固定完全相同的 SVG，用两种朝向重算环的遮挡和受光。在月心半径 64 像素的范围内，远弧撤笔的最大变化分别为 1、2 级，近弧为 203、212 级。近弧从月面下方移到上方。这个实验使用已知的圆环和球体假设。空间解释、笔宽与受光来自[场景程序](../orrery/compose.py)。任意椭圆不会自动获得这些属性。

### 守岸人 · 线对齐后，高光仍可能压错层

两条上睑和一绺头发联动 59 笔，跨 9 层、5 个阶段。单改画面左眼时联动 30 笔，横坐标 730 及右侧的全部像素保持不变。两眼与发束一起移动时，部分虹膜亮边越过前景。保持新坐标、笔序和压力，只给 [7 笔](iris-layers.json) 换层，让它们落在两层前景下方。总数仍为 3,696 笔。两种修改合计涉及 64 个不同 ID。

用 [iris-check.json](iris-check.json) 指定后方笔画、前景图层和检查范围。撤掉这 7 笔，改层前后的两幅完整画面相同。这一对照排除了其他笔发生变化的解释。

| 眼部区域 [510, 536, 933, 625) | 只改坐标 | 再改归层 |
|---|---:|---:|
| 检出超限的像素 | 228 | 0 |
| 前景覆盖至少 90% 时的超限像素 | 124 | 0 |
| 在上述厚覆盖区，撤笔造成的最大通道变化 | 202 | 9 |

依据 [source-over 合成关系](https://www.w3.org/TR/compositing-1/#simplealphacompositing)，普通前景层允许后方变化通过的比例上限为 `T = Π(1 − α)`，α 包含图层不透明度。以两次重放的 RGBA8 最大通道差量为观测值。超过 `ceil(255 × T) + 1` 才计入，额外一级用于量化余量。只适用于独立、普通叠加、无遮挡蒙版和剪贴依赖的前景。程序会检查两次的透过率是否一致。这项检查可找到显著穿透，无法证明其他区域都合理，也不会自动判断谁该在前面。

## 发束拨开以后

这次要检查一件能直接看见的事。让发束挡住眼神光，拨开发束后，原先画好的反光能否重新露出来？再闭眼，检查反光会不会浮在眼皮上。

在仓库根目录运行。输出目录应为新目录，需先按[安装说明](../../README.md#安装)构建原生画笔。

```sh
python3 -m examples.guides.reveal work/eye-study
python3 -m examples.guides.check_reveal work/eye-study
```

打开 `work/eye-study/index.html`，拖动白线或切换「仅左侧」「仅右侧」。第 01 组对照发束位置，第 05 组撤下前景看底笔，第 07 组看新加的一根睫毛。页面内嵌完整画幅，支持离线查看和放大。结果在 `proof.json`。已完成重放时可用 `--page-only` 重建网页。

[整理计划](reveal-plan.json)直接应用在[旧画稿](../moon/events.jsonl)的副本上。眼白、虹膜和高光画在眼色层。上睑移动时，一笔橡皮只在这一层收边。重新睁眼会先重放原来的眼色笔画。再叠眼睑、睫毛、发束投影和发丝。五笔旧修饰被删去，新增两笔橡皮、发梢底色、发丝反光和投影。整理前后都是 3,696 笔。原稿文件不变。

[绑定表](reveal-links.json)显式选中 36 笔。可以自己给出三个数，依次控制发束在画面水平方向的弯曲量（−14 至 40 像素）、闭眼程度（0 至 1）和局部主光由左向右的位置（0 至 1）。例如下面这张画在偏右的光下稍微垂眸。

```sh
python3 -m examples.guides.reveal work/my-pose --pose 18 0.35 0.8
python3 -m painted_skin render work/my-pose work/my-proof
```

`pose.json` 是三项参数。`pose.svg` 是求完关系的六条引导线，仍能逐条编辑。手改其中一条线时，导出的其他线保持独立。需要一起改变发束、发缘和投影时，再用参数生成新状态。`plan.json` 以整理后的 `editions/base` 为父稿。没有改动时不生成空计划。

| 在对照页做的事 | 改动笔数 | 改动的 XY 点对 |
|---|---:|---:|
| 拨开发束 | 9 | 53 |
| 睁眼到闭眼 | 22 | 119 |
| 局部换光 | 7 | 32 |
| 从起稿合并三项 | 36 | 192 |

同一笔发缘和同一笔投影同时受光位与发束影响，所以合并后只计一次。点对数衡量直接展开成笔画时涉及的坐标，无法据此换算工时。对照在同一构图下成立。投影距离、亮边和反光轨迹由作者指定，未做全场景光学求解。

[复验程序](check_reveal.py)核对 SVG 与逐笔计划一致、反向编辑回到原状态、局部手改得到保留，并对遮挡与拨开两幅用独立 CPU 重放比对。再撤掉主高光的四笔，按 8 位图像中最大通道差超过 8 级统计。遮挡时为 0 个像素，拨开后为 208 个。其中 193 个位置的前景透过率从不超过 10% 变为至少 90%。闭眼时，单看眼色层，Alpha 大于 0 的像素为 0。

## 格式约定与性能边界

- 读取 UTF-8 文本，最大 256 KiB。根元素用 SVG 命名空间，`viewBox="0 0 W H"` 与画幅一致，单位为画布像素。若写宽高则必须相等。直接子项有 1 至 128 条引导线，整幅合计至多 1,024 段。单文件笔序最多 2,048 条事件。更大的画稿用独立 SVG 和旧画稿绑定。
- 支持单一子路径的 `M L H V C S Q T Z`，含相对写法和重复参数。椭圆可绕自身中心旋转。仅允许少量预览描边、填色和端点属性。设定这些属性不改变画笔颜色。每条线都需要唯一 ID。现阶段不读 `A`、分组、通用变换、CSS、图像、脚本、外部引用、注释或 DTD。普通矢量软件另存时可能加上这些字段。
- 程序按二阶导数上界细分弧线，单段弦偏差目标 0.002 像素。6 条测试椭圆各在 1,025 个弧长位置与独立数值积分对照，最大位置差小于 0.002 像素。这项结果仅限本组采样点。不同浏览器的几何近似会有差别。笔画引擎有独立的采样和量化误差。
- 画室在松手后再重画。所有控制点都经过常规审计。会话内只缓存由程序算出的空间采样和由画笔执行的图层。相对采样时刻、工具、参数或落笔内容变化都会使对应图层重画。只有各层的顺序、覆盖、位置和 RGBA 字节相同才沿用合成块。块边长 128 像素，持久保留的像素缓存上限 192 MiB。遇到剪贴依赖就整画重放。导出项目不含缓存。
- 最终重放以 libmypaint 的 CPU 结果为准。Rust 与浏览器 WebGPU 通过同一批真实笔尖落点重放《洄》和《潮汐仪》。本机这 15 个版本与 CPU 相差最多 1 个通道等级。《守岸人》含读取当前图层颜色的模糊笔，此次仅用 CPU。跨设备浮点一致性尚未验证。

## 完整复验

前三个实验不需要参考图和模型。为制作带 WebGPU 检查器的完整对照页，先按 [GPU 说明](../../gpu/README.md) 构建 Rust 工具。只复验眼部时可单独运行 `verify eyes`。

```sh
root=work/curves-proof
python3 -m examples.guides.koi "$root/koi"
python3 -m gpu.series "$root/koi/editions" "$root/koi/webgpu"
python3 -m examples.guides.verify koi "$root/koi"
python3 -m examples.guides.orbit "$root/orbit"
python3 -m gpu.series "$root/orbit/editions" "$root/orbit/webgpu"
python3 -m examples.guides.verify orbit "$root/orbit"
python3 -m examples.guides.verify eyes "$root/eyes"
python3 -m examples.guides.check_geometry "$root"
python3 -m examples.guides.check_layers "$root"
python3 -m examples.guides.review "$root" --portable work/curves.html
```

直接打开输出目录的 `index.html`。它展示已经计算好的各版成画，带有通往 WebGPU 逐笔检查器的入口，必须保留旁边的目录。可选的 `--portable` 另存为单个 HTML，包含成画、引导线、改笔计划和拖条，无需相邻文件，逐笔检查器仅随目录版提供。

逐项记录见每组的 `proof.json` 和根目录的 `geometry.json`、`layers.json`。从原始《守岸人》直接得到最后一版可用 `python3 -m painted_skin revise examples/moon "$root/eyes/combined.json" work/final-eyes`。

已准备 Node、Playwright 与 Chromium 时，可运行下面两项浏览器复验。第一项检查拖动、撤销、线稿回读、错误回退和三个导出结果，第二项检查桌面与手机对照界面、浏览器弧长位置和 WebGPU 重放。

```sh
node examples/guides/check_editor.cjs
node examples/guides/check_review.cjs "$root" work/curves.html
```
