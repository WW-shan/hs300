# R593 R578 extended recent 增量失效归因

> research_type=`attribution`；只读归因，不产生新的组合收益结论。

## 结论

- conclusion：`diagnostic_only`
- R592 official extended recent 2x excess：`0.1104502`
- R592 official incremental 2x excess：`0.00163347`
- R592 official incremental 3x excess：`-0.00034026`

## Macro 变化 Top

| macro | recent high ratio | incremental high ratio | delta | recent switches | incremental switches |
| --- | ---: | ---: | ---: | ---: | ---: |
| `pmi` | 0.604651 | 0.0 | -0.604651 | 7 | 0 |
| `market_trend_score` | 0.434109 | 1.0 | 0.565891 | 56 | 0 |
| `market_breadth_above_ma20` | 0.44186 | 1.0 | 0.55814 | 32 | 0 |
| `hsciei_mom_20d` | 0.453488 | 1.0 | 0.546512 | 38 | 0 |
| `hsi_rel_hs300_20d` | 0.46124 | 1.0 | 0.53876 | 23 | 0 |

## Factor IC 衰减 Top

| factor | direction | recent directional IC | incremental directional IC | delta | decay |
| --- | --- | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_fund_holding_ratio_low` | high | 0.02020291 | -0.0479291 | -0.06813201 | 0.06813201 |
| `ext_alt_hs300_short_ratio_low` | high | 0.00797648 | -0.05595572 | -0.0639322 | 0.0639322 |
| `ext_alt_hs300_vol_of_vol_20d_low` | high | 0.04983292 | -0.00916172 | -0.05899464 | 0.05899464 |
| `ext_alt_hs300_lhb_event_count_20d_low` | high | 0.02736831 | -0.01332893 | -0.04069724 | 0.04069724 |
| `ext_alt_hs300_cs_spread_60d` | low | 0.04268028 | 0.01247179 | -0.03020849 | 0.03020849 |

## 交易/成本诊断

| cost | strategy return | excess annual | excess_sharpe | max drawdown | trades | replay entry count | replay turnover annualized |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2x | +0.020054 | +0.110450 | 1.213738 | -0.1227 | 60 | 3 | 0.26895341 |
| 3x | +0.010911 | +0.102215 | 1.445466 | -0.1262 | 60 | 3 | 0.262696 |

## 行业暴露变化（增量窗口）

- 2x industry exposure delta：`{'27': 0.101934, '33': 3e-05, '34': 3.3e-05, '41': 3.2e-05, '48': -0.100657, '49': 3.2e-05, '64': 9.5e-05, '71': -0.102643, '72': 0.101142}`
- 3x industry exposure delta：`{'27': 0.096626, '33': 0.000585, '34': 0.000582, '41': 0.000628, '48': -0.101587, '49': 0.000613, '64': 0.00183, '71': -0.102527, '72': 0.103251}`

## 边界

- R593 is attribution only and does not create a new portfolio return gate or production claim.
- R592 is the frozen official-return reference; trade replay is diagnostic and does not replace it.
- The membership extension after 2026-11-05 remains non-PIT current_members.json as_of 2026-12-04.
- Macro states use date-level macro_daily and training-window median thresholds from R576.
- Factor IC decay is descriptive directional rank IC comparison, not a formal FDR gate.
- Industry exposure and turnover are derived from replayed trades, which may omit unclosed positions or differ from an execution ledger.
- R578/R588/R589/R590/R591/R592, R577A, and R526 files were not modified.
- No active version, orders, paper target, leverage, or production enablement is produced.
