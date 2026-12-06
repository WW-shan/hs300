# R591 R578 conditional_equal 扩展 recent window 复测

> research_type=`diagnostic_simulation`；仅组合诊断，不是 project_formal，不产生 active version、订单或纸面目标。
> R588 报告 IC 层面 0/73 失效；R591 单独检查组合层面的 extended recent 超额。

## 结论

- 合同结论：`data_gap`
- 请求的结论映射：`data_gap`（`diagnostic_simulation` 合同不允许 `admitted_for_research`）
- gate status：`data_gap`；data_gap=`True`；primary gate=`False`
- R588 IC-level 0/73 与 R591 portfolio-level 结果分开报告。

## Benchmark 覆盖

- official HS300：`000300.SH`，start=2025-10-14，end=2026-11-20，required_end=2026-12-02
- covers extended end：`False`；missing sessions：['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02']
- 原因：official HS300 index ends before extended end

## Extended recent 结果

| cost | strategy return | official HS300 return | official excess total | official excess annual | official excess_sharpe | equal-weight excess annual | equal-weight excess_sharpe | max drawdown | trades | observations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2x | +0.020054 | NA | NA | NA | NA | +0.042204 | +0.463775 | -0.122700 | 60 | 277 |
| 3x | +0.010911 | NA | NA | NA | NA | +0.033916 | +0.479623 | -0.126200 | 60 | 277 |

## R578 原 recent 对比

| cost | R578 original strategy return | R578 original excess total | R578 original excess annual | R578 original excess_sharpe proxy | extended excess annual delta | extended excess_sharpe delta |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2x | +0.016500 | +0.110275 | +0.107578 | +1.269551 | NA | NA |
| 3x | +0.016500 | +0.110275 | +0.107578 | +1.571361 | NA | NA |

R578 published full-period `excess_sharpe` reference: 0.853047；published recent annual excess: 0.107578。

## Official HS300 partial（仅到 index 可用日期）

| cost | end | observations | strategy return | HS300 return | excess total | excess annual |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2x | 2026-11-20 | 269 | -0.002920 | -0.128771 | +0.125850 | +0.117448 |
| 3x | 2026-11-20 | 269 | -0.009814 | -0.128771 | +0.118957 | +0.111037 |

## 2026-11-06..2026-12-02 增量窗口

### Equal-weight HS300 proxy（完整 19 sessions，诊断）

| cost | observations | daily excess mean | annualized mean | daily excess sharpe | cumulative excess | strategy return | benchmark return |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2x | 19 | +0.00067079 | +0.169040 | +1.305905 | +0.012218 | -0.007439 | -0.020501 |
| 3x | 19 | +0.00056327 | +0.141944 | +1.095733 | +0.010152 | -0.009413 | -0.020501 |

### Official HS300（仅覆盖到 index end）

| cost | end | observations | daily excess mean | annualized mean | daily excess sharpe | cumulative excess |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2x | 2026-11-20 | 11 | +0.00083277 | +0.209859 | +1.263318 | +0.008648 |
| 3x | 2026-11-20 | 11 | +0.00083856 | +0.211316 | +1.293027 | +0.008730 |

## Gate

- status：`data_gap`
- primary gate 2x：`False`
- primary gate 3x：`False`
- R578 `excess_sharpe_min=0.4` 仅作为 reference；本任务的显式 gate 是 excess annual > 0 且 excess_sharpe > 0。
- failed：['official_hs300_missing_extended_end', '2x:extended_recent_excess_hs300_annual_positive', '2x:extended_recent_excess_sharpe_positive', '3x:extended_recent_excess_hs300_annual_positive', '3x:extended_recent_excess_sharpe_positive']

## 数据与边界

- membership extension：{'base_membership_end': '2026-11-05', 'extension_start': '2026-11-06', 'extension_end': '2026-12-02', 'extension_sessions': 19, 'extension_symbol_count': 300, 'extension_source': 'data/hs300/current_members.json', 'extension_source_as_of': '2026-12-04', 'extension_is_pit': False, 'extension_limitation': 'Recent-only membership extension uses the current 300-member list; it is lookahead-contaminated and is not used for selection.'}
- panel coverage：{'rows': 343717, 'score_non_null': 343717, 'core_non_null': 343684, 'date_min': '2020-12-31', 'date_max': '2026-12-02', 'active_factor_mean': 5.9628, 'active_factor_min': 1, 'active_factor_max': 13}

## 已知限制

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

## 负知识

- Official 000300.SH HS300 index does not cover the extended recent end; index_end=2026-11-20, required_end=2026-12-02, missing_sessions=['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02'].
- R588 reports 0/73 IC-level pair confirmations on the extended window; R591 tests portfolio-level excess separately.
- R591 uses a non-PIT current_members.json extension for 2026-11-06..2026-12-02.
