# tests/ · 单元测试

> 顶层入口：[README.md](../README.md) · 代码地图：[docs/CODE_MAP.md](../docs/CODE_MAP.md)

```bash
cd /path/to/painted-skin
python3 -B -m unittest discover -s tests
# 最近一次：Ran 62 tests in 6.816s — OK（reports/moon_lustre/tests.log）
```

| 文件 | 覆盖 |
|---|---|
| `test_m0.py` | M0 引擎/预设/采样/图层/擦除/裁剪基础 |
| `test_airbrush_spacing.py` | 喷笔点间距 |
| `test_brush_limits.py` | Moon 受限画笔契约、审计、重建 |
| `test_mixing.py` | blur / smudge 混色与图层本地语义 |
| `test_moon_analysis.py` | 阶段感知测量 |
| `test_moon_glaze.py` | 透明叠色/底色求解 |
| `test_moon_history.py` | 追加式历史 |
| `test_moon_junctions.py` | 轮廓/接缝交界诊断（R69） |
| `test_moon_loupe.py` | 多尺度放大镜采样 |
| `test_moon_patch_review.py` | 局部计划复核 |
| `test_moon_profiles.py` | 法线剖面 |
| `test_moon_regions.py` | 固定区域指标 |
| `test_moon_relief.py` | 明暗脊/谷检查 |

> 早期 M1.2 的 14 项测试已并入本目录；当前 62 项包含 Moon 工具与引擎测试。测试不读取参考图进行绘画，只做只读比较/校验。若新增测试，请保持 `-B`（不写 `.pyc`）与可重复性。
