# R562 行业内相对预期 × 现金安全 × T-1 市场状态

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前已观察探索性 IC：本轮是在披露污染的前提下做协议确认，不是原始盲测。

## 数据

- stable7 成员数：7
- 基线有效行：418,268
- 行业排名使用比例：97.36%
- 全市场回退比例：2.64%
- 有效行业组：28981

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r562_expectation_cash_additive` | 20d | 76.46% | 0.031044 | -0.02926 | 0.034908 | -0.032107 | 0.003039 | 0.46993174 | None | 0.074257 | reject |
| `cf_r562_expectation_cash_additive` | 60d | 76.46% | 0.044126 | 0.005782 | 0.05028 | -0.020254 | 0.000189 | 0.98156257 | None | 0.071013 | reject |
| `cf_r562_expectation_cash_interaction` | 20d | 76.46% | 0.027643 | -0.024608 | 0.043928 | -0.031102 | 0.00205 | 0.65246197 | 0.78295436 | 0.067174 | reject |
| `cf_r562_expectation_cash_interaction` | 60d | 76.46% | 0.042687 | 0.008844 | 0.058627 | -0.016187 | -0.000507 | 0.95504568 | 0.95504568 | 0.064122 | reject |
| `cf_r562_industry_relative_expectation` | 20d | 87.83% | -0.003311 | -0.038197 | 0.006286 | -0.028765 | -0.007227 | 0.080879 | 0.242637 | 0.078452 | reject |
| `cf_r562_industry_relative_expectation` | 60d | 87.83% | -0.020145 | -0.007067 | 0.025806 | -0.002579 | -0.017857 | 0.00658277 | 0.03949662 | 0.079179 | reject |
| `cf_r562_market_relative_expectation_control` | 20d | 87.83% | -0.006255 | -0.032629 | 0.00779 | -0.031794 | -0.005319 | 0.29196152 | None | 0.112828 | reject |
| `cf_r562_market_relative_expectation_control` | 60d | 87.83% | -0.027891 | 0.004171 | 0.036959 | -0.006029 | -0.016478 | 0.03353644 | None | 0.111933 | reject |
| `cf_r562_regime_adaptive_expectation_cash` | 20d | 76.46% | 0.044345 | -0.017098 | 0.04462 | -0.029135 | 0.006379 | 0.1486712 | 0.2973424 | 0.08629 | reject |
| `cf_r562_regime_adaptive_expectation_cash` | 60d | 76.46% | 0.070672 | 0.005926 | 0.053517 | -0.029928 | 0.006834 | 0.40495726 | 0.60743589 | 0.082289 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r562_expectation_cash_interaction failed 60-day gates: incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r562_expectation_cash_interaction failed its pre-registered 20-day confirmation: validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r562_industry_relative_expectation failed 60-day gates: minimum_cross_section_ge_30, train_ic_ge_0_005, validation_ic_positive, incremental_train_positive.
- cf_r562_industry_relative_expectation failed its pre-registered 20-day confirmation: minimum_cross_section_ge_30, train_ic_ge_0_005, validation_ic_positive, incremental_train_positive, fdr_q_le_0_20.
- cf_r562_industry_relative_expectation failed its pre-registered construction dominance check.
- cf_r562_regime_adaptive_expectation_cash failed 60-day gates: incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r562_regime_adaptive_expectation_cash failed its pre-registered 20-day confirmation: validation_ic_positive, fdr_q_le_0_20.
- cf_r562_regime_adaptive_expectation_cash failed its pre-registered construction dominance check.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Pre-freeze exploratory IC was observed before this protocol freeze; results are confirmatory under a disclosed contaminated protocol, not a virgin holdout.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Financial fields use project PIT announcement gating; expectation fields use the project extension cache.
- The T-1 regime state is joined from the previous project trading day and never same-day backfilled.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
