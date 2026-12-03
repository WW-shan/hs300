# R576 宏观状态条件 IC 筛选

> 统计筛选，不是组合收益或交易结论；近期仅披露，不参与选择。
> 每个宏观因子按训练期中位数拆成低/高两态，宏观值使用 T-1 可得口径。

## 候选覆盖

| 候选 | 非空覆盖 | 有效日期(>=30) | 中位横截面 |
| --- | ---: | ---: | ---: |
| `ext_alt_hs300_cs_spread_60d` | 80.73% | 825 | 239.0 |
| `ext_alt_hs300_dividend_yield` | 77.08% | 825 | 227.0 |
| `ext_alt_hs300_fund_holding_ratio_low` | 27.93% | 825 | 79.0 |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | 73.52% | 825 | 215.0 |
| `ext_alt_hs300_holder_top10_share_chg_yoy` | 80.32% | 825 | 238.0 |
| `ext_alt_hs300_idio_vol_20d_low` | 80.73% | 825 | 239.0 |
| `ext_alt_hs300_idio_vol_40d_low` | 80.73% | 825 | 239.0 |
| `ext_alt_hs300_idio_vol_60d_low` | 80.73% | 825 | 239.0 |
| `ext_alt_hs300_lhb_event_count_20d_low` | 80.73% | 825 | 239.0 |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 80.73% | 825 | 239.0 |
| `ext_alt_hs300_short_ratio_low` | 27.85% | 825 | 79.0 |
| `ext_alt_hs300_vol_of_vol_20d_low` | 80.73% | 825 | 239.0 |
| `ext_alt_hs300_vol_of_vol_60d_low` | 80.73% | 825 | 239.0 |

## 显著条件交互

- 配对总数：351
- 宏观因子数：27
- 入选交互：116

