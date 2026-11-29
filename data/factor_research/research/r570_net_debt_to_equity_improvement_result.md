# R570 净负债权益比同比改善

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做覆盖率诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 解释 |
| --- | ---: | --- |
| `net_debt_to_equity_improvement_yoy` | 75.73% | continuous_financial_quality_score |

## 结果

| 候选 | 周期 | 覆盖 | 有效日期 | 最小横截面 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r570_net_debt_to_equity_improvement_yoy` | 20d | 75.73% | 1106 | 1 | -0.024445 | -0.0248 | 0.023567 | -0.017006 | -0.011759 | 0.01076944 | 0.01076944 | 0.105564 | reject |
| `cf_r570_net_debt_to_equity_improvement_yoy` | 60d | 75.73% | 1106 | 1 | -0.026623 | -0.02389 | 0.029746 | -0.041267 | -0.014877 | 0.00068362 | 0.00136724 | 0.106205 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r570_net_debt_to_equity_improvement_yoy failed 20-day gates: minimum_cross_section_ge_30, train_ic_ge_0_005, validation_ic_positive, industry_size_train_ic_positive, industry_size_validation_ic_positive, incremental_train_positive.
- cf_r570_net_debt_to_equity_improvement_yoy failed 60-day gates: minimum_cross_section_ge_30, train_ic_ge_0_005, validation_ic_positive, industry_size_validation_ic_positive, incremental_train_positive.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage, valid dates and cross-section size were inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Net-debt-to-equity is computed from balance-sheet levels and requires positive equity in both periods; the lagged value requires four consecutive quarters and missing quarters remain null.
- Financial availability uses the project statutory-deadline fallback and strict T+1 gate.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization must preserve positive training and validation IC.
- The candidate definition remains draft and no active version, orders or leverage are produced.
