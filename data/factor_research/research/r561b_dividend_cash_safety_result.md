# R561 股息 × 现金安全

> 统计因子筛选，不是组合收益或交易结论；20/60 日，训练与验证选参，近期仅披露。

## 基线

- stable7 成员数：7
- 基线有效行：418,268
- 结论：`rejected`

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 增量 IC | 增量 p | q | stable7 相关 | 中性 train IC | 中性 validation IC | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r561_cash_safety` | 20d | 80.73% | 0.01814 | -0.016346 | 0.068417 | 0.003564 | 0.62782016 | 0.98280462 | 0.071137 | 0.033542 | -0.017871 | reject |
| `cf_r561_cash_safety` | 60d | 80.73% | 0.026947 | 0.005089 | 0.108658 | 0.00078 | 0.935139 | 0.98280462 | 0.07239 | 0.061137 | -0.00741 | reject |
| `cf_r561_dividend` | 20d | 95.70% | 0.088488 | -0.036107 | 0.114672 | -9.7e-05 | 0.98280462 | 0.98280462 | 0.610655 | 0.066433 | 0.000478 | reject |
| `cf_r561_dividend` | 60d | 95.70% | 0.141029 | 0.00393 | 0.15212 | 0.001182 | 0.85794448 | 0.98280462 | 0.60844 | 0.112395 | 0.016347 | reject |
| `cf_r561_dividend_cash_additive` | 20d | 77.08% | 0.079356 | -0.040256 | 0.127267 | 0.00443 | 0.50241138 | 0.98280462 | 0.392569 | 0.072444 | -0.01885 | reject |
| `cf_r561_dividend_cash_additive` | 60d | 77.08% | 0.124142 | 0.0031 | 0.182669 | 0.004925 | 0.65174647 | 0.98280462 | 0.390595 | 0.121353 | 0.005002 | reject |
| `cf_r561_dividend_cash_gate` | 20d | 6.85% | None | None | 0.093693 | None | None | None | 0.145489 | None | None | reject |
| `cf_r561_dividend_cash_gate` | 60d | 6.85% | None | None | 0.270567 | None | None | None | 0.136848 | None | None | reject |
| `cf_r561_dividend_cash_interaction` | 20d | 77.08% | 0.0699 | -0.036767 | 0.117266 | 0.003509 | 0.59098765 | 0.98280462 | 0.341894 | 0.071671 | -0.010387 | reject |
| `cf_r561_dividend_cash_interaction` | 60d | 77.08% | 0.108116 | 0.002337 | 0.160252 | 0.002825 | 0.80490888 | 0.98280462 | 0.339272 | 0.120952 | 0.01211 | reject |

## 入选与缺口

- finalists：无
- data gaps：['cf_r561_dividend_cash_gate']

## 负知识

- The frozen dividend and cash-safety definitions did not pass the train-plus-validation 60-day gates; this does not invalidate the wider factor library.
- cf_r561_dividend_cash_interaction failed its pre-registered dominance check; this is construction-specific negative knowledge.
- cf_r561_dividend_cash_gate failed its pre-registered dominance check; this is construction-specific negative knowledge.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Financial fields use project PIT announcement gating; dividend events use the project backward as-of cache.
- Recent-year values are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
