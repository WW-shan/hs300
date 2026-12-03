# R577 宏观条件 IC 区块置换确认

> 对 R576 的 116 个最终交互做区块置换确认；近期仅披露，不参与选择。
> 主检验：区块大小 5，1000 次置换。

## 结论

- R576 来源交互：116
- 区块置换确认：0
- 建议：`stop_treat_r576_as_overfitting`

## 敏感区块大小（诊断）

| 区块大小 | 方向一致数 |
| --- | ---: |
| 20 | 116 |
| 60 | 116 |

## 确认保留的交互

没有交互通过区块置换确认。

## 被拒绝的交互（前 40 条）

| 宏观因子 | 候选因子 | R576 IC 差 | R577 IC 差 | R576 p | 区块 p |
| --- | --- | ---: | ---: | ---: | ---: |
| `m2_yoy` | `ext_alt_hs300_dividend_yield` | +0.058368 | +0.058368 | 0.001998 | 0.07392607 |
| `shibor_3m` | `ext_alt_hs300_dividend_yield` | +0.041537 | +0.041537 | 0.021978 | 0.20979021 |
| `shibor_tightness_z` | `ext_alt_hs300_dividend_yield` | +0.064341 | +0.064341 | 0.000999 | 0.04095904 |
| `hs300_turnover_z` | `ext_alt_hs300_dividend_yield` | -0.044773 | -0.044773 | 0.012987 | 0.17182817 |
| `ah_premium_z` | `ext_alt_hs300_dividend_yield` | +0.057306 | +0.057306 | 0.002997 | 0.09190809 |
| `ah_premium_chg_1m` | `ext_alt_hs300_dividend_yield` | +0.102225 | +0.102225 | 0.000999 | 0.000999 |
| `hsi_mom_20d` | `ext_alt_hs300_dividend_yield` | -0.037218 | -0.037218 | 0.039960 | 0.1978022 |
| `hsciei_mom_20d` | `ext_alt_hs300_dividend_yield` | -0.048420 | -0.048420 | 0.007992 | 0.1008991 |
| `m1_m2_scissors` | `ext_alt_hs300_fund_holding_ratio_low` | -0.050217 | -0.050217 | 0.000999 | 0.02997003 |
| `m2_yoy` | `ext_alt_hs300_fund_holding_ratio_low` | +0.025152 | +0.025152 | 0.052947 | 0.29270729 |
| `pmi` | `ext_alt_hs300_fund_holding_ratio_low` | +0.046326 | +0.046326 | 0.000999 | 0.04795205 |
| `shibor_3m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.049298 | +0.049298 | 0.000999 | 0.04695305 |
| `shibor_tightness_z` | `ext_alt_hs300_fund_holding_ratio_low` | +0.043872 | +0.043872 | 0.001998 | 0.05794206 |
| `market_breadth_above_ma20` | `ext_alt_hs300_fund_holding_ratio_low` | -0.023692 | -0.023692 | 0.051948 | 0.22977023 |
| `qvix_z_252` | `ext_alt_hs300_fund_holding_ratio_low` | -0.042022 | -0.042022 | 0.001998 | 0.04695305 |
| `nh_nl_diff_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.029088 | -0.029088 | 0.025974 | 0.18181818 |
| `nh_nl_diff_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.024546 | -0.024546 | 0.044955 | 0.25774226 |
| `hs300_turnover_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.045838 | -0.045838 | 0.000999 | 0.04195804 |
| `ah_premium_chg_1m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.033568 | +0.033568 | 0.011988 | 0.15184815 |
| `hsi_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.024642 | -0.024642 | 0.063936 | 0.26473526 |
| `hsciei_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.027819 | -0.027819 | 0.032967 | 0.2037962 |
| `margin_safety_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.039081 | -0.039081 | 0.004995 | 0.07992008 |
| `m1_m2_scissors` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.014934 | +0.014934 | 0.018981 | 0.21278721 |
| `cpi_yoy` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.012429 | -0.012429 | 0.048951 | 0.26973027 |
| `shibor_3m` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.015634 | +0.015634 | 0.010989 | 0.17282717 |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.027032 | -0.027032 | 0.000999 | 0.00999001 |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.026933 | -0.026933 | 0.000999 | 0.01098901 |
| `hsi_rel_hs300_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.011769 | -0.011769 | 0.053946 | 0.22477522 |
| `hs300_turnover_z` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.014054 | -0.014054 | 0.028971 | 0.20679321 |
| `ah_premium_chg_1m` | `ext_alt_hs300_holder_top10_share_chg_yoy` | +0.023682 | +0.023682 | 0.000999 | 0.04595405 |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.022553 | -0.022553 | 0.000999 | 0.03796204 |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.024296 | -0.024296 | 0.000999 | 0.02497502 |
| `hsi_rel_hs300_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.016379 | -0.016379 | 0.006993 | 0.08691309 |
| `nh_nl_diff_20d` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.017120 | -0.017120 | 0.034965 | 0.18081918 |
| `nh_nl_diff_z` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.022662 | -0.022662 | 0.005994 | 0.08891109 |
| `ah_premium_z` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.027157 | +0.027157 | 0.005994 | 0.04195804 |
| `ah_premium_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.048225 | +0.048225 | 0.000999 | 0.000999 |
| `pmi` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.019071 | -0.019071 | 0.001998 | 0.05294705 |
| `cpi_yoy` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.020459 | +0.020459 | 0.000999 | 0.04995005 |
| `shibor_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.024763 | +0.024763 | 0.000999 | 0.01198801 |
| _其余 76 条见 JSON_ | | | | | |

