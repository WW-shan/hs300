# R566 隔夜/日内收益分解 × 量价确认

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做字段覆盖诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 非零比例 | 解释 |
| --- | ---: | ---: | --- |
| `overnight_return__20d` | 98.22% | 100.00% | continuous_price_structure_score |
| `overnight_return__60d` | 94.67% | 100.00% | continuous_price_structure_score |
| `intraday_return__20d` | 98.31% | 100.00% | continuous_price_structure_score |
| `intraday_return__60d` | 94.76% | 100.00% | continuous_price_structure_score |
| `obv_trend__20d` | 98.22% | 100.00% | continuous_price_structure_score |
| `obv_trend__60d` | 94.67% | 100.00% | continuous_price_structure_score |
| `volume_price_corr__20d` | 98.22% | 100.00% | continuous_price_structure_score |
| `volume_price_corr__60d` | 94.67% | 100.00% | continuous_price_structure_score |
| `up_day_ratio__20d` | 98.22% | 100.00% | continuous_price_structure_score |
| `up_day_ratio__60d` | 94.67% | 100.00% | continuous_price_structure_score |
| `max_return__20d` | 98.22% | 100.00% | continuous_price_structure_score |
| `max_return__60d` | 94.67% | 100.00% | continuous_price_structure_score |
| `return_skew__20d` | 98.22% | 100.00% | continuous_price_structure_score |
| `return_skew__60d` | 94.67% | 100.00% | continuous_price_structure_score |

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r566_intraday_control` | 20d | 98.31% | 0.039043 | -0.008809 | 0.023292 | 0.012808 | 0.00354 | 0.66491861 | None | 0.254389 | reject |
| `cf_r566_intraday_control` | 60d | 94.76% | 0.034627 | 0.117849 | 0.020591 | 0.052345 | -0.011401 | 0.33735129 | None | 0.273288 | reject |
| `cf_r566_intraday_reversal` | 20d | 98.31% | 0.039043 | -0.008809 | 0.023292 | 0.012808 | 0.00354 | 0.66491861 | 0.66491861 | 0.254389 | reject |
| `cf_r566_intraday_reversal` | 60d | 94.76% | 0.034627 | 0.117849 | 0.020591 | 0.052345 | -0.011401 | 0.33735129 | 0.37483477 | 0.273288 | reject |
| `cf_r566_max_return_control` | 20d | 98.22% | 0.088416 | -0.0379 | 0.083156 | -0.022107 | -0.000134 | 0.96605047 | None | 0.662013 | reject |
| `cf_r566_max_return_control` | 60d | 94.67% | 0.150025 | -0.019634 | 0.132705 | -0.022489 | -0.003005 | 0.46839235 | None | 0.792361 | reject |
| `cf_r566_obv_control` | 20d | 98.22% | -0.026524 | 0.004252 | -0.011356 | -0.002153 | -0.01759 | 0.00873931 | None | 0.212938 | reject |
| `cf_r566_obv_control` | 60d | 94.67% | -0.007145 | -0.048909 | -0.017441 | -0.017789 | -0.014051 | 0.05658193 | None | 0.20672 | reject |
| `cf_r566_overnight_confirmation_interaction` | 20d | 98.22% | -0.011882 | 0.018812 | 0.020633 | 0.009391 | -0.015256 | 0.01365776 | 0.0341444 | 0.19043 | reject |
| `cf_r566_overnight_confirmation_interaction` | 60d | 94.67% | -0.008039 | -0.02501 | 0.039046 | -0.015473 | -0.019279 | 0.01214304 | 0.0341444 | 0.174354 | reject |
| `cf_r566_overnight_control` | 20d | 98.22% | 0.007529 | 0.005966 | 0.049887 | 0.010833 | -0.010069 | 0.05542178 | None | 0.18741 | reject |
| `cf_r566_overnight_control` | 60d | 94.67% | 0.012097 | 0.028908 | 0.082174 | 0.015441 | -0.01808 | 0.03998694 | None | 0.169426 | reject |
| `cf_r566_overnight_persistence` | 20d | 98.22% | 0.007529 | 0.005966 | 0.049887 | 0.010833 | -0.010069 | 0.05542178 | 0.07344331 | 0.18741 | reject |
| `cf_r566_overnight_persistence` | 60d | 94.67% | 0.012097 | 0.028908 | 0.082174 | 0.015441 | -0.01808 | 0.03998694 | 0.0666449 | 0.169426 | reject |
| `cf_r566_return_skew_control` | 20d | 98.22% | -0.038806 | 0.031651 | -0.018994 | 0.01119 | -0.014313 | 0.00594257 | None | 0.178797 | reject |
| `cf_r566_return_skew_control` | 60d | 94.67% | -0.071293 | -0.107435 | -0.078455 | -0.054831 | -0.01658 | 0.19854826 | None | 0.302188 | reject |
| `cf_r566_return_structure_additive` | 20d | 98.22% | -3.2e-05 | 0.012474 | 0.039271 | 0.014175 | -0.011263 | 0.03075841 | 0.06151682 | 0.153179 | reject |
| `cf_r566_return_structure_additive` | 60d | 94.67% | 0.004673 | 0.041648 | 0.045172 | 0.011352 | -0.018405 | 0.05875465 | 0.07344331 | 0.132368 | reject |
| `cf_r566_up_day_control` | 20d | 98.22% | -0.027917 | -0.003707 | -0.007471 | -0.004494 | -0.017235 | 0.00391691 | None | 0.21811 | reject |
| `cf_r566_up_day_control` | 60d | 94.67% | -0.021276 | -0.029415 | -0.018961 | 0.006342 | -0.018754 | 0.06567634 | None | 0.234493 | reject |
| `cf_r566_volume_price_confirmation` | 20d | 98.22% | -0.041159 | 0.022349 | -0.020983 | 0.002795 | -0.020115 | 0.00369386 | 0.0184693 | 0.210763 | reject |
| `cf_r566_volume_price_confirmation` | 60d | 94.67% | -0.041683 | -0.073541 | -0.036088 | -0.04425 | -0.019578 | 0.00216123 | 0.0184693 | 0.222595 | reject |
| `cf_r566_volume_price_corr_control` | 20d | 98.22% | -0.049833 | 0.046082 | -0.023354 | 0.013945 | -0.019434 | 0.00298171 | None | 0.199667 | reject |
| `cf_r566_volume_price_corr_control` | 60d | 94.67% | -0.080275 | -0.069029 | -0.043979 | -0.055245 | -0.026649 | 0.04406288 | None | 0.257012 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r566_intraday_reversal failed 60-day gates: incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r566_intraday_reversal failed its pre-registered 20-day confirmation: validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r566_overnight_confirmation_interaction failed 60-day gates: train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.
- cf_r566_overnight_confirmation_interaction failed its pre-registered 20-day confirmation: train_ic_ge_0_005, incremental_train_positive.
- cf_r566_overnight_confirmation_interaction failed its pre-registered construction dominance check.
- cf_r566_overnight_persistence failed 60-day gates: incremental_train_positive.
- cf_r566_overnight_persistence failed its pre-registered 20-day confirmation: incremental_train_positive.
- cf_r566_return_structure_additive failed 60-day gates: train_ic_ge_0_005, incremental_train_positive.
- cf_r566_return_structure_additive failed its pre-registered 20-day confirmation: train_ic_ge_0_005, incremental_train_positive.
- cf_r566_return_structure_additive failed its pre-registered construction dominance check.
- cf_r566_volume_price_confirmation failed 60-day gates: train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.
- cf_r566_volume_price_confirmation failed its pre-registered 20-day confirmation: train_ic_ge_0_005, incremental_train_positive.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage was inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Overnight, intraday and volume-price factors are materialized by project R530 evaluators.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
