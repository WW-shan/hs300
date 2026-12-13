# R681 K7 net_debt_to_equity_improvement_yoy low raw 0.05 反向机制检验

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- winner：`None`；validation：`not_run`。
- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。
- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=false`（`same_axis_prior_component:uf_merton_dd`），`candidate_decision=null`、`candidate_decision_reason=null`。本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。
- direction=low 来自 R661A 的 train-only reversed orientation（declared_high 的反向），不是 validation/recent 回选；validation `+1.729098`、recent `-1.915742` 仅披露。
- R661A 与 `uf_merton_dd` 同属 `merton_distance_to_default` 轴，不是独立确认样本；baseline signed/abs mean corr 为 `-0.029819 / 0.029819`。
- 覆盖受限：源因子 full/train/validation/recent `0.926542 / 0.876298 / 1.0 / 1.0`，full/train 各有 `71` 个 `constant_or_single_dates`；candidate-rank f1/f2/f3/full/train/validation/recent 为 `0.514485 / 0.997692 / 0.998889 / 0.925972 / 0.875339 / 1.0 / 1.0`，最低 f1 低于 0.80，阈值按实际设为 `0.514485`；缺失保持 null，不填零。
- R570 旧统计筛选结论为 `rejected`，但采用旧口径（train+validation IC 与行业/规模中性化）；仅作 prior negative knowledge，不验证也不否证本假设。
- 固定为 `net_debt_to_equity_improvement_yoy` direction=low raw weight=0.05；不测试 residual、high、0.10、blend、state gate、期限或其他权重网格。
## 限制
- R661A classifies net_debt_to_equity_improvement_yoy as state_candidate with state_alpha_status=not_validated, candidate_eligible=false and candidate_ineligibility_reason=same_axis_prior_component:uf_merton_dd; candidate_decision and candidate_decision_reason are null. R681 is a new predeclared mechanism hypothesis; it does not inherit, validate or promote that posthoc state label.
- R661A selects direction=low from its train-only reversed orientation against declared_high; selected partial NW t is +2.276400 train, +1.409771 full, +1.729098 validation and -1.915742 recent. Validation and recent values are disclosed only and are not used for R681 selection or reorientation.
- R681 is a coverage-limited financial-factor diagnostic. Source factor non-null coverage is full/train/validation/recent=0.926542/0.876298/1.0/1.0, with constant_or_single_dates=71 in full and train. Candidate-rank coverage is f1/f2/f3/full/train/validation/recent=0.514485/0.997692/0.998889/0.925972/0.875339/1.0/1.0. Missing values remain null and are never filled with zero. MIN_EVENT_SPARSE_WINDOW_COVERAGE=0.514485.
- R661A axis is merton_distance_to_default with same-axis prior component uf_merton_dd, so R681 is not an independent confirmation sample. Baseline signed/absolute mean correlation is -0.029819 / 0.029819 and cannot be treated as independent evidence.
- R681 uses only the fixed direction=low raw weight=0.05 candidate; no residual, high, 0.10, blend, state-gate, horizon, weight or other grid is tested.
- Candidate rank is the daily low-direction percentile of net_debt_to_equity_improvement_yoy; missing values remain null and are never filled with zero.
- Selection uses only train mean incremental excess annual and compounded incremental return. Sharpe, MDD, bootstrap, concentration and single-month/single-window metrics are disclosure only and cannot veto.
- Validation is confirmation only and recent is disclosure only; neither is used for selection.
- R681 reuses 12 saved R673 equal control manifests as deterministic non-evidence replays and adds 12 new formal historical candidate runs.
- R681 uses the fixed current 283-symbol pool with hs300=False; historical_pit_claim=false and survivorship/selection bias remain.
- R680, R679, R678, R677A, R676V5, R661A, R673A and R657A are bound as prior research evidence, not R681 positive evidence. R570 is prior negative knowledge only: its old statistical screen required train and validation IC plus industry/size neutralization and concluded rejected; it neither validates nor falsifies R681 under the current research protocol.
- No active version, orders, paper targets, network collection or scheduled task.
