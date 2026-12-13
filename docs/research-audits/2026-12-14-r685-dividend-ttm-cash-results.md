# R685 每股现金分红 TTM 低向残差机制检验审计

## 范围与结论

R685 检验固定候选 `ext_alt_hs300_dividend_ttm_cash direction=low
rank-core-residual weight=0.05` 是否能在 K7/R659A equal p10/c3 基线上提供成本后
train 收益增量。R661A 将其标为 `state_candidate / not_validated`、
`candidate_eligible=true`、`weak_diagnostic`（`candidate_cap_reached`），PIT
`verified`、future-data `clear`。R685 是新的预先声明机制假设，direction=low 为
train-only reversed orientation（相对 declared_high），不继承、验证或晋升
R661A 的 posthoc state 标签。

- result SHA-256：`ea605fe5b512369130ae6ce5852ce904bd66f4184afb470dd909bda30afb34ab`
- preregistration SHA-256：`a70442e0d4652db2ef9a6647afbe4dbd80db88829d98e5bd048d0e9ad3efac17`
- ledger：`lr_d4859b9c0757e264d98ab96b`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 residual

- full research coverage：`0.945613`
- candidate coverage：f1 `0.936547`、f2 `0.942417`、f3 `0.942769`、
  full `0.945613`、train `0.941057`、validation `0.955720`、recent `0.949789`
- coverage-limited，missing 保持 null，不填零
- raw/residual 日均 rank 相关：`0.979189`（n_dates=1900）
- residual 为每日 candidate low percentile rank 对 `rank(core_score)` 带截距 OLS，
  再取残差 high percentile；高相关说明残差化仍保留大部分原始信息

## 股息家族 prior negative

R581 untested factor screen 将 `ext_alt_hs300_dividend_ttm_cash` 归入 rejected
股息家族；R634A core orthogonality screen 记录其与 `dividend_yield` 的 train 最大
绝对相关约 `0.559251`；R663C candidate review 也保留了该家族的 prior negative。
R685 已硬绑定 R581/R634A 的 result/prereg/runner 哈希，并在 known limits 中披露
`max_abs_candidate_corr=0.018694` 与 baseline signed corr `0.153215`；因此本轮
不是完全独立的股息新轴。

## R685 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| dividend_ttm_cash low residual 0.05 | 21.5854% | 21.2965% | 1.3825 | 1.3240 | -12.4660% | 1.7315 |

full 2x 候选相对控制年化收益增量 `-0.584669pp`、超额增量 `-0.590271pp`，MDD
改善 `0.741168pp`。train F1/F2/F3 2x：

- 平均增量年化超额：`-4.769592pp`
- 复合增量收益：`-18.681380%`
- F1/F2/F3 增量年化超额：`+1.182309pp / -1.785228pp / -13.705857pp`
- F1/F2/F3 增量总收益：`+0.70% / -1.69% / -12.99%`
- F1/F2/F3 增量 Sharpe：`+0.3588 / -0.4926 / -2.2497`
- 最差折 MDD：`-12.2300%`

两项 train 收益资格均不成立，`selected_variant=null`，validation 不进入确认。
F1 的正值不能抵消 F2/F3 的负增量；MDD 的小幅改善不构成独立晋升理由。单窗、
单月、Sharpe、MDD 只作披露。

## 处置

- 停止 dividend_ttm_cash/股息水平轴：不扩 raw/high/0.10/blend/state gate/horizon/
  weight 网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R661A 的 `state_candidate / not_validated`、`candidate_eligible=true`、
  `weak_diagnostic` 与股息家族 prior negative 只作血缘披露。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。
