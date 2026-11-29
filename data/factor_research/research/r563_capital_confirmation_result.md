# R563 资金确认 × 回购 × 低基金拥挤

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前已观察探索性 IC：本轮是在披露污染的前提下做协议确认，不是原始盲测。

## 事件与覆盖诊断

| 字段 | 非空覆盖 | 非零事件率 | 非零/非空 | 解释 |
| --- | ---: | ---: | ---: | --- |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 100.00% | 3.98% | 3.98% | zero_filled_event_indicator |
| `ext_alt_hs300_repurchase_event_60d` | 100.00% | 5.56% | 5.56% | zero_filled_event_indicator |
| `ext_alt_hs300_lhb_event_count_20d_low` | 100.00% | 4.33% | 4.33% | zero_filled_event_indicator |
| `ext_alt_hs300_fund_holding_ratio_low` | 98.09% | 100.00% | 100.00% | continuous_score_not_event_indicator |

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r563_capital_confirmation_additive` | 20d | 98.09% | 0.071359 | -0.019687 | 0.025974 | 0.001456 | 0.001397 | 0.74446888 | 0.92974523 | 0.468599 | reject |
| `cf_r563_capital_confirmation_additive` | 60d | 98.09% | 0.12423 | -0.006091 | 0.03803 | 0.007898 | 0.003263 | 0.49477619 | 0.92974523 | 0.470741 | reject |
| `cf_r563_capital_confirmation_core` | 20d | 100.00% | 0.003878 | -0.010325 | -0.017132 | 0.035795 | 0.001814 | 0.30968579 | None | 0.086333 | reject |
| `cf_r563_capital_confirmation_core` | 60d | 100.00% | -0.004559 | 0.026982 | 0.004995 | 0.029498 | -0.000827 | 0.7418169 | None | 0.084743 | reject |
| `cf_r563_capital_confirmation_interaction` | 20d | 98.09% | 0.077245 | -0.027546 | 0.037706 | -0.010372 | 0.000616 | 0.8814951 | 0.92974523 | 0.536568 | reject |
| `cf_r563_capital_confirmation_interaction` | 60d | 98.09% | 0.138404 | -0.017625 | 0.042353 | -0.016758 | 0.004446 | 0.33301984 | 0.92581515 | 0.535786 | reject |
| `cf_r563_lhb_event_count_control` | 20d | 93.67% | 0.040383 | -0.00511 | 0.035921 | 0.036748 | 0.000543 | 0.40436359 | None | 0.235476 | reject |
| `cf_r563_lhb_event_count_control` | 60d | 93.67% | 0.062695 | -0.020731 | 0.074743 | 0.016086 | 0.000919 | 0.4668377 | None | 0.234121 | reject |
| `cf_r563_lhb_institutional_net_buy` | 20d | 93.52% | 0.006178 | 0.006272 | -0.003232 | -0.022935 | -7.9e-05 | 0.92974523 | 0.92974523 | 0.083273 | reject |
| `cf_r563_lhb_institutional_net_buy` | 60d | 93.52% | 0.001277 | 0.023869 | -0.014116 | 0.016899 | -0.001377 | 0.34718068 | 0.92581515 | 0.084191 | reject |
| `cf_r563_low_fund_crowding_control` | 20d | 98.09% | 0.077908 | -0.028759 | 0.046251 | -0.017156 | -0.000581 | 0.8830629 | None | 0.567538 | reject |
| `cf_r563_low_fund_crowding_control` | 60d | 98.09% | 0.142538 | -0.027397 | 0.043363 | -0.028195 | 0.004591 | 0.30213909 | None | 0.565306 | reject |
| `cf_r563_repurchase_event` | 20d | 100.00% | -0.001522 | -0.009655 | -0.02215 | 0.031577 | 0.001516 | 0.30319992 | 0.92581515 | 0.080805 | reject |
| `cf_r563_repurchase_event` | 60d | 100.00% | -0.013458 | 0.018126 | 0.018549 | 0.004765 | -0.000207 | 0.9001115 | 0.92974523 | 0.079155 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r563_capital_confirmation_additive failed 60-day gates: validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r563_capital_confirmation_additive failed its pre-registered 20-day confirmation: validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r563_capital_confirmation_additive failed its pre-registered construction dominance check.
- cf_r563_capital_confirmation_interaction failed 60-day gates: validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r563_capital_confirmation_interaction failed its pre-registered 20-day confirmation: validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r563_capital_confirmation_interaction failed its pre-registered construction dominance check.
- cf_r563_lhb_institutional_net_buy failed 60-day gates: train_ic_ge_0_005, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r563_lhb_institutional_net_buy failed its pre-registered 20-day confirmation: incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r563_repurchase_event failed 60-day gates: train_ic_ge_0_005, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r563_repurchase_event failed its pre-registered 20-day confirmation: train_ic_ge_0_005, validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Pre-freeze exploratory IC was observed before this protocol freeze; results are confirmatory under a disclosed contaminated protocol, not a virgin holdout.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- LHB and repurchase fields are zero-filled; non-null coverage is not equivalent to real event coverage.
- Fund holding/count fields cover roughly 62% of rows and missing values remain null.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
