# R664B 弱因子复用冻结证据恢复

> 研究类型：`diagnostic_simulation`；仅作历史诊断和负知识，不是前向 OOS，不激活策略、不生成订单或纸面目标。

## 结论

- train-only 选择：无赢家（`selected_variant=null`）
- validation 确认：`not_run`；所有已运行 validation/recent 网格只是诊断披露，不是确认，且不回选
- 无赢家原因：`no_point_passed_incremental_risk_gate`
- 证据预算：R664B 本轮新增正式 0，复用 R664 原 84 条新正式 manifest 和 12 条 base，确定性 replay 共 96 条；不把恢复复放计作新证据。
- `active_version=null`，无订单、无纸面目标、无生产启用。

## 候选

| 候选 | 方向 | 全窗覆盖 | PIT | 处置 |
| --- | --- | ---: | --- | --- |
| `ext_alt_hs300_price_delay_60d` | low | 100.00% | not_applicable | state_candidate |
| `core_earnings_ratio` | high | 93.41% | verified | weak_diagnostic |
| `payables_to_cogs_ttm` | low | 83.68% | verified | weak_diagnostic |

> 三个候选来自 R661A：price_delay 是 R209 高 delay 的反向复用；core_earnings 与 uf_core_earnings_quality 同轴，仅作 weak 再检验；payables 披露 R393/R429/R431 统计负知识。源零值原样保留，所有 null/NaN 保持缺失，不填零。raw blend 使用可用候选等权均值，总候选权重固定 0.10。

## 全窗 2x 画像

