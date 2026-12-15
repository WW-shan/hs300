# R717 行业盈利改善广度 A1

同季同行单季营业利润改善广度（剔除本股）减本股自身改善标记，高向 0.05。

训练平均年化超额差 -2.9229%，复合收益差 -8.6520%。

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
|static13_cq_peer_profit_divergence_high_w0p05|f1|2x|15.01%|20.74%|-6.66%|1.14|
|static13_cq_peer_profit_divergence_high_w0p05|f2|2x|8.93%|21.32%|-10.14%|0.75|
|static13_cq_peer_profit_divergence_high_w0p05|f3|2x|44.02%|27.07%|-10.57%|1.97|
|static13_cq_peer_profit_divergence_high_w0p05|full|2x|17.14%|16.81%|-16.14%|1.17|
|static13_cq_peer_profit_divergence_high_w0p05|full|3x|16.41%|16.06%|-16.48%|1.13|
|static13_cq_peer_profit_divergence_high_w0p05|full|5x|14.94%|14.58%|-17.22%|1.04|
|static13_cq_peer_profit_divergence_high_w0p05|train|2x|27.87%|28.42%|-11.73%|1.68|
|static13_cq_peer_profit_divergence_high_w0p05|train|3x|27.05%|27.60%|-11.85%|1.63|
|static13_cq_peer_profit_divergence_high_w0p05|validation|2x|9.38%|-17.81%|-6.52%|0.79|
|static13_cq_peer_profit_divergence_high_w0p05|validation|3x|8.44%|-18.69%|-6.54%|0.72|
|static13_cq_peer_profit_divergence_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_peer_profit_divergence_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；行业为 R526 重建时点，不是严格发布 vintage。
- A5 复用 A1 的同行盈利改善与自身盈利标记，缺失不填零；与 A1 共享信息，不能视为独立样本。
- 只测试高向 0.05 的背离方向，不扩展低向、权重、状态或参数网格。
- 只做本地历史诊断，不激活组合、不产生订单或定时任务。
