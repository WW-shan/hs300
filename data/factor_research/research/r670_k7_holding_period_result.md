# R670 K7 单轴持有期诊断

- 结论：`diagnostic_only`；不确认生产 alpha，不启用 active。
- train winner：`None`；validation：`not_run`。
- 24 条新正式历史回测，12 条 60 日基线 replay；只比较实际 max_hold_days=40/60/80。
- 月度、单窗回撤、bootstrap、集中度只披露，不作一票否决。

| variant | hold | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD | 盈亏比 | profit factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| p10_c3_h60 | 60 | 0.2217 | 0.2189 | 1.4066 | 1.3508 | -0.1321 | 1.62156968 | 2.60566768 |
| p10_c3_h40 | 40 | 0.1823 | 0.1791 | 1.1808 | 1.1355 | -0.1642 | 1.76036287 | 1.9386913 |
| p10_c3_h80 | 80 | 0.2035 | 0.2005 | 1.3208 | 1.2570 | -0.1582 | 1.86105014 | 2.73323851 |

## 限制
- R670 is diagnostic_simulation on a fixed current 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.
- R669 is attribution, not evidence that another holding period is superior; R539/R544 old grids cannot be extrapolated to current K7.
- Only 40/60/80 trading-day maximum holding periods are compared; no stop-loss, position, industry-cap, scoring or further horizon grid.
- The 60-day baseline is deterministic replay of twelve published R659A/R657A records, not new formal evidence.
- The 24 new runs use typed configs, run_with_evidence and require_formal_evidence; manifests remain authoritative.
- Selection uses train F1/F2/F3 2x only; validation confirms a train winner and recent is disclosure only.
- Monthly signs, single-window drawdown, bootstrap and concentration are diagnostics, not standalone vetoes.
- No forward OOS, active version, orders, paper target, production enablement, network collection or scheduled task.
- DeepSeek OfficeAce HTTP 401 means no DeepSeek independent review was available; primary-agent verification does not claim otherwise.