| 变体 | 年化收益 | 年化超额 | 相对基准年化差 | 相对基准 Sharpe | MDD | 超额 Sharpe | validation 超额 | 分数覆盖 | 平均有效候选权重 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base_k7_cq_w0p25_p10_c3` | 22.17% | 21.89% | None | None | -13.21% | 1.351 | -4.90% | 100.00% | 0.0000 |
| `price_delay_raw_w0p05` | 19.46% | 19.15% | -2.74pp | -0.169 | -15.62% | 1.182 | -4.28% | 100.00% | 0.0114 |
| `price_delay_residual_w0p05` | 20.25% | 19.95% | -1.94pp | -0.141 | -13.55% | 1.210 | -4.28% | 100.00% | 0.0114 |
| `core_earnings_raw_w0p05` | 21.57% | 21.28% | -0.61pp | -0.009 | -15.25% | 1.342 | -5.60% | 100.00% | 0.0106 |
| `core_earnings_residual_w0p05` | 21.57% | 21.28% | -0.61pp | -0.009 | -15.25% | 1.342 | -5.60% | 100.00% | 0.0106 |
| `payables_raw_w0p05` | 18.38% | 18.05% | -3.83pp | -0.226 | -16.10% | 1.125 | -8.67% | 100.00% | 0.0095 |
| `payables_residual_w0p05` | 19.62% | 19.31% | -2.58pp | -0.166 | -16.13% | 1.185 | -8.67% | 100.00% | 0.0095 |
| `blend_raw_w0p10` | 20.55% | 20.25% | -1.64pp | -0.085 | -13.90% | 1.265 | -6.88% | 100.00% | 0.0224 |

## 成本压力（全窗）

| 变体 | 2x 年化 | 3x 年化 | 5x 年化 | 3x 超额变化 | 5x 超额变化 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `base_k7_cq_w0p25_p10_c3` | 22.17% | 21.35% | 19.76% | -0.83pp | -2.43pp |
| `price_delay_raw_w0p05` | 19.46% | 18.63% | 17.06% | -0.84pp | -2.43pp |
| `price_delay_residual_w0p05` | 20.25% | 19.51% | 17.87% | -0.75pp | -2.41pp |
| `core_earnings_raw_w0p05` | 21.57% | 20.73% | 19.17% | -0.84pp | -2.42pp |
| `core_earnings_residual_w0p05` | 21.57% | 20.73% | 19.17% | -0.84pp | -2.42pp |
| `payables_raw_w0p05` | 18.38% | 17.56% | 15.99% | -0.82pp | -2.41pp |
| `payables_residual_w0p05` | 19.62% | 18.80% | 17.23% | -0.82pp | -2.41pp |
| `blend_raw_w0p10` | 20.55% | 19.71% | 18.18% | -0.84pp | -2.39pp |

## 选择与确认

- 基准：`base_k7_cq_w0p25_p10_c3` 仅作 reference control，不参与赢家选择。
- 选择规则：`all_point_risk_gate_then_mean_return_min_sharpe_mdd_pareto_then_return_first`
- 增量指标：逐折年化超额差、累计收益差，以及候选减基准日收益的增量 Sharpe。
- train 增量 Pareto：`price_delay_residual_w0p05`, `core_earnings_raw_w0p05`, `core_earnings_residual_w0p05`, `payables_raw_w0p05`, `payables_residual_w0p05`, `blend_raw_w0p10`
- validation 确认：`status=not_run`，`not_run_as_confirmation=true`；全部 validation 网格仍是所有变体的诊断披露，不是确认，不回选。
- 无赢家规则：`no_point_passed_incremental_risk_gate`；无入选点不会触发 bootstrap 或 validation 确认。

## 已知限制

- R664 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。
- 基线为 R659A p10/c3，评分固定复用 R657A K7/w1.5 cash-quality residual 0.25 prepared score；R664 不重估基线。
- 三个候选来自 R661A 只读候选表：price_delay 为 state_candidate，core_earnings/payables 为 weak_diagnostic；统计相关只作轴选择，不作收益结论。
- price_delay 是 R209 高 delay 失败的反向复用，并继承 R634A weak；只固定 declared low 方向，不声明新 alpha。
- core_earnings_ratio 与 uf_core_earnings_quality 公式相同，是同一经济轴的 weak 再检验（R632B weak / R661A already_tested_component），不得计为独立第三轴或首次检验。
- payables_to_cogs_ttm 需披露 R393 旧 300 股票样本 50.61% 覆盖率/statistical_rejected，以及 R429/R431 无合格周期的负边际 IC；当前 83.68% 是 R661A 固定 283 股票面板覆盖率。
- core_earnings_ratio 与 payables_to_cogs_ttm 的 93.41%/83.68% 覆盖均高于当前 0.75 coverage-limited 门槛；缺失值仍保留 null，不填零。
- 所有候选零值按源数据原样保留；null/NaN 视为缺失并跳过分子和分母，不填零。
- low 方向只做非负暴露的反向 rank（1 - percentile），权重始终为正；不做空、不加杠杆。
- 单轴 raw/residual 固定 0.05，available-candidate raw blend 固定总预算 0.10；不搜索权重，不根据 validation/recent 调整。
- 残差按日对 core_score/100 做带截距 OLS；横截面不足 30 时保持 null。
- 新增 84 条正式回测，base 12 条仅复用 R659A/R657A 原始证据并确定性 replay，不计新正式证据。
- train frontier 的每个点分别要求三折年化增量超额均值>0、compounded_incremental_return>0、min_incremental_sharpe>0；若全部排除则 selected_variant=null。
- 无赢家时 validation_confirmation.status=not_run、not_run_as_confirmation=true；已运行的 validation/recent 网格只作诊断披露，不是确认。
- 5x 成本只在 full 窗提供压力披露；train/validation/recent 为 2x/3x。
- R663C result 0910eff... 是已测同轴负知识源，只用于排除重复轴，不作为本轮确认证据或运行预算。
- R662R5 的 0 新增恢复预算不继承；R664 需要真实 84 条新正式回测。
- 没有前向 OOS；结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。
- 数据截止 2026-11-05；不联网、不采集、不同步、不定时。
- R664B only repairs R664A's post-replay boolean aggregation and is not an independent OOS experiment.
- The predecessor's validation floors allow confirmed tolerance even at negative validation excess; confirmation is not a positive-return guarantee.
- A no-winner result intentionally has no selected-curve bootstrap distribution; the bootstrap chart is explicitly labelled no selected candidate.

## 负知识

- R664 failed before result publication on the flattened Markdown run-budget key; R664B preserves its original runner, preregistration, attempt and manifests.
- R664B creates zero new formal evidence; its 84 recovered formal records retain R664's original identities.
- R664B preserves R664A's frozen risk-return Pareto protocol; it changes no candidate, score, window, cost or selection rule.
- All R664 weak/reject/same-axis candidates remain available for negative knowledge, reverse, residual or stateful reuse; none is deleted.
- Monthly or quarterly signs, worst month, concentration and bootstrap are diagnostics, never standalone vetoes.
- Current-constituent survivorship bias remains acknowledged; this is not forward OOS and cannot activate production.

- 生成时间：`2026-12-11T07:51:16+08:00`
