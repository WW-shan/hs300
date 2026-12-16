# R753 核心因子权重结构

固定 R714 当前对照与两个训练贡献推导的权重结构；共 36 条正式路径，不按验证或全期回选。

|方案|窗口|成本|年化差|超额差|回撤差|Sharpe差|
|---|---|---|---:|---:|---:|---:|
|two_train_positive_high|f1|2x|-5.18%|-5.31%|-0.83%|-0.33|
|two_train_positive_high|f2|2x|-2.27%|-2.29%|-1.97%|-0.18|
|two_train_positive_high|f3|2x|-2.05%|-2.05%|-0.69%|-0.11|
|two_train_positive_high|full|2x|-4.16%|-4.21%|-2.60%|-0.25|
|two_train_positive_high|full|3x|-4.13%|-4.17%|-2.53%|-0.25|
|two_train_positive_high|full|5x|-4.15%|-4.20%|-2.58%|-0.25|
|two_train_positive_high|train|2x|-5.16%|-5.13%|-2.27%|-0.26|
|two_train_positive_high|train|3x|-5.14%|-5.12%|-2.35%|-0.26|
|two_train_positive_high|validation|2x|+0.95%|+0.88%|+0.00%|+0.06|
|two_train_positive_high|validation|3x|+0.93%|+0.86%|+0.00%|+0.06|
|two_train_positive_high|recent|2x|+0.33%|+0.33%|+0.00%|+0.03|
|two_train_positive_high|recent|3x|+0.30%|+0.30%|+0.00%|+0.03|
|holder_qoq_low_only|f1|2x|+0.97%|+0.99%|+0.26%|+0.02|
|holder_qoq_low_only|f2|2x|-0.43%|-0.43%|+0.33%|-0.03|
|holder_qoq_low_only|f3|2x|+6.73%|+6.73%|+0.03%|+0.10|
|holder_qoq_low_only|full|2x|-0.63%|-0.64%|+3.23%|-0.04|
|holder_qoq_low_only|full|3x|-0.60%|-0.61%|+3.27%|-0.04|
|holder_qoq_low_only|full|5x|-0.65%|-0.65%|+3.24%|-0.04|
|holder_qoq_low_only|train|2x|-2.25%|-2.24%|-0.60%|-0.12|
|holder_qoq_low_only|train|3x|-2.22%|-2.21%|-0.65%|-0.12|
|holder_qoq_low_only|validation|2x|-2.84%|-2.65%|+0.24%|-0.18|
|holder_qoq_low_only|validation|3x|-2.77%|-2.58%|+0.24%|-0.18|
|holder_qoq_low_only|recent|2x|-1.31%|-1.32%|-0.79%|-0.11|
|holder_qoq_low_only|recent|3x|-1.36%|-1.37%|-0.79%|-0.11|

## 限制

- 固定 R630 的 283 只股票；训练三折结果被用于固定权重方案，验证期、近期和全期不得回选。
- 权重只改变核心因子在有效核心中的相对权重，现金质量仍按 0.25 对加权核心残差化；不是孤立因果效应。
- 高权重只提升 R715 训练平均剔除差为正的一项，低权重只降低两项最负项；不扩展随机权重网格。
- 只做本地历史诊断，不激活组合、不生成订单或定时任务。
