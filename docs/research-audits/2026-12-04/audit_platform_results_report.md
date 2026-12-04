# HS300 R530–R578 结果谱系与真实状态审计

- 审计日期：2026-12-04（Asia/Shanghai）
- 审计方式：只读检查；未修改仓库文件，未执行 `git add/commit`，未重跑回测或 research runner。
- 范围：`data/factor_research/research/` 下 R530–R578 的 **53 个 `*result*.json`**。目录中的 preregistration、attempt failure、非 result JSON 不计入“研究结果”数量；脚本数量也不作为成果。
- 附带核验：53 个 result JSON 的 sidecar 全部匹配；53 个同名 `.md` 的 sidecar 也全部匹配（逐文件计算 SHA-256）。完整逐文件哈希见第 13.5 节。

## 0. 结论摘要

1. **53 个结果的实际类型分布**：`project_formal` 20、`statistical_screen` 29、`derived_analysis_only` 2、`synthetic_market_stress` 2。
2. **真实结论分布**：`admitted_for_research` 5、`watch_only` 5、`rejected` 41、`diagnostic_only` 2。`admitted_for_research` 仅表示研究准入，不代表 active、订单、纸面目标或生产启用。
3. **没有任何 active version**：两个 set 都是 `state=watch`、`active_version=null`；5 个 pool 的 head 结构没有 `state/active_version/watch_version` 字段，只有 revision。
4. **正式证据有历史断层**：20 个 `project_formal` 结果中，19 个 legacy result 的原生 `formal_evidence` 只有 `run_id/persistence/lookahead/execution_timing`，没有 `manifest_path/manifest_sha256`。`legacy_formal_manifest_binding_amendment_2026-12-03.json` 只为 **每个结果的一个顶层 primary run** 补绑 manifest；这 19 个绑定全部与 `data/backtest_runs` 实际 SHA-256 匹配。19 个 legacy 结果按结果局部去重合计 632 个 run_id（跨结果全局去重 617 个），只有 19 个（每结果 1 个）被该 amendment 绑定；其余记录是 status-only，不能从当前 result/amendment 直接核验 manifest。R578 是唯一原生 `formal_evidence.schema_version=2` 的结果，17 个唯一 run 全部有 path/hash，17/17 与实际文件匹配。
5. **R577A 不是新证据而是门禁口径改写**：R577 对 R576 的 116 个 pair 做 block permutation，确认 0 个；R577A 不重算 IC/p 值，只把 pair-level BH q≤0.2 设为主门禁，得到 73 个。73 个中有 36 个的 `block_perm_p > 0.05`，所以不能把“73 个确认”表述为 5% 显著性的独立确认。
6. **R578 通过的是其自定的超额/防御剖面门禁，不是独立 OOS**：full 2x 年化绝对 12.62%、年化超额 12.23%，但 validation 年化超额 **-0.68%**，recent 年化超额 +10.76%。R578 的 GBM 合成诊断中，2x/3x/5x 的 median excess 分别为 -5.11%/-6.47%/-9.13%；它是风险机制 null，不是 alpha 证据。R578 自述有 pre-freeze engineering smoke，且 R577A 在同一历史样本上确认。
7. **没有独立样本外验证**：R575/R576/R577/R577A/R578 使用同一个 2022-05-05 → 2026-11-05 历史面板，train/validation/recent 切分相同；其他多轮同样反复观察 2022–2024 训练段和 2025-10-14 → 2026-11-05 recent 段。历史切分可以叫“验证切分”，不能叫独立 OOS。

## 1. 证据类型判定口径

- **project_formal**：必须走项目 `DataStore -> KlineRepository -> BacktestEngine -> StrategyBacktestService.run_with_evidence` 链路，且 `persistence=saved`、`lookahead=passed`、`execution_timing=passed`。只有 R578 原生带 manifest hash；19 个 legacy 结果依赖 2026-12-03 的单独 manifest binding amendment。
- **statistical_screen**：IC、相关性、覆盖率、统计准入或参数稳定性；不得把 IC/p 值或候选筛出写成组合收益或生产可交易结论。R552C 是一个分类异常：JSON 声明为 `statistical_screen`，但实际保存了全样本/验证/近期组合收益、权益曲线和 formal run 记录，只能按“参数统计筛选”理解，不应自动当作 schema-v2 `project_formal`。
- **derived_analysis_only**：对冻结结果做归因、重审或口径修订，不重新选样、不晋升版本。R533B、R577A 属于此类。
- **synthetic_market_stress / diagnostic_simulation**：合成行情诊断，只能作为风险机制或负知识；R551A、R553 明确为 `diagnostic_only`。
- 用户特别区分的 `synthetic_market_stress` 在本报告不并入 `project_formal`；即使 R551A/R553 有 100 条路径和 GBM 回执，也不代表 HS300 真实 alpha。

## 2. 项目正式结果逐轮表（20 行）

> 以下 20 行的 `research_type` 均为 `project_formal`。

> `年化`为 2x 全样本年化；`Sharpe/MDD`为 2x 全样本；`p05`注明窗口（`T`=训练 bootstrap total p05，`F`=全样本 bootstrap total p05，`R`=252日滚动超额 p05）。`validation/recent`为 2x 年化，除非另注。R533B、R577A 不在此表（它们是 derived）。

| 轮次 | 结论 | 年化(full) | 年化超额 | Sharpe | MDD | p05 | validation | recent | 门禁失败项 | known_limits 摘要 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| R533A | rejected | 14.33% | — | 1.03 | -14.49% | 15.17% (T) | +1.63% | -4.70% | `core_2x.annual_return`, `core_2x.max_drawdown`, `core_2x.recent_return`, `control_2x.annual_return`, `stress.annual_return`, `stress.max_drawdown`, `stress.recent_return` | R533 attempt 1 未发布即失败；六因子/参数冻结于 R530/R531；R526 成分/行业为重建 PIT；训练选参；5x 仅告警；无 active |
| R534B | rejected | 12.27% | — | 0.92 | -16.83% | 15.61% (T) | -1.19% | -9.52% | `core_2x.sharpe`, `core_2x.recent_return`, `core_2x.minimum_fresh_starts`, `stress.recent_return`, `validation_annual_positive`, `recent_excess_vs_always_on` | recent 已在 R533 观察；R534A 是事后 regime conditioning，不是独立发现；regime 历史止于 2026-10-21；R526 重建 |
| R537C | rejected | 12.76% | — | 0.92 | -14.94% | — | +10.19% | -1.77% | `core_2x.sharpe`, `core_2x.recent_return`, `control_2x.sharpe`, `stress.recent_return`, `concentration.top_industry_gross_share` | R537 1–3 次在回测前失败；13 个代表因子全部被 R536A FDR 拒绝；recent 被重复观察；无重新选因子 |
| R538 | rejected | 16.00% | — | 1.07 | -15.88% | 34.98% (T) | +5.37% | -6.06% | `core_2x.recent_return`, `stress.recent_return` | 参数仅训练期选；13 因子冻结；行业上限用当前行业快照非完整历史 vintage；recent 已多次观察 |
| R539 | rejected | 16.72% | — | 1.14 | -19.08% | 41.10% (T) | +6.70% | -0.88% | `core_2x.recent_return` | 13 因子/10仓/60日/行业上限冻结；退出参数训练期选；recent 重复；R526 重建 |
| R540 | rejected | 16.72% | — | 1.14 | -19.08% | 39.79% (T) | +6.70% | -0.88% | `core_2x.recent_return`, `recent_excess_vs_equal` | 13 因子仅改权重；权重用训练 ICIR；R536A 已拒全部 13 成员；recent 重复 |
| R541 | rejected | 16.72% | — | 1.14 | -19.08% | 41.45% (T) | +6.70% | -0.88% | `core_2x.recent_return`, `recent_excess_vs_default` | 因子/执行/止损/行业上限冻结；入场/退出阈值训练期选；recent 重复 |
| R542 | rejected | 16.72% | — | 1.14 | -19.08% | — | — | -0.88% | `recent_absolute_return_positive=false` | 冻结 R539C 的归因，不是新选样；LOO 只是组合边际非因果；PIT 等权基准成本零；regime 覆盖不完整 |
| R543 | watch_only | 13.39% | — | 0.96 | -16.40% | 17.88% (F) | +8.02% | +1.50% | 无 | R542 recent 已观察；因子成员集改动但仍非独立；7 因子等权 mean-available；5x 告警 |
| R544 | rejected | 15.18% | — | 1.03 | -20.94% | 21.13% (F) | -3.14% | +3.64% | `full_mdd_min`, `validation_annual_positive` | R543 recent 已观察；参数仅训练期选；邻域统计不是因果；5x 告警 |
| R545 | rejected | 9.60% | — | 1.02 | -11.26% | 14.41% (F) | +5.78% | +0.55% | `full_annual_min` | R543 recent 已观察；风险预算仅训练期选；vol targeting 只用因果 recent window；PIT 等权基准成本零 |
| R546 | watch_only | 10.75% | — | 1.01 | -12.99% | 17.94% (F) | +7.05% | +0.14% | 无 | 非独立 OOS；仅确认预声明 vol_12；5x 近端为负告警 |
| R549B | rejected | 13.26% | — | 1.17 | -14.53% | 21.19% (F) | +4.18% | -3.09% | `recent_return_positive`, `stress_3x_recent_min` | R547/R548 recent 已观察；选中 control（无加项）；变体用训练+验证选，加项复合固定 draft；5x 告警 |
| R550 | watch_only | 10.38% | — | 0.94 | -12.82% | 9.82% (F) | +0.51% | +3.62% | 无 | cash_safety 是 R549 发现后的事后固定确认，非独立 OOS；R546 及更早 recent 已观察；固定草案复合 |
| R554 | rejected | 8.63% | — | 0.74 | -12.61% | — | +6.30% | +10.04% | `full_annual_min`, `full_sharpe_min` | recent 已在 R550/R552C 观察；仍 watch-only 口径；行业映射可能错分；GBM 不能证明真实 alpha |
| R555B | rejected | 8.63% | — | 0.74 | -12.61% | — | +6.30% | +10.04% | `full_annual_min`, `full_sharpe_min` | R554 之后设计，非独立复现；shrink 选到 1.00 网格边界，等同 R554 行业中性路径；recent 未用于选择；5x 告警 |
| R557C | rejected | 13.95% | — | 1.10 | -12.89% | 19.81% (T) | -2.80% | +4.84% | `validation_annual_positive` | 可直接回测策略使用 R556B 验证 IC 为负的 rank 因子；行业映射 UI fallback 可能不同；recent 已观察；GBM 非 alpha |
| R558 | watch_only | 13.70% | — | 1.13 | -11.58% | 20.52% (T) | +0.75% | +4.05% | 无 | R558 是 R557 后参数搜索，不是独立样本；因子验证 IC 为负；recent 仅披露；GBM 非 alpha |
| R559 | rejected | 18.25% | — | 1.32 | -13.07% | 39.22% (T) | +4.14% | -0.33% | `recent_return_positive` | 六门控只用训练期选；recent 已观察；R556B rank 因子验证 IC 为负；GBM 不能证明真实 alpha；5x 告警 |
| R578 | admitted_for_research | 12.62% | +12.23%（年化） | 0.88（超额 0.85） | -16.38% | -18.56% (R) | +22.63% 绝对 / -0.68% 超额 | +1.61% 绝对 / +10.76% 超额 | 无 | Pre-freeze smoke 观察过 full/validation/recent；R577A 同一历史样本确认，非独立 OOS；宏观状态持续；GBM 只是风险机制；HS300/行业为重建；equal 为主变体；无 active |

