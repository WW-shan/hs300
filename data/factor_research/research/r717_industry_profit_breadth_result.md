# R717 行业盈利改善广度 A1

同季同行单季营业利润同比改善比例，剔除本股；共同披露期限加三天与全部分量可见日取较晚者，次日起可用。

训练平均年化超额差 -1.5249%，复合收益差 -6.1263%。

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
|static13_cq_industry_profit_breadth_high_w0p05|f1|2x|21.45%|27.33%|-5.83%|1.55|
|static13_cq_industry_profit_breadth_high_w0p05|f2|2x|6.71%|19.08%|-12.07%|0.58|
|static13_cq_industry_profit_breadth_high_w0p05|f3|2x|43.86%|26.91%|-10.57%|1.98|
|static13_cq_industry_profit_breadth_high_w0p05|full|2x|19.37%|19.05%|-15.72%|1.29|
|static13_cq_industry_profit_breadth_high_w0p05|full|3x|18.65%|18.33%|-16.18%|1.25|
|static13_cq_industry_profit_breadth_high_w0p05|full|5x|17.21%|16.87%|-17.05%|1.16|
|static13_cq_industry_profit_breadth_high_w0p05|train|2x|30.18%|30.71%|-11.12%|1.78|
|static13_cq_industry_profit_breadth_high_w0p05|train|3x|29.37%|29.91%|-11.24%|1.74|
|static13_cq_industry_profit_breadth_high_w0p05|validation|2x|8.38%|-18.74%|-7.78%|0.71|
|static13_cq_industry_profit_breadth_high_w0p05|validation|3x|7.52%|-19.54%|-7.79%|0.64|
|static13_cq_industry_profit_breadth_high_w0p05|recent|2x|-2.28%|6.90%|-16.59%|-0.12|
|static13_cq_industry_profit_breadth_high_w0p05|recent|3x|-2.92%|6.27%|-16.86%|-0.17|

## 限制

- 固定 R630 的 283 只股票，存在幸存者和重复选择偏差；行业为 R526 重建时点，不是严格发布 vintage。
- 财务数据是本地修订快照；单季利润需要同财年连续累计值，同比需要上年同季，任一依赖缺失则不可计算。
- 仅使用共同披露期限后可见的同行，至少 5 个同行才计算；小行业和缺公告企业不计入分母。
- 只研究高向 0.05 的 A1，不扩展权重、方向、状态和参数网格，不激活组合。
