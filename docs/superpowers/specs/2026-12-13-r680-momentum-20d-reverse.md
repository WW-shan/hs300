# R680 20日动量低位反转固定机制假设（设计）

## 研究问题

R661A 将 `momentum_20d` 标为 `state_candidate`：
train/full/validation/recent K7-partial NW t 为
`1.546657 / 1.273240 / -0.043188 / 0.187432`，full/train/validation/recent
coverage 均为 `1.0`，PIT `not_applicable`，future-data `clear`，
baseline signed/abs mean corr 均为 `0.002799`，`max_abs_candidate_corr=0.564731`，
axis 为空（无 peer_to）。R661A 同时给出 `candidate_eligible=true`、
`candidate_decision=weak_diagnostic`、`candidate_decision_reason=candidate_cap_reached`、
`state_alpha_status=not_validated`，因此它只是 posthoc state candidate，不是已验证的
state alpha。

R680 只提出一个新的固定机制假设：20 日动量低（短期弱势反转）在 K7/R659A equal
p10/c3 基线上是否提供成本后 train 收益增量。`direction=low` 来自 R661A 的
train-only selected orientation（`train_raw_ic`），不是 validation/recent 回选；
validation `-0.043188` 与 recent `0.187432` 仅作披露。R680 不继承、验证或晋升
R661A 的 posthoc state 标签。R661A 无同轴 peer；`max_abs_candidate_corr=0.564731`
是与已有候选的最大相关，不能视为独立确认。

## 固定实验

- 因子：`momentum_20d`，方向 `low`，模式 `raw`，权重 `0.05`。
- 候选评分：每日 low-direction percentile rank；缺失、NaN、非有限值保持 null，
  不填零；最小横截面沿用既有 rank 管道（30）。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score。
- 控制：R673 equal 的 12 条已保存 manifest，确定性非证据 replay。
- 候选：12 条新正式历史 run（F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent
  2x/3x）。
- 执行：equal p10/c3、top20、industry cap3、hold60、stop -0.12、trailing none、
  open_t+1、最大敞口 1.0、无杠杆。
- 固定 283 当前成分池，`hs300=False`，历史只读截至 `2026-11-05`；不联网、不
  采集、不创建定时任务、不生成订单/纸面目标/active。

## 选择与确认

train F1/F2/F3 2x candidate-minus-control 只要求平均增量年化超额 >0 且三折复合
增量收益 >0；缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度、单月/单窗只披露，不单独否决。无 winner 时 `selected_variant=null`，
validation 不进入确认。

有 winner 时 validation 只确认 selected 绝对年化超额和相对控制增量同时 >0；
recent 只披露。无 winner 停止 `momentum_20d` 同轴，不扩 residual、high、0.10、
blend、state gate、期限或权重网格。

## 复用边界

R680 只做薄编排，复用 R679 已稳定的发布链、event-sparse fail-closed loader、
parameter artifact、publisher、audit 语义与 R675 的 raw `candidate_rank_frame` /
`_materialize_candidate_scores` 评分链；不修改 R679/R678/R677A/R676 的冻结
runner、prereg、result 或 attempt，不新建另一套回测/评分/因子库。若 runtime
adapter 再次暴露问题，保留 attempt 并以新版本修复，不伪造结果。
