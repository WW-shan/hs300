# R717 行业盈利改善广度 A1

本季单季营业利润率相对上年同季的改善，再减上一季同口径改善，高向 0.05。

训练平均年化超额差 -0.9199%，复合收益差 -4.3884%。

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
|static13_cq_operating_margin_acceleration_high_w0p05|f1|2x|23.07%|28.98%|-5.38%|1.66|
|static13_cq_operating_margin_acceleration_high_w0p05|f2|2x|6.86%|19.24%|-11.95%|0.59|
|static13_cq_operating_margin_acceleration_high_w0p05|f3|2x|43.87%|26.92%|-10.57%|1.97|
|static13_cq_operating_margin_acceleration_high_w0p05|full|2x|18.21%|17.88%|-17.44%|1.23|
|static13_cq_operating_margin_acceleration_high_w0p05|full|3x|17.47%|17.14%|-17.81%|1.19|
|static13_cq_operating_margin_acceleration_high_w0p05|full|5x|15.98%|15.63%|-18.50%|1.10|
|static13_cq_operating_margin_acceleration_high_w0p05|train|2x|27.35%|27.90%|-11.72%|1.65|
|static13_cq_operating_margin_acceleration_high_w0p05|train|3x|26.60%|27.15%|-11.84%|1.61|
|static13_cq_operating_margin_acceleration_high_w0p05|validation|2x|8.38%|-18.74%|-7.78%|0.71|
|static13_cq_operating_margin_acceleration_high_w0p05|validation|3x|7.52%|-19.54%|-7.79%|0.64|
|static13_cq_operating_margin_acceleration_high_w0p05|recent|2x|-2.28%|6.90%|-16.59%|-0.12|
|static13_cq_operating_margin_acceleration_high_w0p05|recent|3x|-2.92%|6.27%|-16.86%|-0.17|

## 限制

- 固定 R630 的 283 只股票；行业不参与 B3，财务时点使用本地快照重建。
- 单季营业利润率和收入需要同财年连续累计值，同比需要上年同季，加速度需要上一季；任一依赖缺失则不填零。
- 收入必须为正；营业利润率差分沿用真实收入，不采用低基数百分比或额外行业门槛。
- 只测试高向 0.05，不扩展方向、权重、状态或参数网格。
