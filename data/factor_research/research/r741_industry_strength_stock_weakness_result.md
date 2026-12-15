# R741 行业相对领涨与个股相对弱势 F6

行业相对领涨排名与个股相对弱势低向排名取均值，行业和个股价格历史可见后高向 0.05。

训练平均年化超额差 +0.3254%，复合收益差 +0.1445%。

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
|static13_cq_industry_strength_stock_weakness_high_w0p05|f1|2x|22.97%|28.88%|-5.37%|1.66|
|static13_cq_industry_strength_stock_weakness_high_w0p05|f2|2x|7.32%|19.71%|-10.84%|0.63|
|static13_cq_industry_strength_stock_weakness_high_w0p05|f3|2x|47.24%|30.29%|-10.57%|2.00|
|static13_cq_industry_strength_stock_weakness_high_w0p05|full|2x|17.83%|17.51%|-15.07%|1.21|
|static13_cq_industry_strength_stock_weakness_high_w0p05|full|3x|17.08%|16.74%|-15.49%|1.16|
|static13_cq_industry_strength_stock_weakness_high_w0p05|full|5x|15.55%|15.20%|-16.19%|1.07|
|static13_cq_industry_strength_stock_weakness_high_w0p05|train|2x|26.79%|27.34%|-11.84%|1.61|
|static13_cq_industry_strength_stock_weakness_high_w0p05|train|3x|25.97%|26.53%|-12.02%|1.57|
|static13_cq_industry_strength_stock_weakness_high_w0p05|validation|2x|12.11%|-15.26%|-6.52%|0.99|
|static13_cq_industry_strength_stock_weakness_high_w0p05|validation|3x|11.27%|-16.04%|-6.52%|0.93|
|static13_cq_industry_strength_stock_weakness_high_w0p05|recent|2x|-2.28%|6.90%|-16.59%|-0.12|
|static13_cq_industry_strength_stock_weakness_high_w0p05|recent|3x|-2.92%|6.27%|-16.86%|-0.17|

## 限制

- 固定 R630 的 283 只股票；F6 联合使用本地行业动量和个股相对行业动量，不使用未来价格。
- 单季利润和现金流都需要同财年连续累计值、上年同季和公告时点；任一缺失则不填零。
- F6 联合检验行业相对领涨与个股相对弱势，不扩展权重、方向、状态或参数网格。
- 只做本地历史诊断，不激活组合、不产生订单或定时任务。
