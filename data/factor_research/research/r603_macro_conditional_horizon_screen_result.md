# R603 R576 因子 × 宏观条件的持有期维度筛查（horizon 10/20）

> research_type=`statistical_screen`；纯统计筛查，不是组合收益或交易结论。
> 数据源：`data/ext_data/alt_hs300_v4_2026_12_04/timeseries`（111 字段）。
> 宏观状态：date-level macro_daily -> T-1 shift -> 训练期中位数 low/high；recent 仅披露。

## 结论

- 结论：`admitted_for_research`
- pair 总数：702（13 factor × 27 macro × 2 horizon）
- finalist：76；horizon 10：31；horizon 20：45
- rejected：626；data_gap macro：0；data_gap pair：0

## 窗口诊断

| horizon | split | first signal | last signal | last label end |
| ---: | --- | --- | --- | --- |
| 10 | train | 2022-05-05 | 2024-12-17 | 2024-12-31 |
| 10 | validation | 2025-01-02 | 2025-09-19 | 2025-10-13 |
| 10 | recent | 2025-10-14 | 2026-10-22 | 2026-11-05 |
| 20 | train | 2022-05-05 | 2024-12-03 | 2024-12-31 |
| 20 | validation | 2025-01-02 | 2025-09-05 | 2025-10-13 |
| 20 | recent | 2025-10-14 | 2026-09-30 | 2026-11-05 |

## (macro, horizon) cell q 摘要（仅列 q <= 0.20）

| macro | horizon | cell p | cell q | passing pairs |
| --- | ---: | ---: | ---: | --- |
| `m1_m2_scissors` | 10 | 0.038961 | 0.123758 | ext_alt_hs300_fund_holding_ratio_low |
| `pmi` | 10 | 0.025974 | 0.116883 | ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_lhb_inst_net_buy_ratio_20d |
| `shibor_3m` | 10 | 0.077922 | 0.191263 | ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_lhb_inst_net_buy_ratio_20d |
| `shibor_tightness_z` | 10 | 0.051948 | 0.155844 | ext_alt_hs300_dividend_yield, ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_short_ratio_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_cs_spread_60d, ext_alt_hs300_vol_of_vol_20d_low |
| `nh_nl_diff_z` | 10 | 0.038961 | 0.123758 | ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_vol_of_vol_60d_low |
| `hs300_turnover_z` | 10 | 0.077922 | 0.191263 | ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_cs_spread_60d, ext_alt_hs300_vol_of_vol_20d_low |
| `ah_premium_z` | 10 | 0.077922 | 0.191263 | ext_alt_hs300_lhb_event_count_20d_low |
| `ah_premium_chg_1m` | 10 | 0.012987 | 0.077922 | ext_alt_hs300_dividend_yield, ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_short_ratio_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_cs_spread_60d, ext_alt_hs300_vol_of_vol_20d_low |
| `hsi_mom_20d` | 10 | 0.012987 | 0.077922 | ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_short_ratio_low |
| `hsciei_mom_20d` | 10 | 0.012987 | 0.077922 | ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_short_ratio_low |
| `m1_m2_scissors` | 20 | 0.012987 | 0.077922 | ext_alt_hs300_fund_holding_ratio_low |
| `pmi` | 20 | 0.012987 | 0.077922 | ext_alt_hs300_lhb_inst_net_buy_ratio_20d |
| `shibor_3m` | 20 | 0.012987 | 0.077922 | ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_lhb_inst_net_buy_ratio_20d |
| `shibor_3m_chg_20d` | 20 | 0.077922 | 0.191263 | ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_holder_top10_share_chg_yoy |
| `shibor_tightness_z` | 20 | 0.012987 | 0.077922 | ext_alt_hs300_dividend_yield, ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_short_ratio_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_cs_spread_60d, ext_alt_hs300_vol_of_vol_20d_low |
| `qvix_z_252` | 20 | 0.038961 | 0.123758 | ext_alt_hs300_fund_holding_ratio_low |
| `nh_nl_diff_20d` | 20 | 0.025974 | 0.116883 | ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_cs_spread_60d, ext_alt_hs300_vol_of_vol_20d_low |
| `nh_nl_diff_z` | 20 | 0.038961 | 0.123758 | ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_vol_of_vol_20d_low |
| `hs300_turnover_z` | 20 | 0.012987 | 0.077922 | ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_cs_spread_60d, ext_alt_hs300_vol_of_vol_20d_low |
| `ah_premium_chg_1m` | 20 | 0.012987 | 0.077922 | ext_alt_hs300_dividend_yield, ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_short_ratio_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_cs_spread_60d, ext_alt_hs300_vol_of_vol_20d_low |
| `hsi_mom_20d` | 20 | 0.025974 | 0.116883 | ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_lhb_inst_net_buy_ratio_20d, ext_alt_hs300_short_ratio_low |
| `hsciei_mom_20d` | 20 | 0.038961 | 0.123758 | ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_lhb_inst_net_buy_ratio_20d, ext_alt_hs300_short_ratio_low |

