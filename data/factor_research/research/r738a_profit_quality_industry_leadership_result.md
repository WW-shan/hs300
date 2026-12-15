# R738A 盈利质量与行业领涨 F3

盈利质量同步改善排名与行业领涨排名取均值，财务和行业价格可见后高向 0.05。

训练平均年化超额差 +0.1342%，复合收益差 -0.1162%。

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
|static13_cq_profit_quality_industry_leadership_high_w0p05|f1|2x|24.01%|29.94%|-4.87%|1.72|
|static13_cq_profit_quality_industry_leadership_high_w0p05|f2|2x|9.05%|21.45%|-10.05%|0.76|
|static13_cq_profit_quality_industry_leadership_high_w0p05|f3|2x|43.86%|26.91%|-10.57%|1.98|
|static13_cq_profit_quality_industry_leadership_high_w0p05|full|2x|16.50%|16.16%|-17.12%|1.13|
|static13_cq_profit_quality_industry_leadership_high_w0p05|full|3x|15.80%|15.45%|-17.35%|1.09|
|static13_cq_profit_quality_industry_leadership_high_w0p05|full|5x|14.35%|13.98%|-18.24%|1.00|
|static13_cq_profit_quality_industry_leadership_high_w0p05|train|2x|28.30%|28.84%|-11.57%|1.70|
|static13_cq_profit_quality_industry_leadership_high_w0p05|train|3x|27.49%|28.03%|-11.70%|1.66|
|static13_cq_profit_quality_industry_leadership_high_w0p05|validation|2x|10.05%|-17.18%|-6.52%|0.84|
|static13_cq_profit_quality_industry_leadership_high_w0p05|validation|3x|9.25%|-17.93%|-6.52%|0.78|
|static13_cq_profit_quality_industry_leadership_high_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|
|static13_cq_profit_quality_industry_leadership_high_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|

## 限制

- 固定 R630 的 283 只股票；F3 联合使用盈利现金流同步改善和行业动量，不使用未来行业收益。
- 单季利润和现金流都需要同财年连续累计值、上年同季和公告时点；任一缺失则不填零。
- F3 联合检验盈利质量同步改善与行业领涨，不扩展权重、方向、状态或参数网格。
- 只做本地历史诊断，不激活组合、不产生订单或定时任务。
