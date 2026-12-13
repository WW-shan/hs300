# R682 K7 log_amount 低成交额 rank-core-residual 0.05 机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=false`、`candidate_decision=null`（same_axis_prior_component:uf_low_amount），本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。
- direction=low 来自 R661A 的 train-only `train_raw_ic`（selected_sign=-1）；validation `-0.654284`、recent `1.086550` 仅披露。
- R682 与 `uf_low_amount` 同属 low_amount 轴，不是独立确认样本；R652A 已测试该轴并作为 prior negative knowledge；raw/residual 日均 rank 相关为 `0.9354678119182342`。
- residual 固定为每日 `rank(candidate low percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。
- 不测试 raw、high、0.10、blend、state gate 或其他网格。
## 限制
- R661A classifies log_amount as state_candidate with state_alpha_status=not_validated and candidate_eligible=false because same_axis_prior_component:uf_low_amount; candidate_decision and candidate_decision_reason are null. Its axis is low_amount (peer_to uf_low_amount), PIT status is not_applicable and future data status is clear. R682 is a new predeclared mechanism hypothesis; it does not inherit, validate or promote that posthoc state label.
- direction=low is taken from R661A's train-only selected orientation train_raw_ic (selected_sign=-1); validation partial NW t=-0.654284 and recent partial NW t=1.086550 are disclosed only and are not used for selection.
- R682 shares the low_amount axis with uf_low_amount and is not an independent confirmation sample; R661A baseline signed mean correlation is -0.237605 (abs 0.237605). Raw/residual daily rank correlation is measured on the materialized panel and disclosed in the payload and result.
- R652A factor reuse residual grid already tested the low_amount axis (low_amount_20_residual_w0p10, low_amount_residual_w0p10, log_amount_low_residual_w0p10 and log_amount_low_residual_w0p25); it is prior negative knowledge, not an independent confirmation sample for R682.
- R682 uses only the fixed low rank-core-residual 0.05 candidate; no raw, high, 0.10, blend, state-gate, horizon, weight or other grid is tested.
- The residual is daily rank(candidate low percentile) OLS on rank(core_score) with intercept, then high percentile; missing values remain null and are never filled with zero.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap, concentration and single month/window are disclosure only and cannot independently veto.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R682 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R682 uses the fixed current 283-symbol pool with hs300=False, cutoff 2026-11-05; historical_pit_claim=false and survivorship/selection bias remain.
- R681, R680, R679, R678, R677A and R676V5 are prior negative knowledge; R652A is also prior negative knowledge on the low_amount axis. None is reinterpreted as R682 positive evidence.
- No active version, orders, paper targets, network collection or scheduled task.
