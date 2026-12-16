# replay/ · 冷重放入口

> 顶层入口：[README.md](../README.md) · 代码地图：[docs/CODE_MAP.md](../docs/CODE_MAP.md)

| 文件 | 用途 |
|---|---|
| `replay.py` | 事件日志冷重放 CLI：`--events <jsonl> --out <png> [--width --height --origin --background --report]`。默认 647×1410 是早期 M1.2 局部视口。 |
| `brush_only.py` | 受限控件冷重放：只吃 `controls.jsonl`（不含参考像素），从空白画布重放；固定 1727×2428。 |
| `B0_seed0.png` / `B0_seed1.png` | 早期 M1.2 两次冷重放种子结果与报告；历史。 |
| `report.json` | 早期 M1.2 冷重放报告。 |

## R68 冷重放（当前验收）

```bash
cd /path/to/painted-skin

# 受限控件（推荐）：只读 controls → 空白画布 → 与 final.png 逐字节比对
python3 -B replay/brush_only.py reports/moon_brush/R68/controls.jsonl /tmp/R68.png
cmp /tmp/R68.png runs/Moon_R68/final.png          # 期望无输出（完全一致）

# 事件日志：显式全幅尺寸与 origin
python3 -B replay/replay.py --events runs/Moon_R68/events.jsonl --width 1727 --height 2428 \
  --origin 0 0 --out /tmp/R68-events.png --report /tmp/R68-replay.json
cmp /tmp/R68-events.png runs/Moon_R68/final.png
```

- 两种重放均与归档 `final.png` 一致；`png_sha256` 前 16 位 `9d25d55b6b972ea5`。
- 重放记录：`runs/Moon_R68/final.replay.json`；受限动作核验：`reports/moon_brush/R68/audit.json`。
- `brush_only.py` 不接受参考图路径，也不接受图像/蒙版；若改 `src/` 或原生库，请重新构建并重跑测试。
