# R680 K7 momentum_20d low raw 0.05 反向机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=true`、`candidate_decision=weak_diagnostic`（`candidate_cap_reached`），本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。
- direction=low 来自 R661A 的 train-only selected orientation（`train_raw_ic`），不是 validation/recent 回选；validation `-0.043188`、recent `0.187432` 仅披露。
- 无同轴 peer；与已有候选最大相关 `max_abs_candidate_corr=0.564731`，不能视为独立确认。
- 固定为 `momentum_20d` direction=low raw weight=0.05；不测试 residual、high、0.10、blend、state gate 或其他网格。
## 限制
- R661A classifies momentum_20d as state_candidate with state_alpha_status=not_validated, candidate_eligible=true, candidate_decision=weak_diagnostic and candidate_decision_reason=candidate_cap_reached. R680 is a new predeclared mechanism hypothesis; it does not inherit, validate or promote that posthoc state label.
- R661A selects direction=low from its train-only selected orientation (train_raw_ic); validation partial NW t -0.043188 and recent partial NW t 0.187432 are disclosed only and are not used for R680 selection or reorientation.
- R661A axis is empty: momentum_20d has no same-axis peer. Its max_abs_candidate_corr=0.564731 is the maximum correlation with existing candidates and cannot be treated as independent confirmation.
- R680 uses only the fixed direction=low raw weight=0.05 candidate; no residual, high, 0.10, blend, state-gate, horizon, weight or other grid is tested.
- Candidate rank is the daily low-direction percentile of momentum_20d; missing values remain null and are never filled with zero.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap, concentration and single-month/single-window metrics are disclosure only and cannot veto.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R680 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R680 uses the fixed current 283-symbol pool with hs300=False; historical_pit_claim=false and survivorship/selection bias remain.
- R679 cash-flow-stability residual is diagnostic_only prior negative knowledge; R678 analyst-rating residual, R677A turnover residual and R676V5 vol-price residual are also prior negative knowledge, not R680 positive evidence.
- No active version, orders, paper targets, network collection or scheduled task.
