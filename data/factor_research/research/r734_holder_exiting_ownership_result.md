# R734 退出股东持仓规模 D5

相邻完整季度前十名流通股东中退出股东上季持股占上季前十名合计持股的比例，较晚公告后首个交易日可见，低向 0.05。

训练平均年化超额差 -0.3702%，复合收益差 -0.3110%。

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
|static13_cq_holder_exiting_ownership_high_w0p05|f1|2x|16.89%|22.66%|-5.83%|1.28|
|static13_cq_holder_exiting_ownership_high_w0p05|f2|2x|8.97%|21.37%|-10.11%|0.76|
|static13_cq_holder_exiting_ownership_high_w0p05|f3|2x|49.71%|32.76%|-9.88%|2.11|
|static13_cq_holder_exiting_ownership_high_w0p05|full|2x|15.74%|15.39%|-17.92%|1.08|
|static13_cq_holder_exiting_ownership_high_w0p05|full|3x|14.99%|14.63%|-18.36%|1.03|
|static13_cq_holder_exiting_ownership_high_w0p05|full|5x|13.58%|13.20%|-19.19%|0.95|
|static13_cq_holder_exiting_ownership_high_w0p05|train|2x|27.25%|27.79%|-11.08%|1.62|
|static13_cq_holder_exiting_ownership_high_w0p05|train|3x|26.41%|26.96%|-11.19%|1.58|
|static13_cq_holder_exiting_ownership_high_w0p05|validation|2x|7.28%|-19.76%|-6.52%|0.65|
|static13_cq_holder_exiting_ownership_high_w0p05|validation|3x|6.52%|-20.47%|-6.52%|0.59|
|static13_cq_holder_exiting_ownership_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_holder_exiting_ownership_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；股东名单为 R87 历史代理，公告日期为重建时点。
- 只配对相邻完整季度，缺名单、季度断档或公告不完整时为空；不跨缺季沿用。
- D5 只看退出前十名股东的上季持仓规模，不把新进入、留存或身份稳定性混入该因子。
- 只测试高向 0.05，不扩展方向、权重、状态或参数网格。