## 3. 统计筛选逐轮表（29 行）

> 以下 29 行的 `research_type` 均为 `statistical_screen`。

> 本表没有“年化/Sharpe/MDD”项目组合结论；`validation`、`recent` 是 IC/统计筛选口径，不是收益。除非特别注明，代表性数值取 60 日主口径；R547 为 5 日口径；R575 为 5 日增量口径。`—` 表示该结果没有对应窗口或该口径不适用。

| 轮次 | 结论 | 样本/候选 | 关键统计结果 | validation / recent | 主要失败门禁 | known_limits 摘要 |
|---|---:|---|---|---|---|---|
| R530 | admitted_for_research | 235因子/85族/472参数点；15冻结候选，11准入/4拒绝 | 准入候选 full IC 1.57%–3.66%；q ≤ 1.07e-2；bootstrap CI low 为正 | 准入候选 validation 0.42%–3.06%，recent 1.43%–4.44% | 4 拒绝：`amihud` validation IC -0.65%；`repurchase_event_decay` recent -0.19%；`repurchase_holding` recent -0.21%；`margin_change_quantile` full/train IC 与 bootstrap 不过 | 历史建议复验，不是新发现；R526 membership/industry 是重建 PIT；统计准入不是组合收益；无 active |
| R531 | admitted_for_research | 6 个独立簇/6 个代表；核心 rank | full IC 4.14%；bootstrap 10/20/40 CI low 2.39%/2.30%/2.39%；coverage 100% | validation 2.91%；recent 5.20% | 无 | 仅用训练期月末 rank 聚类；core 是研究 rank 非组合收益；0.70 阈值敏感；R526 重建 |
| R532 | rejected | R531 的 6 代表时间稳定性 | full/validation/recent IC 4.14%/2.91%/5.20%；40 个滚动窗口正 IC 比例 100%；bootstrap 正 CI 窗口仅 60%；最差 bootstrap CI low -2.62% | validation 2.91%（正）；recent 5.20%（正） | `period_bootstrap_ci_positive`, `rolling_bootstrap_positive_ratio_ge_0_70`, `rolling_worst_bootstrap_ci_low_ge_minus_0_01` | 252 日滚动窗口重叠 231 日，不是独立样本；bootstrap 作用于 IC，不是组合收益；无 active |
| R535A | rejected | 85 参数族/472 点；22 个 selected/finalist 参数点（全部仍 rejected） | 0 准入；77 rejected；8 data_gap（bond futures 2、ETF share、HSCEI/HSI momentum、HSI relative、market skew、QVIX） | — | 无家族通过全部门槛；data_gap 8 | 全部参数选择仅训练期；block 10/20/40 仅敏感性，block20 是硬门；R526 重建 PIT；无 active |
| R536A | rejected | R535 finalist 22 个→13 独立簇/13 代表 | 13/13 代表 rejected；q 约 0.115–0.885；最高 validation 约 2.79%（max_return）但 FDR/增量/选择门未过 | validation 最正 2.79%；recent 最正 4.27% | 13/13 FDR/簇级选择不过；多个 q>0.1 | 训练期月末聚类；0.70 相关性阈值；原始 NaN 以 null 修正；统计非组合；无 active |
| R547 | rejected | stable7 + 7 个增量候选（5 日） | 0 finalist；best val 4.23%（growth_quality）但 train -2.38% 且增量 train 门未过；recent -0.46%–4.17% | validation 范围 -1.65%–+4.23%；recent 范围 -0.46%–+4.17% | 多候选 `incremental_nw_p`, `fdr_q`, `validation_ic_positive`；data gap `cf_r547_operating_efficiency` | R526 重建；财报用法定截止日 + T+1；扩展字段仅 declared PIT；recent 早已观察；统计非收益 |
| R548 | rejected | 7 候选 × 20/60 日（14 行） | 0 finalist；best val 10.90%（growth_quality 60d）但 train -9.04%、inc p=0.0116，整体仍拒；recent 0.64%–9.76% | validation 范围 -3.10%–+10.90%；recent 全为正 | 7 个候选的 20/60 版本均因 `incremental_train_positive`/FDR 等失败；data gap 同 R547 | 20/60 日收益重叠，Newey-West lag=horizon；recent 是 R547 已观察；统计非收益；无 active |
| R552C | watch_only（声明 statistical_screen） | 27 点：持仓 8/10/12 × 持有 40/60/80 × vol target .10/.12/.14 | selected p10_h60_v14：full 年化 11.10%、Sharpe 0.92、MDD -14.43%、全样本 bootstrap p05 10.17%；train 17.41%、validation 2.42%、recent 4.22% | validation +2.42%；recent +4.22% | 无（参数筛选门全过） | R552C 仅训练选参、验证确认、recent 诊断；score panel 冻结；但该文件声明 statistical_screen 却含组合收益/权益曲线，分类需修正；无 active |
| R556B | rejected | `uf_r550_cash_safety_rank` 单因子，coverage 90.84% | raw IC full 5.93%、train 8.42%、validation -2.25%、recent 5.57%；行业+规模中性 full 4.29%、validation -0.40%、recent 3.69% | validation -2.25%（原始）；recent +5.57% | `validation_ic_positive` | 仅因子级核对，不声明组合收益；可复用 rank 不等于 R531 内部 composite；验证负 IC 阻断晋升；无 active |
| R560B | rejected | 4 候选 × 20/60 日 | 0 finalist；best 60d val 5.94%（expectation_drift）但 train -5.59%、q 0.151；interaction/additive val 约 5.2%、recent 8.1%–8.4%；另一个 val 0.90% | validation 0.90%–5.94%；recent 5.45%–8.37% | 增量 train/FDR/20日确认失败；无 data gap | extension expectation 字段 declared PIT；forecast/express zero 多；20/60 重叠；recent 只披露；统计非收益 |
| R560C | rejected | 4 事件候选 × 20/60 日；事件 2333→去重叠 859→匹配 838 | event_occurrence 主表 IC 为 null（事件发生门禁不过）；60d signed surprise 均值 train -18.73%、val -7.33%、recent -20.62%；positive/negative surprise 也全为负 | validation -7.33%；recent -20.62%（signed surprise 60d） | train/validation mean、sign ratio、NW p 均不过；finalists 0 | 事件研究非组合；项目 enriched open 与同路径等权基准；公告按收盘后信息，次日开盘进入；recent 诊断；无 active |
| R560F | rejected | 5 个事件×上下文交互（60d） | 0 finalist；positive_event 的 event leg 均值 train -15.53%、val -12.08%、recent -18.93%；interaction 有些 val 为正但 FDR/dominance 不过 | 事件 leg validation -12.08%；recent -18.93%（positive event 60d） | `fdr_q`, `interaction_beats_event`, `interaction_beats_confirmation` 等；5/5 rejected | 事件 identity 重用 R560C；T+2 open 重建；T+1 确认后才可见；不完整 60 日窗口剔除；recent 诊断；无 active |
| R561B | rejected | 5 候选 × 20/60 日 | 0 finalist；best 60d val 0.51%（cash_safety），q 0.983、增量 p 0.527；dividend 60d val 0.39%、recent 15.21%；20d 多数 validation 为负 | validation 0.39%–0.51%（正常60d）；recent 10.87%–18.27%（正常覆盖候选；6.85% gate 为 27.06% 仅诊断） | 大多数 `fdr_q_le_0_20`、`incremental_nw_p_le_0_20`、20d `validation_ic_positive`；data gap `cf_r561_dividend_cash_gate` | 财报 PIT，股息 backward as-of；20/60 重叠；事件字段 zero-filled；recent 诊断；统计非收益 |
| R562 | rejected | 5 候选 × 20/60 日 | 0 finalist；best 60d val 0.88%（expectation_cash_interaction），q 0.955、增量 p 0.551；industry_relative 60d val -0.71%、recent 2.58% | best validation +0.88%；industry_relative -0.71%；recent +2.58%–+5.86% | `incremental_train_positive`, `incremental_nw_p_le_0_20`, `fdr_q_le_0_20`；无 data gap | 预注册前已观察探索性 IC（contaminated protocol）；20/60 重叠；recent 已见；统计非收益 |
| R563 | rejected | 7 候选 × 20/60 日 | 0 finalist；best 60d val 2.70%（capital_confirmation_core）但 train -0.46%、增量 p 0.263；capital_confirmation_additive 60d val -0.61%、interaction -1.76%；lhb 控制 -2.07%、low fund crowding -2.74% | validation -2.74%–+2.70%；recent 0.50%（core）、lhb institutional -1.41% | 4 个候选 validation 为负；`fdr_q`, `incremental_nw_p`, `incremental_train_positive`；无 data gap | 预注册前已见探索性 IC；LHB/回购字段 zero-filled；20/60 重叠；recent 诊断；无 active |
| R564B | rejected | 12 候选 × 20/60 日 | 0 finalist；best 60d val 1.87%（capital_return）但 train -1.77%、增量 p 0.306；6 个候选 validation 为负、3 个 recent 为负（如 block_trade_control val -2.57%、capital_allocation_additive -2.65%、dividend_initiation_control -3.49%、recent -6.60%） | validation -6.49%–+1.87%；recent -6.60%–+5.41% | `coverage_ge_0_75`, `validation_ic_positive`, `incremental_train_positive`, `incremental_nw_p`, `fdr_q`；data gap 2+coverage | 仅字段覆盖/非零事件率预检；回购/股息/大宗字段 zero-filled；block trade 覆盖结构性低于 75%；recent 诊断；无 active |
| R565 | rejected | 13 候选 × 20/60 日 | 0 finalist；best 60d val 15.25%（net_income_growth_control）但 train -9.13%，q null；4 个候选 validation 为负、1 个 recent 为负（industry_value_quality_interaction val -0.30%、pb_control -0.95%、industry_value -2.50%、gross_margin_control -3.86%） | validation -3.86%–+15.25%；recent -11.14%–+9.93% | `coverage_ge_0_75`, `train_ic_ge_0_005`, `incremental_train_positive`, `incremental_nw_p`, `fdr_q`；data gap 5+coverage | 仅字段覆盖预检；5 个行业复合覆盖不足；季度缺失保留 null；财报 T+1；recent 诊断；无 active |
| R566 | rejected | 12 候选 × 20/60 日 | 0 finalist；best 60d val 11.78%（intraday_reversal）但增量 p=0.184、q=0.375；7 个 validation 为负、5 个 recent 为负（如 up_day_control val -2.94/recent -1.90、obv_control -4.89/-1.74、volume_price_corr -6.90/-4.40） | validation -10.74%–+11.78%；recent -7.85%–+13.27% | `train_ic_ge_0_005`, `incremental_train_positive`, `incremental_nw_p`, `fdr_q`；无 data gap | 仅字段覆盖预检；intraday/overnight 结构用项目价格；20/60 重叠；recent 诊断；无 active |
| R567 | rejected | 6 候选 × 20/60 日 | 0 finalist；全部 6 个 60d validation 为负，范围 -3.25% 至 -9.51%；best stock_relative_strength val -3.25%、recent -1.27%；无一个 validation 正 | validation 全负；recent stock_relative -1.27% | `train_ic_ge_0_005`, `validation_ic_positive`, `incremental_train_positive` 等；无 data gap | 行业 PIT 按 effective_date 回溯，不向前填充；行业 breadth/RPS 项目 R530 评估器；recent 诊断；无 active |
| R568 | rejected | 1 候选 × 20/60 日；coverage 64.68% | train IC 0.91%、validation 0.44%、recent 7.38% | validation +0.44%；recent +7.38% | `coverage_ge_0_75`, `fdr_q_le_0_20`, `incremental_nw_p_le_0_20`, `incremental_train_positive` | 覆盖/有效日门槛未过；季度值仅由连续 YTD 报告构造；财报 T+1；recent 诊断；无 active |
| R569 | rejected | 1 候选 × 20/60 日；coverage 75.73%，但最小横截面 1 | train IC -4.87%、validation 5.46%、recent 7.88% | validation +5.46%；recent +7.88% | `minimum_cross_section_ge_30`, `train_ic_ge_0_005`, `incremental_train_positive`, 行业/规模中性门 | 最小横截面 1，不能支持横截面结论；季度缺失保留 null；财报 T+1；无 active |
| R570 | rejected | 1 候选 × 20/60 日；min xsec 1 | train -2.66%、validation -2.39%、recent 2.97%；q 0.00137 | validation -2.39%；recent +2.97% | `minimum_cross_section_ge_30`, `train_ic_ge_0_005`, `validation_ic_positive`, `incremental_train_positive` | 净负债权益同比改善方向失败；最小横截面 1；财报 T+1；无 active |
| R571 | rejected | 1 候选 × 20/60 日；min xsec 1 | train -6.82%、validation -2.67%、recent -8.09%；q 0.429 | validation -2.67%；recent -8.09% | `train_ic_ge_0_005`, `validation_ic_positive`, `recent_ic_positive`, `fdr_q`, `incremental_nw_p`, 行业/规模中性 | 现金/负债水平没有增量；最小横截面 1；财报 T+1；无 active |
| R572 | rejected | 1 候选 × 20/60 日 | train -9.54%、validation 2.66%、recent 4.75%；q 0.0161 | validation +2.66%；recent +4.75% | `train_ic_ge_0_005`, `incremental_train_positive`, `industry_size_train_ic_positive` | ROA TTM 需 4 连续季度；资产非正/缺失保留 null；财报 T+1；无 active |
| R573 | rejected | 1 候选 × 20/60 日 | train 8.58%、validation 6.38%、recent 17.07%；q 0.402，增量 p 0.0324 | validation +6.38%；recent +17.07% | `fdr_q_le_0_20`, `incremental_nw_p_le_0_20`, `incremental_train_positive` | EP 为最新公告 EPS/raw close；负 EPS 保留；财报 T+1；无 active |
| R574 | rejected | 1 候选 × 20/60 日 | train -0.09%、validation 2.24%、recent 11.26%；q 0.0244，增量 p 0.265 | validation +2.24%；recent +11.26% | `train_ic_ge_0_005`, `incremental_train_positive`, `industry_size_train_ic_positive` | 营业利润率 TTM 需 4 连续季度；收入非正保留 null；财报 T+1；无 active |
| R575 | rejected | 33 候选（5 日）；11 data gaps | 0 finalist、33/33 gate rejected；最高 validation 1.15%（idio_vol_20d_low），对应 recent 5.70%；全体最高 recent 5.86%（idio_vol_60d_low）；11 个 validation 负 + 3 个无值；8 个 recent 负 + 3 个无值 | validation 最高 1.15%；recent 最高 5.86% | FDR 28、增量 train 25、增量 NW 23、recent 增量 16、train IC 15、validation 14、recent IC 11、coverage 11 | catalog raw 5d IC 在冻结前可见；incremental/validation/recent 未看；extension PIT 未字节审计；同一历史样本；统计非收益 |
| R576 | admitted_for_research | 27 宏观 × 13 候选=351 pair；116 finalists（60 high/56 low） | top m2_yoy×dividend_yield IC diff +5.84pp，perm p 0.0020，pair q 0.0163；27 宏观/18 保留到 R577A | 近期仅披露，不参与选择；conditional IC 无组合收益 | 未过 pair/macro FDR 或 \|IC diff\|<0.005 或 state 日期不足的 pair 被排除 | 条件 IC 非组合；5 日标签重叠；permutation 只测状态标签关联；pre-freeze 只查 coverage；无 active |
| R577 | rejected | R576 116 finalists 全部重测 | block size 5、1000 次；0 个确认；最强 m2_yoy×dividend_yield block p 0.0739；block 20/60 方向一致 116/116 但非 FDR 门 | 近期仅披露；0 确认 | `confirmed_count=0`；建议 `stop_treat_r576_as_overfitting` | candidate set 本身来自 R576，非新发现样本；macro 状态持续；block20/60 只做敏感性；无 active |

