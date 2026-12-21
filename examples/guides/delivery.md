# 画皮 · SVG 曲线实验

直接用浏览器打开同目录的 [index.html](index.html)。页面不联网，所需文件位于相邻的 `koi`、`eyes` 和 `orbit` 目录，移动时请一并保留。普通拖条展示已重放的各个版本。打开「逐笔检查」需要支持 WebGPU 的浏览器。

## 推荐观察顺序

1. **洄**　把横坐标调到 360，点「鳍根」，再开「引导线」和「滑动对照」。下载「纯线稿」可以直接看到控制柄的数值。普通 SVG 查看器只显示引导线。
2. **潮汐仪**　比较「穿月」与「翻面」。两份线稿相同。再选「锁色」，观察环的亮边。前后关系和光照假设由画师设定。
3. **守岸人**　先看「修正遮挡」，再打开引导线。红圈标记修正前超限最强的点。接着切到合并版本，点全图查看其他区域。可下载 [完整成画](eyes/check-finished/full.png) 和 [相对于最初画稿的修改计划](eyes/combined.json)。

## 自己改

研究包里包含项目源码。按[安装说明](../../README.md#安装)准备本机画笔库和适配器，在项目根目录执行以下命令。macOS 版研究包另附两个同名用途的 `.command` 快捷启动文件。在当前机器上可直接双击。关闭终端前先在网页内保存。

```sh
python3 -m painted_skin curves examples/guides/koi.svg --port 0
python3 -m painted_skin curves examples/guides/eyes.svg --port 0 \
  --base work/brush-svg/eyes/depth --links examples/guides/eyes.json
```

两条命令可以选一条启动。第一次打开眼部画稿要画完 3,696 笔，稍等片刻。服务器只监听本机地址，按 Ctrl+C 结束。正式成画可以从普通画稿目录独立重放。

- **洄**　[完整源稿](koi/guides/00.svg) 与 [纯几何](koi/lines/00.svg)。[修改后的五条线](koi/lines/08.svg) 可以直接在曲线画室中读入。改笔计划以 `koi/editions/base` 为起点。[复验记录](koi/proof.json) 含分开改色和改线的合并实验。
- **潮汐仪**　改笔计划以 `orbit/editions/base` 为起点。[复验记录](orbit/proof.json) 含同一投影下的前后遮挡与重新受光对照。
- **守岸人**　合并版的起点是 `examples/moon`。单独调整表情或头发的起点是 `eyes/depth`。修正遮挡的起点是 `eyes/xy-only`，终点是 `eyes/finished`。[复验记录](eyes/proof.json) 列出撤笔前后的数据。

在项目根目录执行以下命令可以从源稿重画《洄》，并给《守岸人》应用完整修改计划。使用新目录以保留旧版。

```sh
python3 -m painted_skin sketch examples/guides/koi.svg work/my-koi --guides work/brush-svg/koi/lines/08.svg
python3 -m painted_skin render work/my-koi work/my-koi-render
python3 -m painted_skin revise examples/moon work/brush-svg/eyes/combined.json work/my-eyes
python3 -m painted_skin render work/my-eyes work/my-eyes-render
```

[格式和全部复现步骤](../../examples/guides/README.md) · [可编辑的最小例子](../../examples/guides/nib.svg)
