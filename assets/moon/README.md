# assets/moon/ · R69 精选素材入口（软链接）

> 快照：`Moon_R69`（2026-12-16 20:53 落盘）· 整理 21:12 HKT
> 这里的文件都是**相对软链接**，指向仓库内的权威归档；不复制、不替代。若拷贝后失效，请直接打开右侧目标路径。

## 先打开

| 文件 | 指向 | 内容 |
|---|---|---|
| `R69_viewer.html` | `reports/moon_junctions/index.html` | **R69 交互审查页**（轮廓与交界：10 区 + 11 路径 + 原画/成画） |
| `R69_full.html` | `reports/moon_junctions/full.html` | R69 全幅原尺寸 |
| `R69_final.png` | `runs/Moon_R69/final.png` | R69 成图（sha256 `b54938d6aa7c1b51…`） |
| `R69_hair.png` / `R69_ribbon.png` | `reports/moon_junctions/…` | 发束 / 颈带接缝对照板 |
| `R69_events.jsonl` | `runs/Moon_R69/events.jsonl` | 4044 笔事件流 |
| `R69_plan.json` | `runs/Moon_R69/plan.json` | 70 个操作（67 insert + 2 create_layer + 1 delete） |
| `R69_run.json` | `runs/Moon_R69/run.json` | 版本元数据（parent `Moon_R68`） |
| `R69_controls.jsonl` | `reports/moon_brush/R69/controls.jsonl` | 受限控件（冷重放输入） |
| `R69_audit.json` | `reports/moon_brush/R69/audit.json` | 动作核验（`byte_identical: true`） |
| `reference.jpg` | `reference/source.jpg` | 原画（sha256 `b7a2c6a9…`） |
| `R68_viewer.html` | `reports/moon_lustre/index.html` | R68 15 区交互审查页（最近一次全量分区评估） |
| `R68_full.html` | `reports/moon_lustre/full.html` | R68 全幅原尺寸 |
| `R68_final.png` | `runs/Moon_R68/final.png` | R68 成图（sha256 `9d25d55b…`） |
| `R68_face_final.png` 等 8 个 | `reports/moon_lustre/*_final.png` | R68 局部高倍对照 |
| `R68_metrics.json` | `reports/moon_lustre/metrics.json` | R68 15 区指标 |
| `R68_audit.json` / `R68_controls.jsonl` | `reports/moon_brush/R68/…` | R68 受限动作与控件 |
| `R68_events.jsonl` / `R68_plan.json` / `R68_run.json` / `R68_final.replay.json` / `R68_preview.png` | `runs/Moon_R68/…` | R68 事件/改笔/元数据/冷重放/预览 |
| `R67_viewer.html` | `reports/moon_skin/brush/index.html` | R67 肤色试验 |
| `R66_viewer.html` | `reports/moon_optics/index.html` | R66 白蝶/银饰 |
| `R64_board.png` / `R65_board.png` / `R66_board.png` | `reports/moon_audit/r*/review_board.png` | 独立复核五列板 |

> 共 **35 个软链接**（`ls -l` 可见），全部已检查有效。最新完整教学视频为 R68（R69 完整版渲染中）；`moon_R68_full_strokes_1080p.mp4` 与 `moon_R58_to_R68_revisions_1080p.mp4` 放在 [Releases · v0.69](https://github.com/sanshanya/painted-skin/releases/tag/v0.69)，不进入 Git 历史。

## 冷重放（R69）

```bash
cd /path/to/painted-skin
python3 -B replay/brush_only.py assets/moon/R69_controls.jsonl /tmp/R69.png
cmp /tmp/R69.png assets/moon/R69_final.png
```

## 说明

- 不包含旧 MLP/Lead 分支运行归档；那些属于已停用的历史分支，未随仓库上传。
- 素材总表与体积清理候选：[docs/ASSETS_GUIDE.md](../../docs/ASSETS_GUIDE.md)。