## 4. 派生分析与合成压力结果（4 行）

| 轮次 | 类型/结论 | 关键内容 | 门禁/限制 |
|---|---:|---|---|
| R533B | derived_analysis_only / rejected | 仅修正 `annual_return -> annual`、`max_drawdown -> mdd` 的映射，不重跑、不改参数；沿用 R533A 的 full 14.33%、Sharpe 1.03、MDD -14.49%、validation +1.63%、recent total -4.82% | 失败路径仍为 `core_2x.recent_return`, `stress.recent_return`；原始 R533A/rejection 保持不可变；5x 仅告警 |
| R577A | derived_analysis_only / admitted_for_research | 从 R577 的 116 个 pair 中按 pair-level BH q≤0.20 选 73 个；43 个拒绝；不重算 IC/p；macro FDR 只作诊断 | 36/73 的 block_perm_p>0.05；同历史样本、候选集继承 R576；无 active、无订单 |
| R551A | synthetic_market_stress / diagnostic_only | R550 策略级 GBM：100 路径、4 情景、2/3/5x 成本、504 评价日；情景 excess p05 -25.81% 至 -15.98%；2x/3x/5x annual p50 -2.53%/-3.20%/-4.56%，MDD p50 -18.69%/-19.44%/-20.77% | 无真实财报/股息/基金/宏观字段；R550 score frozen；GBM adapter 未应用 vol_12；不能证明 alpha、不能启用 |
| R553 | synthetic_market_stress / diagnostic_only | R550 vol_12 策略级 GBM：情景 excess p05 -25.55% 至 -12.08%；成本 annual p50 -1.42%/-1.87%/-2.84%，MDD p50 -13.41%/-13.65%/-14.63% | 合成报价无财务因子信号；仅风险机制；5x 告警；无 active/订单 |

## 5. `project_formal` 的 formal_evidence 审计（20 个结果）

### 5.1 原始 result 的 formal_evidence 与 legacy binding

- 19 个 legacy `project_formal` result 的顶层 `formal_evidence` 都只有：`run_id`、`persistence=saved`、`lookahead=passed`、`execution_timing=passed`；**没有 manifest_path / manifest_sha256**。
- `data/factor_research/research/legacy_formal_manifest_binding_amendment_2026-12-03.json` 的 19 行 primary run 绑定全部 MATCH（manifest 实际 SHA-256 与声明一致；同时每个 result 的 amendment `result_sha256` 也与当前 result 文件 MATCH）。
- “内部唯一 run 数”是该 result JSON 中所有带 `run_id` 的 formal evidence 记录去重计数；legacy 的 amendment 只绑定每结果一个顶层 primary run，其余 run 只有 status，没有独立 manifest 路径/哈希。19 个 legacy 按结果局部去重合计 632 个 run_id（跨结果全局去重 617 个），只有 19 个被绑定（每结果 1 个）。

| 结果 | 原始结论 | 内部唯一 run 数 | 绑定数 | primary run_id | manifest_path（amendment/结果） | manifest_sha256 | persistence / lookahead / execution |
|---|---:|---:|---:|---|---|---|---|
| R533A | rejected | 24 | 1 | `a49a1fbdd7` | `data/backtest_runs/a49a1fbdd7.json` | `01b4be5495114d492a21af5a7b7a4b0fbe61c8f404899fa48ac57e554ffc8def` | saved / passed / passed |
| R534B | rejected | 23 | 1 | `0c93dd9a59` | `data/backtest_runs/0c93dd9a59.json` | `de590cb238e92e866a2b2fb1c588646aec0bb2d44924ca3f9a58cd1a71a26fda` | saved / passed / passed |
| R537C | rejected | 15 | 1 | `4890c4c567` | `data/backtest_runs/4890c4c567.json` | `943f2934a1934dd2b6e36d59f7a12290d9eb6be8af3330e8356bb2ec69b82b4e` | saved / passed / passed |
| R538 | rejected | 24 | 1 | `4f99700e86` | `data/backtest_runs/4f99700e86.json` | `5496baf49d5c1762b4062316a5ea083952cdb0a6aa7a67204daadb73036574a1` | saved / passed / passed |
| R539 | rejected | 22 | 1 | `767cd279c8` | `data/backtest_runs/767cd279c8.json` | `5792bb34b047ae115cf583722aba87cc8768ed9947416e3ff72ce90a6de3d19c` | saved / passed / passed |
| R540 | rejected | 19 | 1 | `2f417b3d98` | `data/backtest_runs/2f417b3d98.json` | `444e0749b88504277a4e539dc5eec0d343e34730a956899da0806884238cfbdd` | saved / passed / passed |
| R541 | rejected | 24 | 1 | `7dd80bb400` | `data/backtest_runs/7dd80bb400.json` | `5eb7b594f13645a9e0d393056d24458c2a2e86bbb8e0ff2102d6547277517793` | saved / passed / passed |
| R542 | rejected | 56 | 1 | `837b695961` | `data/backtest_runs/837b695961.json` | `307fc0cdf0e44f8aaf9b0fd977da97c7c62941a7b2a2d8a5474409e08b3e382b` | saved / passed / passed |
| R543 | watch_only | 13 | 1 | `1445543e24` | `data/backtest_runs/1445543e24.json` | `c6339b15b73b8e71f19fbb0597f3627014a916baad2dbe0ae56140e96724b3fd` | saved / passed / passed |
| R544 | rejected | 123 | 1 | `596a4a1cc2` | `data/backtest_runs/596a4a1cc2.json` | `3c305e60c547e302bc07d72b1e99a655d1ad0034cb1aaf0ae7eb41a67e889591` | saved / passed / passed |
| R545 | rejected | 24 | 1 | `0e2cdba276` | `data/backtest_runs/0e2cdba276.json` | `09642b0bb14cf81ce3225eaa961b3f95ab1e1c1366a1708da5d92abc372a91c1` | saved / passed / passed |
| R546 | watch_only | 17 | 1 | `a2a8c70b93` | `data/backtest_runs/a2a8c70b93.json` | `c3637bcfe43c0c81b180b575c041923675f7c6588911f580be2a4a17de4a4257` | saved / passed / passed |
| R549B | rejected | 25 | 1 | `ae414ee8f7` | `data/backtest_runs/ae414ee8f7.json` | `abc66a9bd4f9c604167711cacb32e03495df382c66a8345112eb03474591d499` | saved / passed / passed |
| R550 | watch_only | 18 | 1 | `f6ae4d2dc7` | `data/backtest_runs/f6ae4d2dc7.json` | `f6ad8cc36bb1f8185b381ccfb081427fe5a87afed7923095288c28efaabd252a` | saved / passed / passed |
| R554 | rejected | 26 | 1 | `7aacdb8e82` | `data/backtest_runs/7aacdb8e82.json` | `68b72a3a25c39ca546be154ef53e2e13289e9e4bea67c41c15ac49791fe16e6d` | saved / passed / passed |
| R555B | rejected | 32 | 1 | `618539a7ed` | `data/backtest_runs/618539a7ed.json` | `d088e434c4764bcfc9f4599e13e807a244baef404ed30364557914a1422f64dc` | saved / passed / passed |
| R557C | rejected | 18 | 1 | `e174f509fa` | `data/backtest_runs/e174f509fa.json` | `d19f78ede5cbe2e8931cbdeb424384067e6b0ff2fc0d89a7e842eb72e1a52976` | saved / passed / passed |
| R558 | watch_only | 98 | 1 | `417c247979` | `data/backtest_runs/417c247979.json` | `405fe82bb8f88355bb9620e431eb43764032728ca229a377c7a65713261118a2` | saved / passed / passed |
| R559 | rejected | 31 | 1 | `5777a1508a` | `data/backtest_runs/5777a1508a.json` | `0ebc2b191d07ba9e13f16b8ce93bceef583a4d3a3a02f525a4681e910392c1b7` | saved / passed / passed |
| R578 | admitted_for_research | 17 | 17 | `a3c29c0353`（顶层） | `backtest_runs/a3c29c0353.json`（实际 `data/backtest_runs/...`） | `cf0fe27e6bf67b046a24f5958a0ef0c7aabf51ccfc46f756deb0c4bf7c8f308e` | saved / passed / passed；`schema_version=2` |

