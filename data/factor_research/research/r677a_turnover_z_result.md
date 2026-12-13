# R677A K7 turnover_z_60d low rank-core-residual 0.05 机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 仅把 `turnover_z_60d` 标为 `weak_diagnostic / candidate_cap_reached`，不是 state candidate。
- residual 固定为每日 `rank(candidate low percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。
- 与已测 `vol_trend_5_60` 的历史相关约 `0.663606`，残差不是独立确认样本。
- 不测试 raw、high、0.10、vol_trend blend、state gate 或其他网格。
## 限制
- R661A classifies turnover_z_60d as weak_diagnostic with candidate_cap_reached, candidate_eligible=true, no axis and no state_alpha_status. R677 is a new predeclared mechanism hypothesis, not a state candidate and not validated alpha.
- R677 uses only the fixed low rank-core-residual 0.05 candidate; no raw, high, 0.10, vol_trend blend, state-gate, horizon, weight or other grid is tested.
- turnover_z_60d has about 0.663606 historical correlation with already tested vol_trend_5_60; residual is not an independent confirmation sample.
- The residual is daily rank(candidate low percentile) OLS on rank(core_score) with intercept, then high percentile; raw/residual daily rank correlation is disclosed from the materialized panel.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap and concentration are disclosure only.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R677 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R677 uses the fixed current 283-symbol pool with hs300=False; historical_pit_claim=false and survivorship/selection bias remain.
- R676V5 is prior negative knowledge and is not reinterpreted as a positive R677 result.
- No active version, orders, paper targets, network collection or scheduled task.
- R677A only repairs the R677 preflight prepare_candidate_bindings adapter. The R677 preflight attempt created zero formal runs and is not a result.
