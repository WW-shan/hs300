# R683 K7 accrual 低应计 rank-core-residual 0.05 机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`accrual_low_rank_core_residual_w0p05`；validation：`not_confirmed`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=false`、`candidate_decision=null`（same_axis_prior_component:uf_cash_quality），本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。
- direction=low 是 R661A 的 `declared_low`（selected_sign=-1，train-only selection basis），不是反向；validation `-1.164867`、recent `0.502216` 仅披露。
- R683 与 `uf_cash_quality` 及 R659A p10/c3 基线中的 K7 cash-quality 0.25 分量同属 cash_quality 轴，不是独立确认样本；raw/residual 日均 rank 相关为 `0.9968654401820599`。
- residual 固定为每日 `rank(candidate low percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。
- 不测试 raw、high、0.10、blend、state gate 或其他网格。
## 限制
- R661A classifies accrual as state_candidate with state_alpha_status=not_validated and candidate_eligible=false because same_axis_prior_component:uf_cash_quality; candidate_decision and candidate_decision_reason are null. Its axis is cash_quality (peer_to uf_cash_quality), PIT status is verified and future data status is clear. R683 is a new predeclared mechanism hypothesis; it does not inherit, validate or promote that posthoc state label.
- direction=low is R661A's declared_low orientation (selected_sign=-1; train-only selection basis); validation partial NW t=-1.164867 and recent partial NW t=0.502216 are disclosed only and are not used for selection.
- R683 shares the cash_quality axis with uf_cash_quality and the K7 cash-quality component in the R659A p10/c3 baseline; it is not an independent confirmation sample. R661A baseline signed mean correlation is -0.096576 (abs 0.096576). Raw/residual daily rank correlation is measured on the materialized panel and disclosed in the payload and result.
- R683 uses only the fixed low rank-core-residual 0.05 candidate; no raw, high, 0.10, blend, state-gate, horizon, weight or other grid is tested.
- The residual is daily rank(candidate low percentile) OLS on rank(core_score) with intercept, then high percentile; missing values remain null and are never filled with zero.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap, concentration and single month/window are disclosure only and cannot independently veto.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R683 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R683 uses the fixed current 283-symbol pool with hs300=False, cutoff 2026-11-05; historical_pit_claim=false and survivorship/selection bias remain.
- R682, R681, R680, R679, R678, R677A and R676V5 are prior negative knowledge; none is reinterpreted as R683 positive evidence.
- R673A is the equal p10/c3 control provenance, and R657A is both the K7 cash-quality baseline component and a same-axis prior component; neither makes R683 an independent confirmation sample.
- No active version, orders, paper targets, network collection or scheduled task.
