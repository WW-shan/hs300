# R594 新财务 PIT conditioner 条件 IC 筛查

> research_type=`statistical_screen`；R594 是八个新财务 conditioner 的首次 IC 筛查，不是 OOS 复测。

## 结论

- 结论：`admitted_for_research`
- pairs：104（8 conditioner × 13 factor）；confirmed：39；rejected：65；data_gap conditioners：0；data_gap pairs：0
- financial PIT audit：{'rows_checked': 125403, 'mismatches': 0, 'financial_pit_rule': 'financial_pit_date(period_end, announce_date) == snapshot._announce_metrics'}

## Financial conditioner 摘要

| conditioner | status | valid dates | last valid | conditioner p | conditioner q | 入选 pair |
| --- | --- | ---: | --- | ---: | ---: | --- |
| `revenue_qoq` | tested | 1334 | 2026-11-05 | 0.012987 | 0.017316 | ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low |
| `net_income_qoq` | tested | 1334 | 2026-11-05 | 0.012987 | 0.017316 | ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low |
| `debt_ratio_chg_qoq` | tested | 1248 | 2026-11-05 | 0.012987 | 0.017316 | ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_short_ratio_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low |
| `core_earnings_ratio` | tested | 1093 | 2026-11-05 | 0.012987 | 0.017316 | ext_alt_hs300_dividend_yield, ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_lhb_event_count_20d_low, ext_alt_hs300_lhb_inst_net_buy_ratio_20d |
| `receivable_turnover_ttm` | tested | 1093 | 2026-11-05 | 0.012987 | 0.017316 | ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_short_ratio_low, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low |
| `ocfps_qoq` | tested | 1248 | 2026-11-05 | 0.012987 | 0.017316 | ext_alt_hs300_dividend_yield, ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_holder_top10_share_chg_yoy, ext_alt_hs300_lhb_inst_net_buy_ratio_20d, ext_alt_hs300_idio_vol_20d_low, ext_alt_hs300_idio_vol_40d_low, ext_alt_hs300_idio_vol_60d_low, ext_alt_hs300_vol_of_vol_20d_low, ext_alt_hs300_vol_of_vol_60d_low, ext_alt_hs300_cs_spread_60d |
| `gross_margin_chg_qoq` | tested | 1248 | 2026-11-05 | 0.18181813 | 0.20779215 | — |
| `inventory_turnover_ttm` | tested | 1093 | 2026-11-05 | 0.23376626 | 0.23376626 | — |

## Confirmed pairs

