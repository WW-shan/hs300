# R751 C2：修复月份连续性与次交易日可见的机构覆盖/融资背离

本方案将相邻 60 日券商覆盖变化做低向排名，与严格相邻月份、次交易日可用的融资买入占成交额变化做高向排名等权平均，固定高向 0.05。它是修复月份连续性与可见时点后的 C2 新定义，不是 R726 C1 的严格反向；R726 的冻结结果保留。

训练平均年化超额差 -1.2191%，三折复合收益差 -3.8108%；训练未入选，未进入 validation 确认程序。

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
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|f1|2x|16.16%|21.91%|-6.51%|1.21|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|f2|2x|7.19%|19.57%|-11.41%|0.62|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|f3|2x|49.71%|32.76%|-9.88%|2.11|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|full|2x|16.83%|16.49%|-14.43%|1.15|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|full|3x|16.11%|15.76%|-14.85%|1.11|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|full|5x|14.59%|14.23%|-15.79%|1.02|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|train|2x|25.97%|26.52%|-10.53%|1.57|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|train|3x|25.13%|25.68%|-10.65%|1.52|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|validation|2x|12.11%|-15.26%|-6.52%|0.99|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|validation|3x|11.27%|-16.04%|-6.52%|0.93|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_analyst_margin_divergence_repaired_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 选择与限制

训练候选：`None`；验证状态：`not_run`；未确认。

- 固定 R630 的 283 只股票；R47 研报和 R50 融资快照是本地历史重建代理。
- R47 缺少原始发布时间，2026-10-14 后两市档案不完整；覆盖不足保持 null。
- R50 买入占比是融资买盘代理，不是净融资或余额变化；严格相邻月份与次交易日可用。
- 只测试修复后的固定高向 0.05；不扩展权重、方向、状态或期限网格。
- 未改变观察集 v4 或 active 版本，不自动激活组合、不生成订单或定时任务。
