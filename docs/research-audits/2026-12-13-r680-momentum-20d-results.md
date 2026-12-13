# R680 20日动量低向反转机制检验审计

## 范围与结论

R680 检验固定候选 `momentum_20d direction=low raw weight=0.05` 是否能在
K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R661A 将其标为
`state_candidate / not_validated`、`candidate_eligible=true`、
`candidate_decision=weak_diagnostic`（`candidate_cap_reached`），axis 为空，
PIT `not_applicable`、未来数据状态 `clear`。R680 是新的预先声明机制假设，
direction 来自 R661A 的 train-only `selected_orientation=train_raw_ic`
（selected_sign=-1），不继承、验证或晋升该 posthoc state 标签。

- result SHA-256：`05fad9003041a34e9efa03494d2112e13cddb5863d69a3cd205f3dc6610f4a73`
- preregistration SHA-256：`e574ef6dac3d0dcfed6d9819e653d1b474e1f3483f061a1b713c8bc8fc57174a`
- ledger：`lr_c06e6955d5ea87fd9b00f28e`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 raw 语义

- full research coverage：`1.000000`
- 研究窗口最低 coverage：`1.000000`（全部窗口）
- panel-wide coverage：`0.989165`（含窗口前 warm-up 行，仅披露）
- 评分：每日 `momentum_20d` 的低向百分位 rank；缺失保持空值，不填零
- R661A `max_abs_candidate_corr=0.564731`，axis 为空；不是独立确认样本的替代

## R680 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| momentum_20d low raw 0.05 | 20.1963% | 19.8936% | 1.3186 | 1.2303 | -14.8528% | 1.3598 |

full 2x 候选相对控制年化收益增量 `-1.973775pp`、超额增量 `-1.993104pp`，
MDD 恶化 `1.645546pp`。train F1/F2/F3 2x：

- 平均增量年化超额：`-1.065215pp`
- 复合增量收益：`-3.657209%`
- F1/F2/F3 增量年化超额：`+0.996300pp / +2.685200pp / -6.877100pp`
- F1/F2/F3 增量 Sharpe：`+0.3022 / +1.1950 / -1.7428`
- 最差折 MDD：`-12.1500%`；平均增量 Sharpe：`-0.0819`

因此两项 train 收益资格均不成立，`selected_variant=null`，validation 不进入确认。
F1/F2 的正值不能抵消 F3 的显著负值；单窗/单月/Sharpe/MDD 也不作为否决理由。
validation 与 recent 仅作诊断披露，不参与选择或回选。

## 处置

- 停止 momentum_20d 同轴：不扩 residual、high、0.10、blend、state gate、期限或
  权重网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R661A 的 `state_candidate / not_validated` 与 `weak_diagnostic` 只作血缘披露；
  `max_abs_candidate_corr=0.564731` 继续作为相关风险披露。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。
