# R560C 事件驱动业绩预期差

> 统计事件研究，不是组合收益或交易结论；公告后下一交易日开盘进入。

## 数据

- 业绩预告原始行：93,304
- 业绩快报原始行：11,688
- 入选事件：2,333
- 去重叠后：859
- 匹配对照：838
- 结论：`rejected`

## 结果

| 候选 | 周期 | train 均值 | train p | validation 均值 | validation p | recent 均值 | q | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `event_occurrence` | 20d | None | None | None | None | None | None | reject |
| `event_occurrence` | 60d | None | None | None | None | None | None | reject |
| `event_signed_surprise_60d` | 20d | -0.16133628 | None | 0.02670276 | None | -0.2842589 | None | reject |
| `event_signed_surprise_60d` | 60d | -0.18731256 | None | -0.07333515 | None | -0.20622708 | None | reject |
| `negative_event_surprise_60d` | 20d | -0.1531809 | None | -0.15943197 | None | -0.0940059 | None | reject |
| `negative_event_surprise_60d` | 60d | -0.09922349 | None | -0.05929827 | None | -0.07126891 | None | reject |
| `positive_event_surprise_60d` | 20d | -0.17627403 | None | 0.02945746 | None | -0.28354393 | None | reject |
| `positive_event_surprise_60d` | 60d | -0.2014108 | None | -0.0733923 | None | -0.22629994 | None | reject |

## 边界

- This is an event study, not a portfolio backtest or trading recommendation.
- Event returns use the project enriched open prices and a same-path equal-weight HS300 benchmark.
- Announcement dates are treated as post-close information; entry is the next trading session open.
- Forecast and express strength units differ by source and are normalized to decimal returns.
- Recent-year values are diagnostic only; selection uses training and validation.
- Matched controls are same-industry and nearest-size but do not prove causal attribution.
- No leverage, orders, paper targets or active version are produced.
