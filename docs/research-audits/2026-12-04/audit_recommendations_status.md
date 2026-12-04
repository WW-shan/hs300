# 审计建议状态核实报告（只读）

- 日期：2026-12-04
- 仓库：`/Users/ww/Project/hs300`（HEAD `977617a4`）
- 方式：只读核对现有证据文件、台账、trial 记录与文档；未修改仓库文件，未执行 `git add/commit`，未重跑回测或 research runner。
- 说明：以下数字均来自文件当前内容，不把“存在证据”表述为“已重跑”。
- 路径约定：`r385_*`/`r386_*`/`r387_*`/`r388_*` 及 `r221_*`/`r232_*`/`r257_*` 均位于 `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/`；其余 `r527_*`/`r528_*`/`r532_*`/`r543_*`/`r452_*`/`r457_*`/`r578_*`/`r558_*`、manifest 与 ledger 均位于 `data/factor_research/research/`（`records.jsonl`、`registry.json` 位于 `data/factor_research/trials/`）。

## 结论表

| # | 建议 | 当前状态 | 证据（文件 + 数字） | 是否需写入 docs |
|---|---|---|---|---|
| 1 | early #4：R385/R386 只做前向纸面验证，不做参数再优化 | **已过时** | `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r385_result.md`：`candidate_for_paper_trading_review`，全样本年化 13.75%、Sharpe 1.441、MDD -8.02%；`r386_result.md`：`candidate_for_paper_trading_review`，2×/3×/5× 年化 14.51%/13.74%/12.56%，但动态状态切换 5 条规则训练阶段全部未晋级；`r387_forward_shadow_result.md`：仅 11 个交易日（2026-11-06 至 2026-11-20），2×/3×/5× 总收益 -0.07%/-0.16%/-0.30%，明确“不是盲测”；`r388_turnover_attribution_result.md`：同一 11 日 2×/3×/5× 总收益均为负，换手 709.00%/640.57%/555.98%，`attribution_complete_no_decision`。后续 `r528_membership_parity_correction_2026-11-23.md`：hold30 检验期年化 16.98%、近期 8.75%、近期 bootstrap p05 -5.30%；five_leg 检验期 18.19%、近期 18.39%、近期 p05 -5.38%；`point_estimate_leader=five_leg`，`winner=null`（`r528_membership_parity_correction_2026-11-23.json` 的 `comparison.winner_reason` 为“both families have negative recent bootstrap p05; no promotion winner”）。R528 窗口截至 2026-11-05，不能覆盖 R387/R388 的 11-06 至 11-20 负归因。R530+ 未把 R385/R386 纳入后续组合；`docs/research-history-and-next-steps.md` §3 明确当前唯一活着的候选线是 R578。 | 否（已过时；最多作为 §2 历史注记，避免把 R385/R386 误写成当前候选） |
| 2 | early #5：R221/R232/R257 保留为“财务质量血缘 + 集中度负知识” | **仍待办** | `r221_sga_nonfin_quality.json`：D1/D2+G1–G8 全过，全样本年化 2.14%、Sharpe 0.206、MDD -32.97%；但 `r237_r221_stress.json` 的 `all_pass=false`，4×/3× 最差年化 -10.21%、MDD -40.74%。`r232_sga_ocf_gm_composite.json`：`all_pass=false`，仅 G1=false（发现集相对收益 -1.01pp），全样本年化 1.63%、Sharpe 0.1852、MDD -43.27%；`r241_r232_concentration.json` 的 C2/C3/C4=false，top1/top3/top5 净收益占比 89.33%/222.54%/318.07%。`r257_quality_relative_strength.json`：D1–D4/I1–I2/G1–G9 通过，但 C2/C3/C4=false，全样本年化 13.03%、Sharpe 0.6676、MDD -22.85%，top1/top3/top5 净收益占比 27.95%/64.08%/94.43%。`docs/research-history-and-next-steps.md` §4.1 的 24 个 `catalog_only` 财务因子清单（`library_manifest_2026-12-03_v2.json` 中 `accrual`、`roe_latest`、`pb_latest`、`ocf_ni` 等）不包含 `sga_ratio_4q_low`、`research_composite_sga_ocf_gm_trend`、`quality_relative_strength_min_rank` 这三条复合线；R575 只重筛了组件 `sga_ratio_4q_low`（覆盖率 64.54%、增量 IC -0.005107、q 0.581）、`gross_margin_yoy_improvement_q`（覆盖率 66.25%、增量 IC -0.003794、q 0.603）、`ocf_margin_4q`（覆盖率 80.73%、增量 IC -0.000859、q 0.856），没有重做 R221/R232/R257 的组合。 | 是 |
| 3 | early #6：旧轮次按类型补充分类，勿把 120 条 legacy `service_run` 混入 104 条 current formal chain | **已被后续轮次解决** | `data/factor_research/research/legacy_backtest_disposition_2026-11-24.json`：`count=190`，`counts={service_run:120, run_with_evidence:0, test_referenced:21, unreferenced:169, total:190}`；`rows` 处置为 166 条 `deleted_after_no_retained_reference_audit` + 24 条 `keep_and_normalize`（文件系统实测 24 个路径存在、166 个路径不存在）。`research_asset_ledger_2026-12-03_v80.json`：`counts.project_chain_with_formal_evidence=104`、`counts.valid=343`、`rows=561`；`method` 原文为“Static inventory plus AST metadata checks. project_chain_with_formal_evidence means the runner calls a guarded project helper or direct run_with_evidence; it is not a rerun result. Custom simulations are retained as negative knowledge.” `research_conformance_audit_2026-11-23.json`：218 个 runner 已分类，`project_chain_without_formal_evidence=0`、`non_project_backtest_or_custom_simulation=0`、`unguarded_formal_calls=0`。 | 是（建议在 §8 补录 190/120/166/24 与 104 的静态库存口径） |
| 4 | middle #1：先冻结一份真正的 strict PIT bundle | **仍待办** | `data/factor_research/research/pit_source_availability_probe_2026-12-03.json`：`strict_pit_asset_count=0`，`status=strict_pit_not_available_from_current_public_sources`；`decision` 明确“Do not upgrade any historical asset to strict_pit… Keep reconstruction_proxy/declared classifications and fail closed.” `research_data_manifest_2026-12-03_v7.json`：`asset_count=17`，`pit_class` 分布为 10 个 `reconstruction_proxy`、7 个 `declared`、0 个 `strict_pit`；`pit_policy` 要求 `strict_pit_requires_available_at=true`。 | 否（§5 第 130 行已记录 17/10/7/0，P3 已明确不要继续投入；建议作为硬阻塞保留） |
| 5 | middle #2：在同一 bundle 上用同一 runner/成本/窗口重跑 hold30 与 five_leg | **已被后续轮次解决** | `r527_unified_pit_family_comparison_2026-11-23.md`：R527 初次比较 hold30 test 16.99%/recent 8.75%，five_leg test 10.88%/recent 15.11%，点估计 hold30 领先但 five-leg membership 未按日名单执行，随后被 R528 invalid。`r528_membership_parity_correction_2026-11-23.md` 与 `.json`：两家族使用同一 R526 bundle（`bundle_checks` 4 项全 true），同一 test 2025-05-06–2026-11-05、recent 2025-10-14–2026-11-05，2×/3×/5× cost runs 齐全；hold30 test 16.98%、recent 8.75%、test p05 +5.48%、recent p05 -5.30%；five_leg test 18.19%、recent 18.39%、test p05 -1.32%、recent p05 -5.38%；`point_estimate_leader=five_leg`，`winner=null`，`winner_reason` 为“both families have negative recent bootstrap p05; no promotion winner”。`same_membership_for_both=true`，但 `same_industry_neutralization_mapping=false`。 | 是（补录 R528 的 winner=null 与 point estimate=five_leg） |
| 6 | middle #3：保留真正未观察的前向 OOS；关闭每个 trial family | **仍待办** | `data/factor_research/trials/records.jsonl`：159 条记录，`record_type` 计数 75 `registered` / 63 `result` / 12 `aborted` / 9 `family_closed`；`registry.json`：`registry_epoch=2026-11-30`，`scope` 覆盖 `stable7_minimum_5d_rerun`、`stable7_minimum_5d_rerun_v4` 与未来 trial，`historical_policy` 排除 2026-11-30 前结果；`backend/app/factor_research/trial_registry.py` 的 `close_family` 机制与 L265-266 的 closed-family 拒绝注册已存在。前向 OOS 仍缺失：`r578_macro_gated_portfolio_result.json` 的 `known_limits` 明确“R577A confirmed the pairs on the same historical sample; this is not independent out-of-sample evidence”及 pre-freeze smoke 已观察聚合指标；`r558_ready_parameter_mc_result.json` 的 `known_limits` 明确“R558 is a post-R557 parameter search and is not an independent sample”；`docs/research-history-and-next-steps.md` §6 P0 记录 R578 评分面板 `date_max=2026-11-05`、之后 0 行，P0.5 记录 R558 实时/前向路径不可运行。 | 否（§6/§8 已记录 9 family_closed 与 forward OOS 缺失；可选补 registry_epoch=2026-11-30 与 historical_policy） |
| 7 | middle #5：把“统计信号”与“组合尾部”拆开 | **已被后续轮次解决** | `r452_financial_quality_composite_2026-11-22.md`：`value_quality` 的 5/20/60 日中性 IC 为 0.026516/0.041048/0.072524，相对四因子 60 日增量 0.005473、NW p=6.197e-05、q=7.968e-05；结论为 `financial_quality_composite_complete_no_promotion`，`admitted_candidates=[value_quality, value_quality_safety]`。`r457_value_quality_weight_stability_2026-11-22.md`：231 个权重变体，中心 60 日中性 IC 0.088653、邻域中位 0.088122、5% 分位 0.086528、bootstrap 95% 下界 0.058642，六项稳定性门全过；结论为 `weight_stability_admitted_no_portfolio_promotion`，明确“不是组合策略证据”。后续 `r532_factor_library_core_stability_result.md`：`research_type=statistical_screen`、`conclusion=rejected`，full/validation/recent IC 0.041368/0.029096/0.052005，滚动 40 窗正 IC 比例 1.0，但 bootstrap 正 CI 窗口比例仅 0.6、最差 bootstrap CI low -0.026194，失败项为三个稳定性门；`r543_stable_ic_subset_result.md`：`research_type=project_formal`、`conclusion=watch_only`，7 因子子集 full 2× 年化 13.39%、Sharpe 0.96、MDD -16.40%，recent 2× 年化 1.50%、Sharpe 0.18、MDD -15.95%，recent bootstrap total p05 -16.67%。 | 是（在 §4 或 §6 补录 R452/R457 的统计证据与 R532/R543 的分层实践） |