## 宏观摘要

| 宏观因子 | macro p | macro q | 继承交互 | 确认交互 |
| --- | ---: | ---: | ---: | ---: |
| `ah_premium_chg_1m` | 0.010989 | 0.296703 | 11 | 0 |
| `ah_premium_z` | 0.10789209 | 0.3263736 | 9 | 0 |
| `cpi_yoy` | 0.0999001 | 0.3263736 | 2 | 0 |
| `hs300_turnover_chg_20d` | 1.0 | 1.0 | 0 | 0 |
| `hs300_turnover_z` | 0.29670327 | 0.53406589 | 9 | 0 |
| `hsciei_mom_20d` | 0.12087911 | 0.3263736 | 11 | 0 |
| `hsi_mom_20d` | 0.07992008 | 0.3263736 | 8 | 0 |
| `hsi_rel_hs300_20d` | 0.17382618 | 0.3610236 | 2 | 0 |
| `if_net_short_chg_1m` | 1.0 | 1.0 | 0 | 0 |
| `m1_m2_scissors` | 0.11988012 | 0.3263736 | 4 | 0 |
| `m1_m2_scissors_chg_1m` | 1.0 | 1.0 | 0 | 0 |
| `m2_yoy` | 0.4075924 | 0.64735264 | 8 | 0 |
| `margin_safety_z` | 0.08191808 | 0.3263736 | 2 | 0 |
| `market_breadth_above_ma20` | 0.39160842 | 0.64735264 | 7 | 0 |
| `market_emotion_score` | 1.0 | 1.0 | 0 | 0 |
| `market_profit_score` | 1.0 | 1.0 | 0 | 0 |
| `market_speculation_score` | 1.0 | 1.0 | 0 | 0 |
| `market_trend_score` | 0.10789212 | 0.3263736 | 6 | 0 |
| `nh_nl_diff_20d` | 0.63536466 | 0.95304699 | 6 | 0 |
| `nh_nl_diff_z` | 0.14385616 | 0.33041956 | 4 | 0 |
| `pmi` | 0.23976025 | 0.46239477 | 5 | 0 |
| `ppi_yoy` | 1.0 | 1.0 | 0 | 0 |
| `qvix_z_252` | 0.14685314 | 0.33041956 | 7 | 0 |
| `shibor_3m` | 0.07192806 | 0.3263736 | 6 | 0 |
| `shibor_3m_chg_20d` | 1.0 | 1.0 | 0 | 0 |
| `shibor_tightness_z` | 0.11688309 | 0.3263736 | 9 | 0 |
| `term_spread_10y_2y` | 1.0 | 1.0 | 0 | 0 |

## 数据缺口


## 边界

- This is a confirmation screen on the R576 candidate set, not a new discovery sample.
- Block permutation with block size 5 addresses 5-day forward-return overlap; macro states persist longer and block sizes 20/60 are disclosed as sensitivity checks.
- Recent diagnostics are disclosure-only and were not used for selection.
- The candidate set was selected by R576's weaker independent-permutation test; selection bias is inherited.
- No active version, orders, leverage or production enablement is produced.
