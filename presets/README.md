# 画笔预设

`index.json` 记录当前画笔配置的 SHA-256。重放前校验索引与五种笔刷，保证同一套控制点可以复验。颜色、透明度、硬度和压力由事件提供。

| 名称 | 用途 |
|---|---|
| pencil | 起稿与细线 |
| taper | 压感曲线和收锋 |
| flat | 大色面和明确的硬边 |
| airbrush | 环境光、软投影、透明罩色 |
| eraser | 擦掉当前层已有颜料 |

`blur` 和 `smudge` 是[本层混色工具](../src/mixing.py)，只移动或融合已有颜料。[格式说明](../docs/format.md)列出参数。

保留的上游文件包括 [brushsettings](./_upstream_brushsettings.json)、[modelling.myb](./_upstream_modelling.myb) 与 [libmypaint 许可](./_UPSTREAM_LICENSE.txt)。
