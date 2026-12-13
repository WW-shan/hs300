# R678 分析师评级变化残差机制检验审计

## 范围与结论

R678 检验固定候选
`ext_alt_hs300_analyst_rating_change_20d direction=high rank-core-residual weight=0.05`
是否能在 K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R661A 将其标为
`state_candidate / not_validated`，axis 为 `analyst_rating`，PIT `declared`；
R678 将其作为新的预先声明机制假设，不继承或验证该 posthoc state 标签。

- result SHA-256：`6a84e1d026dee02ea3bd668cf377c14469f0df3a007084014f1c9dfe4242bb40`
- preregistration SHA-256：`c305d37aa804f2685a0a5a7e20f469bb05298c209c8480514942d82681350b6b`
- ledger：`lr_29d3efa6600517ba593eafac`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 residual

- full research coverage：`0.995155`
- 研究窗口最低 coverage：`0.983145`（F1），event-sparse floor `0.98`
- panel-wide coverage：`0.694582`；窗口前日期保持缺失，不填零
- raw/residual 日均 rank 相关：`0.380503`
- residual 有效日期：`1313`；587 个日期横截面不足，保持空值

residual 为每日 candidate high percentile rank 对 `rank(core_score)` 带截距 OLS，
再取残差 high percentile。R672 helper 的历史算法标识含 `low_rank` 字样，但 R678
通过显式 direction 绑定确认实际候选方向为 `high`。

## R678 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| analyst rating residual 0.05 | 22.7519% | 22.4740% | 1.4247 | 1.3904 | -12.8802% | 1.7664 |

full 2x 候选相对控制年化收益增量 `+0.581812pp`、超额增量 `+0.587287pp`，
MDD 改善 `0.327022pp`。但 train F1/F2/F3 2x：

- 平均增量年化超额：`-2.158220pp`
- 复合增量收益：`-8.342119%`
- F1/F2/F3 增量年化超额：`-0.219161pp / -1.204358pp / -5.051140pp`
- F1/F2/F3 增量 Sharpe：`-0.0986 / -0.7153 / -1.4777`

因此两项 train 收益资格均不成立，`selected_variant=null`，validation 不进入确认。
full 的改善不能反过来覆盖 train 选择；它只作风险画像披露。validation 诊断候选
绝对超额 `-3.933476%`，仍为负；recent 候选超额约 `8.571239%`，低于 control。

## 处置

- 停止 analyst rating 同轴：不扩 raw、low、0.10、blend、state gate、期限或权重
  网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R661A 的 `state_candidate / not_validated` 只作血缘；R678 不继承、不验证、不晋升。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。
