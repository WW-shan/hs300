# R571 现金/总负债安全边际

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做覆盖率诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 解释 |
| --- | ---: | --- |
| `cash_to_liabilities_latest` | 95.39% | continuous_financial_quality_score |

## 结果

| 候选 | 周期 | 覆盖 | 有效日期 | 最小横截面 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r571_cash_to_liabilities` | 20d | 95.39% | 1349 | 1 | -0.039254 | 0.003303 | -0.052423 | -0.004433 | -0.005444 | 0.4974175 | 0.4974175 | 0.342083 | reject |
| `cf_r571_cash_to_liabilities` | 60d | 95.39% | 1349 | 1 | -0.06823 | -0.02674 | -0.08092 | -0.009126 | -0.014292 | 0.21452699 | 0.42905398 | 0.342078 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r571_cash_to_liabilities failed 20-day gates: train_ic_ge_0_005, industry_size_train_ic_positive, industry_size_validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r571_cash_to_liabilities failed 60-day gates: train_ic_ge_0_005, validation_ic_positive, industry_size_train_ic_positive, industry_size_validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage, valid dates and cross-section size were inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Cash-to-liabilities is a current balance-sheet level; non-positive liability denominators and missing cash or liability values remain null.
- Financial availability uses the project statutory-deadline fallback and strict T+1 gate.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization must preserve positive training and validation IC.
- The candidate definition remains draft and no active version, orders or leverage are produced.
