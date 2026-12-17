# 两份可独立重放的画稿

| 示例 | 画布 | 内容 |
|---|---|---|
| [归帆](harbor) | 600 × 340 | 42 笔初稿，一个五操作修改计划，46 笔成画 |
| [守岸人](moon) | 1,727 × 2,428 | 多层画稿重放与校验，3,696 笔，16 个连续阶段 |

[归帆的完整使用步骤](../README.md#回到某一笔) · [复杂画稿的独立校验](../docs/verification.md#复验)

## 小画和可逆修改

![归帆成画](harbor/finished.png)

`harbor/finish.json` 调整船身颜色并插入波光、船沿、尾流与海鸥。初稿始终保留。阶段图由同一画稿按不同事件终点生成，删除任何示例 PNG 都不影响项目重放。

## 多层案例

![守岸人 预览](moon/preview.png)

《守岸人》使用与四分钟成片一致的笔序。可查看 [53 段讲解与镜头](moon/film.json)、[八章投稿文本](moon/chapters.txt) 和 [配乐时间映射](moon/tempo.json)。原画、音乐和成片不随项目分发。

```sh
python3 -m painted_skin render examples/moon work/moon --stages
```

打开 `work/moon/order.csv` 搜索 `s1027`，可看到主笔在前臂反光处的工作顺序。试用 `--until s1027` 或 `--omit s1027` 输出到两个新目录，分别检查当时的层次和它对终稿的影响。图层与阶段可按下一幅作品自由设计。
