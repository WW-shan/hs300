# R587A 未测市场级 conditioner 条件 IC 筛选

> research_type=`statistical_screen`；仅统计筛选，不是组合收益。

## 结论

- 总研究结论：`admitted_for_research`
- 配对总数：169；宏观因子数：13；入选交互：137

## 宏观摘要

| macro | 阈值 | macro p | macro q | 最佳候选 | 最佳 p | 入选数 | valid dates | last valid | covers END |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |
| `bond_mom_20d` | 0.003016 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 9 | 1414 | 2026-11-05 | True |
| `bond_tf_mom_20d` | 0.001863 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 9 | 1414 | 2026-11-05 | True |
| `credit_spread_5y_low` | -0.5482 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 12 | 1414 | 2026-11-05 | True |
| `equity_risk_premium` | 6.478831 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 12 | 1414 | 2026-11-05 | True |
| `equity_risk_premium_chg3m` | 0.042962 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 10 | 1414 | 2026-11-05 | True |
| `etf_share_chg_1m` | 0.061062 | 0.012987 | 0.012987 | `ext_alt_hs300_fund_holding_ratio_low` | 0.000999 | 9 | 1393 | 2026-11-05 | True |
| `etf_share_chg_3m` | 0.224144 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 13 | 1355 | 2026-11-05 | True |
| `hs300_turnover_chg_20d_ext2017` | -0.017981 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 6 | 1414 | 2026-11-05 | True |
| `hs300_turnover_z_ext2017` | -0.398628 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 12 | 1414 | 2026-11-05 | True |
| `margin_safety_chg_20d` | -1.6 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 9 | 1400 | 2026-10-16 | False |
| `market_skew_60d_low` | -0.410412 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 12 | 1414 | 2026-11-05 | True |
| `top30_amount_share_z` | -1.219702 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 11 | 1400 | 2026-10-16 | False |
| `turnover_hhi_z` | -1.187223 | 0.012987 | 0.012987 | `ext_alt_hs300_dividend_yield` | 0.000999 | 13 | 1400 | 2026-10-16 | False |

## 入选交互

