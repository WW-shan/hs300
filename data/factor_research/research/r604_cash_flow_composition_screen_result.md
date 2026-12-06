# R604 现金流构成新因子家族统计筛查

> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalists 只代表可以进入后续独立轮次的候选线索。
> R604 按 R604 可行性预研笔记冻结的 3 个候选、5 日主口径、stable7 80/20 增量口径和 BH family 执行。

## 基线与数据完整性

- stable7：`amount_level`, `bollinger_width`, `dividend_yield_quantile`, `fund_holding_ratio_absolute`, `max_return`, `turnover_level`, `vol_of_vol`
- 基线覆盖行：380,443
- 价格 panel：338,017 行 / 1,414 个交易日 / 301 个 symbol；因 159/460 个历史成员缺少干净价格历史，因子评估 panel 为 272,893 行 / 1,093 个交易日 / 301 个 symbol
- 最终结论：`rejected`

## 候选结果

| 候选 | 覆盖 | valid dates | 中位横截面 | train IC | train NW20 单侧 p | validation IC | recent IC | 增量 IC | 增量 p | q | 原始 q | R578-13 最大相关 | stable7 相关 | 中性 train IC | 中性 validation IC | 筛选 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r604_cash_flow_mix` | 98.49% | 1092 | 247.0 | 0.007458 | 0.15420334 | 0.019132 | 0.046674 | -0.002581 | 0.26074022 | 0.78222066 | 0.15420334 | 0.102699 | 0.005662 | 0.013976 | 0.018809 | reject |
| `cf_r604_financing_flow_share_low` | 98.49% | 1092 | 247.0 | 0.017555 | 0.00124297 | 0.021441 | 0.027461 | 7.8e-05 | 0.9716143 | 0.9716143 | 0.00372891 | 0.055245 | 0.036774 | 0.013004 | 0.006247 | reject |
| `cf_r604_ocfps_yield_ttm` | 99.14% | 1089 | 248.0 | 0.042383 | 0.00265032 | -0.004594 | 0.061062 | 0.001673 | 0.54726859 | 0.82090289 | 0.00397548 | 0.424496 | 0.342601 | 0.031045 | 0.001334 | reject |

## 入选、数据缺口与负知识

- finalists：无
- data gaps：无
- rejected：cf_r604_cash_flow_mix, cf_r604_financing_flow_share_low, cf_r604_ocfps_yield_ttm

### 覆盖率与 notes 预估的偏差

| 候选 | notes 预估 | 实测 | 偏差 |
| --- | ---: | ---: | ---: |
| `cf_r604_cash_flow_mix` | 0.9848 | 0.9849 | +0.0001 |
| `cf_r604_financing_flow_share_low` | 0.9848 | 0.9849 | +0.0001 |
| `cf_r604_ocfps_yield_ttm` | 0.8251 | 0.9914 | +0.1663 |

## 负知识

- cf_r604_cash_flow_mix: incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20
- cf_r604_financing_flow_share_low: incremental_nw_p_le_0_20, fdr_q_le_0_20
- cf_r604_ocfps_yield_ttm: validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20

## 边界

- R604 is a statistical factor screen, not a portfolio return, drawdown, Sharpe or trading conclusion.
- The statistical_screen contract can only return admitted_for_research/rejected/data_gap; the research upper bound is watch_only and portfolio validation requires an independent round.
- Financial statements are current snapshots with restatement risk; announce_date is normalised by the project statutory-deadline fallback and strict T+1 gate.
- r526 membership and industry are reconstructed research inputs, not provider publication vintages.
- The evaluation cross-section contains 422 symbols with clean K-line history out of 460 r526 ever-members; survivorship remains explicit.
- The 2022 warm-up period has lower financial coverage for OCFPS and is reported rather than backfilled.
- No active version, orders, paper target, leverage or production configuration is produced.

## 结论上限

- R604 是 statistical_screen；即使结果通过，也只能进入后续独立轮次，不能直接组合、下单或生产启用。
- `active_version=null`，不生成订单、纸面目标或生产配置。
