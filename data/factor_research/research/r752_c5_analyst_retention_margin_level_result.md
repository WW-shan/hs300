# R752 C5：机构留存与低融资买盘拥挤

相邻 60 日券商覆盖机构留存率做高向排名，与 R708 月末融资买入占成交额水平做低向排名；两端均有效时等权，再对联合值做高向排名，固定高向 0.05。任一端缺失保持 R714 对照分。

训练平均增量年化超额 +0.1572%，三折复合收益差 -0.2408%；训练未入选，验证状态 `not_run`。

|组合|窗口|成本|年化|年化超额|最大回撤|Sharpe|
|---|---|---|---:|---:|---:|---:|
|static13_cq|f1|2x|21.45%|27.33%|-5.83%|1.55|
|static13_cq|f2|2x|8.88%|21.27%|-10.18%|0.75|
|static13_cq|f3|2x|46.24%|29.30%|-9.88%|2.09|
|static13_cq|full|2x|19.11%|18.79%|-15.59%|1.28|
|static13_cq|full|3x|18.35%|18.02%|-16.06%|1.24|
|static13_cq|full|5x|16.92%|16.58%|-16.92%|1.15|
|static13_cq|train|2x|30.07%|30.61%|-11.12%|1.78|
|static13_cq|train|3x|29.27%|29.81%|-11.24%|1.74|
|static13_cq|validation|2x|12.11%|-15.26%|-6.52%|0.99|
|static13_cq|validation|3x|11.27%|-16.04%|-6.52%|0.93|
|static13_cq|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq|recent|3x|-2.63%|6.55%|-16.86%|-0.15|
|static13_cq_analyst_retention_margin_level_high_w0p05|f1|2x|22.97%|28.88%|-5.37%|1.66|
|static13_cq_analyst_retention_margin_level_high_w0p05|f2|2x|7.81%|20.20%|-9.90%|0.67|
|static13_cq_analyst_retention_margin_level_high_w0p05|f3|2x|46.24%|29.30%|-9.88%|2.09|
|static13_cq_analyst_retention_margin_level_high_w0p05|full|2x|17.54%|17.21%|-15.96%|1.21|
|static13_cq_analyst_retention_margin_level_high_w0p05|full|3x|16.76%|16.42%|-16.39%|1.17|
|static13_cq_analyst_retention_margin_level_high_w0p05|full|5x|15.29%|14.93%|-17.31%|1.08|
|static13_cq_analyst_retention_margin_level_high_w0p05|train|2x|27.72%|28.27%|-12.20%|1.69|
|static13_cq_analyst_retention_margin_level_high_w0p05|train|3x|26.90%|27.45%|-12.39%|1.65|
|static13_cq_analyst_retention_margin_level_high_w0p05|validation|2x|8.38%|-18.74%|-7.78%|0.71|
|static13_cq_analyst_retention_margin_level_high_w0p05|validation|3x|7.52%|-19.54%|-7.79%|0.64|
|static13_cq_analyst_retention_margin_level_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_analyst_retention_margin_level_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；R47 研报和 R50 融资快照只解释为本地历史重建代理。
- R47 缺少原始发布时间，2026-10-14 后两市档案不完整；覆盖不足保持 null。
- R50 是融资买盘占成交额代理，不是净融资或余额变化；新快照缺股不沿用旧值。
- 只测试修复时点后的固定高向 0.05；不扩展权重、方向、状态或期限网格。
- 联合覆盖审查为 285,478 / 309,319 股票日（92.2924%），末 14 个信号日因 R47 两市档案不可用而整体缺失。
- 未改变观察集 v4 或 active_version；不自动激活组合、不生成订单或定时任务。
