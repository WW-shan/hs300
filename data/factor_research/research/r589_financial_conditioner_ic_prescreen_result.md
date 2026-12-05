# R589 财务 PIT conditioner 条件 IC 筛查

> research_type=`statistical_screen`；财务因子按公告/PIT 生效日后连接，仅统计筛选，不是组合收益。

## 结论

- 结论：`admitted_for_research`
- pairs：104（8 conditioner × 13 factor）；confirmed：59；rejected：45；data_gap conditioners：0；data_gap pairs：0
- financial PIT audit：{'rows_checked': 125403, 'mismatches': 0, 'financial_pit_rule': 'financial_pit_date(period_end, announce_date) == snapshot._announce_metrics'}

## Financial conditioner 摘要

| conditioner | status | valid dates | last valid | conditioner p | conditioner q | 入选 pair |
| --- | --- | ---: | --- | ---: | ---: | --- |
| `gross_margin_latest` | tested | 1334 | 2026-11-05 | 0.012987 | 0.0207792 | ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_cs_spread_60d |
| `net_margin_latest` | tested | 1334 | 2026-11-05 | 0.025974 | 0.02968457 | ext_alt_hs300_dividend_yield, ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_cs_spread_60d |
| `roe_latest` | tested | 1334 | 2026-11-05 | 0.012987 | 0.0207792 | ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_short_ratio_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_cs_spread_60d |
| `net_income_yoy_latest` | tested | 1334 | 2026-11-05 | 0.012987 | 0.0207792 | ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_short_ratio_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_cs_spread_60d |
| `revenue_yoy_latest` | tested | 1334 | 2026-11-05 | 0.012987 | 0.0207792 | ext_alt_hs300_dividend_yield, ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_lhb_inst_net_buy_ratio_20d, ext_alt_hs300_short_ratio_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_cs_spread_60d |
| `ocf_ni` | tested | 1093 | 2026-11-05 | 0.025974 | 0.02968457 | ext_alt_hs300_dividend_yield, ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_lhb_inst_net_buy_ratio_20d, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_cs_spread_60d |
| `ocf_debt` | tested | 1093 | 2026-11-05 | 0.012987 | 0.0207792 | ext_alt_hs300_dividend_yield, ext_alt_hs300_holder_top10_share_chg_qoq, ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_cs_spread_60d |
| `operating_margin_ttm` | tested | 1093 | 2026-11-05 | 0.15584413 | 0.15584413 | ext_alt_hs300_dividend_yield, ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_cs_spread_60d |

## Confirmed pairs

