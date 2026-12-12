# R676V5 K7 vol_price_corr_20d low rank-core-residual 0.05 机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；本轮是新的预先声明机制假设，不继承或验证该 posthoc state 标签。
- residual 固定为每日 `rank(candidate low percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。
- 不测试 raw、high、0.10、blend、state gate 或其他网格。
## 限制
- R661A classifies vol_price_corr_20d as state_candidate with state_alpha_status=not_validated (train-positive, validation-negative posthoc only). R676 is a new predeclared mechanism hypothesis; it does not inherit, validate, or promote that state label.
- R676 uses only the fixed low rank-core-residual 0.05 candidate; no raw, high, 0.10, blend, state-gate, horizon, weight, or other grid is tested.
- The residual and raw candidate ranks are highly correlated on this sample (daily rank correlation mean about 0.977); the residual is not an independent confirmation sample and may largely inherit raw factor behavior.
- The residual is daily rank(candidate low percentile) OLS on rank(core_score) with an intercept, followed by a high percentile of the residual. It is not a raw-core-score residual.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap, and concentration are disclosure only and cannot independently veto.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R676 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R676 uses the fixed current 283-symbol pool with hs300=False; historical_pit_claim=false and survivorship/selection bias remain.
- No active version, orders, paper targets, network collection, or scheduled task.
- R676V2 is a recursion-only recovery. The frozen R676 preregistration, runner and failed attempt remain unchanged; no factor, direction, residual mode, weight, window, cost, execution, selection or lineage choice is reopened.
- R676V3 only repairs the R676 recursion and R673 runtime _cost_view adapter. No factor, direction, residual mode, weight, window, cost, execution, selection, validation, recent policy or lineage choice is reopened.
- R676V4 only repairs the R676 recursion contract, R673 runtime _cost_view adapter, and R676V3 preregistration filename contract. No factor, direction, residual mode, weight, window, cost, execution, selection, validation, recent policy or lineage choice is reopened.
- R676V5 only repairs the R676 recursion, R673 runtime _cost_view, R676V3 preregistration filename, and R673 parameter-artifact prefix contracts. No factor, direction, residual mode, weight, window, cost, execution, selection, validation, recent policy or lineage choice is reopened.
