# R568 净利率 8 季稳定性

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做覆盖率诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 解释 |
| --- | ---: | --- |
| `net_margin_stability_8q_low` | 64.68% | continuous_financial_quality_score |

## 结果

| 候选 | 周期 | 覆盖 | 有效日期 | 最小横截面 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r568_net_margin_stability_8q` | 20d | 64.68% | 850 | 222 | 0.010169 | 0.002507 | 0.045012 | 0.001494 | 0.000453 | 0.95045715 | 0.95045715 | 0 | reject |
| `cf_r568_net_margin_stability_8q` | 60d | 64.68% | 850 | 222 | 0.009121 | 0.004354 | 0.073843 | 0.007447 | -0.002446 | 0.84113818 | 0.95045715 | 0 | reject |

## 入选与缺口

- finalists：无
- data gaps：['cf_r568_net_margin_stability_8q coverage or valid-date threshold is unmet']

## 负知识

- cf_r568_net_margin_stability_8q failed 20-day gates: coverage_ge_0_75, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r568_net_margin_stability_8q failed 60-day gates: coverage_ge_0_75, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage, valid dates and cross-section size were inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Quarterly values are derived only from consecutive YTD reports; missing quarters remain null and are never filled.
- Financial availability uses the project statutory-deadline fallback and strict T+1 gate.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization are robustness disclosures and do not add selection gates.
- The candidate definition remains draft and no active version, orders or leverage are produced.