| conditioner | factor | IC diff(high-low) | perm p | pair q | conditioner q | n dates |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `gross_margin_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.012401 | 0.048951 | 0.103896 | 0.020779 | 825 |
| `gross_margin_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.013822 | 0.021978 | 0.050794 | 0.020779 | 825 |
| `gross_margin_latest` | `ext_alt_hs300_cs_spread_60d` | +0.021175 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `net_margin_latest` | `ext_alt_hs300_dividend_yield` | +0.021016 | 0.003996 | 0.012593 | 0.029685 | 825 |
| `net_margin_latest` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.015073 | 0.010989 | 0.029304 | 0.029685 | 744 |
| `net_margin_latest` | `ext_alt_hs300_idio_vol_20d_low` | +0.010333 | 0.092907 | 0.169515 | 0.029685 | 825 |
| `net_margin_latest` | `ext_alt_hs300_idio_vol_40d_low` | +0.011075 | 0.094905 | 0.170175 | 0.029685 | 825 |
| `net_margin_latest` | `ext_alt_hs300_idio_vol_60d_low` | +0.011965 | 0.077922 | 0.152904 | 0.029685 | 825 |
| `net_margin_latest` | `ext_alt_hs300_cs_spread_60d` | -0.020897 | 0.001998 | 0.006926 | 0.029685 | 825 |
| `roe_latest` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.015553 | 0.007992 | 0.022464 | 0.020779 | 825 |
| `roe_latest` | `ext_alt_hs300_short_ratio_low` | -0.021522 | 0.013986 | 0.035477 | 0.020779 | 696 |
| `roe_latest` | `ext_alt_hs300_idio_vol_20d_low` | -0.033304 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `roe_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.032105 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `roe_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.024730 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `roe_latest` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.027969 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `roe_latest` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.016839 | 0.004995 | 0.014842 | 0.020779 | 825 |
| `roe_latest` | `ext_alt_hs300_cs_spread_60d` | +0.016756 | 0.006993 | 0.020202 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.008804 | 0.085914 | 0.162456 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.012061 | 0.016983 | 0.041075 | 0.020779 | 800 |
| `net_income_yoy_latest` | `ext_alt_hs300_short_ratio_low` | -0.024180 | 0.001998 | 0.006926 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_idio_vol_20d_low` | -0.029337 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.035518 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.033751 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.024807 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.033342 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `net_income_yoy_latest` | `ext_alt_hs300_cs_spread_60d` | +0.018149 | 0.004995 | 0.014842 | 0.020779 | 825 |
| `revenue_yoy_latest` | `ext_alt_hs300_dividend_yield` | -0.022910 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `revenue_yoy_latest` | `ext_alt_hs300_fund_holding_ratio_low` | -0.014775 | 0.072927 | 0.145854 | 0.020779 | 810 |
| `revenue_yoy_latest` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.015065 | 0.010989 | 0.029304 | 0.020779 | 751 |
| `revenue_yoy_latest` | `ext_alt_hs300_short_ratio_low` | -0.014684 | 0.079920 | 0.153920 | 0.020779 | 810 |
| `revenue_yoy_latest` | `ext_alt_hs300_idio_vol_20d_low` | -0.039145 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `revenue_yoy_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.039128 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `revenue_yoy_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.035925 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `revenue_yoy_latest` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.032946 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `revenue_yoy_latest` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.031770 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `revenue_yoy_latest` | `ext_alt_hs300_cs_spread_60d` | +0.026762 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_ni` | `ext_alt_hs300_dividend_yield` | +0.017047 | 0.001998 | 0.006926 | 0.029685 | 825 |
| `ocf_ni` | `ext_alt_hs300_fund_holding_ratio_low` | -0.020499 | 0.045954 | 0.099567 | 0.029685 | 535 |
| `ocf_ni` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.013186 | 0.002997 | 0.009740 | 0.029685 | 825 |
| `ocf_ni` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.009977 | 0.069930 | 0.142602 | 0.029685 | 777 |
| `ocf_ni` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.007961 | 0.108891 | 0.191944 | 0.029685 | 825 |
| `ocf_ni` | `ext_alt_hs300_cs_spread_60d` | -0.016415 | 0.002997 | 0.009740 | 0.029685 | 825 |
| `ocf_debt` | `ext_alt_hs300_dividend_yield` | -0.023570 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.015097 | 0.001998 | 0.006926 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.024522 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.021785 | 0.000999 | 0.003996 | 0.020779 | 756 |
| `ocf_debt` | `ext_alt_hs300_idio_vol_20d_low` | -0.046626 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_idio_vol_40d_low` | -0.051989 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_idio_vol_60d_low` | -0.050589 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.035545 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.028610 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `ocf_debt` | `ext_alt_hs300_cs_spread_60d` | +0.035070 | 0.000999 | 0.003996 | 0.020779 | 825 |
| `operating_margin_ttm` | `ext_alt_hs300_dividend_yield` | +0.015179 | 0.023976 | 0.054207 | 0.155844 | 825 |
| `operating_margin_ttm` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.011231 | 0.050949 | 0.105974 | 0.155844 | 825 |
| `operating_margin_ttm` | `ext_alt_hs300_idio_vol_20d_low` | +0.014701 | 0.020979 | 0.049587 | 0.155844 | 825 |
| `operating_margin_ttm` | `ext_alt_hs300_idio_vol_40d_low` | +0.016065 | 0.016983 | 0.041075 | 0.155844 | 825 |
| `operating_margin_ttm` | `ext_alt_hs300_idio_vol_60d_low` | +0.014182 | 0.028971 | 0.064106 | 0.155844 | 825 |
| `operating_margin_ttm` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.011415 | 0.091908 | 0.169515 | 0.155844 | 825 |
| `operating_margin_ttm` | `ext_alt_hs300_cs_spread_60d` | -0.017717 | 0.011988 | 0.031169 | 0.155844 | 825 |

## 边界

- Financial conditioner IC prescreen is statistical only; it is not a portfolio backtest or trading recommendation.
- Financial factors are attached after the financial PIT effective date; no pre-announcement values are used.
- The conditioner state is a same-date cross-sectional median split at symbol-row level, not a time-series state.
- The permutation test swaps paired high/low IC labels within dates; it is not a block permutation and does not model portfolio returns.
- Five-day forward returns overlap; the test measures conditional IC association, not Newey-West significance.
- R587C/R576 factor panel and R581 price panel retain the documented PIT survivorship and coverage limitations.
- Recent observations are not used for selection.
- No active version, orders, leverage, or production enablement is produced.
