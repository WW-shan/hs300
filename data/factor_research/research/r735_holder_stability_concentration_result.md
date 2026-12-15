# R735 股东稳定性与集中度联合变化 D6

相邻完整季度前十名流通股东身份留存率与前十名持股集中度上升的联合信号，较晚公告后首个交易日可见，高向 0.05。

训练平均年化超额差 +0.8655%，复合收益差 +2.6632%。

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
|static13_cq_holder_stability_concentration_high_w0p05|f1|2x|23.02%|28.93%|-5.38%|1.66|
|static13_cq_holder_stability_concentration_high_w0p05|f2|2x|8.88%|21.27%|-10.18%|0.75|
|static13_cq_holder_stability_concentration_high_w0p05|f3|2x|47.24%|30.29%|-10.57%|2.00|
|static13_cq_holder_stability_concentration_high_w0p05|full|2x|17.28%|16.94%|-15.72%|1.19|
|static13_cq_holder_stability_concentration_high_w0p05|full|3x|16.57%|16.23%|-16.09%|1.15|
|static13_cq_holder_stability_concentration_high_w0p05|full|5x|15.11%|14.75%|-17.02%|1.06|
|static13_cq_holder_stability_concentration_high_w0p05|train|2x|27.40%|27.94%|-11.39%|1.67|
|static13_cq_holder_stability_concentration_high_w0p05|train|3x|26.60%|27.15%|-11.56%|1.62|
|static13_cq_holder_stability_concentration_high_w0p05|validation|2x|8.38%|-18.74%|-7.78%|0.71|
|static13_cq_holder_stability_concentration_high_w0p05|validation|3x|7.52%|-19.54%|-7.79%|0.64|
|static13_cq_holder_stability_concentration_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_holder_stability_concentration_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；股东名单为 R87 历史代理，公告日期为重建时点。
- 只配对相邻完整季度，缺名单、季度断档或公告不完整时为空；不跨缺季沿用。
- D6 联合观察身份留存与集中度变化，区分稳定持有与持续吸筹，不单独使用 D1–D5 的单一方向。
- 只测试高向 0.05，不扩展方向、权重、状态或参数网格。