| conditioner | factor | IC diff(high-low) | sign | perm p | pair q | conditioner q | n dates |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| `revenue_qoq` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.016142 | 负 | 0.00799201 | 0.02866100 | 0.01731600 | 784 |
| `revenue_qoq` | `ext_alt_hs300_idio_vol_20d_low` | -0.027014 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `revenue_qoq` | `ext_alt_hs300_idio_vol_40d_low` | -0.025841 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `revenue_qoq` | `ext_alt_hs300_idio_vol_60d_low` | -0.023239 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `revenue_qoq` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.021301 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `revenue_qoq` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.028510 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `net_income_qoq` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.017555 | 负 | 0.00499500 | 0.02164500 | 0.01731600 | 778 |
| `net_income_qoq` | `ext_alt_hs300_idio_vol_20d_low` | -0.022894 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `net_income_qoq` | `ext_alt_hs300_idio_vol_40d_low` | -0.015546 | 负 | 0.00599401 | 0.02493508 | 0.01731600 | 825 |
| `net_income_qoq` | `ext_alt_hs300_idio_vol_60d_low` | -0.013403 | 负 | 0.01498501 | 0.04870128 | 0.01731600 | 825 |
| `debt_ratio_chg_qoq` | `ext_alt_hs300_fund_holding_ratio_low` | -0.019029 | 负 | 0.02997003 | 0.07992008 | 0.01731600 | 825 |
| `debt_ratio_chg_qoq` | `ext_alt_hs300_short_ratio_low` | -0.037493 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `debt_ratio_chg_qoq` | `ext_alt_hs300_idio_vol_20d_low` | -0.019352 | 负 | 0.00199800 | 0.01093642 | 0.01731600 | 825 |
| `debt_ratio_chg_qoq` | `ext_alt_hs300_idio_vol_40d_low` | -0.017666 | 负 | 0.00199800 | 0.01093642 | 0.01731600 | 825 |
| `debt_ratio_chg_qoq` | `ext_alt_hs300_idio_vol_60d_low` | -0.015308 | 负 | 0.00299700 | 0.01484229 | 0.01731600 | 825 |
| `debt_ratio_chg_qoq` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.010209 | 负 | 0.02697303 | 0.07581608 | 0.01731600 | 825 |
| `debt_ratio_chg_qoq` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.020713 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `core_earnings_ratio` | `ext_alt_hs300_dividend_yield` | +0.016082 | 正 | 0.00299700 | 0.01484229 | 0.01731600 | 825 |
| `core_earnings_ratio` | `ext_alt_hs300_fund_holding_ratio_low` | +0.035425 | 正 | 0.00099900 | 0.00649350 | 0.01731600 | 761 |
| `core_earnings_ratio` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.012206 | 负 | 0.01198801 | 0.04155843 | 0.01731600 | 825 |
| `core_earnings_ratio` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.012069 | 负 | 0.02297702 | 0.06637806 | 0.01731600 | 789 |
| `core_earnings_ratio` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.010695 | 正 | 0.07792208 | 0.17242333 | 0.01731600 | 771 |
| `receivable_turnover_ttm` | `ext_alt_hs300_fund_holding_ratio_low` | -0.026114 | 负 | 0.00699301 | 0.02693604 | 0.01731600 | 799 |
| `receivable_turnover_ttm` | `ext_alt_hs300_short_ratio_low` | -0.015082 | 负 | 0.06693307 | 0.15358555 | 0.01731600 | 799 |
| `receivable_turnover_ttm` | `ext_alt_hs300_idio_vol_20d_low` | -0.021225 | 负 | 0.00499500 | 0.02164500 | 0.01731600 | 825 |
| `receivable_turnover_ttm` | `ext_alt_hs300_idio_vol_40d_low` | -0.020823 | 负 | 0.00199800 | 0.01093642 | 0.01731600 | 825 |
| `receivable_turnover_ttm` | `ext_alt_hs300_idio_vol_60d_low` | -0.019492 | 负 | 0.00799201 | 0.02866100 | 0.01731600 | 825 |
| `receivable_turnover_ttm` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.031582 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `receivable_turnover_ttm` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.018225 | 负 | 0.00499500 | 0.02164500 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_dividend_yield` | +0.008881 | 正 | 0.05294705 | 0.13110698 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_fund_holding_ratio_low` | +0.026271 | 正 | 0.00099900 | 0.00649350 | 0.01731600 | 799 |
| `ocfps_qoq` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.012244 | 负 | 0.01698302 | 0.05194806 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.015991 | 负 | 0.00699301 | 0.02693604 | 0.01731600 | 727 |
| `ocfps_qoq` | `ext_alt_hs300_idio_vol_20d_low` | -0.015561 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_idio_vol_40d_low` | -0.019394 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_idio_vol_60d_low` | -0.018042 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.023082 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.018529 | 负 | 0.00099900 | 0.00649350 | 0.01731600 | 825 |
| `ocfps_qoq` | `ext_alt_hs300_cs_spread_60d` | +0.010355 | 正 | 0.04695305 | 0.11910042 | 0.01731600 | 825 |

## Recent 披露覆盖

| conditioner | recent rows | recent ratio | dates | dates ≥30 | median cross-section |
| --- | ---: | ---: | ---: | ---: | ---: |
| `revenue_qoq` | 73710 | 1.000000 | 258 | 258 | 281 |
| `net_income_qoq` | 73710 | 1.000000 | 258 | 258 | 281 |
| `debt_ratio_chg_qoq` | 73710 | 1.000000 | 258 | 258 | 281 |
| `core_earnings_ratio` | 68735 | 0.932506 | 258 | 258 | 263 |
| `receivable_turnover_ttm` | 66134 | 0.897219 | 258 | 258 | 251 |
| `ocfps_qoq` | 73710 | 1.000000 | 258 | 258 | 281 |
| `gross_margin_chg_qoq` | 61457 | 0.833767 | 258 | 258 | 233 |
| `inventory_turnover_ttm` | 59778 | 0.810989 | 258 | 258 | 227 |

## 边界

- R594 is the first IC screen for the new financial conditioners, not an OOS retest.
- Financial conditioner states are symbol-row level same-date cross-sectional median splits, not date-level states.
- Financial factors are attached after the financial PIT effective date with strict T+1; no pre-announcement values are used.
- R383 verified status does not imply IC significance; R594 is the statistical IC test.
- Data-gap conditioners are marked data_gap and are not forced into the test.
- Five-day forward returns overlap; sign-flip permutation measures conditional IC association, not Newey-West significance.
- R587C/R576 factor panel and R581 price panel retain the documented PIT survivorship and coverage limitations.
- Recent observations are disclosure-only and are not used for selection.
- No active version, orders, leverage, or production enablement is produced.
