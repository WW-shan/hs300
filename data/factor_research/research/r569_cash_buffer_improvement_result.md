# R569 现金缓冲同比改善

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做覆盖率诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 解释 |
| --- | ---: | --- |
| `cash_buffer_improvement_yoy` | 75.73% | continuous_financial_quality_score |

## 结果

| 候选 | 周期 | 覆盖 | 有效日期 | 最小横截面 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r569_cash_buffer_improvement_yoy` | 20d | 75.73% | 1106 | 1 | -0.016847 | 0.034895 | 0.053745 | 0.003337 | -0.014985 | 0.0004866 | 0.0004866 | 0.072536 | reject |
| `cf_r569_cash_buffer_improvement_yoy` | 60d | 75.73% | 1106 | 1 | -0.04866 | 0.05462 | 0.07884 | -0.008922 | -0.030488 | 0.00043724 | 0.0004866 | 0.072213 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r569_cash_buffer_improvement_yoy failed 20-day gates: minimum_cross_section_ge_30, train_ic_ge_0_005, incremental_train_positive.
- cf_r569_cash_buffer_improvement_yoy failed 60-day gates: minimum_cross_section_ge_30, train_ic_ge_0_005, industry_size_train_ic_positive, industry_size_validation_ic_positive, incremental_train_positive.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage, valid dates and cross-section size were inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Cash-to-assets is computed from balance-sheet levels; the lagged value requires four consecutive quarters and missing quarters remain null.
- Financial availability uses the project statutory-deadline fallback and strict T+1 gate.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization must preserve positive training and validation IC.
- The candidate definition remains draft and no active version, orders or leverage are produced.
