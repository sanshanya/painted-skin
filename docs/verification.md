# 环境、验证和版本迁移

## 安装与构建

先按[首页](../README.md#安装)安装 Python 依赖。单独的 analyze 与 compare 只读图片和测量记录。启用画笔重放和逐笔撤除需要编译原生适配器。构建产物保存在 `src/native/build/`，无需上传到 Git。

- macOS 已验证 Python 3.9.6、arm64、libmypaint 1.6.1、系统 clang。脚本会询问 Homebrew 的 libmypaint 路径。自定义安装可设置 `LIBMYPAINT_PREFIX`，使该目录包含 `include/libmypaint` 和 `lib`。
- Linux 分支使用 pkg-config 和系统 C 编译器构建 .so，需安装 libmypaint 开发头文件。尚未在 Linux 实测。报告缩略图的中文标签需要系统中文字体，默认查找 Noto Sans CJK 或 macOS 中文字体。
- 原生桥接访问 MyPaintFixedTiledSurface 的内部布局。构建通过不能保证其他库版本兼容。更新库后重新编译并运行测试，尽量保持相同平台和依赖版本。

### 从旧工作区升级

更新源码后重新执行 `./scripts/build_adapter.sh`。沿笔虚实需要原生适配器提供 `adapter_brush_edge`。旧画稿不需要添加任何字段。若要运行 GPU 笔触捕获测试，先按 [GPU 模块说明](../gpu/README.md)构建可选的捕获库。缺少该库时相应测试会跳过。

## 复验

```sh
./scripts/build_adapter.sh
python3 -m unittest discover -s tests
python3 -m painted_skin render examples/moon work/portrait --expect ae74e2414c22848a3c230b0527ffe4c61d00fe3923e5f9bc0d8c91720e61d06e
```

测试覆盖跨进程重放、真实曲线与压力、笔刷约束、混色、同一位置的亮暗变化、JPEG 干扰、计划修改、阶段快照和指定笔画的撤除。最后一条是独立的复杂画稿回归检查，读取其画布和稀疏控制点，不读取预览或原画。PNG 摘要比较整个文件，换平台或编码器可能有差异。请同时核对像素和依赖。

[归帆](../examples/harbor) 的 `finished.png` 由随附计划重放得到。将它作为已知答案，可以在未提供任何外部素材的情况下验证工具链。该测试只说明已知笔画可复现，不能用来论证模型有多强的临摹能力。

## 旧版本

[v0.70](https://github.com/sanshanya/painted-skin/tree/v0.70) 指向重构前的完整提交。旧的逐轮脚本、参考图、各版大文件和一次性验证报告由该快照保存。当前仓库将通用工具、画笔预设和[可重放示例](../examples/README.md)分开维护。旧提交与标签未重写，因此完整克隆仍包含历史对象。

| 过去的工作 | 当前入口 |
|---|---|
| 运行某幅画专用脚本 | `init` 和项目自己的两个文件 |
| 固定分辨率重放 | `render` 从 `canvas.json` 读取宽高 |
| 依赖旧版历史树改笔 | `revise` 保留独立版本和父输入摘要 |
| 手写裁切区域 | `analyze` 先全画检查，按需加区域名 |
| 导出每轮所有中间图 | 指定 `--stages`、`--until`，输出到独立工作目录 |

旧的密集事件流含执行样本和绝对时间，不能直接当作新版输入。迁移时提取原画布尺寸、图层事件、真实控制点、相对时间和画笔字段，保留稳定 ID、阶段与意图。去掉 `samples` 和 `t0_ms`，先处理旧版依赖或视口偏移，最后对照原成画验证。当前不提供无损迁移任意旧工程的承诺。
