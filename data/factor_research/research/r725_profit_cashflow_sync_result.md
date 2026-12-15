# R717 行业盈利改善广度 A1

单季营业利润和经营现金流同时同比改善为高信号，任一依赖缺失为空，高向 0.05。

训练平均年化超额差 +0.6746%，复合收益差 +2.0647%。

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
|static13_cq_profit_cashflow_sync_high_w0p05|f1|2x|23.16%|29.07%|-5.38%|1.67|
|static13_cq_profit_cashflow_sync_high_w0p05|f2|2x|9.15%|21.55%|-9.96%|0.77|
|static13_cq_profit_cashflow_sync_high_w0p05|f3|2x|46.24%|29.30%|-9.88%|2.09|
|static13_cq_profit_cashflow_sync_high_w0p05|full|2x|16.06%|15.71%|-16.91%|1.12|
|static13_cq_profit_cashflow_sync_high_w0p05|full|3x|15.38%|15.02%|-17.32%|1.08|
|static13_cq_profit_cashflow_sync_high_w0p05|full|5x|13.91%|13.53%|-18.21%|0.99|
|static13_cq_profit_cashflow_sync_high_w0p05|train|2x|26.29%|26.84%|-11.22%|1.62|
|static13_cq_profit_cashflow_sync_high_w0p05|train|3x|25.51%|26.06%|-11.40%|1.58|
|static13_cq_profit_cashflow_sync_high_w0p05|validation|2x|10.05%|-17.18%|-6.52%|0.84|
|static13_cq_profit_cashflow_sync_high_w0p05|validation|3x|9.25%|-17.93%|-6.52%|0.78|
|static13_cq_profit_cashflow_sync_high_w0p05|recent|2x|-2.30%|6.89%|-16.59%|-0.12|
|static13_cq_profit_cashflow_sync_high_w0p05|recent|3x|-2.93%|6.25%|-16.86%|-0.17|

## 限制

- 固定 R630 的 283 只股票；B4 是盈利与现金流的联合状态，不是新行业因子。
- 单季利润和现金流都需要同财年连续累计值、上年同季和公告时点；任一缺失则不填零。
- B4 是二值同步改善信号，只测试高向 0.05，不扩展权重、方向、状态或参数网格。
- 只做本地历史诊断，不激活组合、不产生订单或定时任务。