> R542 的 amendment/顶层 primary 是 **recent baseline** run `837b695961`，不是其 full baseline `3878e877d4`；因此不能把该 primary 误认为 R542 的 full-run 证据。
>
> R578 的 17 个唯一 run 全部为 schema v2、manifest path/hash 完整，17/17 实际 SHA-256 MATCH；完整清单见 5.2。

### 5.2 R578 的 17 个唯一 formal run

| run_id | manifest_path（结果内相对 `data/`） | manifest_sha256 | status |
|---|---|---|---|
| `07a1d69f15` | `backtest_runs/07a1d69f15.json` | `db26860158c409ff32ee3d4b0f973ba6a55944566943913ea37b8246076e8520` | saved/passed/passed |
| `0eebe3f56a` | `backtest_runs/0eebe3f56a.json` | `d13c3eff405f04ff464a04aa27b675735db0c26cd4be89bcb97297b5751b995f` | saved/passed/passed |
| `14c69869c9` | `backtest_runs/14c69869c9.json` | `9d17694703ae24fed792729b0856bd625a577e80b5698de753899bec30e69889` | saved/passed/passed |
| `17e932e3c0` | `backtest_runs/17e932e3c0.json` | `bc4ea8f2bfa67eb647977691bc69966e48a25a0c62ab59def1942298eaa0f8d9` | saved/passed/passed |
| `2a30c4cba6` | `backtest_runs/2a30c4cba6.json` | `303255b58a8d466cc7619c10a1f6b46f28985f9ccdc16c825ab36cbcbf8a6bf6` | saved/passed/passed |
| `4066f84127` | `backtest_runs/4066f84127.json` | `4c45e4ce9319d082e89fcb6cf6e570f6ac5aa1039025d95999ee1349c40da628` | saved/passed/passed |
| `4ceb71f338` | `backtest_runs/4ceb71f338.json` | `d5cba73f20f60a20778beb8d05352f75bdea8e1f8385c20762e5f7670b2a7118` | saved/passed/passed |
| `5a268b4738` | `backtest_runs/5a268b4738.json` | `59c99eb84ac218d4a6477e74e7db88505a6091b36a56e8d992e2eb926dbf94f5` | saved/passed/passed |
| `5c31f7f7ef` | `backtest_runs/5c31f7f7ef.json` | `74b1d3d3c623ff925669ab796348e7e79b247eeadd6cea6de8b7dc9414ae7dcc` | saved/passed/passed |
| `7e5fbe11e1` | `backtest_runs/7e5fbe11e1.json` | `1818a2f5d201b8505c344bc41ea0b9045f1f59345087be93577c2dd45bc26f64` | saved/passed/passed |
| `886d600214` | `backtest_runs/886d600214.json` | `66abd3508906b2cf20e33e05e1f0d6f8b62ee459ec782c38cc1f34eaa0351f70` | saved/passed/passed |
| `a170bf0ebd` | `backtest_runs/a170bf0ebd.json` | `b4f5873f06b98a2216348c3cb95f4d3dd09906d393b8fc264e80add0ded27459` | saved/passed/passed |
| `a3c29c0353` | `backtest_runs/a3c29c0353.json` | `cf0fe27e6bf67b046a24f5958a0ef0c7aabf51ccfc46f756deb0c4bf7c8f308e` | saved/passed/passed |
| `cd4a278c02` | `backtest_runs/cd4a278c02.json` | `e7ac11c65d63d51c4964fd021d02f9091dbf3fa61e5e36ab8f308e0ca97d39d1` | saved/passed/passed |
| `dbb7732f42` | `backtest_runs/dbb7732f42.json` | `94b32c51686ddb944b1c83f1804e322f16f1a123f7d369938540d01ce864e79e` | saved/passed/passed |
| `ebc4dcff88` | `backtest_runs/ebc4dcff88.json` | `f4825b42c46fa9e566354a02dbfa861ba95038866e09a5ca471408dab90750d8` | saved/passed/passed |
| `f14e11fc49` | `backtest_runs/f14e11fc49.json` | `357824a1c5a070cc385a0d9fd7faf7b4db3f113358b68a8d051b1287027f6984` | saved/passed/passed |

### 5.3 R578 standard_validation 状态 amendment

审计期间检查到 R578 的补充 amendment：`data/factor_research/research/r578_standard_validation_status_amendment_2026-12-04.json`（SHA-256 `c74b0f9d8ccb3d7b877a523ee3bd4e9379ad8d4e1130bdf747474762efca334d`；不是本次审计生成，属于冻结结果的补充说明）。它记录 R578 的 `metrics.design.standard_validation.gbm.status` 是预注册计划态 `planned`，而 `metrics.standard_validation.gbm.status` 的真实回执是 `complete`；按该 amendment，应以 `metrics.standard_validation` 及两张 PNG sidecar 为准，不重跑、不改写设计文字、不改变 `admitted_for_research`。

- `r578_macro_gated_gbm_distribution.png` SHA-256 = `338eabfd98e1d8ad434a1a7120a7934a1329f48651e690c2e87a2090e4d7f8b7`；sidecar MATCH。
- `r578_macro_gated_gbm_constraints.png` SHA-256 = `f28479165815230fa0c5836daad73929a4ff8ca82cd1ede49b97c1bc7a919b0c`；sidecar MATCH。

## 6. R575–R578 的输入来源、样本和门禁

### 6.1 输入来源哈希

这里的“输入来源哈希”严格来自各 result 的 `source_result_hashes`；结果中没有保存原始行情/扩展表文件的 SHA-256。所有列出的上游 result 哈希均已与当前上游文件实际 SHA-256 对齐。