## 逐条核实说明

### 1. R385/R386 与 R387/R388

- `r385_result.md` 的结论是 `candidate_for_paper_trading_review`；27 格 2× 通过 27/27，配对蒙特卡洛全窗 96/96、封存 94/96；但它自己列明“封存窗口不是全新独立样本”“行业不是完整公告 vintage”。
- `r386_result.md` 的结论同样是 `candidate_for_paper_trading_review`；优势参数 2× 年化 14.51%、3× 13.74%、5× 12.56%，但 5 种状态切换规则训练阶段全部未晋级（`dynamic_platform_selection_supported=false`）。
- `r387_forward_shadow_result.md`：新样本只有 11 个交易日，2× 总收益 -0.07%、3× -0.16%、5× -0.30%；`r387_forward_shadow_confirmation.json` 的 `decision.status=shadow_observation_complete_no_decision`，`blind_test_claim_supported=false`。
- `r388_turnover_attribution_result.md`：2×/3×/5× 总收益 -0.07%/-0.16%/-0.30%，Sharpe -0.197/-0.514/-0.969，换手 709.00%/640.57%/555.98%；`decision.status=attribution_complete_no_decision`，不是新的策略选择。
- 后续 R528 的点估计 leader 已变为 five_leg，且 `winner=null`；R528 的 test/recent 窗口截至 2026-11-05，不包含 R387/R388 的 2026-11-06–11-20 观察。因此 R388 的负归因没有被后续轮次覆盖或翻案，但 R385/R386 这条 R399 时代的 paper-review 线已不再是当前候选线。按当前状态标记为“已过时”，不建议作为待办行动。

