# 画皮 · Painted Skin

**用画笔事件画画，用可复现的实验改画。** 画皮是一套给人和多模态大模型使用的绘画工具。你可以从空白画布起稿，也可以带着任意一组已对齐的参考图和画稿，寻找漏掉的高光、投影和边缘。

| 起稿与天光 | 远岸与水面 | 加入帆船与飞鸟 |
|:---:|:---:|:---:|
| ![天光](examples/harbor/sky.png) | ![水面](examples/harbor/water.png) | ![归帆](examples/harbor/finished.png) |

上图是同一份 [归帆示例](examples/harbor) 在三个阶段的真实重放。换一张画，只需要换画布与笔画文件。图层名、阶段名、物体和画布比例都由画师决定。

[分析已有图片](#分析已有图片) · [创建自己的画稿](#创建自己的画稿) · [回到某一笔](#回到某一笔) · [画稿格式](docs/format.md) · [大模型协作指南](PROMPT_GUIDE.md)

## 工作方式

1. **画师决定画什么。** 人或大模型判断物体、遮挡、材质与光源，给出画笔、颜色、压感路径和绘画顺序。无需训练模型、API 密钥或联网推理服务。
2. **程序执行并测量。** libmypaint 从透明画布执行笔画。分析器可以读取参考图，重放器只接收图层和受限画笔事件。原画像素不会充当底图、笔刷纹理或补丁。
3. **用实验决定怎么改。** 固定一批误差位置，试改旧笔、调整顺序或撤掉某一笔，再检查中心反差和周围颜色。所有版本各自保留，能回到任意事件查看画面。

程序可以辅助计算颜色、轮廓、压力和笔距。拿到参考图以后，仍需要画师设计笔触，工具不会自动生成整幅画稿。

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
| [examples/](examples) | 横幅小画和复杂多层画稿，均可独立重放 |
| [tests/](tests) | 引擎、绘画约束、改笔、跨进程重放和合成图像测试 |

旧工具、实验报告和历史素材保存在 [v0.70 快照](https://github.com/sanshanya/painted-skin/tree/v0.70)。旧命令与新版画稿的区别见[迁移说明](docs/verification.md#旧版本)。上游预设资料与许可证见 [presets](presets/README.md)。
