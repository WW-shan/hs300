# R577A 配对级门禁修订

> 读取 R577 冻结结果，不重算区块置换；把 pair 级 BH 作为主门禁，宏级 FDR 仅作诊断。

## 结论

- R577 继承配对：116
- 配对级门禁确认：73
- 建议：`proceed_to_portfolio_construction`

## 确认保留的交互

| 宏观因子 | 候选因子 | R577 IC 差 | 区块 p | pair q | 方向 |
| --- | --- | ---: | ---: | ---: | --- |
| `m2_yoy` | `ext_alt_hs300_dividend_yield` | +0.058368 | 0.073926 | 0.171508 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_dividend_yield` | +0.064341 | 0.040959 | 0.152756 | high_state_better |
| `ah_premium_z` | `ext_alt_hs300_dividend_yield` | +0.057306 | 0.091908 | 0.171957 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_dividend_yield` | +0.102225 | 0.000999 | 0.023177 | high_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_dividend_yield` | -0.048420 | 0.100899 | 0.179094 | low_state_better |
| `m1_m2_scissors` | `ext_alt_hs300_fund_holding_ratio_low` | -0.050217 | 0.029970 | 0.152756 | low_state_better |
| `pmi` | `ext_alt_hs300_fund_holding_ratio_low` | +0.046326 | 0.047952 | 0.152756 | high_state_better |
| `shibor_3m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.049298 | 0.046953 | 0.152756 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_fund_holding_ratio_low` | +0.043872 | 0.057942 | 0.152756 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_fund_holding_ratio_low` | -0.042022 | 0.046953 | 0.152756 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.045838 | 0.041958 | 0.152756 | low_state_better |
| `margin_safety_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.039081 | 0.079920 | 0.171957 | low_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.027032 | 0.009990 | 0.106970 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.026933 | 0.010989 | 0.106970 | low_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_holder_top10_share_chg_yoy` | +0.023682 | 0.045954 | 0.152756 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.022553 | 0.037962 | 0.152756 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.024296 | 0.024975 | 0.152756 | low_state_better |
| `hsi_rel_hs300_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.016379 | 0.086913 | 0.171957 | low_state_better |
| `nh_nl_diff_z` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.022662 | 0.088911 | 0.171957 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.027157 | 0.041958 | 0.152756 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.048225 | 0.000999 | 0.023177 | high_state_better |
| `pmi` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.019071 | 0.052947 | 0.152756 | low_state_better |
| `cpi_yoy` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.020459 | 0.049950 | 0.152756 | high_state_better |
| `shibor_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.024763 | 0.011988 | 0.106970 | high_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.015696 | 0.082917 | 0.171957 | high_state_better |
| `m1_m2_scissors` | `ext_alt_hs300_short_ratio_low` | -0.041584 | 0.064935 | 0.160265 | low_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_short_ratio_low` | +0.045906 | 0.031968 | 0.152756 | high_state_better |
| `ah_premium_z` | `ext_alt_hs300_short_ratio_low` | +0.053452 | 0.011988 | 0.106970 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_short_ratio_low` | +0.067285 | 0.004995 | 0.064380 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.045361 | 0.030969 | 0.152756 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.048551 | 0.017982 | 0.130370 | low_state_better |
| `margin_safety_z` | `ext_alt_hs300_short_ratio_low` | -0.046372 | 0.040959 | 0.152756 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_idio_vol_40d_low` | +0.043412 | 0.101898 | 0.179094 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_idio_vol_40d_low` | +0.038067 | 0.088911 | 0.171957 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_idio_vol_40d_low` | +0.039717 | 0.056943 | 0.152756 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_idio_vol_40d_low` | -0.041378 | 0.080919 | 0.171957 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_idio_vol_40d_low` | +0.037976 | 0.123876 | 0.198432 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_40d_low` | +0.081728 | 0.002997 | 0.049665 | high_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_idio_vol_40d_low` | -0.037806 | 0.091908 | 0.171957 | low_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.051274 | 0.046953 | 0.152756 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.034575 | 0.100899 | 0.179094 | high_state_better |
| `nh_nl_diff_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.052894 | 0.035964 | 0.152756 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.044513 | 0.077922 | 0.171957 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.074074 | 0.002997 | 0.049665 | high_state_better |
| `m2_yoy` | `ext_alt_hs300_idio_vol_60d_low` | +0.044028 | 0.087912 | 0.171957 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_idio_vol_60d_low` | +0.043379 | 0.061938 | 0.156192 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_idio_vol_60d_low` | +0.045332 | 0.034965 | 0.152756 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_idio_vol_60d_low` | -0.046000 | 0.060939 | 0.156192 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_idio_vol_60d_low` | +0.046430 | 0.094905 | 0.174746 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_60d_low` | +0.095303 | 0.000999 | 0.023177 | high_state_better |
| `m2_yoy` | `ext_alt_hs300_idio_vol_20d_low` | +0.047331 | 0.050949 | 0.152756 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_idio_vol_20d_low` | +0.034606 | 0.089910 | 0.171957 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_idio_vol_20d_low` | +0.038697 | 0.047952 | 0.152756 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_idio_vol_20d_low` | -0.034113 | 0.119880 | 0.195860 | low_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_20d_low` | -0.035151 | 0.108891 | 0.180448 | low_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_20d_low` | +0.075726 | 0.000999 | 0.023177 | high_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_idio_vol_20d_low` | -0.039689 | 0.073926 | 0.171508 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_cs_spread_60d` | -0.048209 | 0.057942 | 0.152756 | low_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_cs_spread_60d` | -0.050394 | 0.042957 | 0.152756 | low_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_cs_spread_60d` | -0.043854 | 0.055944 | 0.152756 | low_state_better |
| `market_trend_score` | `ext_alt_hs300_cs_spread_60d` | -0.047548 | 0.017982 | 0.130370 | low_state_better |
| `qvix_z_252` | `ext_alt_hs300_cs_spread_60d` | +0.044377 | 0.070929 | 0.171412 | high_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_cs_spread_60d` | +0.040631 | 0.105894 | 0.179704 | high_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_cs_spread_60d` | +0.041266 | 0.106893 | 0.179704 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_cs_spread_60d` | -0.092724 | 0.000999 | 0.023177 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.042162 | 0.078921 | 0.171957 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.054362 | 0.012987 | 0.107607 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.032806 | 0.124875 | 0.198432 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.034849 | 0.054945 | 0.152756 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.051157 | 0.020979 | 0.143151 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.050583 | 0.032967 | 0.152756 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.038547 | 0.105894 | 0.179704 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.070773 | 0.004995 | 0.064380 | high_state_better |

## 未通过的交互（43 条，前 30 条）

| 宏观因子 | 候选因子 | R577 IC 差 | 区块 p | pair q | 方向一致 |
| --- | --- | ---: | ---: | ---: | --- |
| `shibor_3m` | `ext_alt_hs300_dividend_yield` | 0.041537 | 0.209790 | 0.262588 | True |
| `hs300_turnover_z` | `ext_alt_hs300_dividend_yield` | -0.044773 | 0.171828 | 0.244487 | True |
| `hsi_mom_20d` | `ext_alt_hs300_dividend_yield` | -0.037218 | 0.197802 | 0.262588 | True |
| `m2_yoy` | `ext_alt_hs300_fund_holding_ratio_low` | 0.025152 | 0.292707 | 0.303161 | True |
| `market_breadth_above_ma20` | `ext_alt_hs300_fund_holding_ratio_low` | -0.023692 | 0.229770 | 0.268851 | True |
| `nh_nl_diff_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.029088 | 0.181818 | 0.245243 | True |
| `nh_nl_diff_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.024546 | 0.257742 | 0.293119 | True |
| `ah_premium_chg_1m` | `ext_alt_hs300_fund_holding_ratio_low` | 0.033568 | 0.151848 | 0.234858 | True |
| `hsi_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.024642 | 0.264735 | 0.295667 | True |
| `hsciei_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.027819 | 0.203796 | 0.262588 | True |
| `m1_m2_scissors` | `ext_alt_hs300_holder_top10_share_chg_qoq` | 0.014934 | 0.212787 | 0.262588 | True |
| `cpi_yoy` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.012429 | 0.269730 | 0.295667 | True |
| `shibor_3m` | `ext_alt_hs300_holder_top10_share_chg_qoq` | 0.015634 | 0.172827 | 0.244487 | True |
| `hsi_rel_hs300_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.011769 | 0.224775 | 0.268803 | True |
| `hs300_turnover_z` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.014054 | 0.206793 | 0.262588 | True |
| `nh_nl_diff_20d` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.01712 | 0.180819 | 0.245243 | True |
| `market_breadth_above_ma20` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.012171 | 0.164835 | 0.241908 | True |
| `nh_nl_diff_z` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 0.012973 | 0.166833 | 0.241908 | True |
| `hsi_mom_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 0.012695 | 0.162837 | 0.241908 | True |
| `m1_m2_scissors` | `ext_alt_hs300_idio_vol_40d_low` | -0.032324 | 0.220779 | 0.268803 | True |
| `pmi` | `ext_alt_hs300_idio_vol_40d_low` | 0.025611 | 0.300699 | 0.305975 | True |
| `shibor_tightness_z` | `ext_alt_hs300_idio_vol_40d_low` | 0.036702 | 0.156843 | 0.239392 | True |
| `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_40d_low` | -0.032884 | 0.175824 | 0.245243 | True |
| `hs300_turnover_z` | `ext_alt_hs300_idio_vol_40d_low` | -0.035321 | 0.147852 | 0.231768 | True |
| `hsi_mom_20d` | `ext_alt_hs300_idio_vol_40d_low` | -0.026425 | 0.254745 | 0.292579 | True |
| `m2_yoy` | `ext_alt_hs300_vol_of_vol_60d_low` | 0.027106 | 0.317682 | 0.320445 | True |
| `qvix_z_252` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.028141 | 0.272727 | 0.295667 | True |
| `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.029128 | 0.272727 | 0.295667 | True |
| `hsciei_mom_20d` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.027412 | 0.280719 | 0.301513 | True |
| `pmi` | `ext_alt_hs300_idio_vol_60d_low` | 0.025048 | 0.334665 | 0.334665 | True |

