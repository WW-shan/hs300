# R596 R594 财务 conditioner 独立 OOS 复测

> research_type=`statistical_screen`；严格 PIT，不使用 current_members.json extension。

## 结论

- conclusion：`rejected`
- candidate：39；confirmed：0；rejected：39；data_gap pairs：0
- sign reversal pairs：28（diagnostic only）
- OOS window：2025-10-14..2026-11-05，recent dates=258

## Conditioner 摘要

| conditioner | status | candidate | confirmed | conditioner p | conditioner q | best pair p |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `revenue_qoq` | tested | 6 | 0 | 1.0 | 1.0 | 0.1968032 |
| `net_income_qoq` | tested | 4 | 0 | 1.0 | 1.0 | 0.2007992 |
| `debt_ratio_chg_qoq` | tested | 7 | 0 | 1.0 | 1.0 | 0.2037962 |
| `core_earnings_ratio` | tested | 5 | 0 | 0.11688313 | 0.93506504 | 0.00899101 |
| `receivable_turnover_ttm` | tested | 7 | 0 | 0.38961039 | 1.0 | 0.02997003 |
| `ocfps_qoq` | tested | 10 | 0 | 1.0 | 1.0 | 0.24675325 |
| `gross_margin_chg_qoq` | tested | 0 | 0 | 1.0 | 1.0 | None |
| `inventory_turnover_ttm` | tested | 0 | 0 | 1.0 | 1.0 | None |

## Confirmed pairs

OOS 窗口没有 pair 通过 block sign-flip、方向无关条件 IC 和 pair BH 门禁。

## 边界

- R596 is an independent OOS retest of R594's selected 39 finalist pairs, not a globally virgin OOS.
- The OOS recent window has already been used by R578/R588/R592; R596 does not claim novelty outside the R594-selection context.
- R588 IC-level failure and R592 portfolio-level positive result cannot substitute for this financial-conditioner IC retest.
- The R596 gate uses strict r526 PIT membership through 2026-11-05 and does not use current_members.json extension.
- The 2026-12-02 extension is disclosure only and never enters the gate.
- Conditioner states are symbol-row median splits; paired IC diffs are date-level; the primary test is a contiguous block sign-flip test, not R577 block permutation.
- Direction-agnostic: OOS sign reversals are diagnostic only and do not reject a pair.
- No active version, orders, paper target, leverage, or production enablement is produced.
