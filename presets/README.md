# presets/ · 冻结的 libmypaint 预设

> 顶层入口：[README.md](../README.md) · 代码地图：[docs/CODE_MAP.md](../docs/CODE_MAP.md)

| 文件 | 说明 |
|---|---|
| `airbrush.json` | 喷笔（柔边、低流量） |
| `eraser.json` | 橡皮（在画布上擦除） |
| `flat.json` | 平头笔（硬边铺色/多边形展开用） |
| `pencil.json` | 铅笔（细线/草稿） |
| `taper.json` | 收锋笔（压感细线/勾边；R63–R68 大量使用） |
| `index.json` | 预设索引（名称 → 文件/哈希） |
| `_upstream_brushsettings.json` | 上游 MyPaint 笔刷设置（许可与对照） |
| `_upstream_modelling.myb` | 上游建模笔刷文件（对照） |
| `_UPSTREAM_LICENSE.txt` | 上游许可 |

- 预设是**冻结**的；`scripts/make_presets.py` 可从上游设置重建。不要为了让某一轮好看而改预设；改的是笔触事件。
- 每笔事件记录 `preset` 名称；重放只认这些注册预设。
- 混色/柔化（`blur`、`smudge`）是 `src/mixing.py` + `src/native/paint_adapter.c` 的笔尖能力，不是本目录的预设文件；参数见 `docs/moon_skin_tools.md`。
