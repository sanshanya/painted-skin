# scripts/ · 194 个 Python 脚本 + 构建/检查脚本

> 顶层入口：[README.md](../README.md) · 完整分类清单：[docs/CODE_MAP.md](../docs/CODE_MAP.md) · 机器可读：[docs/code_inventory.json](../docs/code_inventory.json)

**先别逐个翻。** 按你的目的走：

| 目的 | 从哪里进 |
|---|---|
| 继续改画 / 看当前轮 | R70 精细化线稿与交叠顺序见 [阶段说明](../docs/moon_ink.md)，运行 `moon_ink_review.py` 可从归档重建报告 |
| 交界与发影 | R69：`moon_junction_paint.py`、`moon_junction_scan.py`、`moon_junctions.py`、`moon_junction_review.py` → `runs/Moon_R69/`、`reports/moon_junctions/`；R68：`moon_lustre*.py` → `reports/moon_lustre/` |
| 看上一轮 | R67：`moon_skin_*.py`；R65/R66：`moon_optics*.py`；R64：`moon_glaze*.py`；R63：`moon_water*.py` |
| 独立复核 / 找退步 | `moon_audit.py`（只读；`audit.json` + 对照板）；R69 交界诊断：`moon_junctions.py`、`moon_junction_scan.py` |
| 局部放大 / 单笔归因 | `moon_loupe.py`、`moon_patch_review.py`、`moon_rollback.py` |
| 测量 / 剖面 / 脊谷 | `moon_analysis.py`、`moon_analyzer.py`、`moon_profiles.py`、`moon_sections.py`、`moon_relief.py` |
| 透明叠色 / 底色 / 有效不透明度 | `moon_glaze.py` |
| 冷重放 / 动作核验 | `../replay/brush_only.py`、`../replay/replay.py`、`audit_moon_brush.py`、`inspect_moon_brush.py` |
| 教学视频 | `render_moon_strokes.py`、`validate_moon_lesson.py`、`write_moon_manifest.py`、`make_moon_contact_sheets.py` |
| 重建代码清单 | `catalog_project.py` → `docs/code_inventory.*` |
| 构建原生适配器 | `build_adapter.sh` |
| 已停用 | `lead_ai_*.py`（21 个，MLP 排序；**不要训练/不要推进**）；`lead_*.py` 历史 Lead 分支 |
| 早期 M1.2 | `paint_*.py`、`evaluate_*.py`、`verify_m1_*.py`、`make_manifest*.py`、`render_teaching_*.py` 等；见 `docs/M1_2_README.md` |

**命名约定**：`moon_<round>.py` 改笔/试验入口；`*_report.py` / `*_review.py` 只读报告；`*_probe.py` / `*_section.py` 只读探测；`*_finish.py` 归档选中试验；`audit_*` / `verify_*` / `check_*` 验收；`lead_*` 历史/弃用；`paint_*` / `make_*` / `render_*` 早期教学或资产生产。

**共享工作区注意**：`scripts/moon_lustre*`、`render_moon_strokes.py`、`reports/moon_lesson/` 可能正被其他 AI 写入；改前先看 mtime/进程。不要移动/重命名旧脚本（很多历史报告和命令按原路径引用）；用 `docs/code_inventory.json` 查用途即可。`catalog_project.py` 可重新生成清单。
