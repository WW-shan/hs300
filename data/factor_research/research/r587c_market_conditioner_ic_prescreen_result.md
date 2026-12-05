# R587C 市场级 conditioner 条件 IC 预审（修正版）

> research_type=`statistical_screen`；仅统计筛选，不是组合收益。

## 结论

- 结论：`rejected`
- pair：130（10 macro × 13 factor）
- confirmed：0；rejected：91；data_gap macros：3；data_gap pairs：39

## Macro 摘要

| macro | status | last valid | covers END | macro p | macro q | 最佳候选 | 最佳 p | 入选 pair |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | --- |
| `bond_mom_20d` | tested | 2026-12-02 | True | 1.0 | 1.0 | `ext_alt_hs300_idio_vol_20d_low` | 0.14685315 | — |
| `bond_tf_mom_20d` | tested | 2026-12-02 | True | 0.88311691 | 1.0 | `ext_alt_hs300_short_ratio_low` | 0.06793207 | — |
| `etf_share_chg_1m` | tested | 2026-12-01 | True | 1.0 | 1.0 | `ext_alt_hs300_cs_spread_60d` | 0.14985015 | — |
| `etf_share_chg_3m` | tested | 2026-12-01 | True | 0.83116878 | 1.0 | `ext_alt_hs300_holder_top10_share_chg_qoq` | 0.06393606 | — |
| `hs300_turnover_z_ext2017` | tested | 2026-12-01 | True | 0.41558439 | 1.0 | `ext_alt_hs300_vol_of_vol_20d_low` | 0.03196803 | — |
| `hs300_turnover_chg_20d_ext2017` | tested | 2026-12-01 | True | 1.0 | 1.0 | `ext_alt_hs300_dividend_yield` | 0.47152847 | — |
| `margin_safety_chg_20d` | data_gap | 2026-10-16 | False | 0.87012991 | 1.0 | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 0.06693307 | — |
| `top30_amount_share_z` | data_gap | 2026-10-16 | False | 1.0 | 1.0 | `ext_alt_hs300_holder_top10_share_chg_qoq` | 0.18381618 | — |
| `turnover_hhi_z` | data_gap | 2026-10-16 | False | 1.0 | 1.0 | `ext_alt_hs300_vol_of_vol_20d_low` | 0.08991009 | — |
| `market_skew_60d_low` | tested | 2026-11-20 | True | 0.038961 | 0.38961 | `ext_alt_hs300_short_ratio_low` | 0.002997 | — |

## Confirmed pairs

本轮没有 pair 通过方向、block permutation、pair BH 与 macro BH 门禁。

## Data gaps

- `margin_safety_chg_20d`：last non-null `2026-10-16` < END `2026-11-05`；仅诊断，不进入 finalist。
- `top30_amount_share_z`：last non-null `2026-10-16` < END `2026-11-05`；仅诊断，不进入 finalist。
- `turnover_hhi_z`：last non-null `2026-10-16` < END `2026-11-05`；仅诊断，不进入 finalist。

## 边界

- Conditional IC prescreen is not a portfolio backtest or trading recommendation.
- The target factor panel reuses R576's 13 candidates and R578 directions; it is not an independent OOS sample.
- R581 price panel still carries the documented PIT survivorship limitation (median effective cross-section ~248/300).
- Three hard-stale macros (margin_safety_chg_20d, top30_amount_share_z, turnover_hhi_z) are diagnostic data_gap rows only.
- Monthly/step conditioners have fewer effective updates than daily conditioners; block permutation mitigates but does not eliminate serial dependence.
- Five-day forward returns overlap; the permutation test measures state-label association, not Newey-West significance.
- Recent diagnostics are disclosure-only and never used for selection.
- No active version, orders, leverage, or production enablement is produced.
