# R592 R578 extended recent 官方 HS300 benchmark 补齐复测

> research_type=`diagnostic_simulation`；R592 是 R591 的官方 benchmark 补齐重测，不是独立新研究。

## 结论

- 合同结论：`diagnostic_only`
- gate status：`pass`；data_gap=`False`；primary pass=`True`；stress pass=`True`
- 官方 000300.SH：start=`2025-10-14`，end=`2026-12-02`，required_end=`2026-12-02`，covers=`True`

## Extended recent 结果

| cost | strategy return | official HS300 return | official excess total | official excess annual | official excess_sharpe | max drawdown | trades | observations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2x | +0.020054 | -0.10199724 | 0.12205174 | 0.1104502 | 1.21373843 | -0.1227 | 60 | 277 |
| 3x | +0.010911 | -0.10199724 | 0.11290844 | 0.10221507 | 1.44546569 | -0.1262 | 60 | 277 |

## 与 R578 原 recent 对比

| cost | R578 original strategy return | R578 original excess annual | R578 original excess_sharpe proxy | extended excess annual delta | extended excess_sharpe delta |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2x | +0.016500 | +0.107578 | 1.26955123 | 0.00287244 | -0.0558128 |
| 3x | +0.016500 | +0.107578 | 1.57136057 | -0.00536269 | -0.12589488 |

## 11-06..12-02 增量窗口（官方 HS300）

| cost | observations | daily excess mean | annualized mean | daily excess sharpe | cumulative excess |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2x | 19 | 7.30224e-05 | 0.0184016572 | 0.13051402 | 0.0006793919 |
| 3x | 19 | -3.45007e-05 | -0.0086941662 | -0.06221824 | -0.0013504822 |

## 边界

- R591 is a diagnostic portfolio simulation, not project_formal evidence, and does not establish tradability, capacity, or production readiness.
- R591 extends only the recent window; the R526 PIT membership ends at 2026-11-05.
- Membership after 2026-11-05 uses data/hs300/current_members.json as_of 2026-12-04; extension_is_pit=false and this is lookahead-contaminated.
- If the official 000300.SH index series does not cover 2026-12-02, R591 is data_gap for the official HS300 gate; equal-weight HS300 is reported only as a diagnostic proxy and cannot substitute for the official benchmark.
- The extended window is diagnostic and is not independent out-of-sample evidence; R578 used the same historical factor and macro sources.
- R588 reports 0/73 IC-level pair confirmations on the extended window. R591 asks a separate portfolio-level question and does not contradict R588.
- R578/R588/R589/R590, the R577A 73-pair set, and the R526 PIT membership files are not modified.
- The v3 extension dataset is internal research input; active_version remains null.
- R591 uses R578's frozen conditional_equal construction, score_field=score, equal sizing, open_t+1, no leverage, and max exposure 100%.
- The reported extended_recent_excess_sharpe is a recent-window proxy: annualized extended-recent excess divided by the extended-recent strategy annual-return/sharpe volatility proxy. R578's published 0.853 excess_sharpe is full-period and is reported separately for reference.
- No active version, orders, paper target, leverage, or production enablement is produced.
- R592 is the official-benchmark completion retest of R591, not an independent new research sample.
- The only intended data change relative to R591 is that official 000300.SH now covers 2026-12-02 through 2026-12-04.
- R591's prior data_gap was caused by official HS300 index coverage ending 2026-11-20; R592 resolves only that benchmark-coverage issue.
- The membership extension remains non-PIT current_members.json as_of 2026-12-04 and is not used for selection.
- R592 remains diagnostic simulation; a passing gate maps to diagnostic_only, not project_formal or production.
