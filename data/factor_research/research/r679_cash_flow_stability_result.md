# R679 K7 cash-flow-stability-4q high rank-core-residual 0.05 机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=false`（same_axis_prior_component:uf_cash_quality），本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。
- R679 与 `uf_cash_quality` 同属 cash-quality 轴，不是独立确认样本；raw/residual 日均 rank 相关为 `0.9910955467321436`。
- residual 固定为每日 `rank(candidate high percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。
- 不测试 raw、low、0.10、blend、state gate 或其他网格。
## 限制
- R661A classifies ext_alt_hs300_cash_flow_stability_4q_low as state_candidate with state_alpha_status=not_validated and candidate_eligible=false because same_axis_prior_component:uf_cash_quality; its axis is cash_quality (peer_to uf_cash_quality) with declared PIT. R679 is a new predeclared mechanism hypothesis; it does not inherit, validate or promote that posthoc state label.
- R661A's state label is posthoc and not validated. R679 shares the cash-quality axis with uf_cash_quality and is not an independent confirmation sample; raw/residual daily rank correlation is disclosed from the materialized panel in the payload and result.
- R679 uses only the fixed high rank-core-residual 0.05 candidate; no raw, low, 0.10, blend, state-gate, horizon, weight or other grid is tested.
- The residual is daily rank(candidate high percentile) OLS on rank(core_score) with intercept, then high percentile; missing values remain null and are never filled with zero.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap and concentration are disclosure only.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R679 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R679 uses the fixed current 283-symbol pool with hs300=False; historical_pit_claim=false and survivorship/selection bias remain.
- R678 analyst-rating residual is diagnostic_only prior negative knowledge; R677A turnover residual and R676V5 vol-price residual are also prior negative knowledge, not R679 positive evidence.
- No active version, orders, paper targets, network collection or scheduled task.
