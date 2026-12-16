# src/ · Moon 核心引擎

> 顶层入口：[README.md](../README.md) · 代码地图：[docs/CODE_MAP.md](../docs/CODE_MAP.md)

| 文件 | 作用 |
|---|---|
| `engine.py` | 确定性分层画布；libmypaint 预乘 RGBA16 表面；float32 sRGB 合成；`read_events_jsonl` / `replay_events`。不读取参考图。 |
| `adapter.py` | 编译后的 `native/build/libpaint_adapter.dylib` 的 ctypes 绑定；只暴露表面/预设/采样/混色接口，不接受文件路径。 |
| `native/paint_adapter.c` | 原生适配器：libmypaint 调用 + 混色/柔化笔尖（blur/smudge）。改后运行 `bash scripts/build_adapter.sh`。 |
| `presets.py` | 预设加载、确定性 MyPaint brush JSON 构造。 |
| `sampling.py` | 控制点插值与执行采样冻结（`[x,y,pressure,t_ms]`）。 |
| `brush_limits.py` | Moon 画笔契约：校验作者笔触、派生稠密输入、`audit` / `rebuild`；边界是 1727×2428 的工程选择。 |
| `mixing.py` | 无色、图层本地的 blur / smudge 混色；只读当前图层已画出的预乘 RGBA。 |
| `paintlib.py` | 早期 M1.2 手绘辅助（把多边形填充展开成 flat 笔触）；历史，Moon 主线不用。 |
| `__init__.py` | 空包标记。 |

**构建/测试**

```bash
bash scripts/build_adapter.sh
python3 -B -m unittest discover -s tests
```

**约束**：引擎/原生层不接受参考像素、不接受任意蒙版、不接受逐点颜色；绘画输入只有注册预设 + 笔触事件。混色笔依赖先前笔触，修改前序颜料后须重放受影响图层；正式验收用完整冷重放。
