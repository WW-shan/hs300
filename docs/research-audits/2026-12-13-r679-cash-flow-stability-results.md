# R679 经营现金流/总资产4季稳定性残差机制检验审计

## 范围与结论

R679 检验固定候选
`ext_alt_hs300_cash_flow_stability_4q_low direction=high rank-core-residual weight=0.05`
是否能在 K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R661A 将其标为
`state_candidate / not_validated`，axis 为 `cash_quality`（`peer_to=uf_cash_quality`），
PIT `declared`，但因 `same_axis_prior_component:uf_cash_quality` 而
`candidate_eligible=false`。R679 将其作为新的预先声明机制假设，不继承、验证或
晋升该 posthoc state 标签；与 `uf_cash_quality` 同轴，不是独立确认样本。

- result SHA-256：`ecea81da263aac8af9994e4f7b38cfd1985396ce8e06d8b7616835ccec321d26`
- preregistration SHA-256：`28a1777b9072c9e296e737ce0b2bd0d316968e8ac1f164308748ee77eb843c01`
- ledger：`lr_0fd547ffe1be692cf54d9db9`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 residual

- full research coverage：`0.999165`
- 研究窗口最低 coverage：`0.994467`（F1），event-sparse floor `0.98`
- panel-wide coverage：`0.591033`；窗口前日期保持缺失，不填零
- raw/residual 日均 rank 相关：`0.991096`（n_dates=1093）
- residual 有效日期：`1093`；807 个日期横截面不足，保持空值

residual 为每日 candidate high percentile rank 对 `rank(core_score)` 带截距 OLS，
再取残差 high percentile。raw/residual 高度相关说明残差化几乎保留了原始因子
信息，不能视为独立因子；本轮只按固定机制假设检验其组合增量。

## R679 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| cash-flow-stability residual 0.05 | 16.4013% | 16.0579% | 1.0976 | 1.0042 | -16.5373% | 0.9918 |

full 2x 候选相对控制年化收益增量 `-5.768749pp`、超额增量 `-5.828862pp`，
MDD 恶化 `3.330116pp`。train F1/F2/F3 2x：

- 平均增量年化超额：`-0.813568pp`
- 复合增量收益：`-2.852624%`
- F1/F2/F3 增量年化超额：`-2.135521pp / -1.236045pp / +0.930862pp`
- F1/F2/F3 增量 Sharpe：`-0.7748 / -0.7477 / +0.2944`

因此两项 train 收益资格均不成立，`selected_variant=null`，validation 不进入确认。
validation 诊断候选绝对超额 `-3.8650%`、相对控制 `+1.0324pp`；recent 候选绝对
超额约 `8.2244%`、相对控制 `-1.3512pp`，均只作披露。full 的负增量不能由 F3 的
单折正值抵消；单窗/单月/Sharpe/MDD 也不作为否决理由。

## 处置

- 停止 cash-flow-stability 同轴：不扩 raw、low、0.10、blend、state gate、期限或
  权重网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R661A 的 `state_candidate / not_validated` 与 `candidate_eligible=false` 只作
  血缘披露；与 `uf_cash_quality` 同轴，不是独立确认样本。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。

## 审计修正

R679 初次静态资产台账 `research_asset_ledger_2026-12-12_v217.json` 未登记 R679
runner 的显式 conformance 分类，导致其被临时标为
`non_project_backtest_or_custom_simulation`。已在
`scripts/audit_research_conformance.py` 与
`scripts/audit_research_research_assets.py` 补充 R679 的
`diagnostic_custom_simulation` 分类，并发布
`research_asset_ledger_2026-12-12_v219.json`。v217 保留为历史快照，v219 为当前
权威资产台账；R679 结果与 ledger 证据本身未改变。
