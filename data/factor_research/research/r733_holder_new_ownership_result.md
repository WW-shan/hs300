# R733 新进入股东持股规模 D4

相邻完整季度前十名流通股东中新进入股东持股占当季前十名合计持股的比例，较晚公告后首个交易日可见，高向 0.05。

训练平均年化超额差 -0.2543%，复合收益差 +0.0261%。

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
|static13_cq_holder_new_ownership_high_w0p05|f1|2x|17.23%|23.00%|-5.83%|1.30|
|static13_cq_holder_new_ownership_high_w0p05|f2|2x|8.97%|21.37%|-10.11%|0.76|
|static13_cq_holder_new_ownership_high_w0p05|f3|2x|49.71%|32.76%|-9.88%|2.11|
|static13_cq_holder_new_ownership_high_w0p05|full|2x|18.17%|17.84%|-11.82%|1.22|
|static13_cq_holder_new_ownership_high_w0p05|full|3x|17.51%|17.18%|-11.93%|1.19|
|static13_cq_holder_new_ownership_high_w0p05|full|5x|15.98%|15.63%|-12.70%|1.09|
|static13_cq_holder_new_ownership_high_w0p05|train|2x|27.64%|28.18%|-11.82%|1.65|
|static13_cq_holder_new_ownership_high_w0p05|train|3x|26.88%|27.43%|-11.93%|1.61|
|static13_cq_holder_new_ownership_high_w0p05|validation|2x|7.28%|-19.76%|-6.52%|0.65|
|static13_cq_holder_new_ownership_high_w0p05|validation|3x|6.52%|-20.47%|-6.52%|0.59|
|static13_cq_holder_new_ownership_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_holder_new_ownership_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；股东名单为 R87 历史代理，公告日期为重建时点。
- 只配对相邻完整季度，缺名单、季度断档或公告不完整时为空；不跨缺季沿用。
- D4 只看新进入前十名股东的当季持股规模，不把退出股东或留存股东混入该因子。
- 只测试高向 0.05，不扩展方向、权重、状态或参数网格。
