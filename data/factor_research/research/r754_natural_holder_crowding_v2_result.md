# R754 前十流通股东自然人持股拥挤变化

相邻完整季度前十名流通股东中 holder_type=自然人股 的 free_float_ratio 合计之差；较晚公告日后的首个项目交易日可见，低向 0.05，缺值保持 R714 对照分。

训练平均年化超额差 +0.0803%，复合收益差 -0.1688%；训练资格：`False`；验证状态：`not_run`。

|组合|窗口|成本|年化收益|年化超额|最大回撤|Sharpe|Sortino|Calmar|盈亏比|利润因子|胜率|
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|static13_cq|f1|2x|21.45%|27.33%|-5.83%|1.55|2.52|3.68|unknown|4.37|68.75%|
|static13_cq|f2|2x|8.88%|21.27%|-10.18%|0.75|1.17|0.87|unknown|1.96|59.52%|
|static13_cq|f3|2x|46.24%|29.30%|-9.88%|2.09|3.54|4.68|unknown|3.71|64.58%|
|static13_cq|full|2x|19.11%|18.79%|-15.59%|1.28|2.02|1.23|unknown|2.62|61.54%|
|static13_cq|full|3x|18.35%|18.02%|-16.06%|1.24|1.94|1.14|unknown|2.52|61.54%|
|static13_cq|full|5x|16.92%|16.58%|-16.92%|1.15|1.80|1.00|unknown|2.36|60.51%|
|static13_cq|train|2x|30.07%|30.61%|-11.12%|1.78|3.02|2.71|unknown|4.49|65.81%|
|static13_cq|train|3x|29.27%|29.81%|-11.24%|1.74|2.95|2.61|unknown|4.32|65.81%|
|static13_cq|validation|2x|12.11%|-15.26%|-6.52%|0.99|1.32|1.86|unknown|1.86|52.50%|
|static13_cq|validation|3x|11.27%|-16.04%|-6.52%|0.93|1.23|1.73|unknown|1.78|52.50%|
|static13_cq|recent|2x|-1.99%|7.19%|-16.59%|-0.10|-0.14|-0.12|unknown|0.87|45.10%|
|static13_cq|recent|3x|-2.63%|6.55%|-16.86%|-0.15|-0.21|-0.16|unknown|0.83|45.10%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|f1|2x|22.30%|28.20%|-5.63%|1.61|2.63|3.96|unknown|5.02|68.75%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|f2|2x|8.25%|20.64%|-10.20%|0.71|1.10|0.81|unknown|1.90|59.52%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|f3|2x|46.24%|29.30%|-9.88%|2.09|3.54|4.68|unknown|3.71|64.58%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|full|2x|15.74%|15.39%|-18.53%|1.07|1.63|0.85|unknown|2.16|58.67%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|full|3x|15.00%|14.64%|-19.03%|1.03|1.56|0.79|unknown|2.08|58.16%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|full|5x|13.59%|13.21%|-19.90%|0.94|1.42|0.68|unknown|1.95|55.61%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|train|2x|28.15%|28.70%|-11.63%|1.66|2.68|2.42|unknown|4.39|64.66%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|train|3x|27.35%|27.89%|-11.72%|1.62|2.61|2.33|unknown|4.21|64.66%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|validation|2x|12.11%|-15.26%|-6.52%|0.99|1.32|1.86|unknown|1.86|52.50%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|validation|3x|11.27%|-16.04%|-6.52%|0.93|1.23|1.73|unknown|1.78|52.50%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|recent|2x|-1.99%|7.19%|-16.59%|-0.10|-0.14|-0.12|unknown|0.87|45.10%|
|static13_cq_natural_holder_ratio_chg_low_w0p05|recent|3x|-2.63%|6.55%|-16.86%|-0.15|-0.21|-0.16|unknown|0.83|45.10%|

## 限制

- 固定 R630 的 283 只股票；R87 股东名单是本地查询日重建代理，公告日不能证明供应商原始发布时间。
- 前十名名单会截断自然人身份，股东更名、名义持有人、类别口径变化和第十名边界变化未被消除。
- 只配对相邻完整季度；公告缺失、报告不完整或季度断档保持 null，不填零、不跨季沿用。
- 只测试固定的自然人类别占比变化和低向 0.05，不扩展其他投资者类别、窗口、方向或权重网格。
- 仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。
