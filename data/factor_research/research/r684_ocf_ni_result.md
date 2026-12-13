# R684 K7 经营现金流/净利润高 rank-core-residual 0.05 机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=false`、`candidate_decision=null`（same_axis_prior_component:uf_cash_quality），本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。
- direction=high 是 R661A 的 `declared_high`（selected_sign=+1，train-only selection basis）；validation `-1.815417`、recent `1.590442` 仅披露。
- R684 与 `uf_cash_quality` 及 R659A p10/c3 基线中的 K7 cash-quality 0.25 分量同属 cash_quality 轴，不是独立确认样本；raw/residual 日均 rank 相关为 `0.9865265144663383`。
- coverage 非 1.0：源因子 full/train/validation/recent=`0.937538/0.940059/0.934227/0.933582`，实际 candidate 窗口 coverage 由 binding-check 披露；最低窗口 coverage `0.933582` 作为 event-sparse 阈值，缺失不填零。
- R683 应计低 rank-core-residual 0.05 是 prior watch candidate（train winner、validation not_confirmed），不是 negative/no-winner 知识；其静态 negative_knowledge 文案在本轮不重用。
- residual 固定为每日 `rank(candidate high percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。
- 不测试 raw、low、0.10、blend、state gate 或其他网格。
## 限制
- R661A classifies ocf_ni as state_candidate with state_alpha_status=not_validated and candidate_eligible=false because same_axis_prior_component:uf_cash_quality; candidate_decision and candidate_decision_reason are null. Its axis is cash_quality (peer_to uf_cash_quality), PIT status is verified and future data status is clear. R684 is a new predeclared mechanism hypothesis; it does not inherit, validate or promote that posthoc state label.
- direction=high is R661A's declared_high orientation (selected_sign=+1; train-only selection basis); validation partial NW t=-1.815417 and recent partial NW t=1.590442 are disclosed only and are not used for selection.
- R684 shares the cash_quality axis with uf_cash_quality and the K7 cash-quality component in the R659A p10/c3 baseline; it is not an independent confirmation sample. R661A baseline signed mean correlation is 0.201015 (abs 0.201015). Raw/residual daily rank correlation is measured on the materialized panel and disclosed in the payload and result.
- R684 ocf_ni coverage is not 1.0: R661A source coverage is full/train/validation/recent=0.937538/0.940059/0.934227/0.933582 and the actual candidate window coverage is determined by binding-check. MIN_EVENT_SPARSE_WINDOW_COVERAGE is fixed to the actual minimum window coverage 0.933582; coverage is explicitly coverage-limited where below 1.0 and missing values are never zero-filled.
- R684 uses only the fixed high rank-core-residual 0.05 candidate; no raw, low, 0.10, blend, state-gate, horizon, weight or other grid is tested.
- The residual is daily rank(candidate high percentile) OLS on rank(core_score) with intercept, then high percentile; missing values remain null and are never filled with zero.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap, concentration and single month/window are disclosure only and cannot independently veto.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R684 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R684 uses the fixed current 283-symbol pool with hs300=False, cutoff 2026-11-05; historical_pit_claim=false and survivorship/selection bias remain.
- R683 accrual low rank-core-residual 0.05 is a prior watch candidate: selection_eligible=true (train winner) but validation not_confirmed, not prior negative or no-winner knowledge. Its published static negative_knowledge text is stale and is not reused.
- R682, R681, R680, R679, R678, R677A and R676V5 are prior negative knowledge; none is reinterpreted as R684 positive evidence.
- R673A is the equal p10/c3 control provenance, and R657A is both the K7 cash-quality baseline component and a same-axis prior component; neither makes R684 an independent confirmation sample.
- No active version, orders, paper targets, network collection or scheduled task.