## Finalists

| horizon | macro | factor | IC diff(high-low) | sign | block p | pair q | cell q |
| ---: | --- | --- | ---: | --- | ---: | ---: | ---: |
| 10 | `m1_m2_scissors` | `ext_alt_hs300_fund_holding_ratio_low` | -0.079130 | negative | 0.002997 | 0.053946 | 0.123758 |
| 10 | `pmi` | `ext_alt_hs300_fund_holding_ratio_low` | +0.054103 | positive | 0.024975 | 0.186516 | 0.116883 |
| 10 | `pmi` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.038997 | negative | 0.001998 | 0.043831 | 0.116883 |
| 10 | `shibor_3m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.065426 | positive | 0.005994 | 0.082506 | 0.191263 |
| 10 | `shibor_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.032099 | positive | 0.006993 | 0.094406 | 0.191263 |
| 10 | `shibor_tightness_z` | `ext_alt_hs300_dividend_yield` | +0.097409 | positive | 0.008991 | 0.105195 | 0.155844 |
| 10 | `shibor_tightness_z` | `ext_alt_hs300_fund_holding_ratio_low` | +0.065130 | positive | 0.007992 | 0.100186 | 0.155844 |
| 10 | `shibor_tightness_z` | `ext_alt_hs300_short_ratio_low` | +0.071578 | positive | 0.003996 | 0.066790 | 0.155844 |
| 10 | `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.080691 | positive | 0.004995 | 0.077922 | 0.155844 |
| 10 | `shibor_tightness_z` | `ext_alt_hs300_cs_spread_60d` | -0.069804 | negative | 0.016983 | 0.145391 | 0.155844 |
| 10 | `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.081484 | positive | 0.003996 | 0.066790 | 0.155844 |
| 10 | `nh_nl_diff_z` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.035454 | negative | 0.009990 | 0.106257 | 0.123758 |
| 10 | `nh_nl_diff_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.087080 | negative | 0.002997 | 0.053946 | 0.123758 |
| 10 | `hs300_turnover_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.067112 | negative | 0.005994 | 0.082506 | 0.191263 |
| 10 | `hs300_turnover_z` | `ext_alt_hs300_cs_spread_60d` | +0.064697 | positive | 0.019980 | 0.161218 | 0.191263 |
| 10 | `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.068577 | negative | 0.009990 | 0.106257 | 0.191263 |
| 10 | `ah_premium_z` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.037816 | positive | 0.005994 | 0.082506 | 0.191263 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_dividend_yield` | +0.128716 | positive | 0.001998 | 0.043831 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.077307 | positive | 0.000999 | 0.035065 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_short_ratio_low` | +0.086724 | positive | 0.001998 | 0.043831 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_40d_low` | +0.102013 | positive | 0.000999 | 0.035065 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.092143 | positive | 0.002997 | 0.053946 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_60d_low` | +0.117201 | positive | 0.000999 | 0.035065 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_20d_low` | +0.091812 | positive | 0.000999 | 0.035065 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_cs_spread_60d` | -0.121704 | negative | 0.000999 | 0.035065 | 0.077922 |
| 10 | `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.092379 | positive | 0.001998 | 0.043831 | 0.077922 |
| 10 | `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.038733 | negative | 0.000999 | 0.035065 | 0.077922 |
| 10 | `hsi_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.056621 | negative | 0.018981 | 0.154938 | 0.077922 |
| 10 | `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.039621 | negative | 0.000999 | 0.035065 | 0.077922 |
| 10 | `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.027179 | negative | 0.017982 | 0.152089 | 0.077922 |
| 10 | `hsciei_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.062691 | negative | 0.008991 | 0.105195 | 0.077922 |
| 20 | `m1_m2_scissors` | `ext_alt_hs300_fund_holding_ratio_low` | -0.110664 | negative | 0.000999 | 0.035065 | 0.077922 |
| 20 | `pmi` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.052118 | negative | 0.000999 | 0.035065 | 0.077922 |
| 20 | `shibor_3m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.083120 | positive | 0.003996 | 0.066790 | 0.077922 |
| 20 | `shibor_3m` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.034183 | positive | 0.007992 | 0.100186 | 0.077922 |
| 20 | `shibor_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.042538 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `shibor_3m_chg_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.028668 | negative | 0.022977 | 0.181234 | 0.191263 |
| 20 | `shibor_3m_chg_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.036019 | negative | 0.005994 | 0.082506 | 0.191263 |
| 20 | `shibor_tightness_z` | `ext_alt_hs300_dividend_yield` | +0.143489 | positive | 0.001998 | 0.043831 | 0.077922 |
| 20 | `shibor_tightness_z` | `ext_alt_hs300_fund_holding_ratio_low` | +0.109004 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `shibor_tightness_z` | `ext_alt_hs300_short_ratio_low` | +0.109650 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.109317 | positive | 0.001998 | 0.043831 | 0.077922 |
| 20 | `shibor_tightness_z` | `ext_alt_hs300_cs_spread_60d` | -0.091611 | negative | 0.001998 | 0.043831 | 0.077922 |
| 20 | `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.104468 | positive | 0.001998 | 0.043831 | 0.077922 |
| 20 | `qvix_z_252` | `ext_alt_hs300_fund_holding_ratio_low` | -0.072192 | negative | 0.002997 | 0.053946 | 0.123758 |
| 20 | `nh_nl_diff_20d` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.048880 | negative | 0.001998 | 0.043831 | 0.116883 |
| 20 | `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_40d_low` | -0.089598 | negative | 0.005994 | 0.082506 | 0.116883 |
| 20 | `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_60d_low` | -0.088761 | negative | 0.005994 | 0.082506 | 0.116883 |
| 20 | `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_20d_low` | -0.094539 | negative | 0.001998 | 0.043831 | 0.116883 |
| 20 | `nh_nl_diff_20d` | `ext_alt_hs300_cs_spread_60d` | +0.091253 | positive | 0.004995 | 0.077922 | 0.116883 |
| 20 | `nh_nl_diff_20d` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.066411 | negative | 0.015984 | 0.142035 | 0.116883 |
| 20 | `nh_nl_diff_z` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.033999 | negative | 0.026973 | 0.197240 | 0.123758 |
| 20 | `nh_nl_diff_z` | `ext_alt_hs300_idio_vol_40d_low` | -0.081827 | negative | 0.009990 | 0.106257 | 0.123758 |
| 20 | `nh_nl_diff_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.094925 | negative | 0.002997 | 0.053946 | 0.123758 |
| 20 | `nh_nl_diff_z` | `ext_alt_hs300_idio_vol_60d_low` | -0.085792 | negative | 0.007992 | 0.100186 | 0.123758 |
| 20 | `nh_nl_diff_z` | `ext_alt_hs300_idio_vol_20d_low` | -0.069263 | negative | 0.011988 | 0.113724 | 0.123758 |
| 20 | `nh_nl_diff_z` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.071742 | negative | 0.011988 | 0.113724 | 0.123758 |
| 20 | `hs300_turnover_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.104275 | negative | 0.000999 | 0.035065 | 0.077922 |
| 20 | `hs300_turnover_z` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.034030 | negative | 0.007992 | 0.100186 | 0.077922 |
| 20 | `hs300_turnover_z` | `ext_alt_hs300_cs_spread_60d` | +0.079258 | positive | 0.016983 | 0.145391 | 0.077922 |
| 20 | `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.066419 | negative | 0.024975 | 0.186516 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_dividend_yield` | +0.146713 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.078793 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_short_ratio_low` | +0.092214 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_40d_low` | +0.107655 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.095793 | positive | 0.002997 | 0.053946 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_60d_low` | +0.130109 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_20d_low` | +0.102624 | positive | 0.000999 | 0.035065 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_cs_spread_60d` | -0.131130 | negative | 0.000999 | 0.035065 | 0.077922 |
| 20 | `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.096005 | positive | 0.001998 | 0.043831 | 0.077922 |
| 20 | `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.038709 | negative | 0.001998 | 0.043831 | 0.116883 |
| 20 | `hsi_mom_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.026498 | positive | 0.024975 | 0.186516 | 0.116883 |
| 20 | `hsi_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.070831 | negative | 0.004995 | 0.077922 | 0.116883 |
| 20 | `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.036409 | negative | 0.002997 | 0.053946 | 0.123758 |
| 20 | `hsciei_mom_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.027901 | positive | 0.016983 | 0.145391 | 0.123758 |
| 20 | `hsciei_mom_20d` | `ext_alt_hs300_short_ratio_low` | -0.074388 | negative | 0.008991 | 0.105195 | 0.123758 |

## 与 R576 horizon-5 的 73 对重叠

- R577A horizon-5 confirmed：73 对。
- R603 finalist 中与这 73 对重叠：63 个 pair-horizon （distinct pair：35）；horizon 10：31；horizon 20：32。

| macro | factor | horizon | IC diff |
| --- | --- | ---: | ---: |
| `m1_m2_scissors` | `ext_alt_hs300_fund_holding_ratio_low` | 10 | -0.079130 |
| `pmi` | `ext_alt_hs300_fund_holding_ratio_low` | 10 | +0.054103 |
| `pmi` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 10 | -0.038997 |
| `shibor_3m` | `ext_alt_hs300_fund_holding_ratio_low` | 10 | +0.065426 |
| `shibor_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 10 | +0.032099 |
| `shibor_tightness_z` | `ext_alt_hs300_dividend_yield` | 10 | +0.097409 |
| `shibor_tightness_z` | `ext_alt_hs300_fund_holding_ratio_low` | 10 | +0.065130 |
| `shibor_tightness_z` | `ext_alt_hs300_short_ratio_low` | 10 | +0.071578 |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_60d_low` | 10 | +0.080691 |
| `shibor_tightness_z` | `ext_alt_hs300_cs_spread_60d` | 10 | -0.069804 |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_20d_low` | 10 | +0.081484 |
| `nh_nl_diff_z` | `ext_alt_hs300_lhb_event_count_20d_low` | 10 | -0.035454 |
| `nh_nl_diff_z` | `ext_alt_hs300_vol_of_vol_60d_low` | 10 | -0.087080 |
| `hs300_turnover_z` | `ext_alt_hs300_fund_holding_ratio_low` | 10 | -0.067112 |
| `hs300_turnover_z` | `ext_alt_hs300_cs_spread_60d` | 10 | +0.064697 |
| `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_20d_low` | 10 | -0.068577 |
| `ah_premium_z` | `ext_alt_hs300_lhb_event_count_20d_low` | 10 | +0.037816 |
| `ah_premium_chg_1m` | `ext_alt_hs300_dividend_yield` | 10 | +0.128716 |
| `ah_premium_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | 10 | +0.077307 |
| `ah_premium_chg_1m` | `ext_alt_hs300_short_ratio_low` | 10 | +0.086724 |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_40d_low` | 10 | +0.102013 |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_60d_low` | 10 | +0.092143 |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_60d_low` | 10 | +0.117201 |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_20d_low` | 10 | +0.091812 |
| `ah_premium_chg_1m` | `ext_alt_hs300_cs_spread_60d` | 10 | -0.121704 |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_20d_low` | 10 | +0.092379 |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | 10 | -0.038733 |
| `hsi_mom_20d` | `ext_alt_hs300_short_ratio_low` | 10 | -0.056621 |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | 10 | -0.039621 |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | 10 | -0.027179 |
| `hsciei_mom_20d` | `ext_alt_hs300_short_ratio_low` | 10 | -0.062691 |
| `m1_m2_scissors` | `ext_alt_hs300_fund_holding_ratio_low` | 20 | -0.110664 |
| `pmi` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 20 | -0.052118 |
| `shibor_3m` | `ext_alt_hs300_fund_holding_ratio_low` | 20 | +0.083120 |
| `shibor_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 20 | +0.042538 |
| `shibor_tightness_z` | `ext_alt_hs300_dividend_yield` | 20 | +0.143489 |
| `shibor_tightness_z` | `ext_alt_hs300_fund_holding_ratio_low` | 20 | +0.109004 |
| `shibor_tightness_z` | `ext_alt_hs300_short_ratio_low` | 20 | +0.109650 |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_60d_low` | 20 | +0.109317 |
| `shibor_tightness_z` | `ext_alt_hs300_cs_spread_60d` | 20 | -0.091611 |
| `shibor_tightness_z` | `ext_alt_hs300_vol_of_vol_20d_low` | 20 | +0.104468 |
| `qvix_z_252` | `ext_alt_hs300_fund_holding_ratio_low` | 20 | -0.072192 |
| `nh_nl_diff_20d` | `ext_alt_hs300_idio_vol_20d_low` | 20 | -0.094539 |
| `nh_nl_diff_20d` | `ext_alt_hs300_cs_spread_60d` | 20 | +0.091253 |
| `nh_nl_diff_z` | `ext_alt_hs300_lhb_event_count_20d_low` | 20 | -0.033999 |
| `nh_nl_diff_z` | `ext_alt_hs300_vol_of_vol_60d_low` | 20 | -0.094925 |
| `hs300_turnover_z` | `ext_alt_hs300_fund_holding_ratio_low` | 20 | -0.104275 |
| `hs300_turnover_z` | `ext_alt_hs300_cs_spread_60d` | 20 | +0.079258 |
| `hs300_turnover_z` | `ext_alt_hs300_vol_of_vol_20d_low` | 20 | -0.066419 |
| `ah_premium_chg_1m` | `ext_alt_hs300_dividend_yield` | 20 | +0.146713 |
| `ah_premium_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | 20 | +0.078793 |
| `ah_premium_chg_1m` | `ext_alt_hs300_short_ratio_low` | 20 | +0.092214 |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_40d_low` | 20 | +0.107655 |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_60d_low` | 20 | +0.095793 |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_60d_low` | 20 | +0.130109 |
| `ah_premium_chg_1m` | `ext_alt_hs300_idio_vol_20d_low` | 20 | +0.102624 |
| `ah_premium_chg_1m` | `ext_alt_hs300_cs_spread_60d` | 20 | -0.131130 |
| `ah_premium_chg_1m` | `ext_alt_hs300_vol_of_vol_20d_low` | 20 | +0.096005 |
| `hsi_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | 20 | -0.038709 |
| `hsi_mom_20d` | `ext_alt_hs300_short_ratio_low` | 20 | -0.070831 |
| `hsciei_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | 20 | -0.036409 |
| `hsciei_mom_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 20 | +0.027901 |
| `hsciei_mom_20d` | `ext_alt_hs300_short_ratio_low` | 20 | -0.074388 |

## Data gaps

- 无宏观 data gap。

## 边界

- R603 是条件 IC 统计筛查，不是组合回测、收益模拟或交易建议。
- horizon 10/20 的前瞻收益与 R576 horizon=5 的标签重叠（同一价格路径），三组结果不是独立样本，不能视为独立复现。
- R603 复用 R576 的 13 个因子与 27 个宏观状态，因子/宏观选择偏差继承自 R576；这是持有期维度筛查，不是新因子发现。
- recent 窗口是非独立 OOS 披露，且不参与任何选择或 gate。
- 七个宏观字段（ah_premium_chg_1m, ah_premium_z, hs300_turnover_z, margin_safety_z, nh_nl_diff_20d, nh_nl_diff_z, shibor_tightness_z）在 2026-10-19 后停更（最后有值 2026-10-16）；selection 截止 2025-10-13 不受影响，recent 披露已标注尾部缺失。
- R581/R587C 价格面板仍带有 PIT 幸存者偏差披露（中位有效横截面约 248/300），R603 未修复该底层数据限制。
- primary block size=5；horizon 10/20 的标签重叠强于 horizon 5，block 20/60 仅作敏感性披露，不参与 gate。
- 缺失宏观或 state 训练样本不足的 pair 以 p=1.0 保留在固定 702 BH 家族中，不剔除分母。
- 不产生 active version、orders、leverage 或 production enablement。
