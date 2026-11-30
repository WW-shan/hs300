# R573 最新公告盈利收益率

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做覆盖率诊断，没有计算候选 IC；本轮是未污染协议确认。

## 覆盖诊断

| 字段 | 非空覆盖 | 解释 |
| --- | ---: | --- |
| `ep_latest` | 95.24% | continuous_financial_quality_score |

## 结果

| 候选 | 周期 | 覆盖 | 有效日期 | 最小横截面 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r573_ep_latest` | 20d | 95.24% | 1334 | 199 | 0.052996 | 0.016193 | 0.111241 | 0.041222 | -0.006533 | 0.29539376 | 0.40176643 | 0.499097 | reject |
| `cf_r573_ep_latest` | 60d | 95.24% | 1334 | 199 | 0.085767 | 0.063776 | 0.170662 | 0.056418 | -0.007314 | 0.40176643 | 0.40176643 | 0.500139 | reject |

## 入选与缺口

- finalists：无
- data gaps：无

## 负知识

- cf_r573_ep_latest failed 20-day gates: incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r573_ep_latest failed 60-day gates: incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage, valid dates and cross-section size were inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Earnings yield is latest reported EPS divided by raw close; negative EPS is retained and non-positive prices remain null.
- Financial availability uses the project statutory-deadline fallback and strict T+1 gate.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization must preserve positive training and validation IC.
- The candidate definition remains draft and no active version, orders or leverage are produced.