### 2. R221/R232/R257

- 三个证据文件均存在：`r221_sga_nonfin_quality.json`、`r232_sga_ocf_gm_composite.json`、`r257_quality_relative_strength.json`，并有对应 `.sha256`。
- R221：`decision.all_pass=true`，但 `r237_r221_stress.json` 的 `decision.all_pass=false`，4×/3× 最差年化 -10.21%、MDD -40.74%；其 caveats 明确行业为当前快照回填、财务存在重述风险。
- R232：`decision.all_pass=false`，仅 G1 失败（发现集 candidate -20.85% vs control -19.84%，即 -1.01pp），其余 11 个门槛通过；`r241_r232_concentration.json` 的 C2/C3/C4 失败，top1/top3/top5 净收益占比 89.33%/222.54%/318.07%。
- R257：预测/收益/成本门通过，但 C2/C3/C4 集中度失败，全样本年化 13.03%、Sharpe 0.6676、MDD -22.85%，top1/top3/top5 净收益占比 27.95%/64.08%/94.43%。
- `docs/research-history-and-next-steps.md` §4.1 的“24 个财务因子在 R102–R574 被检验过”针对的是 `library_manifest_2026-12-03_v2.json` 中 24 个 `catalog_only` 财务因子（如 `accrual`、`roe_latest`、`pb_latest`、`ocf_ni`）；这些 ID 不包含 R221/R232/R257 的复合因子。R575 只做了部分组件的统计筛选，`finalists=[]`，没有做这三条复合线的统一 PIT 组合重跑。因此它们仍应作为财务质量血缘和集中度负知识保留，当前 `research-history` 没有汇总记录。

