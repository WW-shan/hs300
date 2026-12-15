# R744 盈利改善与近期价格反应差 E1

营业利润改善加速度排名减过去20日价格收益排名，财务和价格历史可见后高向 0.05。

训练平均年化超额差 +0.4552%，复合收益差 +0.5373%。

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
|static13_cq_profit_price_reaction_divergence_high_w0p05|f1|2x|23.07%|28.98%|-5.38%|1.66|
|static13_cq_profit_price_reaction_divergence_high_w0p05|f2|2x|7.24%|19.62%|-11.36%|0.62|
|static13_cq_profit_price_reaction_divergence_high_w0p05|f3|2x|47.61%|30.66%|-10.57%|2.00|
|static13_cq_profit_price_reaction_divergence_high_w0p05|full|2x|18.16%|17.83%|-15.80%|1.24|
|static13_cq_profit_price_reaction_divergence_high_w0p05|full|3x|17.48%|17.14%|-16.09%|1.20|
|static13_cq_profit_price_reaction_divergence_high_w0p05|full|5x|15.99%|15.64%|-16.84%|1.11|
|static13_cq_profit_price_reaction_divergence_high_w0p05|train|2x|26.65%|27.20%|-11.71%|1.62|
|static13_cq_profit_price_reaction_divergence_high_w0p05|train|3x|25.89%|26.44%|-11.82%|1.58|
|static13_cq_profit_price_reaction_divergence_high_w0p05|validation|2x|12.11%|-15.26%|-6.52%|0.99|
|static13_cq_profit_price_reaction_divergence_high_w0p05|validation|3x|11.27%|-16.04%|-6.52%|0.93|
|static13_cq_profit_price_reaction_divergence_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_profit_price_reaction_divergence_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；F1 只使用本地 PIT 财务与历史成交额，不联网补数。
- 单季利润需要同财年连续累计值，同比需要上年同季，加速度需要上一季；任一依赖缺失则不填零。
- 总资产使用上年同季资产负债表并按公告日可见；金融企业和其他行业不做额外门槛。
- 只测试联合信号高向 0.05，不扩展方向、权重、状态或参数网格。