| 宏观因子 | 候选因子 | IC 差(高-低) | 置换 p | pair q | macro q | 方向 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `m2_yoy` | `ext_alt_hs300_dividend_yield` | +0.058368 | 0.001998 | 0.016309 | 0.023377 | high_state_better |
| `shibor_3m` | `ext_alt_hs300_dividend_yield` | +0.041537 | 0.021978 | 0.091837 | 0.023377 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_dividend_yield` | +0.064341 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_dividend_yield` | -0.044773 | 0.012987 | 0.059201 | 0.023377 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_dividend_yield` | +0.057306 | 0.002997 | 0.022382 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_dividend_yield` | +0.102225 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_dividend_yield` | -0.037218 | 0.039960 | 0.144598 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_dividend_yield` | -0.048420 | 0.007992 | 0.041869 | 0.023377 | low_state_better |
| `m1_m2_scissors` | `ext_alt_hs300_fund_holding_ratio_low` | -0.050217 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_fund_holding_ratio_low` | +0.025152 | 0.052947 | 0.168949 | 0.023377 | high_state_better |
| `pmi` | `ext_alt_hs300_fund_holding_ratio_low` | +0.046326 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `shibor_3m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.049298 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_fund_holding_ratio_low` | +0.043872 | 0.001998 | 0.016309 | 0.023377 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_fund_holding_ratio_low` | -0.023692 | 0.051948 | 0.168831 | 0.043831 | low_state_better |
| `qvix_z_252` | `ext_alt_hs300_fund_holding_ratio_low` | -0.042022 | 0.001998 | 0.016309 | 0.023377 | low_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.029088 | 0.025974 | 0.106010 | 0.082506 | low_state_better |
| `nh_nl_diff_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.024546 | 0.044955 | 0.157792 | 0.023377 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.045838 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.033568 | 0.011988 | 0.056862 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.024642 | 0.063936 | 0.195144 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.027819 | 0.032967 | 0.127159 | 0.023377 | low_state_better |
| `margin_safety_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.039081 | 0.004995 | 0.029716 | 0.023377 | low_state_better |
| `m1_m2_scissors` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.014934 | 0.018981 | 0.081248 | 0.023377 | high_state_better |
| `cpi_yoy` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.012429 | 0.048951 | 0.163636 | 0.023377 | low_state_better |
| `shibor_3m` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.015634 | 0.010989 | 0.053571 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.027032 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.026933 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hsi_rel_hs300_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.011769 | 0.053946 | 0.170586 | 0.136364 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.014054 | 0.028971 | 0.115555 | 0.023377 | low_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_holder_top10_share_chg_yoy` | +0.023682 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.022553 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.024296 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hsi_rel_hs300_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.016379 | 0.006993 | 0.037762 | 0.136364 | low_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.017120 | 0.034965 | 0.133399 | 0.082506 | low_state_better |
| `nh_nl_diff_z` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.022662 | 0.005994 | 0.033934 | 0.023377 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.027157 | 0.005994 | 0.033934 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.048225 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `pmi` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.019071 | 0.001998 | 0.016309 | 0.023377 | low_state_better |
| `cpi_yoy` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.020459 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `shibor_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.024763 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.012171 | 0.042957 | 0.152302 | 0.043831 | low_state_better |
| `nh_nl_diff_z` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.012973 | 0.037962 | 0.140260 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.012695 | 0.032967 | 0.127159 | 0.023377 | high_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.015696 | 0.006993 | 0.037762 | 0.023377 | high_state_better |
| `m1_m2_scissors` | `ext_alt_hs300_short_ratio_low` | -0.041584 | 0.002997 | 0.022382 | 0.023377 | low_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_short_ratio_low` | +0.045906 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `ah_premium_z` | `ext_alt_hs300_short_ratio_low` | +0.053452 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_short_ratio_low` | +0.067285 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.045361 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.048551 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `margin_safety_z` | `ext_alt_hs300_short_ratio_low` | -0.046372 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `m1_m2_scissors` | `ext_alt_hs300_idio_vol_40d_low` | -0.032324 | 0.017982 | 0.077922 | 0.023377 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_idio_vol_40d_low` | +0.043412 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `pmi` | `ext_alt_hs300_idio_vol_40d_low` | +0.025611 | 0.067932 | 0.197059 | 0.023377 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_idio_vol_40d_low` | +0.036702 | 0.003996 | 0.026973 | 0.023377 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_idio_vol_40d_low` | +0.038067 | 0.006993 | 0.037762 | 0.043831 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_idio_vol_40d_low` | +0.039717 | 0.004995 | 0.029716 | 0.023377 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_idio_vol_40d_low` | -0.041378 | 0.004995 | 0.029716 | 0.023377 | low_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_40d_low` | -0.032884 | 0.017982 | 0.077922 | 0.082506 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_idio_vol_40d_low` | -0.035321 | 0.013986 | 0.062937 | 0.023377 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_idio_vol_40d_low` | +0.037976 | 0.003996 | 0.026973 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_40d_low` | +0.081728 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_idio_vol_40d_low` | -0.026425 | 0.063936 | 0.195144 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_idio_vol_40d_low` | -0.037806 | 0.008991 | 0.046409 | 0.023377 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.027106 | 0.066933 | 0.197059 | 0.023377 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.051274 | 0.001998 | 0.016309 | 0.023377 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.034575 | 0.025974 | 0.106010 | 0.023377 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.028141 | 0.046953 | 0.160005 | 0.023377 | low_state_better |
| `nh_nl_diff_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.052894 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.029128 | 0.051948 | 0.168831 | 0.023377 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.044513 | 0.007992 | 0.041869 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.074074 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.027412 | 0.066933 | 0.197059 | 0.023377 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_idio_vol_60d_low` | +0.044028 | 0.001998 | 0.016309 | 0.023377 | high_state_better |
| `pmi` | `ext_alt_hs300_idio_vol_60d_low` | +0.025048 | 0.066933 | 0.197059 | 0.023377 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_idio_vol_60d_low` | +0.032667 | 0.028971 | 0.115555 | 0.023377 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_idio_vol_60d_low` | +0.043379 | 0.001998 | 0.016309 | 0.043831 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_idio_vol_60d_low` | +0.045332 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_idio_vol_60d_low` | -0.046000 | 0.003996 | 0.026973 | 0.023377 | low_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_60d_low` | -0.035429 | 0.012987 | 0.059201 | 0.082506 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_idio_vol_60d_low` | -0.030533 | 0.037962 | 0.140260 | 0.023377 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_idio_vol_60d_low` | +0.046430 | 0.004995 | 0.029716 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_60d_low` | +0.095303 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_idio_vol_60d_low` | -0.031845 | 0.039960 | 0.144598 | 0.023377 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_idio_vol_20d_low` | +0.047331 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `pmi` | `ext_alt_hs300_idio_vol_20d_low` | +0.026947 | 0.045954 | 0.158136 | 0.023377 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_idio_vol_20d_low` | +0.027891 | 0.041958 | 0.150278 | 0.023377 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_idio_vol_20d_low` | +0.034606 | 0.009990 | 0.049387 | 0.043831 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_idio_vol_20d_low` | +0.038697 | 0.003996 | 0.026973 | 0.023377 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_idio_vol_20d_low` | -0.034113 | 0.009990 | 0.049387 | 0.023377 | low_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_20d_low` | -0.035151 | 0.009990 | 0.049387 | 0.082506 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_idio_vol_20d_low` | -0.025434 | 0.060939 | 0.189289 | 0.023377 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_idio_vol_20d_low` | +0.026517 | 0.037962 | 0.140260 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_20d_low` | +0.075726 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `hsi_mom_20d` | `ext_alt_hs300_idio_vol_20d_low` | -0.027468 | 0.047952 | 0.161838 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_idio_vol_20d_low` | -0.039689 | 0.004995 | 0.029716 | 0.023377 | low_state_better |
| `m2_yoy` | `ext_alt_hs300_cs_spread_60d` | -0.048209 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `shibor_3m` | `ext_alt_hs300_cs_spread_60d` | -0.026989 | 0.067932 | 0.197059 | 0.023377 | low_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_cs_spread_60d` | -0.050394 | 0.001998 | 0.016309 | 0.023377 | low_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_cs_spread_60d` | -0.043854 | 0.004995 | 0.029716 | 0.043831 | low_state_better |
| `market_trend_score` | `ext_alt_hs300_cs_spread_60d` | -0.047548 | 0.001998 | 0.016309 | 0.023377 | low_state_better |
| `qvix_z_252` | `ext_alt_hs300_cs_spread_60d` | +0.044377 | 0.002997 | 0.022382 | 0.023377 | high_state_better |
| `nh_nl_diff_20d` | `ext_alt_hs300_cs_spread_60d` | +0.040631 | 0.003996 | 0.026973 | 0.082506 | high_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_cs_spread_60d` | +0.041266 | 0.005994 | 0.033934 | 0.023377 | high_state_better |
| `ah_premium_z` | `ext_alt_hs300_cs_spread_60d` | -0.028041 | 0.045954 | 0.158136 | 0.023377 | low_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_cs_spread_60d` | -0.092724 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hsciei_mom_20d` | `ext_alt_hs300_cs_spread_60d` | +0.025282 | 0.067932 | 0.197059 | 0.023377 | high_state_better |
| `m2_yoy` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.042162 | 0.004995 | 0.029716 | 0.023377 | high_state_better |
| `shibor_3m` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.027953 | 0.032967 | 0.127159 | 0.023377 | high_state_better |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.054362 | 0.000999 | 0.010313 | 0.023377 | high_state_better |
| `market_breadth_above_ma20` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.032806 | 0.011988 | 0.056862 | 0.043831 | high_state_better |
| `market_trend_score` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.034849 | 0.012987 | 0.059201 | 0.023377 | high_state_better |
| `qvix_z_252` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.051157 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.050583 | 0.000999 | 0.010313 | 0.023377 | low_state_better |
| `ah_premium_z` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.038547 | 0.002997 | 0.022382 | 0.023377 | high_state_better |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.070773 | 0.000999 | 0.010313 | 0.023377 | high_state_better |

## 宏观摘要

| 宏观因子 | 阈值 | macro p | macro q | 最佳候选 | 最佳 p | 入选数 |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| `ah_premium_chg_1m` | 0.009971 | 0.012987 | 0.0233766 | `ext_alt_hs300_dividend_yield` | 0.000999 | 11 |
| `ah_premium_z` | 0.606386 | 0.012987 | 0.0233766 | `ext_alt_hs300_short_ratio_low` | 0.000999 | 9 |
| `cpi_yoy` | 0.4 | 0.012987 | 0.0233766 | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 0.000999 | 2 |
| `hs300_turnover_chg_20d` | -0.017981 | 1.0 | 1.0 | `ext_alt_hs300_cs_spread_60d` | 0.22677323 | 0 |
| `hs300_turnover_z` | -0.322786 | 0.012987 | 0.0233766 | `ext_alt_hs300_fund_holding_ratio_low` | 0.000999 | 9 |
| `hsciei_mom_20d` | -0.012166 | 0.012987 | 0.0233766 | `ext_alt_hs300_holder_top10_share_chg_qoq` | 0.000999 | 11 |
| `hsi_mom_20d` | -0.012102 | 0.012987 | 0.0233766 | `ext_alt_hs300_holder_top10_share_chg_qoq` | 0.000999 | 8 |
| `hsi_rel_hs300_20d` | -0.004246 | 0.09090913 | 0.1363637 | `ext_alt_hs300_holder_top10_share_chg_yoy` | 0.00699301 | 2 |
| `if_net_short_chg_1m` | -0.000293 | 1.0 | 1.0 | `ext_alt_hs300_fund_holding_ratio_low` | 0.22477522 | 0 |
| `m1_m2_scissors` | -7.8 | 0.012987 | 0.0233766 | `ext_alt_hs300_fund_holding_ratio_low` | 0.000999 | 4 |
| `m1_m2_scissors_chg_1m` | 0.2 | 0.68831165 | 0.84474612 | `ext_alt_hs300_lhb_event_count_20d_low` | 0.05294705 | 0 |
| `m2_yoy` | 10.5 | 0.012987 | 0.0233766 | `ext_alt_hs300_idio_vol_40d_low` | 0.000999 | 8 |
| `margin_safety_z` | 0.472649 | 0.012987 | 0.0233766 | `ext_alt_hs300_short_ratio_low` | 0.000999 | 2 |
| `market_breadth_above_ma20` | 0.4493 | 0.025974 | 0.04383113 | `ext_alt_hs300_idio_vol_60d_low` | 0.001998 | 7 |
| `market_emotion_score` | 46.0 | 0.64935065 | 0.83487941 | `ext_alt_hs300_holder_top10_share_chg_yoy` | 0.04995005 | 0 |
| `market_profit_score` | 46.0 | 1.0 | 1.0 | `ext_alt_hs300_holder_top10_share_chg_yoy` | 0.2987013 | 0 |
| `market_speculation_score` | 0.0 | 0.92207791 | 1.0 | `ext_alt_hs300_lhb_event_count_20d_low` | 0.07092907 | 0 |
| `market_trend_score` | 48.0 | 0.012987 | 0.0233766 | `ext_alt_hs300_idio_vol_60d_low` | 0.000999 | 6 |
| `nh_nl_diff_20d` | -0.021323 | 0.051948 | 0.08250565 | `ext_alt_hs300_cs_spread_60d` | 0.003996 | 6 |
| `nh_nl_diff_z` | 0.395128 | 0.012987 | 0.0233766 | `ext_alt_hs300_vol_of_vol_60d_low` | 0.000999 | 4 |
| `pmi` | 49.4 | 0.012987 | 0.0233766 | `ext_alt_hs300_fund_holding_ratio_low` | 0.000999 | 5 |
| `ppi_yoy` | -2.5 | 0.22077926 | 0.31373895 | `ext_alt_hs300_idio_vol_20d_low` | 0.01698302 | 0 |
| `qvix_z_252` | -0.297077 | 0.012987 | 0.0233766 | `ext_alt_hs300_vol_of_vol_20d_low` | 0.000999 | 7 |
| `shibor_3m` | 2.09 | 0.012987 | 0.0233766 | `ext_alt_hs300_fund_holding_ratio_low` | 0.000999 | 6 |
| `shibor_3m_chg_20d` | -0.033 | 0.93506491 | 1.0 | `ext_alt_hs300_vol_of_vol_60d_low` | 0.07192807 | 0 |
| `shibor_tightness_z` | -0.981726 | 0.012987 | 0.0233766 | `ext_alt_hs300_dividend_yield` | 0.000999 | 9 |
| `term_spread_10y_2y` | 0.4806 | 0.25974026 | 0.35064935 | `ext_alt_hs300_holder_top10_share_chg_yoy` | 0.01998002 | 0 |

## 数据缺口


## 负知识

- m1_m2_scissors x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.02801, pair_q=0.2891718742207792)
- m1_m2_scissors_chg_1m x ext_alt_hs300_dividend_yield failed conditional gate (diff=0.014044, pair_q=0.6228834448101266)
- pmi x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.003222, pair_q=0.9300760224695122)
- cpi_yoy x ext_alt_hs300_dividend_yield failed conditional gate (diff=0.012129, pair_q=0.7133900575862069)
- ppi_yoy x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.005177, pair_q=0.8936611953291534)
- shibor_3m_chg_20d x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.022621, pair_q=0.452450775483871)
- term_spread_10y_2y x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.021356, pair_q=0.452450775483871)
- market_breadth_above_ma20 x ext_alt_hs300_dividend_yield failed conditional gate (diff=0.027032, pair_q=0.2772025345945946)
- market_profit_score x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.004436, pair_q=0.8936611953291534)
- market_trend_score x ext_alt_hs300_dividend_yield failed conditional gate (diff=0.025754, pair_q=0.33322577422360244)
- market_speculation_score x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.022635, pair_q=0.452450775483871)
- market_emotion_score x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.008524, pair_q=0.8211249178057555)
- qvix_z_252 x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.031993, pair_q=0.22314048545454546)
- nh_nl_diff_20d x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.030168, pair_q=0.25155279782608697)
- nh_nl_diff_z x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.028193, pair_q=0.2623906708163265)
- hs300_turnover_chg_20d x ext_alt_hs300_dividend_yield failed conditional gate (diff=0.021163, pair_q=0.45454544571428573)
- hsi_rel_hs300_20d x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.014843, pair_q=0.6228834448101266)
- if_net_short_chg_1m x ext_alt_hs300_dividend_yield failed conditional gate (diff=0.004479, pair_q=0.8936611953291534)
- margin_safety_z x ext_alt_hs300_dividend_yield failed conditional gate (diff=-0.008356, pair_q=0.8104752385714287)
- m1_m2_scissors_chg_1m x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.018537, pair_q=0.28004881288590605)
- cpi_yoy x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.004786, pair_q=0.8498376656250001)
- ppi_yoy x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.004535, pair_q=0.8718526368367346)
- shibor_3m_chg_20d x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.004088, pair_q=0.8760370108695653)
- term_spread_10y_2y x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.013969, pair_q=0.494728036039604)
- market_profit_score x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.00475, pair_q=0.8507162996907217)
- market_trend_score x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.008869, pair_q=0.6815834718072289)
- market_speculation_score x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=0.003614, pair_q=0.8760370108695653)
- market_emotion_score x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.005223, pair_q=0.8358789143661972)
- hs300_turnover_chg_20d x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=-0.011689, pair_q=0.565931748139535)
- ah_premium_z x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=0.013515, pair_q=0.494728036039604)
- hsi_rel_hs300_20d x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=0.010125, pair_q=0.6166592065086207)
- if_net_short_chg_1m x ext_alt_hs300_fund_holding_ratio_low failed conditional gate (diff=0.015847, pair_q=0.45083486982857146)
- m1_m2_scissors_chg_1m x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=0.009708, pair_q=0.2623906708163265)
- m2_yoy x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=0.007635, pair_q=0.452450775483871)
- pmi x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=-0.00783, pair_q=0.4070037005357142)
- ppi_yoy x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=-0.010159, pair_q=0.22017517116279073)
- shibor_3m_chg_20d x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=0.003968, pair_q=0.7133900575862069)
- shibor_tightness_z x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=0.002531, pair_q=0.8358789143661972)
- term_spread_10y_2y x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=-0.008757, pair_q=0.34639904945454547)
- market_breadth_above_ma20 x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=0.001957, pair_q=0.8760370108695653)

## 边界

- This is a conditional IC screen, not a portfolio backtest or trading recommendation.
- Only coverage and non-null counts were inspected before the protocol freeze; no conditional IC was computed.
- Macro states use one-session T-1 availability shift and a training-window median split.
- The 5-day forward returns overlap; the permutation test only tests state-label association, not Newey-West significance.
- Recent diagnostics are disclosure-only and were not used for selection.
- Macro and candidate definitions remain research inputs; no active version, orders, leverage or production enablement is produced.

_其余 195 条负知识见 JSON 结果。_