### 3. legacy `service_run` 与 104 条 current formal chain

- `legacy_backtest_disposition_2026-11-24.json` 的 `purpose` 是“Historical classification plus final disposition after checked-in test/dependency closure audit”；190 条中 120 条 `service_run`、0 条 `run_with_evidence`；166 条删除、24 条保留（21 条测试引用 + 3 条 retained dependency）。
- `research_asset_ledger_2026-12-03_v80.json` 的 `method` 已明确：“Static inventory plus AST metadata checks. … it is not a rerun result. Custom simulations are retained as negative knowledge.” 其中 `project_chain_with_formal_evidence=104`，与 120 条 legacy `service_run` 分开。
- `research_conformance_audit_2026-11-23.json`：218 个 runner 已分类，`project_chain_without_formal_evidence=0`、`non_project_backtest_or_custom_simulation=0`、`unguarded_formal_calls=0`。分类已完成。

### 4. strict PIT

- `pit_source_availability_probe_2026-12-03.json`：`strict_pit_asset_count=0`，`status=strict_pit_not_available_from_current_public_sources`；`decision` 明确不把任何历史资产升级为 strict PIT，保留 `reconstruction_proxy`/`declared` 并 fail-closed。
- `research_data_manifest_2026-12-03_v7.json`：17 个资产，10 个 `reconstruction_proxy`、7 个 `declared`、0 个 `strict_pit`；`pit_policy.strict_pit_requires_available_at=true`。
- 结论：strict PIT 未达成；且当前公开源不可行。`docs/research-history-and-next-steps.md` §5 已记录同样的 17/10/7/0 硬阻塞，P3 明确“不要再为此投入研究轮次”，因此不应把它写成新一轮研究计划，只能作为数据前提未满足的待办/硬阻塞。

### 5. R527/R528

- R527 的“同名单”声明无效：`r527_unified_pit_family_comparison_2026-11-23.md` 明确 five-leg 未按日名单执行；R527 的 hold30 test 16.99%/recent 8.75%，five_leg test 10.88%/recent 15.11%，点估计 hold30 领先。
- R528 修正后两家族使用同一 R526 bundle（4 个文件 `bundle_checks` 全 true），同一 test/recent 窗口和 2×/3×/5× 成本；hold30 test 16.98%/recent 8.75%，five_leg test 18.19%/recent 18.39%；`point_estimate_leader=five_leg`，但 `winner=null`，原因是两家族 recent bootstrap p05 均为负（-5.30%/-5.38%）。`same_industry_neutralization_mapping=false` 仍是限制，不能宣称完全统一的行业口径。

