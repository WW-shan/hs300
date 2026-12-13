# R684 经营现金流/净利润高向残差机制检验审计

## 范围与结论

R684 检验固定候选 `ocf_ni direction=high rank-core-residual weight=0.05` 是否能在
K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R661A 将其标为
`state_candidate / not_validated`、`candidate_eligible=false`（同轴
`uf_cash_quality`）、`candidate_decision=null`，PIT `verified`、future-data
`clear`。R684 是新的预先声明机制假设，direction=high 为 declared_high，不继承、
验证或晋升 R661A 的 posthoc state 标签；与 `uf_cash_quality`/K7 cash-quality
同轴，不是独立确认样本。

- result SHA-256：`6911a65f1a690efc128cf88bd44578da5c2b755d10f2887767d4fd4e984c2398`
- preregistration SHA-256：`4e6b4a3be537cd1a77b77a068bce757f2f32e141c9f71c5e00b778608dae1049`
- ledger：`lr_6ce7dc41bd37634255af4a05`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 residual

- full research coverage：`0.937538`
- 研究窗口 candidate coverage：f1 `0.938327`、f2 `0.935157`、f3 `0.946146`、
  full `0.937538`、train `0.940059`、validation `0.934227`、recent `0.933582`
- coverage-limited，missing 保持 null，不填零
- raw/residual 日均 rank 相关：`0.986527`（n_dates=1093）
- residual 为每日 candidate high percentile rank 对 `rank(core_score)` 带截距 OLS，
  再取残差 high percentile；高相关说明残差化仍保留大部分原始信息

## R684 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| ocf_ni high residual 0.05 | 23.9382% | 23.6712% | 1.5231 | 1.4981 | -13.4142% | 1.7845 |

full 2x 候选相对控制年化收益增量 `+1.768153pp`、超额增量 `+1.784494pp`、Sharpe
提升 `+0.116490`，MDD 恶化 `-0.207017pp`。train F1/F2/F3 2x：

- 平均增量年化超额：`-4.863931pp`
- 复合增量收益：`-18.458722%`
- F1/F2/F3 增量年化超额：`+0.388063pp / -0.179629pp / -14.800227pp`
- F1/F2/F3 增量总收益：`+0.23% / -0.17% / -14.03%`
- F1/F2/F3 增量 Sharpe：`+0.0973 / -0.1265 / -2.1929`
- 最差折 MDD：`-12.6400%`

两项 train 收益资格均不成立，`selected_variant=null`，validation 不进入确认。
full 的收益和 Sharpe 改善不能覆盖 train F2/F3 的负增量；单窗、单月、Sharpe、
MDD 只作披露。

## R683 血亲与 prior negative

R683 accrual 是 train winner、validation `not_confirmed` 的 prior watch
candidate；R683 result JSON 的静态 `No winner stops...` 文案已被
`r683_result_label_amendment_2026-12-13.json`（ledger
`lr_217edc866646071b44107f4e`）澄清。R684 不把 R683 当作 negative 或 no-winner
证据，也未复制该静态文案。

## 处置

- 停止 ocf_ni 同轴：不扩 raw/low/0.10/blend/state gate/horizon/weight 网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R661A 的 `state_candidate / not_validated`、`candidate_eligible=false`、
  `candidate_decision=null` 与 K7 cash-quality 同轴关系只作血缘披露。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。