## 宏观摘要

| 宏观因子 | 继承交互 | 确认交互 |
| --- | ---: | ---: |
| `ah_premium_chg_1m` | 11 | 10 |
| `ah_premium_z` | 9 | 7 |
| `cpi_yoy` | 2 | 1 |
| `hs300_turnover_z` | 9 | 3 |
| `hsciei_mom_20d` | 11 | 7 |
| `hsi_mom_20d` | 8 | 3 |
| `hsi_rel_hs300_20d` | 2 | 1 |
| `m1_m2_scissors` | 4 | 2 |
| `m2_yoy` | 8 | 6 |
| `margin_safety_z` | 2 | 2 |
| `market_breadth_above_ma20` | 7 | 5 |
| `market_trend_score` | 6 | 6 |
| `nh_nl_diff_20d` | 6 | 2 |
| `nh_nl_diff_z` | 4 | 2 |
| `pmi` | 5 | 2 |
| `qvix_z_252` | 7 | 6 |
| `shibor_3m` | 6 | 2 |
| `shibor_tightness_z` | 9 | 6 |

## 边界

- This is a derived gate amendment over R577's frozen block-permutation p-values; no IC or p-value was recomputed.
- The candidate set is inherited from R576 and is not an independent discovery or holdout sample.
- Pair-level BH controls the 116 inherited tests; macro-level FDR is diagnostic only, not a gate.
- Recent diagnostics were disclosure-only in R576/R577 and remain non-selective here.
- No active version, orders, leverage or production enablement is produced.
