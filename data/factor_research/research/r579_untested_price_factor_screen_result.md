# R579 七个未测纯价量因子首次统计筛选

> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalist 只代表可以进入下一轮正式测试。
> 七个因子在全项目 568 个 research JSON 中的引用次数均为 0（首次评估）。

## 基线

- stable7：`amount_level`, `bollinger_width`, `dividend_yield_quantile`, `fund_holding_ratio_absolute`, `max_return`, `turnover_level`, `vol_of_vol`
- 基线覆盖行：382,526
- 最终结论：`rejected`

## 候选结果（原始 rank IC，方向在训练窗内选择）

| 候选 | 覆盖 | valid dates | 有效横截面中位数 | train IC | validation IC | recent IC | 增量 IC | 增量 p | q | stable7 相关 | 中性化 train IC | 筛选 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `amplitude_trend_20_60` | 98.30% | 1093 | 240.0 | 0.01212 | 0.004613 | -0.018612 | -0.005039 | 0.16599925 | 0.38733158 | 0.221144 | -0.002592 | reject |
| `atr_14` | 100.00% | 1093 | 248.0 | 0.067367 | -0.006381 | 0.047359 | 0.003485 | 0.28679014 | 0.50188275 | 0.626554 | 0.043724 | reject |
| `mom_accel_20_60` | 98.30% | 1093 | 240.0 | 0.017345 | 0.009424 | -0.015073 | -0.001708 | 0.7547516 | 0.83043092 | 0.268725 | 0.013567 | reject |
| `rsi_14_delta_5d` | 99.86% | 1093 | 248.0 | 0.013827 | -0.013183 | -0.001434 | -0.001708 | 0.64938341 | 0.83043092 | 0.22108 | -0.00341 | reject |
| `vol_regime_5_60` | 98.30% | 1093 | 240.0 | 0.003248 | 0.035805 | 0.004116 | -0.005259 | 0.08295589 | 0.38733158 | 0.152469 | -0.002068 | reject |
| `vol_trend_5_10` | 99.74% | 1093 | 248.0 | 0.002498 | -0.027718 | -0.01632 | -0.004733 | 0.14833475 | 0.38733158 | 0.15245 | -0.004231 | reject |
| `vol_trend_5_60` | 98.33% | 1093 | 240.0 | 0.016782 | 0.005693 | 0.007324 | -0.000763 | 0.83043092 | 0.83043092 | 0.189189 | 0.001812 | reject |

## 入选与数据缺口

- finalists：无
- data gaps：无

## 尺度无关参照（atr_pct）

| 参照 | 覆盖 | train IC | validation IC | recent IC |
| --- | ---: | ---: | ---: | ---: |
| `atr_pct` | 100.00% | 0.069796 | -0.001112 | 0.051531 |

## 敏感性：剔除 5 个全市场快照日后重算

| 候选 | full IC 主口径 | full IC 敏感性 | validation IC 主口径 | validation IC 敏感性 |
| --- | ---: | ---: | ---: | ---: |
| `amplitude_trend_20_60` | 0.003691 | 0.004049 | 0.004613 | 0.004588 |
| `atr_14` | 0.050107 | 0.049872 | -0.006381 | -0.006391 |
| `mom_accel_20_60` | 0.008452 | 0.008432 | 0.009424 | 0.009465 |
| `rsi_14_delta_5d` | 0.005661 | 0.005342 | -0.013183 | -0.01314 |
| `vol_regime_5_60` | 0.009016 | 0.009166 | 0.035805 | 0.035762 |
| `vol_trend_5_10` | -0.007043 | -0.006993 | -0.027718 | -0.027669 |
| `vol_trend_5_60` | 0.012687 | 0.012983 | 0.005693 | 0.005654 |

## 数据完整性处置

- 整分区排除：`date=2026-10-15`
- 全市场快照（按当日 r526 名单逐行过滤）：`2026-10-16`, `2026-10-19`, `2026-10-20`, `2026-10-21`, `2026-10-22`

## 边界

- The evaluation cross-section is r526 daily membership intersected with available K-line prices. 159 of 460 r526 members have no clean price history; the window median effective cross-section is 248/300.
- That survivorship bias overstates long-side portfolio returns; this screen reports it and does not impute missing constituents.
- 2026-10-15 is excluded before forward-return shifting because it is not a trading day and carries a single spurious row.
- 2026-10-16/19/20/21/22 are full-market snapshots; only rows joining the r526 snapshot for that exact date are retained.
- atr_14 is not scale-free; rank IC plus industry+size neutralized IC are reported, and atr_pct is included as a scale-free reference.
- rsi_14_delta_5d can saturate when rsi_14 sits at 0 or 100. No explicit winsorization is applied; the per-date rank transform is the declared bounding policy for that saturation.
- Factor sign is selected on the train window only; validation and recent windows are reported without re-selection.
- Recent-year results are diagnostic only and never used for selection.
- A statistical IC result is not a portfolio return, order instruction or production authorization.
