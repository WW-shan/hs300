# R567 PIT 行业广度 × 个股相对行业强弱

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做字段覆盖诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 非零比例 | 解释 |
| --- | ---: | ---: | --- |
| `industry_breadth__20d` | 98.68% | 90.22% | continuous_industry_price_context_score |
| `industry_breadth__60d` | 96.30% | 90.29% | continuous_industry_price_context_score |
| `stock_rel_industry_strength__20d` | 98.03% | 99.37% | continuous_industry_price_context_score |
| `stock_rel_industry_strength__60d` | 94.50% | 99.37% | continuous_industry_price_context_score |
| `industry_momentum__20d` | 98.62% | 100.00% | continuous_industry_price_context_score |
| `industry_momentum__60d` | 96.24% | 100.00% | continuous_industry_price_context_score |
| `industry_rps__20d` | 98.62% | 100.00% | continuous_industry_price_context_score |
| `industry_rps__60d` | 96.24% | 100.00% | continuous_industry_price_context_score |

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r567_breadth_relative_interaction` | 20d | 98.03% | -0.00494 | 0.018365 | 0.000618 | -0.013428 | -0.012931 | 0.03822149 | 0.0436817 | 0 | reject |
| `cf_r567_breadth_relative_interaction` | 60d | 94.50% | -0.013273 | -0.055941 | 0.003396 | -0.035784 | -0.019778 | 0.00160559 | 0.00428157 | 0 | reject |
| `cf_r567_industry_breadth` | 20d | 98.68% | -0.020808 | 0.036252 | 0.019676 | None | -0.016903 | 0.00924898 | 0.01479837 | 0 | reject |
| `cf_r567_industry_breadth` | 60d | 96.30% | -0.02399 | -0.089741 | 0.014188 | None | -0.022246 | 1.834e-05 | 0.00014672 | 0 | reject |
| `cf_r567_industry_context_additive` | 20d | 98.03% | -0.01395 | 0.016578 | 0.009117 | -0.016145 | -0.014611 | 0.02404364 | 0.03205819 | 0 | reject |
| `cf_r567_industry_context_additive` | 60d | 94.50% | -0.031348 | -0.078769 | 0.007318 | -0.044857 | -0.024021 | 0.00040214 | 0.00160856 | 0 | reject |
| `cf_r567_industry_momentum_control` | 20d | 98.62% | -0.058238 | 0.040702 | -0.00415 | None | -0.025284 | 0.00132808 | None | 0 | reject |
| `cf_r567_industry_momentum_control` | 60d | 96.24% | -0.017554 | -0.095118 | 0.052123 | None | -0.015126 | 0.06879048 | None | 0 | reject |
| `cf_r567_industry_rps_control` | 20d | 98.62% | -0.058238 | 0.040702 | -0.00415 | None | -0.025284 | 0.00132808 | None | 0 | reject |
| `cf_r567_industry_rps_control` | 60d | 96.24% | -0.017554 | -0.095118 | 0.052123 | None | -0.015126 | 0.06879048 | None | 0 | reject |
| `cf_r567_stock_relative_strength` | 20d | 98.03% | -0.000887 | -0.013175 | -0.011632 | -0.016239 | -0.007866 | 0.10465476 | 0.10465476 | 0 | reject |
| `cf_r567_stock_relative_strength` | 60d | 94.50% | -0.023209 | -0.032502 | -0.012651 | -0.045127 | -0.018089 | 0.00386813 | 0.00773626 | 0 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r567_breadth_relative_interaction failed 60-day gates: train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.
- cf_r567_breadth_relative_interaction failed its pre-registered 20-day confirmation: train_ic_ge_0_005, incremental_train_positive.
- cf_r567_breadth_relative_interaction failed its pre-registered construction dominance check.
- cf_r567_industry_breadth failed 60-day gates: train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.
- cf_r567_industry_breadth failed its pre-registered 20-day confirmation: train_ic_ge_0_005, incremental_train_positive.
- cf_r567_industry_context_additive failed 60-day gates: train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.
- cf_r567_industry_context_additive failed its pre-registered 20-day confirmation: train_ic_ge_0_005, incremental_train_positive.
- cf_r567_industry_context_additive failed its pre-registered construction dominance check.
- cf_r567_stock_relative_strength failed 60-day gates: train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.
- cf_r567_stock_relative_strength failed its pre-registered 20-day confirmation: train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage was inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- PIT industry is mapped backward by effective_date and never forward-filled from a future industry vintage.
- Industry breadth, relative strength, momentum and RPS are materialized by project R530 P3 evaluators.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
