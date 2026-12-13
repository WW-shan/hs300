# R682 成交额对数低向残差机制检验审计

## 范围与结论

R682 检验固定候选 `log_amount direction=low rank-core-residual weight=0.05` 是否
能在 K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R661A 将其标为
`state_candidate / not_validated`、`candidate_eligible=false`（同轴
`uf_low_amount`）、`candidate_decision=null`，PIT `not_applicable`、future-data
`clear`。R682 是新的预先声明机制假设，direction=low 来自 train-only
`train_raw_ic`，不继承、验证或晋升 R661A 的 posthoc state 标签；与
`uf_low_amount`/R652A low_amount 轴同轴，不是独立确认样本。

- result SHA-256：`132f1d3cea6ca22061e879a9630da77483f76132494d4d953d1284c77ee5ceb5`
- preregistration SHA-256：`9d38c8c7f1e6e1a0431e80f09629036ec837869264ce57458917da1d4c64717e`
- ledger：`lr_81b052f072ae109f698f5bde`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 residual

- full research coverage：`1.000000`；所有窗口 coverage 均为 `1.0`
- 缺失、NaN、非有限值保持 null，不填零
- raw/residual 日均 rank 相关：`0.935468`（n_dates=1900）
- residual 为每日 candidate low percentile rank 对 `rank(core_score)` 带截距 OLS，
  再取残差 high percentile；高相关说明残差化仍保留大部分原始信息

## R682 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| log_amount low residual 0.05 | 20.3414% | 20.0402% | 1.3116 | 1.2339 | -12.7979% | 1.5894 |

full 2x 候选相对控制年化收益增量 `-1.828674pp`、超额增量 `-1.846540pp`，MDD
改善 `0.409282pp`。train F1/F2/F3 2x：

- 平均增量年化超额：`-3.287202pp`
- 复合增量收益：`-12.879938%`
- F1/F2/F3 增量年化超额：`+1.893480pp / +0.834892pp / -12.589978pp`
- F1/F2/F3 增量总收益：`+1.12% / +0.79% / -11.93%`
- F1/F2/F3 增量 Sharpe：`+0.4324 / +0.2898 / -2.6718`
- 最差折 MDD：`-12.4300%`

两项 train 收益资格均不成立，`selected_variant=null`，validation 不进入确认。
F1/F2 的正值不能抵消 F3 的显著负值；MDD 的小幅改善不构成独立晋升理由。单窗、
单月、Sharpe、MDD 均只作披露。

## 处置

- 停止 log_amount/low_amount 同轴：不扩 raw、high、0.10、blend、state gate、
  期限或权重网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R661A 的 `state_candidate / not_validated`、`candidate_eligible=false`、
  `candidate_decision=null` 与 R652A 的 low_amount 轴负知识只作血缘披露。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。
