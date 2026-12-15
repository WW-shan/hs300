# R717 行业盈利改善广度 A1

近60日研报评级变化均值的高向排名，与近20日相对前20日成交额变化的低向排名等权平均，高向 0.05。

训练平均年化超额差 -1.8779%，复合收益差 -5.9280%。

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
|static13_cq_rating_turnover_divergence_high_w0p05|f1|2x|14.32%|20.02%|-7.34%|1.08|
|static13_cq_rating_turnover_divergence_high_w0p05|f2|2x|6.71%|19.08%|-12.07%|0.58|
|static13_cq_rating_turnover_divergence_high_w0p05|f3|2x|50.10%|33.16%|-9.88%|2.11|
|static13_cq_rating_turnover_divergence_high_w0p05|full|2x|18.77%|18.45%|-15.85%|1.26|
|static13_cq_rating_turnover_divergence_high_w0p05|full|3x|18.01%|17.68%|-16.18%|1.22|
|static13_cq_rating_turnover_divergence_high_w0p05|full|5x|16.55%|16.21%|-16.85%|1.13|
|static13_cq_rating_turnover_divergence_high_w0p05|train|2x|28.84%|29.38%|-11.38%|1.72|
|static13_cq_rating_turnover_divergence_high_w0p05|train|3x|27.98%|28.52%|-11.54%|1.68|
|static13_cq_rating_turnover_divergence_high_w0p05|validation|2x|10.05%|-17.18%|-6.52%|0.84|
|static13_cq_rating_turnover_divergence_high_w0p05|validation|3x|9.25%|-17.93%|-6.52%|0.78|
|static13_cq_rating_turnover_divergence_high_w0p05|recent|2x|-2.28%|6.90%|-16.59%|-0.12|
|static13_cq_rating_turnover_divergence_high_w0p05|recent|3x|-2.92%|6.27%|-16.86%|-0.17|

## 限制

- 固定 R630 的 283 只股票；R47 评级和本地成交额只解释为历史代理。
- R47 缺少原始发布时间，且 2026-10-14 后两市覆盖未确认；窗口覆盖不明则 C4 为空。
- 评级变化依赖供应商分类，成交额变化受市场整体波动影响；缺失不填零。
- 只测试高向 0.05，不扩展方向、权重、状态或参数网格。
