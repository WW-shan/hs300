# R717 行业盈利改善广度 A1

同季同行单季营业利润改善广度（剔除本股）减行业20日价格动量排名，高向 0.05。

训练平均年化超额差 -2.1395%，复合收益差 -6.7454%。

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
|static13_cq_industry_profit_price_divergence_high_w0p05|f1|2x|15.46%|21.19%|-6.66%|1.17|
|static13_cq_industry_profit_price_divergence_high_w0p05|f2|2x|7.24%|19.62%|-11.36%|0.62|
|static13_cq_industry_profit_price_divergence_high_w0p05|f3|2x|47.61%|30.66%|-10.57%|2.00|
|static13_cq_industry_profit_price_divergence_high_w0p05|full|2x|18.19%|17.87%|-15.04%|1.21|
|static13_cq_industry_profit_price_divergence_high_w0p05|full|3x|17.45%|17.12%|-15.49%|1.17|
|static13_cq_industry_profit_price_divergence_high_w0p05|full|5x|16.00%|15.65%|-16.35%|1.08|
|static13_cq_industry_profit_price_divergence_high_w0p05|train|2x|28.81%|29.35%|-11.89%|1.69|
|static13_cq_industry_profit_price_divergence_high_w0p05|train|3x|27.98%|28.52%|-12.06%|1.65|
|static13_cq_industry_profit_price_divergence_high_w0p05|validation|2x|5.51%|-21.41%|-7.78%|0.50|
|static13_cq_industry_profit_price_divergence_high_w0p05|validation|3x|4.68%|-22.18%|-7.79%|0.44|
|static13_cq_industry_profit_price_divergence_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_industry_profit_price_divergence_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；行业为 R526 重建时点，不是严格发布 vintage。
- A6 将 A1 盈利扩散与行业20日价格动量结合；A1 未入选，二者共享行业分组，不能视为独立样本。
- 只测试高向 0.05 的基本面与价格背离方向，不扩展低向、权重、状态或参数网格。
- 只做本地历史诊断，不激活组合、不产生订单或定时任务。
