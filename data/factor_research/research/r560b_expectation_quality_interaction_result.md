# R560B 预期漂移 × 现金质量安全交互

> 统计因子筛选，不是组合收益或交易结论；乘法交互要求预期与现金质量同时较强。

## 数据

- 基线有效行：418,268
- 结论：`rejected`

| 字段 | 非空行 | 非零行 | 非零占非空 | 不同取值 |
| --- | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_analyst_rating_score_20d` | 296,882 | 296,870 | 100.00% | 11041 |
| `ext_alt_hs300_analyst_rating_change_20d` | 314,388 | 18,896 | 6.01% | 1572 |
| `ext_alt_hs300_forecast_surprise_60d` | 338,003 | 69,418 | 20.54% | 54237 |
| `ext_alt_hs300_express_surprise_60d` | 338,003 | 27,736 | 8.21% | 27737 |

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 周期门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r560_cash_quality_safety` | 20d | 80.73% | 0.047235 | -0.009825 | 0.043679 | -0.028407 | 0.007591 | 0.07499355 | 0.22011605 | 0.084071 | reject |
| `cf_r560_cash_quality_safety` | 60d | 80.73% | 0.076424 | 0.009026 | 0.054502 | -0.040623 | 0.009272 | 0.20970783 | 0.41941566 | 0.079974 | reject |
| `cf_r560_expectation_drift` | 20d | 92.99% | -0.020509 | 0.007205 | 0.015689 | -0.012741 | -0.009983 | 0.08254352 | 0.22011605 | 0.162661 | reject |
| `cf_r560_expectation_drift` | 60d | 92.99% | -0.055907 | 0.059378 | 0.056461 | 0.010554 | -0.02453 | 0.01887022 | 0.15096176 | 0.157912 | reject |
| `cf_r560_expectation_quality_additive` | 20d | 93.01% | 0.015003 | -0.000705 | 0.043662 | -0.022657 | 0.00058 | 0.910634 | 0.910634 | 0.101778 | reject |
| `cf_r560_expectation_quality_additive` | 60d | 93.01% | 0.011954 | 0.051213 | 0.081102 | -0.01292 | -0.005956 | 0.52876175 | 0.70501567 | 0.102218 | reject |
| `cf_r560_expectation_quality_interaction` | 20d | 80.71% | 0.016835 | -0.000685 | 0.050266 | -0.019765 | 0.000777 | 0.88479255 | 0.910634 | 0.064992 | reject |
| `cf_r560_expectation_quality_interaction` | 60d | 80.71% | 0.013278 | 0.051998 | 0.083695 | -0.002222 | -0.006301 | 0.50048329 | 0.70501567 | 0.065565 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Financial fields use project PIT announcement gating; extension expectation fields remain declared PIT.
- Forecast and express surprise fields are often zero; event density is reported because non-null coverage alone overstates information.
- Recent-year values were observed in earlier research and are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- A horizon can pass by multiple testing chance; the next formal add-one test must confirm it.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
