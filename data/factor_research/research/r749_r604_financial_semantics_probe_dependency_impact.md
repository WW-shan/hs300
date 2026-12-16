# R749 / R604 依赖与证据影响

结论：当前 R714 的 `static13_cq` 对照不调用 R604 私有 `_add_ttm`、`_attach_asof`，也不使用 `cf_r604_cash_flow_mix`、`cf_r604_financing_flow_share_low` 或 `cf_r604_ocfps_yield_ttm`。R749 对这条私有链的修正没有给出再次重放 R714 的理由。这个判断来自实际加载与评分依赖；不代表重新证明了 R714 的评分、交易或收益逐值相等。

## 实际加载与评分链

| 环节 | 可复核代码与行为 |
| --- | --- |
| 13-core | [R714 `base()`](../../../scripts/research_r714_financial_correction_replay.py:80) → [R630 `_load_fixed_panel_and_prepared()`](../../../scripts/research_r630_fixed_current_universe_evaluation.py:627) / `build_fixed_score_panel()` → [R578 `build_score_panel()`](../../../scripts/research_r578_macro_gated_portfolio.py:465)。R578 的 13 个 `FACTOR_DIRECTIONS`（该文件 99 行）通过 `_load_factor_frame()`（447 行）读取既有扩展表；[实际读取器](../../../backend/app/factor_research/extended_parameter_data.py:434)选择 Parquet 字段，不调用 R604。R654 经 R635 重建并检查这些 core ranks。 |
| 财务加载 | [R714 `_work_panel(old=False)`](../../../scripts/research_r714_financial_correction_replay.py:142) → R654 / R644 的 R632B → [R632B `build_work_panel()`](../../../scripts/research_r632b_untested_factor_screen.py:905)：943 行加载共享 `load_fundamental_snapshot()`，946 行调用共享 `attach_fundamental_factors()`，949 行物化注册因子。这里虽然构建较广的工作面板，[R654 `_build_injection_panel()`](../../../scripts/research_r654_high_return_residual_composition.py:570)只将所需 EP / cash-quality 列接入评分。 |
| 现金质量原值 | [定义](../../../data/user_data/custom_factors/uf_cash_quality.json:7)是 `ocf_ni - accrual`。[共享 `_derive_ttm_factors()`](../../../backend/app/backtest/fundamentals.py:389)计算连续四季 TTM；498–505 行分别计算 `TTM_OCF / TTM_NI`（NI 为正）与 `(TTM_NI - TTM_OCF) / total_assets`（资产为正）。报告期附加走该模块 `attach_fundamental_factors()` / `_latest_effective_snapshot()`，没有走 R604 私有附加器。 |
| 最终对照评分 | [R714 `_score_panel()`](../../../scripts/research_r714_financial_correction_replay.py:159) → [R657A `materialize_cash_quality_scores()`](../../../scripts/research_r657a_k6_cash_quality.py:915) → [R652A `_residualize_rank_against_core()`](../../../scripts/research_r652a_factor_reuse_residual_grid.py:654)：现金质量逐日排名，对 `core_score/100` 作含截距 OLS，再对残差排名。[R708 `score_panel()`](../../../scripts/research_r708_margin_flow.py:165)将 13 项 core 设为等权，macro / EP 关闭；[R664 `_base_terms_expr()`](../../../scripts/research_r664_factor_reuse.py:1360)加入权重 0.25 的现金质量残差，缺失腿不计入分子和分母。 |

评分器的 runtime 别名也已追到：R708 `history.runtime` → R690 `_private_adapter()` / `round_adapter.runtime`（68 / 91 行）→ R686 导入 R673（23 行）→ R673 导入 R664 为 `base`（29 行）。不是仅根据直接 import 的缺席判断。R714 的 R713 分支还读取共享 `accrual`（R714 183 行），同样不调用 R604 私有实现。

