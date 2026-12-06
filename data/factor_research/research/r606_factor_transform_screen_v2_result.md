# R606 现有因子变换形式统计筛查

> 这是项目数据上的 `statistical_screen`，不是组合收益、回撤或交易结论。
> 三个公式、方向、窗口、gate 和 BH family 均按 R606 可行性预研笔记冻结；`active_version=null`。

## 数据完整性与基线

- ext config：`alt_hs300_v4_2026_12_04`
- 丢弃非交易日：date=2026-10-15
- 全市场快照按 r526 PIT 横截面归一：2026-10-16, 2026-10-19, 2026-10-20, 2026-10-21, 2026-10-22
- 干净价格评估 panel：272,893 行 / 1,093 个交易日 / 301 个 symbol
- PIT 成员整整形网格：327,900 行；月度相关：55 个月末
- stable7 成员：`amount_level`, `bollinger_width`, `dividend_yield_quantile`, `fund_holding_ratio_absolute`, `max_return`, `turnover_level`, `vol_of_vol`
- `cs_spread_60d` 域审计：非空 533,776 行，负值 0 行，零值 0 行

## 候选结果

| 候选 | 干净 panel 覆盖 | notes 口径覆盖 | valid dates | 中位横截面 | train IC | train NW20 单侧 p | validation IC | recent IC | 增量 IC | 增量 p | BH q | stable7 相关 | R578-13 最大相关 | 判定 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `r606_cs_spread_60d_logdrop_20d` | 99.89% | 83.14% | 1093 | 248.0 | -0.002329 | 0.6113675 | -0.030464 | -0.005753 | -0.005836 | 0.05038784 | 0.15116352 | 0.024468 | 0.170055 | reject |
| `r606_idio_vol_20d_low_chg_20d` | 99.89% | 83.14% | 1093 | 248.0 | -0.001727 | 0.57531879 | -0.005958 | 0.002683 | -0.004042 | 0.18556111 | 0.18556111 | 0.015078 | 0.366916 | reject |
| `r606_idio_vol_curve_stability_20_40_60` | 99.99% | 83.22% | 1093 | 248.0 | 0.025591 | 0.00774465 | -0.004718 | 0.037023 | -0.003162 | 0.11264338 | 0.16896507 | 0.397862 | 0.456819 | reject |

## 公式与方向

| 候选 | 冻结方向 | 公式 |
| --- | --- | --- |
| `r606_cs_spread_60d_logdrop_20d` | high | `log1p(cs_spread_60d[t-20]) - log1p(cs_spread_60d[t])` |
| `r606_idio_vol_20d_low_chg_20d` | high | `idio_vol_20d_low[t] - idio_vol_20d_low[t-20]` |
| `r606_idio_vol_curve_stability_20_40_60` | high | `-abs(idio_vol_20d_low - 2 * idio_vol_40d_low + idio_vol_60d_low)` |

## 入选、缺口与负知识

- 最终结论：`rejected`
- finalists：无
- data gaps：无
- rejected：r606_cs_spread_60d_logdrop_20d, r606_idio_vol_20d_low_chg_20d, r606_idio_vol_curve_stability_20_40_60
- r606_cs_spread_60d_logdrop_20d: train_directional_ic_gt_0, validation_ic_same_sign_positive, incremental_train_positive
- r606_idio_vol_20d_low_chg_20d: train_directional_ic_gt_0, validation_ic_same_sign_positive, incremental_train_positive
- r606_idio_vol_curve_stability_20_40_60: validation_ic_same_sign_positive, incremental_train_positive

## 与 notes 预估的偏差

覆盖率比较采用 notes 的 1,093 × 300 PIT 成员-日分母；gate 使用 R579/R581/R604 干净价格 panel 分母。

| 候选 | notes 覆盖 | 实测 notes 口径覆盖 | 覆盖偏差 | notes 最大相关 | 实测最大相关 | 相关偏差 | 实测最大相关因子 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `r606_cs_spread_60d_logdrop_20d` | 0.831369 | 0.831369 | +0.000000 | 0.163520 | 0.163637 | +0.000117 | `cs_spread_60d` |
| `r606_idio_vol_20d_low_chg_20d` | 0.831369 | 0.831369 | +0.000000 | 0.370105 | 0.370105 | +0.000000 | `idio_vol_20d_low` |
| `r606_idio_vol_curve_stability_20_40_60` | 0.832202 | 0.832202 | +0.000000 | 0.460464 | 0.460464 | +0.000000 | `vol_of_vol_60d_low` |

## 边界

- This is a statistical screen, not a portfolio return or execution claim.
- Any finalist is only a candidate clue; independent portfolio and cost validation is required.
- Historical r526 membership and PIT industry are reconstructed project inputs, not provider publication vintages.
- The clean-price evaluation panel contains 422 symbols with usable K-line history out of 460 r526 ever-members.
- R578 13-factor correlations and stable7 correlations are diagnostics, not causal explanations.
- The cs_spread log1p rule fails closed on negative current or lagged values; v4 measured zero such rows through the study end.
- Recent observations are report-only and are not used for candidate selection.
- No active version, orders, paper target, leverage or production configuration is produced.
- GBM and parameter Monte Carlo are not applicable because there is no portfolio path and no parameter search.

## 结论上限

- 通过者只代表可以进入下一轮独立加一或组合验证，不产生订单、纸面目标或生产启用。
- BH family 固定为 3 个候选；20/60 日或其他窗口不得在本轮事后接入选择。
