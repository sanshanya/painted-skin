# 画皮 · Painted Skin

**用画笔事件画画，用可复现的实验改画。** 画皮是一套给人和多模态大模型使用的绘画工具。你可以从空白画布起稿，也可以带着任意一组已对齐的参考图和画稿，寻找漏掉的高光、投影和边缘。

[安装](#安装) · [画室](#本地绘画工作台) · [示例目录](examples/README.md) · [大模型协作指南](PROMPT_GUIDE.md) · [画稿格式](docs/format.md) · [架构](docs/architecture.md)

## 先试三笔

[构建原生适配器](#安装)后，在仓库根目录运行下面的命令。升级已有工作区时也要重新运行 `./scripts/build_adapter.sh`，以便画笔在行进中改变硬度和不透明度。

```sh
python3 -m painted_skin curves examples/guides/facet.svg --port 0
```

这块小样由底色、过渡和亮芯三笔画成。选中「亮面上沿」，查看 `window-sun` 沿途的虚实曲线。拖动对边，亮面的位置和宽度会一起变化。试撤这一组，底色仍留在画布上。

| 想做什么 | 从哪里开始 |
|---|---|
| 从空白起稿，管理图层和笔序 | [创建画稿](#创建自己的画稿) · [修改旧笔](#回到某一笔) |
| 拆分物件，检查露底和穿透 | [物件归属与团扇小样](docs/objects.md) |
| 调整轮廓、亮面和反光 | [明暗与材质线稿](docs/linework.md) · [局部白模](docs/linework.md#局部白模和材质) |
| 查找漏画的小高光和投影 | [图片分析](#分析已有图片) · [固定区域复测](docs/analysis.md) |
| 让已有笔画跟随形体运动 | [SVG 曲线](examples/guides/README.md) · [转头对照](examples/turn/README.md) · [动态画室](examples/pond/README.md) |
| 制作过程视频 | [分镜、笔刷参数与双分辨率导出](#导出绘画讲解视频) |

## 画皮想走到哪里

> 画皮的初期目标是寻找最优过程，但是中期目标是超越原画，后期目标是形成新的艺术形式

1. **寻找最优过程。** 复现原画只是起点。用可重放的画稿追问一笔为什么需要存在、还能不能更短、换个次序会失去什么。少几笔不能弥补形体、明暗或画意的损失。
2. **超越原画。** 不再把像素误差当成最终裁判。试一次不同的光位、构图或动作，保留作者真正想要的东西，再并排看哪一版表达得更好。
3. **形成新的艺术形式。** 让形体、光、时间和笔触之间的关系也成为作品。它可以像画一样被观看，像画稿一样被拆开，又能随一个动作重新落笔。

## 从一张静态画稿开始

准备让物件移动或单独返修时，先做一次[起稿拆分与遮挡检查](docs/objects.md)。在工作台的「落笔归属」里填入物件名，就能跨阶段和图层找回同一物件的笔画。用 `check-object` 复查单独画出、撤掉物件、移开遮挡后的局部变化。

| 起稿与天光 | 远岸与水面 | 加入帆船与飞鸟 |
|:---:|:---:|:---:|
| ![天光](examples/harbor/sky.png) | ![水面](examples/harbor/water.png) | ![归帆](examples/harbor/finished.png) |

上图是同一份 [归帆示例](examples/harbor) 在三个阶段的真实重放。换一张画，只需要换画布与笔画文件。图层名、阶段名、物体和画布比例都由画师决定。

## 工作方式

1. **画师决定画什么。** 人或大模型判断物体、遮挡、材质与光源，给出画笔、颜色、压感路径和绘画顺序。无需训练模型、API 密钥或联网推理服务。
2. **程序执行并测量。** libmypaint 从透明画布执行笔画。分析器可以读取参考图，重放器只接收图层和受限画笔事件。原画像素不会充当底图、笔刷纹理或补丁。
3. **用实验决定怎么改。** 固定一批误差位置，试改旧笔、调整顺序或撤掉某一笔，再检查中心反差和周围颜色。所有版本各自保留，能回到任意事件查看画面。

程序可以辅助计算颜色、轮廓、压力和笔距。拿到参考图以后，仍需要画师设计笔触，工具不会自动生成整幅画稿。

## 让画面反过来指导落笔

[《潮汐仪》实验](examples/orrery/README.md)从一个画面要求出发。要让近岸的水光亮起来，同时给旁边留一片暗色，太阳应该画在哪里？

这幅画用程序组织了 15 层、1,542 笔，分别定义天空、黄铜、海面和近景如何响应光位。程序把 17 个光位写成可以逐笔检查的版本。选两个区域，分别设定最想增强的效果和不能超过的上限，工具逐版重放并比较。它能帮助区分反光没有产生可测增亮、反光被岩岸挡住和两处要求无法同时满足。

这套[可选的 Rust 与 WebGPU 工具](gpu/README.md)也能打开单份画稿。点选一处高光，可以找到改变中心颜色的笔，还能找到改变两侧明暗关系的笔。导出改笔计划后，继续用普通画稿流程复核。原有的画画、分析和导出命令无需安装 Rust。

## 用 SVG 改一组笔的走势

[《洄》](examples/guides/README.md) 把两条鱼各自的脊线画在 SVG 里。拖动丹鲤的一个控制柄，鳞纹沿弧长分布，胸鳍绕鳍根转动，银鲤和水月保持原来的笔画。画室能导出纯线稿、改笔计划和可逐笔重放的画稿。

![洄的 471 笔重放](examples/guides/koi.png)

[构建画笔适配器](#安装)后，运行 `python3 -m painted_skin curves examples/guides/koi.svg`。也可以给旧画稿绑定引导线。[发束拨开以后](examples/guides/README.md#发束拨开以后)用一幅 3,696 笔的画稿演示怎样只移动前景，让眼神光露出来，再合上眼睑。可逐笔检查修改范围。另见[金属环的前后关系和格式约定](examples/guides/README.md)。

## 让一笔跟着形体、光和时间变化

[守岸人转头对照](examples/turn/README.md)用同一套笔画向两侧各转 12°，比较二维引导线和局部白模。拨开眼前的发束可以检查被挡住的四笔反光。只留下起始稿和两张端点稿，也能用二维控制点复画中间角度。

### 示例作品《洄 · 月下双游》

![《洄 · 月下双游》第 0 帧](examples/pond/pond.png)

这幅 16 秒循环画给上面的 471 笔增加了 48 笔游痕，每帧从空白重放 519 笔。拖动丹鲤的头，尾鳍迟一点才转。改变光位，鳞片和投影也会重新落笔。

按下节安装后运行 `python3 -m examples.pond.studio`。选择「载入示例」，再试「试播 6 秒」或「导出本帧」。单帧使用原生 CPU 画笔，试播另需 FFmpeg。完整的 4K 渲染、局部实验、倒序重画与 CPU、GPU 对照见[动态画室说明](examples/pond/README.md)。

## 安装

从仓库根目录运行命令。历史版本保存过较大的实验文件，首次下载可以使用浅克隆。

```sh
git clone --depth 1 https://github.com/sanshanya/painted-skin.git
cd painted-skin
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

只做图片分析，到这里即可。重放画稿还需要 libmypaint 和 C 编译器。以下是 macOS 的构建方法。

```sh
brew install libmypaint
./scripts/build_adapter.sh
python3 -m unittest discover -s tests
```

已验证环境为 macOS arm64、Python 3.9.6、libmypaint 1.6.1。构建脚本也提供 Linux 的 pkg-config 分支，尚未在 Linux 验证。原生适配器依赖 libmypaint 1.6.1 的内部布局，切换版本后请重新构建并跑测试。更多说明见[安装和验证](docs/verification.md)。

## 本地绘画工作台

构建原生适配器后，在仓库根目录启动工作台。默认打开「归帆」示例，也可以把任意画稿目录作为参数传入。

```sh
python3 -m painted_skin studio
# 或者打开已有画稿
python3 -m painted_skin studio work/my-project --port 8766
```

默认地址为 [127.0.0.1:8765](http://127.0.0.1:8765/)，仅本机可访问。加 `--no-open` 可关闭自动打开浏览器。用 Ctrl+C 结束服务。

- **画布**　点左上角画稿名，新建透明画布或打开 ZIP。左侧选择七种工具，右侧选择颜色和图层。按 B 绘制、H 平移、I 从画稿吸色、0 适应视口、F 切换专注模式。拖动时显示简化轨迹，抬笔后由原生引擎重放，等待完成后再落下一笔。大画稿可能需要几十秒。
- **阶段和笔序**　时间轴的加号让下一笔进入新阶段。点阶段缩略图或搜索一笔，查看截至该事件的画面。在此处补笔会保留其后的事件并重放至末尾。也可修改旧笔的直径、颜色或强度，撤销或重做本次会话的编辑。
- **对照**　选择同尺寸、已对齐的参考图，拖动分界线。扫描明暗后，点击候选位置放大查看。透明处按白底计算误差。参考图只用于对照和分析。
- **保存**　编辑保存在浏览器当前页面内，关闭或刷新前请点「保存画稿」下载包含完整事件的 ZIP。解压后可供命令行继续处理。原目录不被覆盖。「导出 PNG」只导出当前笔序位置的画稿，不包含参考图、界面和误差标记。

界面设计参考 [Endfield UI Skill](https://github.com/hhikr/endfield-ui-skill) 的公开说明，运行时无需该 skill。随工作台加载的 [Saira 字体](https://github.com/google/fonts/tree/main/ofl/saira) 采用 [SIL OFL 1.1](painted_skin/ui/OFL.txt)。

## 导出绘画讲解视频

画皮把笔迹和画笔放在上方的 1920 × 1080 画面中，把画笔名称、色值、直径、不透明度、硬度、实时笔压和绘画理由放在下方的实色 HTML 底栏。直径按原画布像素计，笔压取自当前采样，提笔时归零。模糊和涂抹工具显示半径或拖动距离及强度。最后三秒停留在成画，底栏保留最后一笔的设置。

安装支持 libx264 的 FFmpeg，在仓库根目录运行下面的命令。单文件 HTML 内嵌视频、字体与同步数据，可离线播放、拖动、调速和全屏。

```sh
python3 -m painted_skin film examples/harbor work/film/painted-skin-fixed.html
```

要同时导出 MP4 和同名 HTML，把输出扩展名换成 `.mp4`。MP4 使用 Chrome 或 Chromium 绘制同一份底栏，高 152 像素，成片为 1920 × 1232、30 fps、无声。找不到浏览器时可用环境变量 `PAINTED_SKIN_CHROME` 指定可执行文件。

换画稿时，可用 `--script 路径` 指定讲解文件。默认读取画稿目录中的 [film.json](examples/harbor/film.json)。其中 `title` 为作品名，输出文件的标题为「画皮 · 作品名」，选填的 `revision` 指向讲解文件同目录下的修改计划。每条 `cues` 依次填写这组笔画的最后一笔 ID、播放秒数、脚本小标题和绘画理由。各组按笔序连续覆盖至最后一笔，给每笔至少留一帧。小标题供编辑脚本时查找。讲解由作者编写，可单独修改，不会作为绘画指令传给画笔。

### 竖幅全画与细节双视图

《守岸人》的[镜头与讲解脚本](examples/moon/film.json)按最新的 3,696 笔组织 53 段讲解，左侧显示全画，右侧使用同帧的局部放大。每个 `shots` 元组记录原画布的中心横坐标、纵坐标和取景宽度。`closing` 记录收尾镜头的中心、起止宽度和帧数。此示例使用普通无剪贴图层。首次使用请重新构建原生适配器。

```sh
./scripts/build_adapter.sh
python3 -m painted_skin film examples/moon work/guardian/painted-skin-keeper.mp4
```

HTML 播放器可从下方菜单跳转阶段。按左右方向键暂停并逐笔查看，按空格继续播放。

### 一次导出 4K 和 1080p

具有 `shots` 和 `closing` 的双视图脚本可用 `--uhd`。指定一个新目录，得到 `4K.mp4` 和 `1080p.mp4`。两个文件均为 16∶9、30 fps、H.264、BT.709。底栏包含在画幅中。1080p 从同一份高分辨率合成画面缩小，原画稿的笔触和坐标保持不变。

```sh
python3 -m painted_skin film examples/moon work/delivery --uhd
```

可追加 `--music "本地音乐文件路径"` 对整首音乐保调变速，或同时加上 `--tempo examples/moon/tempo.json` 指定时间映射。[配乐示例](examples/moon/tempo.json)对应 266.56 秒的《Elephant Island》，需自行提供音频。换曲时同步修改署名和时间点。每对数字分别为原曲秒数和视频秒数，从零开始，视频终点包含收尾镜头。每段至少 0.2 秒，速度范围 0.5 至 2 倍。相邻段交叉淡化 160 毫秒。未提供音乐时导出无声视频。

《守岸人》讲解共 234 秒，成画停留 6 秒。[八章投稿文本](examples/moon/chapters.txt)可以直接复制，编辑章节不需要重新渲染视频。

## 分析已有图片

把下面的路径换成你的参考图和画稿。两张图应有相同尺寸、裁切位置和朝向，透明图层需先在同一底色上合成。建议用 PNG 保存画稿。

```sh
python3 -m painted_skin analyze reference.jpg draft.png work/review --stage finish
```

打开 `work/review/index.html` 查看明暗候选和亮度剖面，打开 `work/review/full.html` 拖动分界线看全幅。两个页面均可离线使用，**内嵌了对照图片**，分享前请检查内容。

| 想查什么 | 参数 | 测量半径（像素） |
|---|---|---|
| 大形和转面 | `--stage form` | 12、20 |
| 光源、投影和反射 | `--stage light` | 7、12、20 |
| 边线与小褶皱 | `--stage refine` | 4、7、12、20 |
| 闪光、发丝和细小暗折 | `--stage finish` | 2、4、7、12、20 |

先查看 `batch.jsonl` 的分散候选，每批最多 36 处。画完后用**原来那批坐标**复测。全画重点检查可改用 `focus.jsonl`。

```sh
python3 -m painted_skin compare work/review/batch.jsonl reference.jpg draft.png revised.png work/scores.json
```

复测同时记录全图 RGB 误差、各处明暗反差和两档邻域色差。扫描页给出的是候选位置。材料反射、刻意留白、压缩纹理与偏位都可能造成相似读数。[如何解读结果和追查旧笔](docs/analysis.md)

如果检查点取自早期版本，想单独比较两份新稿，可用 `impact`。它会用相同位置、方向和尺度重测三张图，另行统计**发生变化的全部像素**中多少更接近参考、多少更远。省略 `--points` 可只测改动画到哪里。

```sh
python3 -m painted_skin impact reference.jpg draft.png revised.png work/impact.json --points work/review/batch.jsonl
```

## 创建自己的画稿

```sh
python3 -m painted_skin init work/first --size 640 400
```

也可把 `--size 640 400` 换成 `--reference your-image.png`，只取宽高。新建的 `events.jsonl` 已有一个名为 `paint` 的空图层。运行以下命令画出第一笔并重放。

```sh
cat >> work/first/events.jsonl <<'EOF'
{"op":"stroke","id":"arc","stage":"轮廓","layer":"paint","preset":"taper","color":"#355670","diameter_px":18,"control_points":[[60,270,0.1],[240,92,0.85],[410,128,0.72],[572,242,0.08]]}
EOF
python3 -m painted_skin render work/first work/first-render --stages
```

每个控制点依次描述横坐标、纵坐标、压力。打开 `work/first-render/final.png` 查看透明背景上的弧线。继续追加事件就能铺色、叠光、擦除或柔化本层颜料。

### 检查局部退步

将同尺寸、对齐的参考图和两次重放结果交给 `regions`。区域文件沿用扫描器的 JSON 格式，例如 `{"船帆":[100,40,280,200]}`，坐标按左、上、右、下排列，右下边界不含在选区内。

```bash
python3 -m painted_skin regions reference.png before.png after.png areas.json changes.json --window 16
```

每个区域同时报告 RGB 通道平均绝对误差和亮度梯度误差（水平与垂直 Sobel 差值的绝对值均值）。程序逐像素移动窗口，分别标出这两项误差增加最多的位置和增加量。没有退步时 `worst` 为空。窗口大于选区时按选区裁小。整区变好时也值得检查这里的细线、反光和投影。

### 检查笔触和顺序

运行 `python3 -m painted_skin strokes examples/harbor work/strokes`，可将示例路径换成任意画稿目录。无需参考图。输出到新目录，原稿保持不变。

- `strokes.csv` 按落笔顺序列出意图、笔刷、压感范围、控制点折线长度和最大转角。根据 `previous` 和 `lift` 可追查同一阶段、同一图层内前一笔终点到当前起点的直线距离。跨层切换不计入距离。
- `strokes.json` 给出各阶段摘要、最长的 30 次提笔和压感笔接续候选。长度和距离均以画布像素计，跨分辨率比较时需换算。候选按端点距离、颜色、笔宽、不透明度和控制点预算筛选，附带转角和接缝压力差。试合笔前先确认两笔属于同一轮廓，再重放检查接缝、遮挡和局部明暗。

## 回到某一笔

下面是可以直接跑通的完整示例。以仓库内的帆船成稿作为已知目标，先重放 42 笔初稿，再用一份[可读的改笔计划](examples/harbor/finish.json)调整船身并插入四笔。

```sh
python3 -m painted_skin render examples/harbor work/draft --stages
python3 -m painted_skin analyze examples/harbor/finished.png work/draft/final.png work/check
python3 -m painted_skin revise examples/harbor examples/harbor/finish.json work/v2
python3 -m painted_skin render work/v2 work/done --stages
python3 -m painted_skin compare work/check/batch.jsonl examples/harbor/finished.png work/draft/final.png work/done/final.png work/changes.json
```

这份计划由画师预先写好，用于测试重放与测量。你可以单独改动其中一条，再输出到另一个新目录。

| 想做的事 | 命令 |
|---|---|
| 看画到船桅时的状态 | `python3 -m painted_skin render examples/harbor work/mast --until mast` |
| 试着略过船身 | `python3 -m painted_skin render examples/harbor work/no-hull --omit hull` |
| 量化船身对候选点的影响 | `python3 -m painted_skin analyze examples/harbor/finished.png work/draft/final.png work/probe --project examples/harbor --probe hull` |
| 查看所有参数 | `python3 -m painted_skin --help` |

每次运行请选新输出路径，避免覆盖原稿。重放目录包含最终图、逐笔顺序表 `order.csv` 和审计记录 `audit.json`。加上 `--stages` 可输出每段连续阶段的真实快照。

## 仓库导航

| 目录 | 内容 |
|---|---|
| [painted_skin/](painted_skin) | 命令行、项目读写、改笔计划、节奏与逐笔记录 |
| [painted_skin/analysis/](painted_skin/analysis) | 多尺度扫描、位置匹配、压缩敏感度、复测和离线页面 |
| [src/](src) · [presets/](presets) | 画布、真实画笔、原生适配器、控制点采样和笔刷约束 |
| [gpu/](gpu) | Rust / WebGPU 局部重绘、成画溯源、按位置比较版本与原生复核 |
| [examples/](examples) | 小型画稿、多层案例和几何光影实验，附各自的运行说明 |
| [tests/](tests) | 引擎、绘画约束、改笔、跨进程重放和合成图像测试 |

旧工具、实验报告和历史素材保存在 [v0.70 快照](https://github.com/sanshanya/painted-skin/tree/v0.70)。旧命令与新版画稿的区别见[迁移说明](docs/verification.md#旧版本)。上游预设资料与许可证见 [presets](presets/README.md)。
