# R682 成交额对数低值残差固定机制假设（设计）

## 研究问题

R661A 将 `log_amount`（成交额对数）标为 `state_candidate`：
train/full/validation/recent K7-partial NW t 为
`2.877796 / 2.466478 / -0.654284 / 1.086550`，full/train/validation/recent
coverage 均为 `1.0`，PIT `not_applicable`，baseline signed mean corr
`-0.237605`（abs `0.237605`），axis 为 `low_amount`（`peer_to=uf_low_amount`）。
该因子是 `state_candidate / not_validated`，`candidate_eligible=false`，
`candidate_ineligibility_reason=same_axis_prior_component:uf_low_amount`，
`candidate_decision=null`，`candidate_decision_reason=null`；它不是已验证的
state alpha。`direction=low` 来自 train-only `train_raw_ic`（`selected_sign=-1`），
validation/recent 结果只披露，不参与回选。

R682 只提出一个新的固定机制假设：成交额低（低流动性/小规模）在每日
`rank(core_score)` 残差化后，是否能在 K7/R659A equal p10/c3 基线上提供成本后
train 收益增量。R682 不继承、验证或晋升 R661A 的 posthoc state 标签。

R682 与 `uf_low_amount` 同轴，不是独立确认样本；R652A 的 factor reuse residual
grid 已测试 low_amount 轴（prior negative knowledge），同样不是独立确认样本。
raw/residual 日均 rank 相关必须从实际物化面板披露。

## 固定实验

- 因子：`log_amount`，方向 `low`，模式 `rank-core-residual`，权重 `0.05`。
- residual：每日 low percentile rank 对 `rank(core_score)` 带截距 OLS，残差再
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
只作为血缘披露，且必须如实记录 `candidate_eligible=false`、
`candidate_decision=null` 与 `same_axis_prior_component:uf_low_amount`。

## 选择与确认

train F1/F2/F3 2x candidate-minus-control 只要求平均增量年化超额 >0 且三折复合
增量收益 >0；缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度、单月/单窗只披露，不单独否决。无 winner 时 `selected_variant=null`，
validation 不进入确认。

有 winner 时 validation 只确认 selected 绝对年化超额和相对控制增量同时 >0；
recent 只披露。无 winner 停止 log_amount 同轴，不扩 raw、high、0.10、blend、
state gate、期限或权重网格。

## 复用边界

R682 只做薄编排，复用 R677A 已稳定的 K7 prepared、formal guard、control replay、
runtime adapter、parameter artifact 和 publisher 链；不修改 R681/R680/R679/R678/
R677/R677A 的冻结 runner、prereg、result 或 attempt，不新建另一套回测/评分/因子库。
若 runtime adapter 再次暴露问题，保留 attempt 并以新版本修复，不伪造结果。
