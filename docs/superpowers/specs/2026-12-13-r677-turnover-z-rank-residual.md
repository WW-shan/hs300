# R677 换手率 surprise 残差固定机制假设（设计）

## 研究问题

R661A 将 `turnover_z_60d` 标为 `weak_diagnostic / candidate_cap_reached`，不是
`state_candidate`，且没有 same-axis peer。它的 train/full/validation/recent
K7-partial NW t 分别为 `1.110875 / 2.089234 / 1.205985 / 1.412696`，full coverage
`1.0`，baseline signed mean corr `0.004793`。R677 只回答一个固定机制问题：在
K7/R659A equal p10/c3 基线上，低换手 surprise 的 rank-core residual 是否提供
成本后 train 收益增量。

这是新的、预先声明的机制假设；不把 weak diagnostic 当作已验证 alpha，也不根据
validation/recent 回选方向或参数。

## 固定实验

- 因子：`turnover_z_60d`，方向 `low`，模式 `rank-core-residual`，权重 `0.05`。
- residual：每日 low percentile rank 对 `rank(core_score)` 带截距 OLS，残差再取
  high percentile；最小横截面 30。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score。
- 控制：R673 equal 的 12 条已保存 manifest，确定性非证据 replay。
- 候选：12 条新正式历史 run（F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent
  2x/3x）。
- 执行：equal p10/c3、top20、industry cap3、hold60、stop -0.12、trailing none、
  open_t+1、最大敞口 1.0、无杠杆。
- 固定 283 当前成分池，`hs300=False`，历史只读截至 `2026-11-05`；不联网、不
  采集、不创建定时任务、不生成订单/纸面目标/active。

缺失、NaN、非有限值不填零；候选缺失时同时跳过分子和分母。当前 baseline 与
`turnover_z_60d` 的相关很低，但仍披露 raw/residual 相关和与已测
`vol_trend_5_60` 的历史相关（R661A 约 0.6636），不把 residual 当作独立确认样本。

## 选择与确认

train F1/F2/F3 2x candidate-minus-control 只要求平均增量年化超额 >0 且三折复合
增量收益 >0；缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度、单月/单窗只披露，不单独否决。无 winner 时 `selected_variant=null`，
validation 不进入确认。

有 winner 时 validation 只确认 selected 绝对年化超额和相对控制增量同时 >0；
recent 只披露。无 winner 停止 `turnover_z_60d` 同轴，不扩 raw、high、0.10、
vol_trend blend、state gate、期限或权重网格。

## 复用边界

R677 只做薄编排，复用 R676V5 已验证的 K7 prepared、formal guard、control replay、
runtime adapter、parameter artifact 和 publisher 链；不修改 R676/R676V5 的冻结
runner、prereg、result 或 attempt，不新建另一套回测/评分/因子库。若 R676V5 的
runtime adapter 再次暴露问题，保留 attempt 并以新版本修复，不伪造结果。
