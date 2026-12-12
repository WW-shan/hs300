# R676 量价相关残差固定机制假设（设计）

## 研究问题与边界

R661A 将 `vol_price_corr_20d` 标为 `state_candidate / not_validated`：train partial
NW t 为 `2.759537`，但 validation partial NW t 为 `-0.477092`，且它是 posthoc
标签，不能直接当作普通固定权重候选。R676 只提出一个新的、可证伪的机制假设：
在每日 `rank(core_score)` 上做残差化后，20 日量价相关的低方向是否仍能提供 K7
之外的成本后组合增量。R676 不继承、不验证、不晋升原 posthoc state 标签。

只使用截至 `2026-11-05` 的本地历史数据和 R661A 固定 283 只；`hs300=False`，
继续披露当前成分池的幸存者/选择偏差。无联网、同步、向前采集、定时任务、订单、
纸面目标或 active 版本。沿用现有评分、回测、因子集、证据发布链，不新建工作台。

## 冻结对象与血缘

- 唯一候选：`vol_price_corr_20d`，方向 `low`，模式 `rank-core-residual`，权重
  `0.05`，定义指纹
  `sha256:518efbfce9150466c386288ddb537b00001d672e541ae662276349ab251d9817`。
- R661A full coverage `1.0`，future data clear，lookahead static/prefix audit
  通过；validation t 只作血缘披露，不参与本轮选择。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score，字段
  `r657_k7_cq_w0p25_source_score`。
- R661A 的 same-axis peer 是 `cf_volume_price_structure`；本候选只声明为新的
  残差机制假设，不宣称独立新经济轴或已验证状态 alpha。

## 固定评分与执行预算

| 项目 | 固定值 |
| --- | --- |
| 候选 | `vol_price_corr_20d low rank-core-residual 0.05` |
| residual | 每日 low percentile rank 对 `rank(core_score)` 带截距 OLS，残差再 high percentile |
| 最小横截面 | 30 |
| 控制 | R673 equal 的 12 条已保存 manifest，确定性非证据 replay |
| 候选 | 12 条新正式 run（F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent 2x/3x） |
| 执行 | equal p10/c3、top20、industry cap3、hold60、stop -0.12、trailing none、open_t+1、最大敞口 1.0、无杠杆 |

缺失、NaN、非有限值保持缺失；候选缺失时同时跳过评分分子和分母，不填零。真实
源 0 不是缺失。`direction=low` 只反向 rank，不是负股票权重、做空或杠杆。不测试
raw、high、0.10、blend、state gate、期限或权重网格。

本样本 raw 与 residual 的日度 rank 相关均值约为 `0.977`；residual 不是独立确认
样本，可能仍大量继承 raw 因子行为，结果必须披露。

## 选择与确认

train F1/F2/F3 2x 候选减控制只要求：平均增量年化超额严格大于 0，且三折复合增量
收益严格大于 0。缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度和单月/单窗表现只披露，不作独立否决。无 winner 时 `selected_variant=null`，
不能从负收益点中选“最不差”。

validation 只确认选中候选绝对年化超额和 candidate-minus-control 增量同时为正；
recent 只披露，不参与选择或回选。无 winner 时 validation 状态为
`not_run_as_confirmation`，但已运行的诊断网格仍完整披露。

## 停止线

若 train 两项收益增量不成立，记录负知识并停止该残差机制，不扩 raw/high/0.10/
blend/state 后缀。若 validation 确认，也只保留为历史诊断，不直接 active、生产、
订单或纸面目标；后续进入独立确认或机制归因。
