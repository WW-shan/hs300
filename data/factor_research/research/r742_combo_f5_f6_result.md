# R742 F5 与 F6 组合暴露

F5 与 F6 两个独立机制每日等权平均，固定总候选权重 0.10。

训练平均年化超额差 +1.7365%，复合收益差 +4.7527%。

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
|static13_cq_combo_f5_f6_profit_industry_w0p10|f1|2x|23.02%|28.94%|-5.27%|1.66|
|static13_cq_combo_f5_f6_profit_industry_w0p10|f2|2x|6.73%|19.11%|-11.30%|0.59|
|static13_cq_combo_f5_f6_profit_industry_w0p10|f3|2x|52.01%|35.07%|-7.21%|2.21|
|static13_cq_combo_f5_f6_profit_industry_w0p10|full|2x|14.55%|14.18%|-16.30%|1.04|
|static13_cq_combo_f5_f6_profit_industry_w0p10|full|3x|13.80%|13.43%|-16.70%|0.99|
|static13_cq_combo_f5_f6_profit_industry_w0p10|full|5x|12.42%|12.02%|-17.55%|0.90|
|static13_cq_combo_f5_f6_profit_industry_w0p10|train|2x|23.92%|24.48%|-12.70%|1.51|
|static13_cq_combo_f5_f6_profit_industry_w0p10|train|3x|23.05%|23.62%|-12.90%|1.47|
|static13_cq_combo_f5_f6_profit_industry_w0p10|validation|2x|15.43%|-12.16%|-5.36%|1.27|
|static13_cq_combo_f5_f6_profit_industry_w0p10|validation|3x|14.61%|-12.92%|-5.37%|1.21|
|static13_cq_combo_f5_f6_profit_industry_w0p10|recent|2x|-2.28%|6.90%|-16.59%|-0.12|
|static13_cq_combo_f5_f6_profit_industry_w0p10|recent|3x|-2.92%|6.27%|-16.86%|-0.17|

## 限制

- 固定 R630 的 283 只股票；F1 只使用本地 PIT 财务与历史成交额，不联网补数。
- 单季利润需要同财年连续累计值，同比需要上年同季，加速度需要上一季；任一依赖缺失则不填零。
- 总资产使用上年同季资产负债表并按公告日可见；金融企业和其他行业不做额外门槛。
- 只测试联合信号高向 0.05，不扩展方向、权重、状态或参数网格。
