# R574 营业利润率TTM

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做覆盖率诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 解释 |
| --- | ---: | --- |
| `operating_margin_ttm` | 80.70% | continuous_financial_quality_score |

## 结果

| 候选 | 周期 | 覆盖 | 有效日期 | 最小横截面 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r574_operating_margin_ttm` | 20d | 80.70% | 1093 | 208 | 0.002024 | 0.007482 | 0.063012 | 0.029378 | -0.014549 | 0.02046837 | 0.0244342 | 0.161192 | reject |
| `cf_r574_operating_margin_ttm` | 60d | 80.70% | 1093 | 208 | -0.000877 | 0.022359 | 0.112611 | 0.049695 | -0.023187 | 0.0244342 | 0.0244342 | 0.163088 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r574_operating_margin_ttm failed 20-day gates: train_ic_ge_0_005, industry_size_train_ic_positive, incremental_train_positive.
- cf_r574_operating_margin_ttm failed 60-day gates: train_ic_ge_0_005, industry_size_train_ic_positive, incremental_train_positive.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage, valid dates and cross-section size were inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Operating margin is TTM operating profit divided by TTM revenue; four consecutive quarters are required and non-positive revenue remains null.
- Financial availability uses the project statutory-deadline fallback and strict T+1 gate.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization must preserve positive training and validation IC.
- The candidate definition remains draft and no active version, orders or leverage are produced.
