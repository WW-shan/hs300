# R717 行业盈利改善广度 A1

同季同行单季经营现金流同比改善比例，剔除本股；共同披露期限加三天与全部分量可见日取较晚者，次日起可用。

训练平均年化超额差 -1.1401%，复合收益差 -4.3623%。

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
|static13_cq_industry_cashflow_breadth_high_w0p05|f1|2x|21.45%|27.33%|-5.83%|1.55|
|static13_cq_industry_cashflow_breadth_high_w0p05|f2|2x|7.85%|20.24%|-10.89%|0.67|
|static13_cq_industry_cashflow_breadth_high_w0p05|f3|2x|43.86%|26.91%|-10.57%|1.98|
|static13_cq_industry_cashflow_breadth_high_w0p05|full|2x|16.97%|16.64%|-16.01%|1.16|
|static13_cq_industry_cashflow_breadth_high_w0p05|full|3x|16.26%|15.92%|-16.33%|1.12|
|static13_cq_industry_cashflow_breadth_high_w0p05|full|5x|14.85%|14.49%|-17.05%|1.03|
|static13_cq_industry_cashflow_breadth_high_w0p05|train|2x|25.28%|25.83%|-13.15%|1.54|
|static13_cq_industry_cashflow_breadth_high_w0p05|train|3x|24.49%|25.05%|-13.26%|1.50|
|static13_cq_industry_cashflow_breadth_high_w0p05|validation|2x|12.11%|-15.26%|-6.52%|0.99|
|static13_cq_industry_cashflow_breadth_high_w0p05|validation|3x|11.27%|-16.04%|-6.52%|0.93|
|static13_cq_industry_cashflow_breadth_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_industry_cashflow_breadth_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；行业为 R526 重建时点，不是严格发布 vintage。
- 现金流单季化必须依赖同财年连续累计值，缺季度或上年同季则不可计算；不填零。
- A4 与现金质量残差和 A1 共享部分信息，单独结果不能证明独立 alpha。
- 只测试 A4 高向 0.05，不扩展方向、权重、状态或参数网格。
