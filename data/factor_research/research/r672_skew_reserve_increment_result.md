# R672 低偏度固定小权重 K7 增量诊断

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- train winner：`None`；validation：`not_run`。
- 新增 24 条正式历史回测，12 条 base replay；近期只披露、不回选。
- 两项 train 收益资格先于收益—风险 Pareto；最低折 Sharpe/月度/MDD/bootstrap/集中度不单独否决。
- residual 明确使用 `rank(core_score)`；R249/R261/R663 与 R662–R668 选择负知识保留。

| variant | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD | 盈亏比 | profit factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| base_k7_cq_w0p25_p10_c3 | 0.2217 | 0.2189 | 1.4066 | 1.3508 | -0.1321 | 1.62156968 | 2.60566768 |
| ret_skew_raw_w0p05 | 0.2111 | 0.2081 | 1.3661 | 1.2688 | -0.1382 | 1.86218945 | 2.55988964 |
| ret_skew_residual_w0p05 | 0.2093 | 0.2064 | 1.3571 | 1.2676 | -0.1437 | 1.89427787 | 2.47625662 |

## 限制
- R672 is diagnostic_simulation on a fixed 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.
- R671A2 is watch_only, not portfolio alpha; ret_skew has 0.569223 mean train rank correlation with max_ret_20d.
- Only two fixed 0.05 raw/ranked-core-residual alternatives; no direction, weight, horizon or state search.
- Selection requires positive mean and compounded train incremental return; minimum-fold Sharpe is disclosed only.
- Validation confirms only when absolute excess and increment are both positive; recent is disclosure only.
- R249/R261/R663 and R662/R663/R664/R668 selection-protocol negative knowledge are retained.
- Fixed R659A p10/c3 and R657A K7 cash-quality 0.25; base replay is not new formal evidence.
- No forward OOS, active version, orders, paper target, production enablement, network collection or scheduled task.
