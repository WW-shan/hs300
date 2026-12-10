# R662R5 增量因子冻结证据恢复

> 研究类型：`diagnostic_simulation`；仅作历史诊断和负知识，不是前向 OOS，不激活策略、不生成订单或纸面目标。

## 结论

- train-only 选择：`margin_raw_w0p10`
- validation 确认：`False`，不回选
- 证据预算：本轮新增正式0，复用原R662 manifest84，复用base12，确定性replay96。
- `active_version=null`，无订单、无纸面目标、无生产启用。

## 候选

| 候选 | 方向 | 全窗覆盖 | PIT | 处置 |
| --- | --- | ---: | --- | --- |
| `ext_alt_hs300_margin_chg_1m_low` | high | 98.63% | declared | direct_candidate |
| `ext_alt_hs300_industry_mom_20d` | low | 100.00% | not_applicable | inverse_candidate |
| `inventory_growth_minus_cogs_growth` | low | 63.39% | verified | coverage_limited |

> inventory 覆盖不足 75%，保留 `coverage_limited`；所有缺失保持缺失，不填零。raw blend 使用可用候选等权均值，总候选权重固定 0.10。

## 全窗 2x 画像

| 变体 | 年化收益 | 年化超额 | 相对基准年化差 | 相对基准 Sharpe | MDD | 超额 Sharpe | validation 超额 | 分数覆盖 | 平均有效候选权重 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base_k7_cq_w0p25_p10_c3` | 22.17% | 21.89% | None | None | -13.21% | 1.351 | -4.90% | 100.00% | 0.0000 |
| `margin_raw_w0p10` | 21.89% | 21.60% | -0.29pp | -0.046 | -15.49% | 1.305 | -10.49% | 100.00% | 0.0222 |
| `margin_residual_w0p10` | 21.54% | 21.25% | -0.63pp | -0.054 | -15.12% | 1.297 | -10.49% | 100.00% | 0.0222 |
| `industry_raw_w0p10` | 19.97% | 19.66% | -2.23pp | -0.110 | -11.45% | 1.241 | 0.24% | 100.00% | 0.0224 |
| `industry_residual_w0p10` | 19.48% | 19.17% | -2.72pp | -0.113 | -13.08% | 1.238 | 0.85% | 100.00% | 0.0224 |
| `inventory_raw_w0p10` | 21.77% | 21.48% | -0.40pp | -0.015 | -15.80% | 1.335 | -5.81% | 100.00% | 0.0152 |
| `inventory_residual_w0p10` | 21.36% | 21.07% | -0.82pp | -0.046 | -18.26% | 1.304 | -5.81% | 100.00% | 0.0152 |
| `blend_raw_w0p10` | 20.93% | 20.64% | -1.25pp | -0.067 | -15.68% | 1.284 | -1.53% | 100.00% | 0.0224 |

## 成本压力（全窗）

| 变体 | 2x 年化 | 3x 年化 | 5x 年化 | 3x 超额变化 | 5x 超额变化 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `base_k7_cq_w0p25_p10_c3` | 22.17% | 21.35% | 19.76% | -0.83pp | -2.43pp |
| `margin_raw_w0p10` | 21.89% | 21.07% | 19.45% | -0.83pp | -2.46pp |
| `margin_residual_w0p10` | 21.54% | 20.73% | 19.13% | -0.82pp | -2.43pp |
| `industry_raw_w0p10` | 19.97% | 19.22% | 17.59% | -0.75pp | -2.40pp |
| `industry_residual_w0p10` | 19.48% | 18.66% | 17.11% | -0.83pp | -2.39pp |
| `inventory_raw_w0p10` | 21.77% | 20.90% | 19.31% | -0.87pp | -2.48pp |
| `inventory_residual_w0p10` | 21.36% | 20.55% | 18.93% | -0.81pp | -2.46pp |
| `blend_raw_w0p10` | 20.93% | 20.08% | 18.48% | -0.87pp | -2.48pp |

## 选择与确认

- 基准：`base_k7_cq_w0p25_p10_c3` 仅作 reference control，不参与赢家选择。
- 选择规则：`train_internal_three_fold_incremental_excess_pareto_then_max_min_incremental_sharpe`
- 增量指标：逐折年化超额差、累计收益差，以及候选减基准日收益的增量 Sharpe。
- train 增量 Pareto：`margin_raw_w0p10`
- validation：selected `-10.48%`，base `-4.90%`，差 `-5.59%`；不回选。

## 已知限制

- R662 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。
- 基线为 R659A p10/c3，评分固定复用 R657A K7/w1.5 cash-quality residual 0.25 prepared score；R662 不重估基线。
- 三个候选方向和选择只用 R661A train-only 结果；validation/recent 只确认/披露，不是干净前向 OOS，也不得回选。
- margin 的 PIT 状态是 declared；industry 使用当前行业快照回填历史；inventory 的 PIT 为 verified 但全窗覆盖率仅 63.39%。
- inventory 为 coverage_limited；所有缺失保持缺失，不填零；raw blend 使用可用候选等权均值，总候选权重固定 0.10。
- R468 operating-efficiency sleeve 的历史负知识保留；R662 只做当前 K7 基线下的 coverage-limited 条件复验。
- R662 只测试固定 0.10 原始/残差增量和 available-candidate raw blend，不测试 high/low 双方向，不做权重网格扩张。
- 5x 成本只在 full 窗提供压力披露；train/validation/recent 为 2x/3x。
- 选择只用 F1/F2/F3 2x train 三折、相对 base 的增量收益 Pareto 与 max-min 增量 Sharpe；base 只作 reference control，validation 只确认、不回选。
- 没有前向 OOS；结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。
- 数据截止 2026-11-05；不联网、不采集、不同步、不定时。
- 原 R662 历史计划产生 84 条 manifest（正式回测设计）；R662R5 本轮正式回测新增 0 条，复用原 84 条 manifest 与 base 12 条，仅执行 96 次确定性 replay。
- R662R4 remains an unreleased frozen preregistration: its --run was not started after a P2 pre-publication review found stale known_limits budget wording and an unlabelled metrics.run_budget.
- R662R5 binds every original R662 runtime_code_binding file, every helper_binding runner and every runtime.* input path, plus the base/R662B/R662R2/R662R3/R662R4 runner and preregistration bytes, before freeze and on every preflight.
- The 84 saved R662 manifests retain result summaries but not curves; replay verification is limited to summary statistics and trade counts.
- The 12 base records are replayed with curve SHA, stats and trade-count checks against their published evidence.
- R662R5 is a publication/recovery correction, not a new alpha experiment or independent out-of-sample test.

## 负知识

- R662, R662A, R662B, R662R, R662R2, R662R3 and R662R4 all failed before result publication; R662R5 preserves their engineering negative knowledge.
- R662R4 --run was not started; its P2 known-limits and run-budget semantics failure is recorded rather than resumed.
- The 84 saved R662 manifests retain their original evidence identities and are not new return runs.
- The 12 base curves are reused published evidence; all 96 runs are deterministic replays, not new formal experiments.
- Every replay metric is deterministically derived from the saved configuration and frozen prepared matrix.
- The 84 saved manifests preserve summaries but not curves; replay verification is limited to summary statistics and trade counts.
- This recovery does not remove fixed-current-universe survivorship bias or establish forward OOS.
- inventory remains coverage_limited; blend renormalizes only across available candidates; no zero fill.
- active_version remains null; no orders, paper targets or production enablement are generated.

- 生成时间：`2026-12-11T00:55:04+08:00`
