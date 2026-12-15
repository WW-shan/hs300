# R717 行业盈利改善广度 A1

相邻60日券商覆盖机构数变化的高向排名，与相邻月末融资买盘变化低向排名的等权均值，高向 0.05。

训练平均年化超额差 +0.6906%，复合收益差 +2.1271%。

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
|static13_cq_analyst_margin_divergence_high_w0p05|f1|2x|23.87%|29.80%|-4.87%|1.72|
|static13_cq_analyst_margin_divergence_high_w0p05|f2|2x|9.65%|22.06%|-9.57%|0.81|
|static13_cq_analyst_margin_divergence_high_w0p05|f3|2x|45.06%|28.11%|-10.57%|2.02|
|static13_cq_analyst_margin_divergence_high_w0p05|full|2x|18.71%|18.39%|-14.40%|1.26|
|static13_cq_analyst_margin_divergence_high_w0p05|full|3x|17.94%|17.61%|-14.82%|1.21|
|static13_cq_analyst_margin_divergence_high_w0p05|full|5x|16.47%|16.13%|-15.41%|1.13|
|static13_cq_analyst_margin_divergence_high_w0p05|train|2x|27.28%|27.83%|-13.03%|1.65|
|static13_cq_analyst_margin_divergence_high_w0p05|train|3x|26.47%|27.02%|-13.19%|1.60|
|static13_cq_analyst_margin_divergence_high_w0p05|validation|2x|8.22%|-18.89%|-7.78%|0.69|
|static13_cq_analyst_margin_divergence_high_w0p05|validation|3x|7.35%|-19.70%|-7.79%|0.63|
|static13_cq_analyst_margin_divergence_high_w0p05|recent|2x|-2.18%|7.00%|-16.59%|-0.11|
|static13_cq_analyst_margin_divergence_high_w0p05|recent|3x|-2.82%|6.36%|-16.86%|-0.16|

## 限制

- 固定 R630 的 283 只股票；R47 研报和 R50 融资快照只解释为本地历史代理。
- R47 缺少原始发布时间，且 2026-10-14 后两市覆盖未确认；任一端覆盖不明则 C1 为空。
- 融资快照偿还量不全，不能解释为完整融资余额变化；缺失不填零。
- 只测试高向 0.05，不扩展方向、权重、状态或参数网格。
