# R70 · 物体交界与精细线稿

[全画拖动对比](../reports/moon_ink/full.html) · [局部轮廓](../reports/moon_ink/index.html) · [修改计划](../runs/Moon_R70/plan.json)

## 绘画顺序

从 R69 回看原笔触。先依据相邻材质、交点和遮挡关系指定要检查的几段线，再计算哪里适合改笔。独立的明暗变化不一定是轮廓，发影区尤其要保留皮肤底色，区分投影和贴近发丝的暗边。新增笔触的名称、初始控制点、色彩、笔径和意图在 `scripts/moon_ink_marks.py` 中逐项给出。

- 原位调整保留笔画 ID、先后顺序和图层。数值试验可微调单色、硬度、透明度、直径，部分短线整体平移 0.55 px。与后续混色笔接触的原笔跳过这一轮拟合。笔画覆盖估算忽略混色，最终评估使用真实重放。
- 新笔在第 9、13、14 阶段及第 16 阶段的不同层位试放。先测量相同位置 RGB 和梯度误差，再选保留至少 85% 最佳局部收益的最早位置。后画的发丝、反射或水痕需要前景覆盖时可放在后期。候选层位选取与语义归类由人或大模型决定。
- 21 个退步窗口触发第一次回退。第二次回退处理相邻窗口。最终放弃 115 项旧笔调整和肩带局部试画的 3 笔细线。撤回以整笔为单位。新增笔画的试画结果与归档结果可能不同，验收以 `runs/Moon_R70/final.png` 为准。

## 验收

原图固定为 1727 × 2428。用 R69 同一组 96 × 96 窗口复核，至少有 80 个强边缘点才纳入排名。以参考强边上 RGB 梯度向量差的窗口均值比较，取三位小数。所有用于检测的区域都参与过优化，数据只能说明这张原画上的拟合表现。窗口内具体某条线、某一侧颜色或局部结构仍可能退步。

- [每个窗口的比较](../reports/moon_ink/windows.json) 与 [R70 扫描](../reports/moon_ink/scan.json)
- [原图与 R69、R70 对照](../reports/moon_ink/full.png)
- [右肩扣头的第 9、13、14、16 阶段](../reports/moon_ink/pin_R70_stages.png)
- [颈带的第 9、13、14、16 阶段](../reports/moon_ink/ribbon_R70_stages.png)
- [鬓发的第 9、13、14、16 阶段](../reports/moon_ink/locks_R70_stages.png)

公开快照保留了 R69、R70 的画笔事件、修改计划、控件和[历史核验结果](../reports/moon_clarity/R70_verification.json)。完整历史对象库保留在绘画工作目录，只有那里可以运行 `verify_moon_clarity.py R70`。独立重放请参考[快速开始](../README.md#快速开始复现-r70)。

在仓库根目录运行下面的命令，可以复核画笔并重新生成阶段图和对比页。这些命令会写入报告目录。

```sh
python3 -B scripts/audit_moon_brush.py R70
python3 -B scripts/moon_ink_process.py
python3 -B scripts/moon_ink_review.py
```

重新研究深度时可先用 `python3 -B scripts/moon_ink_stack.py` 生成六块可丢弃的绘画缓存。缓存只含已画的内容。试画命令例如 `python3 -B scripts/moon_ink.py clasp` 会覆盖该组试验记录。保存的笔画计划和独立播放器无需这些缓存。
