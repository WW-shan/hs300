# R668 营收增长 low 固定小权重 K7 增量诊断

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- train winner：`None`；validation 确认状态：`not_run`。
- 新增 24 条正式历史回测，12 条 base 确定性 replay；近期只披露、不回选。
- R667C 的 validation/recent 负统计保留；月度/单窗回撤/bootstrap 不单独否决。

| variant | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD | 盈亏比 | profit factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| base_k7_cq_w0p25_p10_c3 | 0.2217 | 0.2189 | 1.4066 | 1.3508 | -0.1321 | 1.62156968 | 2.60566768 |
| revenue_growth_raw_w0p05 | 0.2230 | 0.2202 | 1.4256 | 1.3786 | -0.1438 | 1.80753354 | 2.58857391 |
| revenue_growth_residual_w0p05 | 0.2037 | 0.2007 | 1.3250 | 1.2395 | -0.1673 | 1.82685926 | 2.26169618 |

## 限制
- R668 is diagnostic_simulation on a fixed current 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.
- R667C is watch_only, not stable alpha; revenue-low validation/recent partial IC is negative and remains disclosed.
- Only two fixed 0.05 raw/core-residual alternatives are tested; no direction/weight/horizon/state search.
- Fixed R659A p10/c3 and R657A K7 cash-quality 0.25 prepared score; base is replayed, not new formal evidence.
- The 24 new runs use the project typed config, run_with_evidence and require_formal_evidence; manifests remain authoritative.
- Current-member runtime caches are not used to reselect symbols; prepared matrices use fixed 283 symbols with hs300=False.
- Selection uses train F1/F2/F3 2x only; validation confirms a train winner, recent is disclosure only.
- Monthly signs, single-window drawdown, bootstrap and concentration are diagnostics, not standalone vetoes.
- No forward OOS, active version, orders, paper target, production enablement, network collection or scheduled task.
