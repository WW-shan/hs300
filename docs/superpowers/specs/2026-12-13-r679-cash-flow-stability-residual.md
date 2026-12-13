# R679 经营现金流/总资产4季稳定性残差固定机制假设（设计）

## 研究问题

R661A 将 `ext_alt_hs300_cash_flow_stability_4q_low` 标为 `state_candidate`：
train/full/validation/recent K7-partial NW t 为
`1.631208 / 2.214401 / -0.512136 / 3.147188`，full coverage `0.999165`，PIT
`declared`，baseline signed mean corr `0.122746`，axis 为 `cash_quality`
（`peer_to=uf_cash_quality`）。该因子是 `state_candidate / not_validated`，
且 `candidate_eligible=false`，原因是
`same_axis_prior_component:uf_cash_quality`；它不是已验证的 state alpha。
R679 只提出一个新的固定机制假设：经营现金流/总资产 4 季稳定性反向（高值）在
每日 `rank(core_score)` 残差化后，是否能在 K7/R659A equal p10/c3 基线上提供
成本后 train 收益增量。

R679 不继承、验证或晋升 R661A 的 posthoc state 标签，不使用 validation/recent
回选。R679 与 `uf_cash_quality` 同轴，不是独立确认样本；raw/residual 日均 rank
相关必须从实际物化面板披露。

## 固定实验

- 因子：`ext_alt_hs300_cash_flow_stability_4q_low`，方向 `high`，模式
  `rank-core-residual`，权重 `0.05`。
- residual：每日 high percentile rank 对 `rank(core_score)` 带截距 OLS，残差再
  high percentile；最小横截面 30。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score。
- 控制：R673 equal 的 12 条已保存 manifest，确定性非证据 replay。
- 候选：12 条新正式历史 run（F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent
  2x/3x）。
- 执行：equal p10/c3、top20、industry cap3、hold60、stop -0.12、trailing none、
  open_t+1、最大敞口 1.0、无杠杆。
- 固定 283 当前成分池，`hs300=False`，历史只读截至 `2026-11-05`；不联网、不
  采集、不创建定时任务、不生成订单/纸面目标/active。

缺失、NaN、非有限值不填零；候选缺失时同时跳过分子和分母。R661A 的 state 标签
只作为血缘披露，且必须如实记录 `candidate_eligible=false` 与
`same_axis_prior_component:uf_cash_quality`；R679 是新的 mechanism hypothesis，
raw/residual 相关必须披露。

## 选择与确认

train F1/F2/F3 2x candidate-minus-control 只要求平均增量年化超额 >0 且三折复合
增量收益 >0；缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度、单月/单窗只披露，不单独否决。无 winner 时 `selected_variant=null`，
validation 不进入确认。

有 winner 时 validation 只确认 selected 绝对年化超额和相对控制增量同时 >0；
recent 只披露。无 winner 停止 cash-flow-stability 同轴，不扩 raw、low、0.10、
blend、state gate、期限或权重网格。

## 复用边界

R679 只做薄编排，复用 R677A 已稳定的 K7 prepared、formal guard、control replay、
runtime adapter、parameter artifact 和 publisher 链；不修改 R678/R677/R677A 的
冻结 runner、prereg、result 或 attempt，不新建另一套回测/评分/因子库。若 runtime
adapter 再次暴露问题，保留 attempt 并以新版本修复，不伪造结果。
