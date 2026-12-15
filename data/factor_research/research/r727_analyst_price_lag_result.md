# R717 行业盈利改善广度 A1

相邻60日券商覆盖机构数变化的高向排名，与股价相对行业20日收益的低向排名的等权均值，高向 0.05。

训练平均年化超额差 +1.1825%，复合收益差 +2.7997%。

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
|static13_cq_analyst_price_lag_high_w0p05|f1|2x|23.24%|29.16%|-5.13%|1.68|
|static13_cq_analyst_price_lag_high_w0p05|f2|2x|6.75%|19.13%|-11.12%|0.59|
|static13_cq_analyst_price_lag_high_w0p05|f3|2x|50.10%|33.16%|-9.88%|2.11|
|static13_cq_analyst_price_lag_high_w0p05|full|2x|17.74%|17.41%|-15.98%|1.19|
|static13_cq_analyst_price_lag_high_w0p05|full|3x|16.98%|16.65%|-16.42%|1.15|
|static13_cq_analyst_price_lag_high_w0p05|full|5x|15.55%|15.20%|-17.28%|1.06|
|static13_cq_analyst_price_lag_high_w0p05|train|2x|29.35%|29.89%|-11.71%|1.73|
|static13_cq_analyst_price_lag_high_w0p05|train|3x|28.50%|29.04%|-11.88%|1.68|
|static13_cq_analyst_price_lag_high_w0p05|validation|2x|9.96%|-17.26%|-6.52%|0.83|
|static13_cq_analyst_price_lag_high_w0p05|validation|3x|9.14%|-18.03%|-6.52%|0.77|
|static13_cq_analyst_price_lag_high_w0p05|recent|2x|-2.28%|6.90%|-16.59%|-0.12|
|static13_cq_analyst_price_lag_high_w0p05|recent|3x|-2.92%|6.27%|-16.86%|-0.17|

## 限制

- 固定 R630 的 283 只股票；R47 研报和价格面板只解释为本地历史代理。
- R47 缺少原始发布时间，且 2026-10-14 后两市覆盖未确认；任一端覆盖不明则 C3 为空。
- 价格滞后使用信号日前已知的相对行业20日收益，不用未来价格；缺失不填零。
- 只测试高向 0.05，不扩展方向、权重、状态或参数网格。