| 轮次 | source_result_hashes | 对应上游 | 原始数据哈希 |
|---|---|---|---|
| R575 | `700d6cfbd12ce980e466d4c20cf82e842bde669fa23cd8e16f8e53ee912210ad`；`0b8b0c1317dd1be43f59a794bbea557bd2a148a6fcd6e9fbbf879b06ded6e2d8` | R543（stable7 子集）；R530（统一因子库 MC） | 无 |
| R576 | 空 `[]` | 无上游 result；直接从项目数据/扩展因子计算 | 无 |
| R577 | `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` | R576 条件 IC 结果 | 无 |
| R577A | `6fbc58f5096516e0b00a57be9fdb71d65172f9a6d708d05d40b3275f237681b2` | R577 confirmation 结果 | 无 |
| R578 | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e`；`8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5`；`6fbc58f5096516e0b00a57be9fdb71d65172f9a6d708d05d40b3275f237681b2` | R577A；R576；R577 | 无 |

R575 的 `metrics.design.baseline` 文本称基线是“stable7 rank-percentile composite from R547”，但其 `source_result_hashes` 只包含 R543 和 R530，**没有 R547 的 result hash**；这是一个可追溯性缺口，不能只凭文本认为 R547 被哈希绑定。

### 6.2 同一样本与 OOS

- R575：窗口 `2022-05-05 → 2026-11-05`，train `2022-05-05 → 2024-12-31`，validation `2025-01-01 → 2025-10-13`，recent `2025-10-14 → 2026-11-05`。不是独立 OOS；`blindness_status=catalog_ic_only_incremental_unobserved` 只说明 5 日 catalog IC 可见而 increment/validation/recent 未预看，不改变同历史面板的属性。
- R576：使用同样的窗口和 5 日标签；`protocol_status=coverage_only_no_conditional_ic_observed` 只表示预注册前没有看 conditional IC；不是独立 OOS。
- R577：使用 R576 的同一批 116 个 finalists 和同一 2022-05-05 → 2026-11-05 样本；只是把 label permutation 从独立标签改为 block shuffle。不是新样本。
- R577A：对 R577 冻结结果做门禁重审，不重算；完全同一历史样本。
- R578：`2022-05-05 → 2026-11-05`；R577A pair 在同一历史样本确认；design 里还有 pre-freeze smoke 观察 full/validation/recent 的记录。不是独立 OOS。

**结论：R575–R578 没有一轮是独立 OOS。** R575 是最接近“未看增量/验证/近期”的盲筛，但依旧是在同一个历史样本上做的筛选，而且最终 0 finalist。

### 6.3 是否只用 pair-level 门禁

| 轮次 | 门禁口径 | 实际结果 |
|---|---|---|
| R575 | 否：标准增量筛（coverage≥0.75、FDR q≤0.20、incremental NW p≤0.20、增量 train>0、validation IC>0、stable7 corr≤0.85） | 33/33 rejected；0 finalists |
| R576 | 否：27 宏观 ×13 候选=351 pair；同时有 pair FDR q≤0.20、macro FDR q≤0.20、minimum dates/state、IC diff、permutation 等 | 116 finalists |
| R577 | 否：pair FDR + macro-level FDR/Bonferroni 同时门禁 | 0/116 confirmed |
| R577A | **是（pair-level BH 为主门禁；macro FDR 只诊断）**；q≤0.20、\|IC diff\|≥0.005、方向一致 | 73/116 confirmed；但 36/73 block p>0.05 |
| R578 | 否：使用 R577A pair set 构造组合，但组合层使用 excess 门禁（full/recent/validation 超额、excess Sharpe、capture、3x stress）及 formal/no-leverage 检查 | 14/14 checks pass；validation excess -0.68% |

## 7. Trial ledger / registry 真实状态

### 7.1 registry.json

`data/factor_research/trials/registry.json` **本身不含登记条数、family 数或 scope 统计**；它只有：

- `schema_version=1`
- `registry_epoch=2026-11-30`
- `scope="stable7_minimum_5d_rerun, stable7_minimum_5d_rerun_v4, and every future registered trial"`
- `historical_policy`: 2026-11-30 之前发布的研究结果仍为 exploratory，不进入当前 family BH-FDR scope。

请不要把 `registry.json` 的空统计误读为“没有 trial”；真实登记需要看 `records.jsonl` 与 `head.json`。

### 7.2 records.jsonl / head.json

| 项目 | 数值/事实 |
|---|---|
| head.record_count | 159 |
| records.jsonl 行数 | 159 |
| `registered` | 75 |
| `result` | 63 |
| `aborted` | 12 |
| `family_closed` | 9 |
| 全部记录均无 `status`/`decision` 字段 | 不能按不存在的字段统计“失败率”；应按 `record_type` |
| 最新记录 hash | `sha256:25b4e348505ff5fd1ef091537d291ae5965c89a345b12427850a296637ff52d8` |

### 7.3 已关闭 family 与 scope size

| family | scope_size | 关闭时间 | aborted_ids 数（该行记录的累计列表） | 说明 |
|---|---:|---|---:|---|
| `stable7_minimum_5d_rerun` | 4 | 2026-11-30T05:20:02Z | 8 | 4 个 result；两次 prereg supersession 的 8 个 abort |
| `stable7_minimum_5d_rerun_v4` | 4 | 2026-11-30T06:34:01Z | 8 | 4 个 result；继承历史 aborted_ids |
| `r576_macro_conditional_ic_v1` | 27 | 2026-12-03T11:57:31Z | 8 | 27 registered + 27 result；历史 aborted_ids 被累计重复列出 |
| `r577_macro_conditional_confirmation_v1` | 27 | 2026-12-03T13:47:16Z | 8 | 27 registered + 27 result；继承 aborted_ids |
| `r578_macro_gated_portfolio_v1` | 0 | 2026-12-04T01:36:30Z | 9 | 预数据 GBM universe coverage 失败 |
| `r578_macro_gated_portfolio_v2` | 0 | 2026-12-04T01:51:53Z | 10 | GBM benchmark simulation optimized 后中断 |
| `r578_macro_gated_portfolio_v3` | 0 | 2026-12-04T01:56:52Z | 11 | formal evidence summary schema_version 键错误 |
| `r578_macro_gated_portfolio_v4` | 0 | 2026-12-04T02:01:33Z | 12 | prereg execution block 含不允许的策略参数 |
| `r578_macro_gated_portfolio_v5` | 1 | 2026-12-04T02:06:07Z | 12 | 最终 1 个 trial/result；scope_size=1；q=0.039056738857 |

> `family_closed.aborted_ids` 是累计列表，不能把 9 行各自长度相加；去重后的实际 `aborted` 记录为 **12**。R578 v1–v4 的 4 个 abort 均有明确工程/合同原因，且没有 result 发布；R578 v5 成功登记并关闭（trial_id=`tr_2fcff2cb7d0ce275de2e4044`，trial_family=`r578_macro_gated_portfolio_v5`，scope_size=1，p=0.039056738857，q=0.039056738857）。

### 7.4 aborted 记录（12 条）

- `stable7_minimum_5d_rerun` 8 条：4 条为 dependency-adapter 修复后 prereg superseded；4 条为 standard-validation declaration 修复后 superseded；均无 p 值/result。
- `r578_macro_gated_portfolio_v1` 1 条：GBM universe coverage check failed，未发布 result。
- `r578_macro_gated_portfolio_v2` 1 条：GBM benchmark simulation optimized，未发布 result。
- `r578_macro_gated_portfolio_v3` 1 条：formal evidence summary 的 `schema_version` 键错误。
- `r578_macro_gated_portfolio_v4` 1 条：prereg execution block 含不允许的 strategy 参数。

## 8. Sets / Pools heads 状态

### 8.1 sets

| set | state | active_version | watch_version | watch_version_sha256 | updated_at |
|---|---|---|---:|---|---|
| `core_v1` | `watch` | `null` | 2 | `sha256:996bfce3b7041131e5db6cde654be052e89c2b9da2b078954b335a9f0f3c6ff4` | 2026-11-10T14:15:05Z |
| `multi_dimension_v1` | `watch` | `null` | 1 | `sha256:9eb577a43d549e1b9218ae61d125fa393dd65263988f0d5b221067a23c61822b` | 2026-11-10T14:19:27Z |

### 8.2 pools

pool head 的 schema 没有 `state`、`active_version`、`watch_version` 字段；下列字段是实际存在的全部 head 内容。

| pool | revision | revision_sha256 | updated_at |
|---|---:|---|---|
| `core_v1` | 2 | `sha256:edc2ea91cc9820f45826766c5f78bcca031c9c68bf4490e182b659930b208e25` | 2026-11-10T14:15:05Z |
| `financial_v1` | 2 | `sha256:925c223bc46bc2f9e879ba7efcf91dd75bbd1e02abbeba3b3099b967f3ee23aa` | 2026-11-10T14:15:05Z |
| `industry_v1` | 2 | `sha256:98837c61dce33f3913283aa40bc7fa2ac415c92745e2e9a7d58008c2c2e869e4` | 2026-11-10T14:15:05Z |
| `regime_v1` | 2 | `sha256:d8b936236fcbc9818cd86e29e0d91d07da4b0e0d7c1c1ec3dd72000bbfef85f0` | 2026-11-10T14:15:05Z |
| `sentiment_flow_v1` | 2 | `sha256:f2fee33bcda23e80a0e78593cf63e167893175cfbfa0275f54b1b41230f00146` | 2026-11-10T14:15:05Z |

## 9. `library_manifest_2026-12-03_v2.json`：258 因子分布

- 文件：`data/factor_research/catalog/library_manifest_2026-12-03_v2.json`
- `counts`: total 258；with_research_evidence 118；incremental_pass 11
- JSON 的实际字段是 `.records`（不是 `.factors`）。

### 9.1 group 分布（21 组）

| group | 数量 | group | 数量 |
|---|---:|---|---:|
| 价值 | 1 | 价格位置 | 8 |
| 动量 | 8 | 反转 | 2 |
| 均线偏离 | 10 | 情绪与反转 | 2 |
| 扩展数据 | 114 | 收益形态 | 6 |
| 波动率 | 11 | 波动结构 | 1 |
| 流动性 | 9 | 涨停基因 | 2 |
| 组合 | 20 | 行业动量 | 1 |
| 规模 | 2 | 财务 | 35 |
| 资金拥挤 | 1 | 超买超卖 | 4 |
| 趋势 | 9 | 量价 | 11 |
| 风险 | 1 |  |  |

### 9.2 其他字段分布

| 字段 | 分布 |
|---|---|
| `data_class` | financial 57；flow 38；industry 10；macro 20；price 123；sentiment 10 |
| `library_state` | catalog_only 140；research_evidence 118 |
| `pit_status` | declared 86；not_applicable 96；unknown 42；verified 34 |
| `future_data_status` | clear 198；unknown 60 |

### 9.3 `incremental_pass` 的 11 个因子

JSON 的 `counts.incremental_pass=11`，实际行级字段是 `research.incremental_status="statistical_pass"`（不是 `project_formal`，不是策略准入）。

| 因子 | group | data_class | library_state | pit_status | future_data_status | incremental IC | q |
|---|---|---|---:|---|---|---:|---:|
| `ext_alt_hs300_dividend_yield` | 扩展数据 | financial | research_evidence | verified | clear | 2.08% | 0.031706 |
| `inventory_turnover_improvement_yoy` | 财务 | financial | research_evidence | verified | clear | 0.99% | 0.019609 |
| `ext_alt_hs300_fund_holding_ratio_low` | 扩展数据 | flow | research_evidence | declared | clear | 1.21% | 0.031706 |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | 扩展数据 | flow | research_evidence | declared | clear | 0.74% | 0.031706 |
| `ext_alt_hs300_holder_top10_share_chg_yoy` | 扩展数据 | flow | research_evidence | declared | clear | 0.73% | 0.023371 |
| `ext_alt_hs300_lhb_event_count_20d_low` | 扩展数据 | flow | research_evidence | declared | clear | 0.90% | 0.023371 |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 扩展数据 | flow | research_evidence | declared | clear | 0.34% | 0.078084 |
| `ext_alt_hs300_short_ratio_low` | 扩展数据 | flow | research_evidence | declared | clear | 1.34% | 0.031706 |
| `amihud_20d` | 流动性 | price | research_evidence | not_applicable | clear | 1.09% | 0.031706 |
| `ext_alt_hs300_idio_vol_40d_low` | 扩展数据 | price | research_evidence | not_applicable | clear | 2.45% | 0.009829 |
| `ext_alt_hs300_vol_of_vol_60d_low` | 扩展数据 | price | research_evidence | not_applicable | clear | 1.53% | 0.078897 |

关键提醒：**这 11 个只是统计增量通过，不是 11 个正式策略，也不是 11 个 active 版本。**

### 9.4 与 R578 的交叉

R578 的 13 个因子与上述 11 个统计通过因子有 9 个交集；`inventory_turnover_improvement_yoy`、`amihud_20d` 不在 R578。R578 另含 4 个不在统计通过名单的因子：`ext_alt_hs300_cs_spread_60d`、`ext_alt_hs300_idio_vol_20d_low`、`ext_alt_hs300_idio_vol_60d_low`、`ext_alt_hs300_vol_of_vol_20d_low`。其中 `ext_alt_hs300_cs_spread_60d`、`ext_alt_hs300_idio_vol_20d_low`、`ext_alt_hs300_idio_vol_60d_low` 的 `library_state` 为 `catalog_only`；所以 R578 的候选谱系不能简化为“11 个统计 pass 因子的组合”。

## 10. R578 与 R555B / R557C / R558 的关系

### 10.1 结论先写

- R555B / R557C / R558 不是 R578 的上游：R578 的 `source_result_hashes` 只有 R577A、R576、R577，不含这三者。R578 的 13 个 factor_id 与 R577A 的 13 个确认 factor_id **逐一相同**；R578 只使用其中 18 个宏观状态变量。
- R555B / R557C / R558 的候选是一个 `uf_r550_cash_safety_rank` 复合因子（R557C/R558 再部署为 `ai_hs300_cash_safety_v14`），不是 R578 的 13 因子集合；因此只能谈底层因子重合，不能把它们说成同一候选。
- R555B / R557C / R558 共用 `uf_r550_cash_safety_rank`（R557C、R558 再包到 `ai_hs300_cash_safety_v14`）。R578 的 13 因子中有 **3 个**与该 cash-safety 复合的底层因子重合：
  - `ext_alt_hs300_dividend_yield`：R578 `high`；R550 复合中的 `uf_r550_dividend_q70` 为正权重。
  - `ext_alt_hs300_fund_holding_ratio_low`：R578 `high`；R550 复合中的 `uf_r550_fund_holding_n005` 为正权重。
  - `ext_alt_hs300_vol_of_vol_20d_low`：R578 `high`；R550 composite 直接正权重。
- 其余 10 个 R578 因子不在 R550 cash-safety 复合的依赖中。R578 的 `factor_directions` 是静态方向；`R577A` 的 `high_state_better` / `low_state_better` 是宏观状态方向，两者不能混为一谈。

### 10.2 R578 的 13 因子与方向

| 因子 | R578 direction | 是否在 cash-safety 复合依赖中 | manifest `library_state` |
|---|---|---:|---|
| `ext_alt_hs300_cs_spread_60d` | low | 否 | catalog_only |
| `ext_alt_hs300_dividend_yield` | high | 是 | research_evidence |
| `ext_alt_hs300_fund_holding_ratio_low` | high | 是 | research_evidence |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | high | 否 | research_evidence |
| `ext_alt_hs300_holder_top10_share_chg_yoy` | high | 否 | research_evidence |
| `ext_alt_hs300_idio_vol_20d_low` | high | 否 | catalog_only |
| `ext_alt_hs300_idio_vol_40d_low` | high | 否 | research_evidence |
| `ext_alt_hs300_idio_vol_60d_low` | high | 否 | catalog_only |
| `ext_alt_hs300_lhb_event_count_20d_low` | high | 否 | research_evidence |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | high | 否 | research_evidence |
| `ext_alt_hs300_short_ratio_low` | high | 否 | research_evidence |
| `ext_alt_hs300_vol_of_vol_20d_low` | high | 是 | research_evidence |
| `ext_alt_hs300_vol_of_vol_60d_low` | high | 否 | research_evidence |

### 10.3 R555B / R557C / R558 真实状态

内部 lineage 可核对为：`R552C -> R554 -> R555B -> R557C -> R558`；R554 的 source hashes 含 R552C/R553，R555B 含 R554，R557C 含 R555B，R558 含 R557C。

| 结果 | 候选/链路 | 原始结论 | 关键 validation/recent | 2026-12-03 超额门禁重审 |
|---|---|---|---:|---|
| R555B | `uf_r550_cash_safety_rank`；shrink 参数 MC，lineage R552C→R554 | rejected | full 8.63%、Sharpe 0.74；validation +6.30%、recent +10.04%（绝对）；validation 超额 **-16.16%**、recent 超额 +19.21% | 推荐 watch_only，仅 defensive_capture；严格 excess gate 仍 rejected（upside capture 0.702） |
| R557C | `ai_hs300_cash_safety_v14` + `uf_r550_cash_safety_rank` | rejected | full 13.95%、Sharpe 1.10；validation -2.80%、recent +4.84%（绝对）；validation 超额 **-24.72%**、recent 超额 +14.00% | 推荐 watch_only；defensive_capture；严格 excess gate rejected（upside capture 0.957） |
| R558 | 同策略，entry_score/top_rank/industry cap MC | watch_only | full 13.70%、Sharpe 1.13；validation +0.75%、recent +4.05%（绝对）；validation 超额 **-21.39%**、recent 超额 +13.20% | 仍 watch_only；defensive_capture；严格 excess gate rejected（upside capture 0.894） |

补充：R555B 的 `shrink=1.00` 是 0.00–1.00 网格的边界最大值，实际路径等同 R554 的行业中性原评分（full 8.63%、validation 6.30%、recent 10.04%）；这并不是一个内部最优 shrink，也没有给 R554 增加新的因子信息。

### 10.4 R558 override 的实际内容

文件：`data/user_data/strategy_overrides/ai_hs300_cash_safety_v14.json`

```json
{
  "params": {
    "entry_score": 80.0,
    "top_rank": 30,
    "max_industry_positions": 2
  }
}
```

- 这正是 R558 选中的 `e80_t30_c2`（entry_score=80.0、top_rank=30、max_industry_positions=2）。
- 该文件没有 `.sha256` sidecar；计算 SHA-256 为 `b708245d79174ba066fb0308d278d731b5df66f7ab0a75fc10ee9d464edfb014`。
- R578 的 JSON 中没有 strategy_id，也没有 override 文件引用；R578 不是 R558 策略的别名或复用。

## 11. 特别回答

### 11.1 哪些轮次的“高收益”来自同一段已被观察的样本？

**所有高收益策略轮次都来自同一段 2022-05-05 → 2026-11-05 历史面板，且重复使用了 2022-05-05 → 2024-12-31 训练段和 2025-10-14 → 2026-11-05 recent 段。** 具体地说：

- R533A 使用 10仓/60日，在训练期得到 19.91%、全样本 14.33%；R534B 在同一训练段得到 20.45%、全样本 12.27%。
- R538 使用同一 13 因子和训练段，训练 27.91%、全样本 16.00%；R539/R540/R541 使用的默认/等权/阈值路径都把训练收益推到 31.54%、全样本 16.72%。R540/R541 的默认路径与 R539 的 `stop_12` full 路径相同，不是独立结果。
- R542 的 baseline 正是 R539C 的 full 16.72%、recent -0.88%；它是对同一路径的失败归因。
- R544 的训练年化 28.91%、全样本 15.18%，同样从 R543 的同一 recent 和同一 2022–2024 训练段继续搜索。
- R557C 全样本 13.95%、R558 全样本 13.70%、R559 全样本 18.25%（训练 29.23%），都来自同一 cash-safety/ready-strategy 数据面板；R559 的 gate 还在训练期从六条规则中选，recent 为 -0.33%。
- R578 全样本绝对 12.62%、超额 12.23%，同样使用 R577A 在同一 2022–2026 样本选出的 73 pairs；validation 超额 -0.68%。其 design 明确记录 pre-freeze engineering smoke 已看过 conditional/static 的 full/validation/recent 聚合结果。

因此，高 full-period 收益不能当作“新发现”或“独立确认”；它们至少部分来自反复使用的训练/评估样本，且大多数对应 recent 为负。

### 11.2 哪些结论只是门禁口径修订（不是新证据）？

1. **R533B**：把 gate key 从 `annual_return/max_drawdown` 改为 `annual/mdd`，不改结果、不重跑；原 R533A 和 rejected 保持。
2. **R577A**：`amendment_type=derived_analysis_only`，`no_recomputation=true`；把 macro-level Bonferroni/FDR 从主门禁降为诊断，只用 pair-level BH。R577 的 0→R577A 的 73 完全是门禁解释变化；36/73 block p>0.05 继续存在。
3. **R555B / R557C / R558 的 2026-12-03 excess gate amendments**：文件均明确“frozen-result re-audit; no backtest was rerun”，只读取已冻结结果。原始结论分别为 rejected/rejected/watch_only，重审只是给出 `qualified_for_core_excess_review`/`qualified_for_defensive_excess_review` 和 watch_only 建议；strict excess gate 仍均 rejected，且 validation 超额分别为 -16.16%/-24.72%/-21.39%。
4. R535A/R536A/R537C/R560F 等有 attempt→A/B/C 的发布修复（runner、NaN、路径/schema），属于“把同一研究重新发布”，不是独立新样本；不能把 attempt 数量当证据增量。

### 11.3 哪些候选在 validation/recent 段为负？

#### A. 策略/组合层（绝对收益）

| 结果 | validation 为负 | recent 为负 |
|---|---|---|
| R533A | — | **-4.70%** |
| R534B | **-1.19%** | **-9.52%** |
| R537C | — | **-1.77%** |
| R538 | — | **-6.06%** |
| R539/R540/R541 | — | **-0.88%** |
| R542 | — | **-0.88%** |
| R544 | **-3.14%** | — |
| R549B | — | **-3.09%** |
| R557C | **-2.80%** | — |
| R559 | — | **-0.33%** |
| R578 | 绝对 +22.63%，但**超额 -0.68%** | 绝对 +1.61%，超额 +10.76% |

其余 project_formal 绝对 validation/recent 为正：R543 (+8.02/+1.50)、R545 (+5.78/+0.55)、R546 (+7.05/+0.14)、R550 (+0.51/+3.62)、R554 (+6.30/+10.04)、R555B (+6.30/+10.04)、R558 (+0.75/+4.05)。但 R554/R555B/R557C/R558 的 validation **超额**均明显为负（见 11.3B）。

#### B. 策略/组合层（相对 HS300 超额）

| 结果 | validation 超额 | recent 超额 | 说明 |
|---|---:|---:|---|
| R554 industry-neutral | **-12.14%** | +19.71% | 原始 control validation 超额 -14.97% |
| R555B | **-16.16%** | +19.21% | 2026-12-03 amendment |
| R557C | **-24.72%** | +14.00% | 2026-12-03 amendment |
| R558 | **-21.39%** | +13.20% | 2026-12-03 amendment |
| R578 | **-0.68%** | +10.76% | 自身 relative_metrics |

#### C. 统计筛选中的负 validation/recent（代表性/全部关键项）

- **R530**：拒绝项中 `amihud` validation -0.65%；`repurchase_event_decay` recent -0.19%；`repurchase_holding` recent -0.21%。
- **R532**：核心 IC 全为正，但 period bootstrap CI 不全部为正、滚动 bootstrap 正比例 60%、最差 bootstrap CI low -2.62%；不是“负 IC”，而是稳定性门失败。
- **R547**：validation 为负：`cf_r547_smart_money_quality` -0.59%、`cf_r547_value_quality` -0.94%、`cf_r547_cash_quality` -1.08%、`cf_r547_value_quality_safety` -1.36%、`cf_r547_industry_quality` -1.65%；`cf_r547_growth_quality` recent -0.46%。
- **R548**：validation 负的 20/60 日候选包括 `cf_r547_value_quality`（60d -0.35%、20d -1.67%）、`cf_r547_cash_quality`（20d -1.22%）、`cf_r547_value_quality_safety`（20d -1.71%）、`cf_r547_industry_quality`（60d -2.04%）、`cf_r547_smart_money_quality`（20d -3.05%、60d -3.10%）；recent 均为正。
- **R556B**：validation raw -2.25%、neutral -0.40%。
- **R560B**：60d 代表候选 validation 0.90%–5.94%；20d 有 validation 负值，所有候选仍 rejected。
- **R560C**：60d signed-surprise 候选 train -18.73%、validation -7.33%、recent -20.62%；positive surprise -20.14%/-7.34%/-22.63%；negative surprise -9.92%/-5.93%/-7.13%。
- **R562**：`cf_r562_industry_relative_expectation` 60d validation -0.71%、recent +2.58%。
- **R563**：validation 负：`capital_confirmation_additive` -0.61%、`capital_confirmation_interaction` -1.76%、`lhb_event_count_control` -2.07%、`low_fund_crowding_control` -2.74%；`lhb_institutional_net_buy` recent -1.41%。
- **R564B**：validation 负 6 个：`block_trade_control` -2.57%、`capital_allocation_additive` -2.65%、`capital_allocation_interaction` -0.95%、`dividend_initiation_control` -3.49%、`net_financing_control` -6.49%、`supply_discipline` -6.04%；recent 负 3 个：`holder_alignment_control` -0.96%、`shareholder_alignment` -0.96%、`dividend_initiation_control` -6.60%。
- **R565**：validation 负：`gross_margin_control` -3.86%、`industry_value` -2.50%、`industry_value_quality_interaction` -0.30%、`pb_control` -0.95%；`pb_control` recent -11.14%。
- **R566**：validation 负 7 个（`max_return_control`、`overnight_confirmation_interaction`、`return_skew_control`、`up_day_control`、`volume_price_confirmation`、`volume_price_corr_control`、`obv_control`，范围 -1.96% 至 -10.74%）；recent 负 5 个（`obv_control`、`return_skew_control`、`up_day_control`、`volume_price_confirmation`、`volume_price_corr_control`，约 -1.74% 至 -7.85%）。
- **R567**：6/6 个 60d 候选 validation 为负（-3.25% 至 -9.51%）；`stock_relative_strength` recent -1.27%。
- **R570**：validation -2.39%；recent +2.97%。
- **R571**：validation -2.67%；recent -8.09%。
- **R575**：11 个 validation 负值（如 `net_financing_4q_low` -2.09%、`express_surprise_60d` -1.88%、`cash_flow_stability_4q_low` -1.05%），另有 3 个无有效值；8 个 recent 负值（如 `pledge_ratio_chg_1m_low` -3.00%、`cash_to_assets` -2.79%、`rd_intensity` -1.57%），另有 3 个无有效值；33/33 仍未过门禁。
- R568/R569/R572/R573/R574 的 validation/recent 均为正，但均因 coverage/最小横截面/train IC/incremental/FDR 等失败，不能称为可用候选。

### 11.4 有没有任何一个可以被称为“独立样本外验证”？

**没有。** 依据如下：

- 所有后续策略研究共享 `2022-05-05 → 2026-11-05` 的固定历史面板；train/validation/recent 只是同一段历史内的日期切分，且许多轮次明确写着 recent 已观察、不是独立 OOS。
- R575 的 `catalog_ic_only_incremental_unobserved` 是最接近“未预看”的声明，但它仍是同一历史 panel 的统计增量筛，且 0 finalist；不是独立 OOS。
- R576 预注册前没有看 conditional IC，但 R577 在同一 116 个候选/同一历史面板上做 block permutation；R577A 只是门禁解释，R578 又在同一面板构建组合并做过 pre-freeze smoke。整个链条不是一个未见过的 forward holdout。
- R543/R544/R546/R550/R554/R555B/R557C/R558/R559 的 known_limits 都明确“not independent OOS”或“recent already observed”。
- R578 的 validation **年化超额为 -0.68%**，而 recent 超额为正；recent 本身已被历史观测，不能当独立 OOS。R578 的 admitted 仅是 `qualified_for_excess_review` 的研究状态。

## 12. 真实状态判断与风险清单

### 12.1 结果分类与“可用性”

- **可称为项目正式回测的结果**：20 个 `project_formal` 中，19 个有 legacy top-level manifest binding（但内部 run 未逐个绑定），R578 有完整 17 个 run binding。`R533A/R534B/R537C/R538/R539/R540/R541/R542/R544/R545/R549B/R554/R555B/R557C/R559` 等即便 formal evidence 完整，也均因财务/执行/近期门禁被 rejected；formal 不等于可交易。
- **只可称统计筛选**：R530/R531/R532/R535A/R536A/R547/R548/R552C/R556B/R560B/R560C/R560F/R561B/R562–R575（除已标 project/derived/synthetic 的）以及 R576/R577。R552C 的组合收益是分类异常，须按 research contract 修正后才能称 project_formal；R576/R577/R577A 的 IC/p 值不是组合收益。
- **只能诊断**：R551A、R553 是 synthetic_market_stress diagnostic_only；R542 的归因、R533B 的映射重审、R577A 的 pair gate amendment 不应被当成独立的 alpha 证据。
- **watch_only**：R543、R546、R550、R558、R552C（及其后 excess re-audit 的 R555B/R557C/R558 建议）都不是 active；没有创建订单/纸面目标。

### 12.2 关键风险

1. **同一样本反复使用**：R533A 的训练段被 R534B—R545 等反复使用；R549B—R559 的 cash-safety 线也在同一 panel 上反复选参；R576→R577→R577A→R578 全部同 panel。
2. **门禁口径漂移**：R577A 的 0→73 是口径变化而非新证据；R555B/R557C/R558 的 excess re-audit 也是先有结果后换防御 profile。
3. **validation 与 recent 的绝对/超额冲突**：R557C/R558 的绝对 validation 分别为 -2.80%/+0.75%，但 validation 超额 -24.72%/-21.39%；R578 validation 超额 -0.68%。不能只看绝对收益。
4. **正式证据覆盖不均**：legacy 19 个结果按结果局部去重有 632 个 formal run_id（跨结果全局去重 617 个），仅 19 个 top-level run 被 manifest binding；R578 的 17/17 才是完整 hash-bound。任何“全部正式回测均可复核”的表述都不成立。
5. **R578 GBM 为负**：100 路径 ×4 情景合成中 2x/3x/5x median excess -5.11%/-6.47%/-9.13%，全部成本轴中位为负；这只是风险机制诊断，不能为 R578 的 alpha 背书。R578 的 `metrics.design.standard_validation.gbm.status` 是预注册计划态 `planned`，实际 `metrics.standard_validation.gbm.status=complete`；该差异已由 `r578_standard_validation_status_amendment_2026-12-04.json` 解释并以实际 metrics/PNG sidecar 为准，不能把 planned 当作未执行。
6. **R575 基线 lineage 不闭合**：文本声称 stable7 来自 R547，但 `source_result_hashes` 没有 R547 hash。R575 的 33 个候选最终 0 finalist，实际价值是负知识。
7. **因子库 11 个 incremental_pass 不是策略**：其中 2 个（inventory turnover、amihud）不在 R578；R578 另有 4 个因子没有统计 pass（3 个 catalog_only + vol_of_vol_20d_low），不能把 manifest 的 11 个统计 pass 当作 R578 的完整因子谱系。

## 13. 证据文件与哈希

### 13.1 必须阅读/审计入口

| 文件 | SHA-256 |
|---|---|
| `AGENTS.md` | `f5fa658bd45ae26962d08fcf5ed9c9613a876682b456a629234071d52a574394` |
| `CONTRIBUTING.md` | `5fe00e4e8d3e0c4a44530efe0357024d9004baf74532c3413f693f3703690ad5` |
| `docs/research-standard.md` | `1de1232d32efbb0637d5d08ae96f49db753e51d92988e748d1f98a32e9da57d5` |
| `data/factor_research/research/legacy_formal_manifest_binding_amendment_2026-12-03.json` | `f5e3dbe6c2fea958482e5bc701b25ad19f29cb6fbfd46c3a82fdbe6c467637ff` |
| `data/factor_research/research/r578_standard_validation_status_amendment_2026-12-04.json` | `c74b0f9d8ccb3d7b877a523ee3bd4e9379ad8d4e1130bdf747474762efca334d` |
| `data/factor_research/catalog/library_manifest_2026-12-03_v2.json` | `3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc` |
| `data/factor_research/catalog/library_manifest_2026-12-03_v2.md` | `f8b20d99110d4e557f99d73d4d440bbdccffc6924bc5eeafcffe43b8409b5a38` |
| `data/factor_research/trials/registry.json` | `8c13cee15986ea56531350098afd2362a528335be52cbdc652f559dec7781b75` |
| `data/factor_research/trials/records.jsonl` | `566bc771c40d3ac4c8912c7bce19d453c1d4ef77d143fe785b56061cdd7d8450` |
| `data/factor_research/trials/head.json` | `238bdaa92466d27f107046a7f7019ff89fc54c28a1e4104b04dd8ac6ef05455d` |
| `data/user_data/strategy_overrides/ai_hs300_cash_safety_v14.json` | `b708245d79174ba066fb0308d278d731b5df66f7ab0a75fc10ee9d464edfb014`（无 sidecar） |

### 13.2 sets / pools

| 文件 | SHA-256 |
|---|---|
| `data/factor_research/sets/core_v1/head.json` | `59bb226a361d054dc78d4233a7b20288e423fb6f116e01173fce44c4ad22f9e4` |
| `data/factor_research/sets/multi_dimension_v1/head.json` | `5e0033cd842505acf10f63622787055b9aafba37801d9e98ca5305612b149e39` |
| `data/factor_research/pools/core_v1/head.json` | `1841b2628588bffd6e14f9bca4350cfecc1854c9aefb99a2efb8aed7a625a560` |
| `data/factor_research/pools/financial_v1/head.json` | `b55d257bcee6cbb182ef2ff781932e7223d633fa92c5159f1110532b2b1ad7fe` |
| `data/factor_research/pools/industry_v1/head.json` | `995441d40aeb347ad7cf3d4b00a14f865f9e3c1ce0573b8ad3473fe8fc527ba2` |
| `data/factor_research/pools/regime_v1/head.json` | `854d2025ad58602ba4fd8eafedb801fbd2fde96aa41dca95b2fb25c949afd4c7` |
| `data/factor_research/pools/sentiment_flow_v1/head.json` | `92abe1b235d5e10da10ca49eeb32c8336500bfa37c03599eb3300fca4558b18b` |

### 13.3 R555B/R557C/R558 excess gate amendments

| 文件 | SHA-256 |
|---|---|
| `data/factor_research/research/r555b_excess_gate_amendment_2026-12-03.json` | `cca4d71e21b51b80d08070f66381b2ec5a471d6e2d429a70cd9f6c5840a1269f` |
| `data/factor_research/research/r557c_excess_gate_amendment_2026-12-03.json` | `f71a6543490577b9dc7ca098ef2cce05b70892c50f0f07af6577ffb470717b7d` |
| `data/factor_research/research/r558_excess_gate_amendment_2026-12-03.json` | `c04760a4f170c7df702cea8115202e1d260d3c2e3796abcf0ae8c0d45766378d` |

### 13.4 R575–R578 关键 result 文件

| 文件 | SHA-256 |
|---|---|
| `data/factor_research/research/r575_untapped_incremental_screen_result.json` | `69278c681e2a75d0168377aae0eb2ae3d142a943d4223967a610e6ce2bb7241b` |
| `data/factor_research/research/r576_macro_conditional_ic_result.json` | `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` |
| `data/factor_research/research/r577_macro_conditional_confirmation_result.json` | `6fbc58f5096516e0b00a57be9fdb71d65172f9a6d708d05d40b3275f237681b2` |
| `data/factor_research/research/r577a_pair_level_gate_amendment_result.json` | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` |
| `data/factor_research/research/r578_macro_gated_portfolio_result.json` | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |

### 13.5 全部 53 个 result JSON 的路径与 SHA-256

> 所有条目均通过同名 `.json.sha256` 校验；对应的 `.md.sha256` 也均通过。此处按 research_id 排序。

| research_id | research_type | conclusion | result path | SHA-256 |
|---|---|---|---|---|
| R530 | statistical_screen | admitted_for_research | `data/factor_research/research/r530_unified_factor_library_mc_result.json` | `0b8b0c1317dd1be43f59a794bbea557bd2a148a6fcd6e9fbbf879b06ded6e2d8` |
| R531 | statistical_screen | admitted_for_research | `data/factor_research/research/r531_factor_library_core_result.json` | `d8ad81f623cedf9e66b93df09d99ba98c1345421ab48c0693b538f576d48906c` |
| R532 | statistical_screen | rejected | `data/factor_research/research/r532_factor_library_core_stability_result.json` | `4b32dc230ed08bfae27224c95340382bd0217dc872a5cb51d1ea83dc15c82ef8` |
| R533A | project_formal | rejected | `data/factor_research/research/r533a_core_formal_portfolio_result.json` | `e11c91864ac8a43d479ebf466e1fb2b004407dc940b1fbe7faeb0ee5e41ca1d7` |
| R533B | derived_analysis_only | rejected | `data/factor_research/research/r533b_core_formal_gate_reaudit_result.json` | `9ae5adbae3031524267e1b2b310d496790ca255902b84418d122fbd34d34f01a` |
| R534B | project_formal | rejected | `data/factor_research/research/r534b_regime_gated_core_result.json` | `15a6b034aa574d3e7818c1e8f173fd3cc84d2933fe4d64f84cd6a657b02f9c0c` |
| R535A | statistical_screen | rejected | `data/factor_research/research/r535a_full_family_census_result.json` | `c54221f800f4509ec5e42f71b864694591a81272e1251990f3361298b950d4ab` |
| R536A | statistical_screen | rejected | `data/factor_research/research/r536a_finalist_cluster_fdr_result.json` | `968851e407df5c197c6e895d1057d1db850fb57167a30eba633a00bb346af93c` |
| R537C | project_formal | rejected | `data/factor_research/research/r537c_expanded_factor_portfolio_result.json` | `c156a8abbc28fb2840772d05eb8d596dcfc40874753014e23188dacfd49506a1` |
| R538 | project_formal | rejected | `data/factor_research/research/r538_expanded_portfolio_execution_grid_result.json` | `48ee6f4a9536fee0dbab375815a7631e8b82d9e3c2620507afa80d765d15bc2f` |
| R539 | project_formal | rejected | `data/factor_research/research/r539_exit_risk_grid_result.json` | `a2aa3b04d56783b724f91f40f03b4f71669b17f1db07703265bf195958e4b850` |
| R540 | project_formal | rejected | `data/factor_research/research/r540_weighted_expanded_core_result.json` | `618bd4c6260a8c6586e4402dcab8049ff8b8909181cf4c25b02dd00580e213ba` |
| R541 | project_formal | rejected | `data/factor_research/research/r541_entry_exit_threshold_grid_result.json` | `7265e09fa6bf93b954b8147b69c69fbe040494233ce7f7e9c6f3b310f3888d5e` |
| R542 | project_formal | rejected | `data/factor_research/research/r542_recent_failure_attribution_result.json` | `988988dab0f8db3cdb4a66e20b64984f56e3f5c292d07277fbf51e795c1e5216` |
| R543 | project_formal | watch_only | `data/factor_research/research/r543_stable_ic_subset_result.json` | `700d6cfbd12ce980e466d4c20cf82e842bde669fa23cd8e16f8e53ee912210ad` |
| R544 | project_formal | rejected | `data/factor_research/research/r544_stable7_parameter_mc_result.json` | `72f62812628b253ad89a023ae165b6dc83c4bc6461ab8f06330d1feb74a9e380` |
| R545 | project_formal | rejected | `data/factor_research/research/r545_stable7_risk_budget_result.json` | `867e6eeed717db6f750b933030f83ffb3564d93cadfc4e730bfa91b4906814bb` |
| R546 | project_formal | watch_only | `data/factor_research/research/r546_vol12_confirmation_result.json` | `2026fd6e49a548c90f65e493eb8e4a0b54daefd793f6f9087249b5349d0f97b0` |
| R547 | statistical_screen | rejected | `data/factor_research/research/r547_incremental_factor_screen_result.json` | `16d8e02c680f8cd25d1d21cd701416d4dfd357f44172f7330ba1e4e138325195` |
| R548 | statistical_screen | rejected | `data/factor_research/research/r548_multi_horizon_incremental_screen_result.json` | `e04c9007eceefc6f4a2f59b9491a40a9de95c7234eb93ee1e71a415c9d017154` |
| R549B | project_formal | rejected | `data/factor_research/research/r549b_quality_addon_portfolio_result.json` | `51d28e2b17150855a8372a14671249606998db11c070a4070e28c383caa0c14a` |
| R550 | project_formal | watch_only | `data/factor_research/research/r550_cash_safety_confirmation_result.json` | `4fc131f34cefad189a943134f66c9fc92846c2f19d9e14f2a109cbf92af08f32` |
| R551A | synthetic_market_stress | diagnostic_only | `data/factor_research/research/r551a_r550_gbm_stress_result.json` | `0a15775b38b19f808db9c768af7a666d6f4a448e39aa1beb23ea8fbe126524f6` |
| R552C | statistical_screen | watch_only | `data/factor_research/research/r552c_cash_safety_parameter_mc_result.json` | `530a2a9ba9bd431145d64203283c11c6f5ca2f7b9de5a7f9e7a9e5ca706dab18` |
| R553 | synthetic_market_stress | diagnostic_only | `data/factor_research/research/r553_r550_policy_gbm_stress_result.json` | `cadbd0ef340cc3173900dc46b8fc94d8210eec374a39d5bbdeabcadb2bbf6f93` |
| R554 | project_formal | rejected | `data/factor_research/research/r554_industry_neutral_confirmation_result.json` | `cb4cbe24b3f485ef43f0812bb43917f8bda76eae74a1a49c1c22ceeb47142e5a` |
| R555B | project_formal | rejected | `data/factor_research/research/r555b_neutralization_shrink_mc_result.json` | `f9b9e401bb1f1d78ad48e32c629fe82dcda313960b77cf01af87dad18e69e285` |
| R556B | statistical_screen | rejected | `data/factor_research/research/r556b_cash_safety_factor_bundle_result.json` | `530d4feea751b769b2cb7ad5c3ac2e682643790d41d5f8fcf819ffdb1dc85f19` |
| R557C | project_formal | rejected | `data/factor_research/research/r557c_ready_cash_safety_confirmation_result.json` | `ca3db35ed6f205e3460e95ea63fe118150f5dcd07008337e31cc25fe7c5bea28` |
| R558 | project_formal | watch_only | `data/factor_research/research/r558_ready_parameter_mc_result.json` | `72e74775c477269cade6a5618fb805af381ef26f8129694522c98c884751de90` |
| R559 | project_formal | rejected | `data/factor_research/research/r559_ready_regime_gate_result.json` | `4a543e39ef4f93fbb104a3e52aa8e249a53a1b18f75b3a01a34ed4ca40a4d1e9` |
| R560B | statistical_screen | rejected | `data/factor_research/research/r560b_expectation_quality_interaction_result.json` | `b5c75ac483a3c5b504663dd6f642903182e29bf659b16df568eef057d4881085` |
| R560C | statistical_screen | rejected | `data/factor_research/research/r560c_event_aware_earnings_surprises_result.json` | `49d5849c33ec192a8fe55a93ad3fe27ee388fd9f3db91b3cb7053fa61a32e471` |
| R560F | statistical_screen | rejected | `data/factor_research/research/r560f_event_drift_confirmation_result.json` | `b2cd00317d3d7a219fead5585484586dcadafa8809f7e65b90a85a6b22437fb7` |
| R561B | statistical_screen | rejected | `data/factor_research/research/r561b_dividend_cash_safety_result.json` | `aaed30040e0f88737c7182a215cbbe35f583610e6170c1df1fd1eb6c3a05759e` |
| R562 | statistical_screen | rejected | `data/factor_research/research/r562_industry_relative_expectation_regime_result.json` | `af05430f51c0fd6b9b1ca838414ab4591ebcf160cceb89c093c4c6540889196c` |
| R563 | statistical_screen | rejected | `data/factor_research/research/r563_capital_confirmation_result.json` | `7cf0a8bb0726c0b0f9befff4b0a545a45a4e8072dfc4a94ec1e6a11b6cf3be6d` |
| R564B | statistical_screen | rejected | `data/factor_research/research/r564b_capital_allocation_result.json` | `5f9ebcaf0ee8452240ccb73878605fd53bd27b7b60ca374864d9bf3c04ef668e` |
| R565 | statistical_screen | rejected | `data/factor_research/research/r565_industry_relative_fundamentals_result.json` | `314b1774d17e5500d3252be3612e619a00664b87f66a2c728f3a69b5fee44dd2` |
| R566 | statistical_screen | rejected | `data/factor_research/research/r566_intraday_overnight_structure_result.json` | `a32968674e31ab8afd2626eb80e0349cd4d3f2cd927acebb1ccfc9de42852a9f` |
| R567 | statistical_screen | rejected | `data/factor_research/research/r567_industry_context_result.json` | `c8e87a98e3e7e50e13f31e9d39e34c7ff00004bd4375f8cc5d369ef88c740a11` |
| R568 | statistical_screen | rejected | `data/factor_research/research/r568_net_margin_stability_result.json` | `f46523c1f73a11cc24ad9eb7d024b542a04710b7acd15fa62fdcaaf58d46144a` |
| R569 | statistical_screen | rejected | `data/factor_research/research/r569_cash_buffer_improvement_result.json` | `b4da140ff61a9425d3dbec993b8c83c0531c3ee9a86b227cf3fa8db27ea22859` |
| R570 | statistical_screen | rejected | `data/factor_research/research/r570_net_debt_to_equity_improvement_result.json` | `6efa9029a78ec13732e92c7ae5192619835eb21576a693f5a60a2cd6821eef9a` |
| R571 | statistical_screen | rejected | `data/factor_research/research/r571_cash_to_liabilities_result.json` | `1ae5b43b77ab6beadca2df1e332f2b78ffdc611d2bf80ca82ce1780a6d9397be` |
| R572 | statistical_screen | rejected | `data/factor_research/research/r572_roa_ttm_result.json` | `8eb1ab41b9a2656c6d9e16d0269323b86010204650ace326a7e4daefa2405d7e` |
| R573 | statistical_screen | rejected | `data/factor_research/research/r573_ep_latest_result.json` | `53cc2e737a18ebfa3e5fca7805f0ffdf5295ec7f7bcccc8988fa280f4d70a64b` |
| R574 | statistical_screen | rejected | `data/factor_research/research/r574_operating_margin_ttm_result.json` | `f257fb70e0471d551bc7ec5f6aa0989ed04b94fa525d66f0eb61a1bd18cdc449` |
| R575 | statistical_screen | rejected | `data/factor_research/research/r575_untapped_incremental_screen_result.json` | `69278c681e2a75d0168377aae0eb2ae3d142a943d4223967a610e6ce2bb7241b` |
| R576 | statistical_screen | admitted_for_research | `data/factor_research/research/r576_macro_conditional_ic_result.json` | `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` |
| R577 | statistical_screen | rejected | `data/factor_research/research/r577_macro_conditional_confirmation_result.json` | `6fbc58f5096516e0b00a57be9fdb71d65172f9a6d708d05d40b3275f237681b2` |
| R577A | derived_analysis_only | admitted_for_research | `data/factor_research/research/r577a_pair_level_gate_amendment_result.json` | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` |
| R578 | project_formal | admitted_for_research | `data/factor_research/research/r578_macro_gated_portfolio_result.json` | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |

