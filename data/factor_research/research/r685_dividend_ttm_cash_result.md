# R685 K7 低现金股息 TTM rank-core-residual 0.05 机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=true`、`candidate_decision=weak_diagnostic`、`candidate_decision_reason=candidate_cap_reached`、axis `{}`，本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。
- direction=low 来自 R661A 的 train-only reversed orientation（相对 `declared_high`；selected_sign=-1，base_orientation_source=declared_high）；validation `0.600740`、recent `-1.004750` 仅披露，不参与回选。
- 股息家族旧负知识：R581 untested factor screen 被拒绝；R634A core orthogonality screen 记录 dividend_yield 与 dividend_ttm_cash 的 train max abs 相关 `0.559251`；R663C 为候选复审参考。R661A max_abs_candidate_corr=`0.018694`，不能声称完全独立；baseline signed mean corr=`0.153215`（abs `0.153215`）。raw/residual 日均 rank 相关为 `0.9791886726519529`。
- coverage 非 1.0：源因子 full/train/validation/recent=`0.945613/0.941057/0.955720/0.949789`，实际 candidate 窗口 coverage 为 `{'full': 0.945613, 'train': 0.941057, 'validation': 0.95572, 'recent': 0.949789, 'f1': 0.936547, 'f2': 0.942417, 'f3': 0.942769}`；最低窗口 coverage `0.936547` 作为 event-sparse 阈值，缺失不填零。
- R683 应计低 rank-core-residual 0.05 是 prior watch candidate（train winner、validation not_confirmed），不是 negative/no-winner 知识；其静态 negative_knowledge 文案在本轮不重用。
- R684/R682/R681/R680/R679/R678/R677A/R676V5 为 diagnostic_only prior negative knowledge；R581/R634A/R663C 为股息家族 prior negative/review binding。
- residual 固定为每日 `rank(candidate low percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。
- 不测试 raw、high、0.10、blend、state gate 或其他网格。
## 限制
- R661A classifies dividend_ttm_cash as state_candidate with state_alpha_status=not_validated, candidate_eligible=true, candidate_decision=weak_diagnostic and candidate_decision_reason=candidate_cap_reached; its axis is {} and candidate_ineligibility_reason is null. PIT status is verified and future data status is clear. R685 is a new predeclared mechanism hypothesis; it does not inherit, validate or promote that posthoc state label.
- direction=low is R661A's train-only reversed orientation relative to declared_high (selected_sign=-1; selected_orientation=reversed; base_orientation_source=declared_high). Original train partial NW t is -1.669893 and selected-orientation train partial NW t is 1.669893. Validation partial NW t=0.600740 and recent partial NW t=-1.004750 are disclosed only and are not used for selection.
- dividend-family prior negative knowledge is binding: R581 untested factor screen is rejected; R634A core orthogonality screen records dividend_yield train max abs correlation 0.559251 with dividend_ttm_cash; R663C candidate review is the published review reference. R661A max_abs_candidate_corr is 0.018694, so R685 cannot claim full independence from dividend/value crowding. R685 is not an independent confirmation sample. R661A baseline signed mean correlation is 0.153215 (abs 0.153215). Raw/residual daily rank correlation is measured on the materialized panel: mean=0.9791886726519529, mean_abs=0.9791886726519529, max_abs=0.99995244215573.
- R685 dividend_ttm_cash coverage is not 1.0: R661A source coverage is full/train/validation/recent=0.945613/0.941057/0.955720/0.949789 and the actual candidate window coverage is full/train/validation/recent/f1/f2/f3=0.945613/0.941057/0.955720/0.949789/0.936547/0.942417/0.942769. MIN_EVENT_SPARSE_WINDOW_COVERAGE is fixed to the actual minimum f1 coverage 0.936547 (no window is below 0.90); coverage is explicitly coverage-limited where below 1.0 and missing values are never zero-filled.
- R685 uses only the fixed dividend_ttm_cash low rank-core-residual 0.05 candidate; no raw, high, 0.10, blend, state-gate, horizon, weight or other grid is tested.
- The residual is daily rank(candidate low percentile) OLS on rank(core_score) with intercept, then high percentile; missing values remain null and are never filled with zero.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap, concentration and single month/window are disclosure only and cannot independently veto.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R685 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R685 uses the fixed current 283-symbol pool with hs300=False, cutoff 2026-11-05; historical_pit_claim=false and survivorship/selection bias remain.
- R683 accrual low rank-core-residual 0.05 is a prior watch candidate: selection_eligible=true (train winner) but validation not_confirmed, not prior negative or no-winner knowledge. Its published static negative_knowledge text is stale and is not reused.
- R684, R682, R681, R680, R679, R678, R677A and R676V5 are prior negative knowledge; none is reinterpreted as R685 positive evidence.
- R673A is the equal p10/c3 control provenance, and R657A is the K7 cash-quality baseline component; neither makes R685 an independent confirmation sample.
- No active version, orders, paper targets, network collection or scheduled task.