### 6. trial family 与前向 OOS

- `records.jsonl` 的 159 条记录：75 `registered`、63 `result`、12 `aborted`、9 `family_closed`；`registry.json` 的 `registry_epoch=2026-11-30`，`historical_policy` 明确 2026-11-30 前的结果只作 exploratory、不进入当前 family BH-FDR scope；`trial_registry.py` 的 `close_family()` 和 closed-family 注册拒绝已实现。
- 但真正未观察的前向 OOS 仍缺失：R578 `known_limits` 明确 R577A 使用同一样本、不是独立 OOS，且 pre-freeze smoke 已观察 full/validation/recent 聚合指标；R558 `known_limits` 明确是 post-R557 参数搜索、非独立样本。`docs/research-history-and-next-steps.md` §6 P0/P0.5 也说明 R578 评分面板止于 2026-11-05、R558 实时/前向路径不可运行。

### 7. R452/R457 与 R532/R543

- R452 的 `value_quality` 是统计复合准入证据：5/20/60 日中性 IC 0.026516/0.041048/0.072524、60 日增量 0.005473、NW p=6.197e-05、q=7.968e-05；但 `decision.status=financial_quality_composite_complete_no_promotion`，没有组合晋升。
- R457 是权重稳定性审计：231 个变体、中心 60 日 IC 0.088653、邻域中位 0.088122、5% 分位 0.086528、bootstrap 95% 下界 0.058642；六项稳定性门全过，但 `decision.status=weight_stability_admitted_no_portfolio_promotion`，且 caveat 明确“the audit uses neutralized IC, not a portfolio return”。
- 后续 R532 是 `statistical_screen`，`conclusion=rejected`，稳定性门失败项包括 `period_bootstrap_ci_positive`、`rolling_bootstrap_positive_ratio_ge_0_70`、`rolling_worst_bootstrap_ci_low_ge_minus_0_01`（bootstrap 正 CI 窗口比例 0.6、最差 CI low -0.026194）。R543 是 `project_formal`，7 因子子集 `conclusion=watch_only`，full 2× 年化 13.39%、recent 2× 年化 1.50%、recent bootstrap total p05 -16.67%。这体现了“统计/权重稳定性证据”与“组合尾部/正式晋升”分层。`docs/research-history-and-next-steps.md` 没有 R452/R457 的字面记录，建议补一句该区分。

## 可直接写入 `docs/research-history-and-next-steps.md` 的仍待办表述

- **（建议 2）** R221/R232/R257 只保留为财务质量血缘与集中度负知识：R221 原门槛全过但 R237 的 4×/3× 最差年化 -10.21%、MDD -40.74%，R232 仅 11/12 门通过（发现集相对收益 -1.01pp、top1 净收益占比 89.33%），R257 收益/成本门通过但 C2/C3/C4 集中度失败（top1/top3/top5 净收益占比 27.95%/64.08%/94.43%）；`docs/research-history-and-next-steps.md` §4.1 的 24 个 catalog-only 财务因子不包含这三条复合线，R530–R575 未重做其组合。
- **（建议 4）** 严格 PIT 仍未达成：`pit_source_availability_probe_2026-12-03.json` 的 `strict_pit_asset_count=0`，`research_data_manifest_2026-12-03_v7.json` 的 17 个资产中 10 个 `reconstruction_proxy`、7 个 `declared`、0 个 `strict_pit`；探针明确不将任何资产升级为 strict PIT，在现有公开源下只能按 fail-closed 处理。
- **（建议 6）** trial family 关闭已制度化：`records.jsonl` 共 159 条（75 registered / 63 result / 12 aborted / 9 family_closed），`registry.json` 的 `registry_epoch=2026-11-30` 且 historical policy 排除该日期前结果；但真正未观察的前向 OOS 仍缺失，R578 的 `known_limits` 明确 R577A 同一样本、不是独立 OOS，R558 也自述为 post-R557 参数搜索、非独立样本。

## 只读核验声明

- 未修改仓库文件、未 git add/commit、未重跑回测或 research runner。
- `git status --short` 为空；HEAD 为 `977617a4`。
- 报告仅写入 `/tmp/sdd-reports/2026-12-04/audit_recommendations_status.md`。
