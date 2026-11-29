# R564 资本回报 × 供给纪律 × 股东增持

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做字段覆盖和非零事件率诊断，没有计算候选 IC；本轮是未污染协议确认。

## 事件与覆盖诊断

| 字段 | 非空覆盖 | 非零事件率 | 非零/非空 | 解释 |
| --- | ---: | ---: | ---: | --- |
| `ext_alt_hs300_repurchase_event_60d` | 100.00% | 5.56% | 5.56% | zero_filled_event_indicator |
| `ext_alt_hs300_dividend_initiation_flag` | 95.70% | 6.32% | 6.32% | zero_filled_event_indicator |
| `ext_alt_hs300_block_trade_ratio_20d_low` | 100.00% | 19.58% | 19.58% | zero_filled_event_indicator |
| `ext_alt_hs300_dividend_growth_ttm` | 89.50% | 91.27% | 91.27% | continuous_score_not_event_indicator |
| `ext_alt_hs300_equity_supply_ratio_180d_low` | 100.00% | 19.54% | 19.54% | continuous_score_not_event_indicator |
| `ext_alt_hs300_net_financing_4q_low` | 80.40% | 100.00% | 100.00% | continuous_score_not_event_indicator |
| `ext_alt_hs300_holder_net_buy_ratio_90d` | 100.00% | 13.82% | 13.82% | continuous_score_not_event_indicator |
| `ext_alt_hs300_holder_net_buy_count_90d` | 100.00% | 14.31% | 14.31% | continuous_score_not_event_indicator |

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r564_block_trade_control` | 20d | 59.32% | 0.023393 | -0.031732 | 0.03502 | -0.024038 | -0.003786 | 0.52938977 | None | 0.149745 | reject |
| `cf_r564_block_trade_control` | 60d | 59.32% | 0.039405 | -0.025742 | 0.032252 | -0.025964 | -0.002318 | 0.70047163 | None | 0.145193 | reject |
| `cf_r564_capital_allocation_additive` | 20d | 72.32% | 0.014363 | -0.020996 | 0.018759 | -0.008016 | -0.002471 | 0.63421372 | 0.9561107 | 0.065782 | reject |
| `cf_r564_capital_allocation_additive` | 60d | 72.32% | 0.025583 | -0.026527 | 0.035544 | -0.003197 | -0.005216 | 0.58427703 | 0.9561107 | 0.0672 | reject |
| `cf_r564_capital_allocation_interaction` | 20d | 72.32% | 0.021626 | -0.009426 | 0.029358 | -0.000997 | -0.000854 | 0.86049963 | 0.9561107 | 0.076022 | reject |
| `cf_r564_capital_allocation_interaction` | 60d | 72.32% | 0.04751 | -0.009462 | 0.054139 | 0.011428 | 0.000259 | 0.9765393 | 0.9765393 | 0.076015 | reject |
| `cf_r564_capital_return` | 20d | 89.50% | -0.008384 | 0.012424 | -0.012713 | 0.007832 | -0.005751 | 0.27074448 | 0.6768612 | 0.127203 | reject |
| `cf_r564_capital_return` | 60d | 89.50% | -0.017743 | 0.018728 | 0.023175 | 0.014023 | -0.012157 | 0.10812064 | 0.5406032 | 0.123092 | reject |
| `cf_r564_dividend_growth_control` | 20d | 89.50% | -0.006278 | 0.012487 | -0.000473 | -0.000469 | -0.006629 | 0.20093642 | None | 0.113535 | reject |
| `cf_r564_dividend_growth_control` | 60d | 89.50% | -0.013935 | 0.013594 | 0.030361 | 0.009527 | -0.013007 | 0.08323343 | None | 0.110139 | reject |
| `cf_r564_dividend_initiation_control` | 20d | 95.70% | 0.006799 | -0.000999 | -0.028852 | 0.034356 | 0.00116 | 0.46155425 | None | 0.068322 | reject |
| `cf_r564_dividend_initiation_control` | 60d | 95.70% | -0.009369 | -0.034861 | -0.066015 | 0.065379 | -0.001629 | 0.59434813 | None | 0.068239 | reject |
| `cf_r564_equity_supply_control` | 20d | 100.00% | 0.012067 | -0.006078 | 0.016618 | 0.0193 | -0.001719 | 0.54490105 | None | 0.107932 | reject |
| `cf_r564_equity_supply_control` | 60d | 100.00% | 0.033102 | 0.005529 | 0.036981 | 0.05602 | -0.001223 | 0.78590924 | None | 0.105586 | reject |
| `cf_r564_holder_alignment_control` | 20d | 100.00% | 0.021274 | -0.005204 | 0.011796 | -0.024176 | -0.002309 | 0.21647781 | None | 0.120397 | reject |
| `cf_r564_holder_alignment_control` | 60d | 100.00% | 0.016687 | 0.009988 | -0.009572 | -0.031032 | -0.006097 | 0.0534092 | None | 0.120286 | reject |
| `cf_r564_net_financing_control` | 20d | 80.40% | 0.023997 | -0.039978 | 0.045215 | -0.011946 | -0.000768 | 0.86431786 | None | 0.119605 | reject |
| `cf_r564_net_financing_control` | 60d | 80.40% | 0.042346 | -0.064931 | 0.042152 | -0.025834 | -0.00267 | 0.78731998 | None | 0.114359 | reject |
| `cf_r564_repurchase_control` | 20d | 100.00% | -0.001522 | -0.009655 | -0.02215 | 0.031577 | 0.001516 | 0.30319992 | None | 0.080805 | reject |
| `cf_r564_repurchase_control` | 60d | 100.00% | -0.013458 | 0.018126 | 0.018549 | 0.004765 | -0.000207 | 0.9001115 | None | 0.079155 | reject |
| `cf_r564_shareholder_alignment` | 20d | 100.00% | 0.021275 | -0.00521 | 0.011771 | -0.024056 | -0.002307 | 0.21678073 | 0.6768612 | 0.120402 | reject |
| `cf_r564_shareholder_alignment` | 60d | 100.00% | 0.016695 | 0.009978 | -0.009601 | -0.032392 | -0.006096 | 0.05345272 | 0.5345272 | 0.120292 | reject |
| `cf_r564_supply_discipline` | 20d | 80.40% | 0.022982 | -0.039166 | 0.045538 | -0.012556 | -0.00159 | 0.71815431 | 0.9561107 | 0.140062 | reject |
| `cf_r564_supply_discipline` | 60d | 80.40% | 0.047387 | -0.060442 | 0.047552 | -0.019329 | -0.001733 | 0.83115274 | 0.9561107 | 0.134573 | reject |

## 入选与缺口

- finalists：无
- data gaps：['cf_r564_capital_allocation_additive', 'cf_r564_capital_allocation_interaction', 'candidate factor coverage is below the 75% selection threshold']

## 负知识

- cf_r564_capital_allocation_additive failed 60-day gates: coverage_ge_0_75, validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r564_capital_allocation_additive failed its pre-registered 20-day confirmation: coverage_ge_0_75, validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r564_capital_allocation_additive failed its pre-registered construction dominance check.
- cf_r564_capital_allocation_interaction failed 60-day gates: coverage_ge_0_75, validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r564_capital_allocation_interaction failed its pre-registered 20-day confirmation: coverage_ge_0_75, validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r564_capital_allocation_interaction failed its pre-registered construction dominance check.
- cf_r564_capital_return failed 60-day gates: train_ic_ge_0_005, incremental_train_positive, fdr_q_le_0_20.
- cf_r564_capital_return failed its pre-registered 20-day confirmation: train_ic_ge_0_005, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r564_shareholder_alignment failed 60-day gates: incremental_train_positive, fdr_q_le_0_20.
- cf_r564_shareholder_alignment failed its pre-registered 20-day confirmation: validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r564_supply_discipline failed 60-day gates: validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r564_supply_discipline failed its pre-registered 20-day confirmation: validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage and nonzero-event rates were inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Repurchase, dividend-initiation and block-trade fields are zero-filled; non-null coverage is not equivalent to real event coverage.
- Block-trade coverage is structurally below 75% and is kept as a diagnostic control only.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
