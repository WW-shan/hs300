# R595 R589 财务 conditioner 独立 OOS 复测

> research_type=`statistical_screen`；严格 PIT，不使用 current_members.json extension。

## 结论

- conclusion：`admitted_for_research`
- candidate：59；confirmed：8；rejected：51；data_gap pairs：0
- sign reversal pairs：17（diagnostic only）
- OOS window：2025-10-14..2026-11-05，recent dates=258

## Conditioner 摘要

| conditioner | status | candidate | confirmed | conditioner p | conditioner q | best pair p |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `gross_margin_latest` | tested | 3 | 0 | 1.0 | 1.0 | 0.4005994 |
| `net_margin_latest` | tested | 6 | 0 | 1.0 | 1.0 | 0.84815185 |
| `roe_latest` | tested | 8 | 1 | 0.051948 | 0.207792 | 0.003996 |
| `net_income_yoy_latest` | tested | 9 | 0 | 0.61038965 | 1.0 | 0.04695305 |
| `revenue_yoy_latest` | tested | 10 | 0 | 1.0 | 1.0 | 0.09490509 |
| `ocf_ni` | tested | 6 | 0 | 0.70129865 | 1.0 | 0.05394605 |
| `ocf_debt` | tested | 10 | 7 | 0.012987 | 0.103896 | 0.000999 |
| `operating_margin_ttm` | tested | 7 | 0 | 1.0 | 1.0 | 0.26273726 |

## Confirmed pairs

| conditioner | factor | ic diff(high-low) | block p | pair q | conditioner q | sign reversal |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `ocf_debt` | `ext_alt_hs300_dividend_yield` | -0.063076 | 0.000999 | 0.029471 | 0.103896 | False |
| `ocf_debt` | `ext_alt_hs300_idio_vol_20d_low` | -0.053127 | 0.013986 | 0.117882 | 0.103896 | False |
| `ocf_debt` | `ext_alt_hs300_idio_vol_40d_low` | -0.049850 | 0.021978 | 0.162088 | 0.103896 | False |
| `ocf_debt` | `ext_alt_hs300_idio_vol_60d_low` | -0.058618 | 0.006993 | 0.068765 | 0.103896 | False |
| `ocf_debt` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.038884 | 0.006993 | 0.068765 | 0.103896 | False |
| `ocf_debt` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.058612 | 0.000999 | 0.029471 | 0.103896 | False |
| `ocf_debt` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.053853 | 0.003996 | 0.058941 | 0.103896 | False |
| `roe_latest` | `ext_alt_hs300_short_ratio_low` | -0.078933 | 0.003996 | 0.058941 | 0.207792 | False |

## 边界

- R595 is an independent OOS retest of R589's selected 59 finalist pairs, not a globally virgin OOS.
- The OOS recent window has already been used by R578/R588/R592; R595 does not claim novelty outside the R589-selection context.
- R588 IC-level failure and R592 portfolio-level positive result cannot substitute for this financial-conditioner IC retest.
- The R595 gate uses strict r526 PIT membership through 2026-11-05 and does not use current_members.json extension.
- The 2026-12-02 extension is disclosure only and never enters the gate.
- Conditioner states are symbol-row median splits; paired IC diffs are date-level; the primary test is a contiguous block sign-flip test, not R577 block permutation.
- Direction-agnostic: OOS sign reversals are diagnostic only and do not reject a pair.
- No active version, orders, paper target, leverage, or production enablement is produced.
