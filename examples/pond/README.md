# 洄 · 月下双游

[画皮](../../README.md) · [原始画笔线稿](../guides/koi.svg) · [场景](scene.json) · [一次转向](direction.json) · [通用曲线与水面计算](../../painted_skin/motion.py)

![第 0 帧，原生画笔重放](pond.png)

在画稿里留住一条鱼的脊线、鳍根、鳞片和受光关系，后来只改一次游动方向，哪些笔应该跟着变？这个 16 秒的无声循环把问题拆成可独立复查的画稿。每帧由画笔从空白画布重画，视频、白模和上帧像素都不进入落笔流程。

## 先试一次

在仓库根目录完成[主项目安装](../../README.md#安装)，运行下面的命令。macOS 也可以双击本目录的「打开动态画室.command」。启动器会在找不到原生适配器时尝试本地构建，不安装依赖。

```sh
python3 -m examples.pond.studio
```

1. 第 260 帧拖动丹鲤头上的圆点，或点「载入示例」。示例把丹鲤向左拉 32、向下拉 20 个画稿像素，前后各用 1.5 秒过渡。帧号从 0 开始。
2. 点击「看原稿」对照同一帧。按左右键逐帧走，按住 Shift 每次走十帧。转向点可叠加、删除、撤销和保存。单帧由 CPU 原生笔刷重画。
3. 点「空间预演」转动白模，检查尾鳍转折、构图和光位。点击下方的数字会跳到该处。把主光方向带回画稿可以看见鳞片、眼神光和投影重新落笔。相机仅用于检查形体，成画的构图保持俯视。
4. 有 FFmpeg 和 ffprobe 时可点「试播 6 秒」。程序按当前改动重画前 1.5 秒到后 4.5 秒的画面。区间跨过片尾时自动绕回。可下载 MP4，也可暂停后回到对应的原画稿帧。预览为 720p，有已构建的 GPU 工具时使用 20 fps，否则使用 CPU 的 10 fps。加 `--cpu-preview` 可指定 CPU。画面上的极值只统计这次抽取的帧。
5. 点「导出本帧」得到可以独立复查的 ZIP。根目录的 `canvas.json`、`events.jsonl` 是改后画稿，`still.png` 是重放结果。`base/` 是同一帧的原稿。本帧有变化时，`plan.json` 可以用 `revise` 重建这一帧。如果 `pose.json` 中的 `changed` 为 0，包里会省略 `plan.json`。两种情况都保留整段指令 `changes.json`，可交给动态画室或整段渲染器。

画室只监听本机回环地址。关闭网页前请保存指令，终端按 Ctrl+C 退出。已有的成片和复查网页不随编辑自动改写。

### 不用浏览器也能复查

指定新的输出目录。第一条命令仅需要 CPU。最后两条假定已把含有 `plan.json` 的画室导出包解压到 `work/pose-export`。如果本帧无变化，直接对 `work/pose-export` 运行 `render` 即可。

```sh
python3 -m examples.pond.render work/pose-0260 --pose 260 --changes examples/pond/direction.json
python3 -m painted_skin revise work/pose-export/base work/pose-export/plan.json work/rebuilt
python3 -m painted_skin render work/rebuilt work/rebuilt-check
```

看 `work/rebuilt-check/final.png` 和导出包里的 `still.png` 是否逐像素相同。命令行也可用 `--pose 350` 或 `--pose 595` 查看后续的变化。

## 画面里有什么关系

[场景配置](scene.json)的 `owners` 登记部位，`anchors` 按 ID 指定有特殊用途的笔。丹鲤左眼的 `gold_022` 定位瞳孔，`gold_023` 随光位移动。添加普通反光只需登记部位。去掉随光反光时一起移除 `glint`，可保留瞳孔。白模和预览共用六根指定鳍条，`probe` 决定放大哪一笔尾鳍。笔序仍决定颜料覆盖。旧版原片的配置缺少 `anchors` 时沿用初始绑定。

- **造型**　[SVG 线稿](../guides/README.md)中的 471 笔保留稳定 ID。[场景配置](scene.json)把每层的笔画分配到体色、鳞片、眼、鳍、投影、月轮等部位。增加一层 48 笔游痕，每帧重放 8 层、519 笔、2,526 个控制点。被覆盖、极淡的笔也计入重放数。
- **运动**　[游动程序](swim.py)用 400 段等长线段构成每条脊线。转向改变朝向并沿身体延迟传递，鳍根有自己的支点，尾鳍内侧随转弯收拢。波动向后传播、后段摆幅增大的处理参考 [Di Santo 等对多种鱼游动的研究](https://pmc.ncbi.nlm.nih.gov/articles/PMC8670443/)。这幅画的频率、弯曲上限和延迟由作者设定，未做锦鲤实测标定。
- **光和水**　每笔按截面法向、主光和月光调整颜色与覆盖率。[水面](water.py)取鱼吻和尾部过去 0.06 到 1.08 秒的位置，叠加风浪和 12 个衰减波包。由水面坡度、水深和折射率估计控制点的表观位置，再提交画笔。两条鱼共用水面，脊线独立。这里只近似了水波和折射，没有求解流体或多次光线反弹。
- **空间**　[白模](volume.py)从相同的脊线和鳍条生成截面与网格，供 WebGL 2 旋转、侧视和调光。白模的腹部经过补形。二维笔画与白模共用部分几何和光位，两种表现的轮廓、明暗无需逐像素一致。
- **输出**　笔画先通过 `project.compile_score`，再由 libmypaint 采样。单帧和局部对照用 CPU。整片由 [Rust 与 wgpu](../../gpu/README.md#连续重画) 重放。4K 输出在栅格化前把笔尖位置和半径放大三倍，保持原画稿的采样密度。1080p 来自同一批 4K 帧。无位图底稿、贴图或生成模型输入。

## 实验一　把折痕追到早期

第 290 帧的银鲤尾端有一处回钩。先找同一笔内连续三个控制点的方向变化，排除抬笔跨越的空隙。定位到 `pearl_veil_014` 后调整尾段弯曲与内侧收拢，发现鱼尾又更靠近画边。于是把环游路线、摆幅和尾鳍展开程度一起复查。

| 折射前的控制点 | 最大转折 | 离画边最近 | 离月心最近 | 尾鳍同笔相邻点最小间距 |
|---|---:|---:|---:|---:|
| 初稿 | 77.23° | 40.56 px | 22.62 px | 9.37 px |
| 调整尾段 | 55.47° | 26.24 px | 22.70 px | 12.70 px |
| 调整路线与摆幅后 | 54.51° | 43.51 px | 49.62 px | 13.38 px |

[搜索程序](study.py)分批抽查 315 组设置，对两个基准和入选的十组逐帧复查。评分包含这一镜的留白和动作偏好。距离按 1280 × 720 画稿计，离月心的读数不代表月轮外缘净空。

选定方案在投影前的最大转折发生在第 281 帧。折射后为第 285 帧的 55.00°。再检查真实笔尖的保守包围盒，连投影、被遮挡笔尖和抗锯齿余量都算上，双鱼距画边至少 31.34 px，两组鱼身笔尖间至少 21.03 px。后两项仅针对默认成片，用户改动后需要重测。

## 实验二　只动一次鱼头

[对照程序](compare.py)重画原版和转向版的第 150 至 599 帧。每对画面写在同一帧视频中，拖动分界线时不会有两个播放器错开的情况。表格统计压缩前的画稿，像素变化的门槛是 RGB 中任一通道绝对差超过 8 级。

| 帧 | 观察对象 | 变化笔数 | 超过门槛的像素 |
|---:|---|---:|---:|
| 260 | 鱼头抵达指定偏移 | 256 | 92,904 |
| 350 | 鱼头已回原路，尾鳍控制点仍偏移最多 17.51 px | 242 | 56,380 |
| 470 | 尾鳍已归位，水波仍影响折射和游痕 | 87 | 1,542 |
| 595 | 同帧两份画稿与压缩前画面再次一致 | 0 | 0 |

对照区间里银鲤的脊线始终不动。水纹使银鲤的折射后控制点最多改变约 0.254 px。若用「任何变化都是串扰」的规则，反而会错过两者共用水面的事实。

## 从头生成成片和检查页

安装 FFmpeg、ffprobe、Rust 和可用的 GPU 驱动。命令从仓库根目录执行。建议内存紧张时使用 `--workers 1` 或 `--workers 2`。已有影片无需重画即可打开离线网页。请为新一轮的完整实验选择空的输出路径。

```sh
bash gpu/build.sh --release
python3 -m examples.pond.study work/pond-routes.json --workers 3
python3 -m examples.pond.render work/pond-run --workers 3
python3 -m examples.pond.compare work/pond-run --workers 3
python3 -m examples.pond.verify work/pond-run --workers 2
python3 -m examples.pond.parity work/pond-run --workers 3
python3 -m examples.pond.review work/pond-run
python3 -m examples.pond.volume work/pond-run/volume.html
```

- `study` 只写报告。默认的 `scene.json` 已采用选定方案。
- `render` 导出 4K 和 1080p、原生 CPU 校样、逐帧摘要和结构记录。只看草片可另用 `--draft`。指定 `--changes work/pose-export/changes.json` 可以渲染自己的整段，随后给 `verify` 同一份指令。
- `compare`、`parity` 和 `review` 面向默认的完整样片。离线 `index.html` 需要主片和 `compare` 结果。有 `reverse.json` 和 `parity.json` 时它也会带上验证读数。独立 `volume.html` 可单独生成。
- `verify` 检查视频时间戳并在新进程倒序重画。M3 Pro 上的默认成片中，960 帧逐帧匹配笔画、笔尖和编码前的 4K RGBA 摘要。960 帧图像互不重复。
- `parity` 比较同一台机器在画稿尺寸下的原生 CPU 和 Metal 输出。3,538,944,000 个通道值中 10,099 个相差 1 级，其他相同。4K、视频编码后的像素与其他设备不在这项测试的范围内。

### 如何复查第 544 帧的时间警告

在本机用 `python3 -m examples.pond.render work/time-check --pose 544` 重画，libmypaint 1.6.1 可能在丹鲤尾鳍 `gold_veil_011` 打印 `Time is running backwards!`。这次输入由第 1046 毫秒增加到第 1049 毫秒。库在[分配笔尖步长](https://github.com/mypaint/libmypaint/blob/v1.6.1/mypaint-brush.c#L1419-L1493)时从双精度余量中减掉单精度步长。临时诊断构建在该处读到约 −2.61 × 10⁻¹¹ 秒的舍入余差。[内部检查](https://github.com/mypaint/libmypaint/blob/v1.6.1/mypaint-brush.c#L614-L622)会把负值和零都按 0.001 秒处理。

只在临时对照构建中将这个微小负余量归零，警告消失。原版、诊断版和对照版的整帧笔尖摘要和 CPU 像素摘要分别相同。系统库和交付成片保留原版。该帧 CPU 与 GPU 仅 9 个通道相差 1 级，两个成片的显示时间戳均等间隔。

### 浏览器复测

有 Node、Playwright 和支持 H.264 的 Chromium 时，`node examples/pond/check.cjs work/pond-run` 可验证离线页、独立白模、转向对照和手机布局。在目录参数后加上画室终端打印的本地地址，可以继续验证拖动、导出、调光和撤销。再加 `--clip` 会实际重画一次六秒试播，检查能否跳回原画稿的正确帧。

## 换到另一幅画

[三笔例子](ribbon.py)读取另一份 SVG 的开放引导线。它演示分布在曲线上的笔与固定部位的笔如何一起弯曲，保留原有压感、时间与 ID。可以换用符合[画笔线稿约定](../guides/README.md)的 SVG，指定 `--guide` 和 `--angle`。复杂的分件、遮挡和材质需要另行设计。

```sh
python3 -m examples.pond.ribbon work/ribbon.webp --svg examples/guides/nib.svg --guide spine
python3 -m unittest discover -s tests
python3 -m unittest gpu.test_preview gpu.test_studio gpu.test_frames
cargo test --locked --release --manifest-path gpu/Cargo.toml
```

可复用的部分在 [motion.py](../../painted_skin/motion.py) 与 [sketch.structure](../../painted_skin/sketch.py)。选择引导线、组织笔画、设定响应关系之后才进入求解。这套工具没有学习模型，也不会从任意一张扁平图片自动推断完整的三维结构。