**原始财务字段确实重合。** [R604 `_load_period_factors()`](../../../scripts/research_r604_cash_flow_composition_screen.py:661)与[共享财务加载器](../../../backend/app/backtest/fundamentals.py:706)都读取现金流表的 `net_operating_cash_flow`、资产负债表的 `total_assets`，并涉及财务公告日期归一化。R604 两个现金比例另用投资、筹资现金流，OCFPS 因子另用每股现金流和原价；这与现金质量公式及实现不同。不能将“没有 R604 私有调用”扩大为“没有共享现金流字段”，也不能据此证明全部上游字段无误。本次对既有 core 扩展表仅追至当前读取入口，未重新审计所有历史生成来源。

R749 冻结提交 `a78142cc` 未修改共享 `fundamentals.py` 或 R714 评分器；当前共享文件 SHA256 为 `538663ba5cf05ad7519ec9e0f5d55bf155d883c6011994b13982ccfb876614de`，与 [R714 预注册绑定](../../../data/factor_research/research/r714_financial_correction_replay_preregistration.json:176)一致。因此目前没有由 R749 引发的 R714 输入实现变更。这里没有额外声称已重验 R714 的全部数据文件、运行时绑定或交易产物。

## R604 原统计证据应如何使用

保留原预注册、runner、结果与 ledger，不改写历史 `rejected` 结论。原 [结果](../../../data/factor_research/research/r604_cash_flow_composition_screen_result.json:1303)是 `statistical_screen`，finalists 为空、三项均被拒绝，实际 factor panel / evaluation 为 301 股（1310 / 1313 行）。它记录的是旧私有实现、旧样本与旧筛选协议下的结果；不能继续将其当作修正实现的确定失败或准入证据。

若要用于修正后的候选判断，以下证据需在另行冻结的研究中重测：覆盖率、空值掩码与有效横截面；方向 IC、NW 检验 / p 值、年度与各窗口统计；行业规模中性化 IC；stable7 的 0.20 候选混合增量 IC、NW5 与 p 值（包括候选有效交集上的对照 IC）；与 stable7 / R578 的相关性；三候选共同 BH 家族的 `q_value` / `raw_q_value`，以及依赖上述结果的 gate / 负知识。依据为 R604 `_evaluate_candidate()`（940–1058 行）及 `_assign_fdr()`（1095 行）；一个候选变化也可能影响同一家族其余候选的 q 值。旧 stable7 统计混合协议不能替代当前 R714 的 13-core + cash-quality 收益准入协议。

原负知识应保留并限定为“旧实现下观察到的失败项，修正后待重测”：

| 原候选 | 原失败项（[冻结结果](../../../data/factor_research/research/r604_cash_flow_composition_screen_result.json:1339)） |
| --- | --- |
| `cf_r604_cash_flow_mix` | `incremental_train_positive`、`incremental_nw_p_le_0_20`、`fdr_q_le_0_20` |
| `cf_r604_financing_flow_share_low` | `incremental_nw_p_le_0_20`、`fdr_q_le_0_20` |
| `cf_r604_ocfps_yield_ttm` | `validation_ic_positive`、`incremental_nw_p_le_0_20`、`fdr_q_le_0_20` |

## 301 与 283 的比较边界

[R749 计划](../../../docs/research-audits/2026-12-16-r749-r604-financial-semantics-plan.md:3)两侧统一为 R630 冻结的 283 股，比较同一输入、同一网格下旧 / 修正计算的数值与时点；它没有重放原 R604 的 301 股统计试验。R749 内部配对差异可说明这 283 股上的实现影响，不能将原 301 股产物与本次 283 股产物之间的差异全归因于修复。即使本轮独立数值验证完全一致，也没有重新验证旧 IC、负知识或任何收益。

原 R604 已明确不作组合收益、回撤、Sharpe 或交易结论（结果 1331 行）；R749 的 `non_return_research` 同样没有这些证据。因此目前既不能宣称修正后收益改善，也不能凭旧拒绝结果宣称修正后仍无收益增量。若未来研究修正候选的 IC 或在当前对照上的收益，应另行预注册，固定样本、窗口、方向与选择规则后执行；本次不增加回测。

本报告为当前仓库代码与绑定的只读追踪。相关目录全文搜索 `cf_r604|research_r604|_add_ttm|_attach_asof` 仅命中 R604 / R749，作为正向调用链的补充佐证；未运行财务工作面板、标签、IC、评分或回测，未修改仓库及冻结研究文件。