| macro | factor | IC diff(高-低) | p | pair q | macro q | 方向 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `bond_mom_20d` | `ext_alt_hs300_dividend_yield` | +0.010289 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_dividend_yield` | +0.027705 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_dividend_yield` | -0.040881 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_dividend_yield` | +0.038944 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_dividend_yield` | +0.007914 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_dividend_yield` | -0.010383 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_dividend_yield` | -0.049000 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_chg_20d_ext2017` | `ext_alt_hs300_dividend_yield` | +0.023426 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_dividend_yield` | +0.028443 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_dividend_yield` | +0.006605 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_dividend_yield` | -0.035100 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_dividend_yield` | -0.044541 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.005592 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_fund_holding_ratio_low` | +0.008151 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_fund_holding_ratio_low` | -0.014760 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_fund_holding_ratio_low` | +0.020279 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_fund_holding_ratio_low` | -0.025590 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_fund_holding_ratio_low` | -0.017693 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_fund_holding_ratio_low` | +0.017658 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_fund_holding_ratio_low` | -0.046479 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_chg_20d_ext2017` | `ext_alt_hs300_fund_holding_ratio_low` | -0.016397 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_fund_holding_ratio_low` | -0.030919 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.016842 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_fund_holding_ratio_low` | -0.027832 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_fund_holding_ratio_low` | -0.038989 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.010703 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.012108 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.023901 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.008537 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.014238 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.023622 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.005236 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.015510 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.009900 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `bond_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | +0.010948 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | +0.021902 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.005218 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.015472 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_holder_top10_share_chg_yoy` | +0.008852 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.009205 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.015682 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.008955 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_mom_20d` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.009623 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.010321 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.019291 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.005327 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_lhb_event_count_20d_low` | +0.016786 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.005117 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.007583 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.007207 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.005098 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.005070 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.010386 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.013977 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.006614 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.009772 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.016522 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.013764 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.014311 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.008960 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_mom_20d` | `ext_alt_hs300_short_ratio_low` | +0.016457 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_short_ratio_low` | +0.031778 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_short_ratio_low` | +0.031576 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium` | `ext_alt_hs300_short_ratio_low` | +0.049516 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_short_ratio_low` | +0.013788 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_short_ratio_low` | +0.021105 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_short_ratio_low` | -0.019880 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_chg_20d_ext2017` | `ext_alt_hs300_short_ratio_low` | -0.020732 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_short_ratio_low` | -0.024658 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_short_ratio_low` | -0.038756 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_short_ratio_low` | -0.071025 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_mom_20d` | `ext_alt_hs300_idio_vol_20d_low` | +0.027763 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_idio_vol_20d_low` | +0.019089 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_idio_vol_20d_low` | -0.028562 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_idio_vol_20d_low` | +0.027428 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_idio_vol_20d_low` | -0.011433 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_idio_vol_20d_low` | +0.022982 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_idio_vol_20d_low` | -0.010851 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_idio_vol_20d_low` | -0.028513 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_chg_20d_ext2017` | `ext_alt_hs300_idio_vol_20d_low` | -0.015235 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_idio_vol_20d_low` | +0.008520 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_idio_vol_20d_low` | -0.006894 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_idio_vol_20d_low` | -0.030077 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_mom_20d` | `ext_alt_hs300_idio_vol_40d_low` | +0.015473 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_idio_vol_40d_low` | +0.015799 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_idio_vol_40d_low` | -0.024217 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_idio_vol_40d_low` | +0.032490 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_idio_vol_40d_low` | -0.017336 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_idio_vol_40d_low` | +0.024253 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_idio_vol_40d_low` | -0.006988 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_idio_vol_40d_low` | -0.038146 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_chg_20d_ext2017` | `ext_alt_hs300_idio_vol_40d_low` | -0.013633 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_idio_vol_40d_low` | +0.009837 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_idio_vol_40d_low` | +0.005555 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_idio_vol_40d_low` | -0.015220 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_idio_vol_40d_low` | -0.036678 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_idio_vol_60d_low` | +0.010684 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_idio_vol_60d_low` | -0.017954 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_idio_vol_60d_low` | +0.028269 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_idio_vol_60d_low` | -0.025648 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_idio_vol_60d_low` | +0.029262 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_idio_vol_60d_low` | -0.011428 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_idio_vol_60d_low` | -0.033703 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_idio_vol_60d_low` | +0.008766 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_idio_vol_60d_low` | +0.010304 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_idio_vol_60d_low` | -0.019266 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_idio_vol_60d_low` | -0.038951 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.018017 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.022206 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.028869 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.010320 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.047946 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.019666 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.011832 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.041279 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.022248 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_mom_20d` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.012853 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `bond_tf_mom_20d` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.010633 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.013479 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.036463 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.018139 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.027223 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.029740 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `margin_safety_chg_20d` | `ext_alt_hs300_vol_of_vol_60d_low` | +0.008498 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `top30_amount_share_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.005230 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.029839 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.024827 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `bond_mom_20d` | `ext_alt_hs300_cs_spread_60d` | +0.012084 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `credit_spread_5y_low` | `ext_alt_hs300_cs_spread_60d` | +0.029887 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `equity_risk_premium` | `ext_alt_hs300_cs_spread_60d` | -0.024504 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `equity_risk_premium_chg3m` | `ext_alt_hs300_cs_spread_60d` | +0.016483 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `etf_share_chg_1m` | `ext_alt_hs300_cs_spread_60d` | -0.042303 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `etf_share_chg_3m` | `ext_alt_hs300_cs_spread_60d` | +0.005877 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `hs300_turnover_z_ext2017` | `ext_alt_hs300_cs_spread_60d` | +0.045009 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `hs300_turnover_chg_20d_ext2017` | `ext_alt_hs300_cs_spread_60d` | -0.015125 | 0.000999 | 0.001075 | 0.012987 | low_state_better |
| `turnover_hhi_z` | `ext_alt_hs300_cs_spread_60d` | +0.029731 | 0.000999 | 0.001075 | 0.012987 | high_state_better |
| `market_skew_60d_low` | `ext_alt_hs300_cs_spread_60d` | +0.021783 | 0.000999 | 0.001075 | 0.012987 | high_state_better |

## 候选覆盖

| factor | 非空覆盖 | 有效日期(>=30) | 中位横截面 |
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

## 数据缺口


## 负知识

- etf_share_chg_1m x ext_alt_hs300_dividend_yield failed conditional gate (diff=0.004601, pair_q=0.0021103875)
- bond_mom_20d x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=-0.003078, pair_q=0.0010753566878980892)
- hs300_turnover_z_ext2017 x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=-0.002875, pair_q=0.0010753566878980892)
- hs300_turnover_chg_20d_ext2017 x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=0.002031, pair_q=0.0010753566878980892)
- market_skew_60d_low x ext_alt_hs300_holder_top10_share_chg_qoq failed conditional gate (diff=0.001283, pair_q=0.0021103875)
- credit_spread_5y_low x ext_alt_hs300_holder_top10_share_chg_yoy failed conditional gate (diff=-0.001958, pair_q=0.0010753566878980892)
- equity_risk_premium x ext_alt_hs300_holder_top10_share_chg_yoy failed conditional gate (diff=-0.002068, pair_q=0.0010753566878980892)
- equity_risk_premium_chg3m x ext_alt_hs300_holder_top10_share_chg_yoy failed conditional gate (diff=0.003622, pair_q=0.0010753566878980892)
- etf_share_chg_1m x ext_alt_hs300_holder_top10_share_chg_yoy failed conditional gate (diff=0.001275, pair_q=0.005243198757763976)
- hs300_turnover_chg_20d_ext2017 x ext_alt_hs300_holder_top10_share_chg_yoy failed conditional gate (diff=-0.002112, pair_q=0.0010753566878980892)
- bond_tf_mom_20d x ext_alt_hs300_lhb_event_count_20d_low failed conditional gate (diff=-0.00091, pair_q=0.0726485626060606)
- hs300_turnover_chg_20d_ext2017 x ext_alt_hs300_lhb_event_count_20d_low failed conditional gate (diff=0.002752, pair_q=0.0010753566878980892)
- margin_safety_chg_20d x ext_alt_hs300_lhb_event_count_20d_low failed conditional gate (diff=0.002187, pair_q=0.0010753566878980892)
- top30_amount_share_z x ext_alt_hs300_lhb_event_count_20d_low failed conditional gate (diff=0.002432, pair_q=0.0010753566878980892)
- bond_mom_20d x ext_alt_hs300_lhb_inst_net_buy_ratio_20d failed conditional gate (diff=-0.001885, pair_q=0.0010753566878980892)
- bond_tf_mom_20d x ext_alt_hs300_lhb_inst_net_buy_ratio_20d failed conditional gate (diff=-0.002039, pair_q=0.0010753566878980892)
- equity_risk_premium_chg3m x ext_alt_hs300_lhb_inst_net_buy_ratio_20d failed conditional gate (diff=0.000572, pair_q=0.12232677413173652)
- hs300_turnover_chg_20d_ext2017 x ext_alt_hs300_lhb_inst_net_buy_ratio_20d failed conditional gate (diff=-0.000703, pair_q=0.07000316969512194)
- equity_risk_premium_chg3m x ext_alt_hs300_short_ratio_low failed conditional gate (diff=0.002181, pair_q=0.009379510432098767)
- margin_safety_chg_20d x ext_alt_hs300_short_ratio_low failed conditional gate (diff=0.00143, pair_q=0.08238147301204819)
- margin_safety_chg_20d x ext_alt_hs300_idio_vol_20d_low failed conditional gate (diff=0.003882, pair_q=0.0010753566878980892)
- bond_mom_20d x ext_alt_hs300_idio_vol_60d_low failed conditional gate (diff=0.003565, pair_q=0.0010753566878980892)
- hs300_turnover_chg_20d_ext2017 x ext_alt_hs300_idio_vol_60d_low failed conditional gate (diff=0.004132, pair_q=0.0010753566878980892)
- bond_mom_20d x ext_alt_hs300_vol_of_vol_20d_low failed conditional gate (diff=0.003928, pair_q=0.0010753566878980892)
- bond_tf_mom_20d x ext_alt_hs300_vol_of_vol_20d_low failed conditional gate (diff=0.002927, pair_q=0.0021103875)
- etf_share_chg_1m x ext_alt_hs300_vol_of_vol_20d_low failed conditional gate (diff=0.004244, pair_q=0.0010753566878980892)
- hs300_turnover_chg_20d_ext2017 x ext_alt_hs300_vol_of_vol_20d_low failed conditional gate (diff=0.001645, pair_q=0.05696756717791412)
- etf_share_chg_1m x ext_alt_hs300_vol_of_vol_60d_low failed conditional gate (diff=0.001437, pair_q=0.1396876944047619)
- hs300_turnover_chg_20d_ext2017 x ext_alt_hs300_vol_of_vol_60d_low failed conditional gate (diff=0.004708, pair_q=0.0010753566878980892)
- bond_tf_mom_20d x ext_alt_hs300_cs_spread_60d failed conditional gate (diff=0.004481, pair_q=0.0010753566878980892)
- margin_safety_chg_20d x ext_alt_hs300_cs_spread_60d failed conditional gate (diff=7.2e-05, pair_q=0.9420579399999999)
- top30_amount_share_z x ext_alt_hs300_cs_spread_60d failed conditional gate (diff=0.002836, pair_q=0.0010753566878980892)

## 边界

- Conditional IC screen is not a portfolio backtest or trading recommendation.
- Only candidate coverage and macro non-null dates were inspected before freeze; no conditional IC was computed pre-freeze.
- Macro states use one-session T-1 availability shift and training-window median split.
- Five-day forward returns overlap; permutation tests state-label association, not Newey-West significance.
- Recent diagnostics are disclosure-only and not used for selection.
- Factor set reuses R576's 13 candidates; results are not independent OOS from prior IC exposure.
- No active version, orders, leverage, or production enablement is produced.
