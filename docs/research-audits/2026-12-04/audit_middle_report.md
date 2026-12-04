# HS300 研究史审计报告（R400～R527）

- 审计日期：2026-12-04
- 审计范围：`R400`～`R527`，重点核验 R499/R506 及其后的轮动、风险预算、状态切换、严格 PIT 和 R526 数据重建
- 审计性质：只读研究史审计；未修改仓库代码、数据、台账，未提交，未派发子代理
- 必读材料：`AGENTS.md`、`CONTRIBUTING.md`、`docs/secondary-development.md`、`docs/research-standard.md`

## 0. 结论先行

1. **R400～R527 没有产生可上线的无杠杆策略。** 这 127 个有实际产物的轮次中，审计到的所有 `decision` 均为 `active_version=null`、`production_enabled=false`、`orders_generated=false`、`paper_target_generated=false`。R419 只是 `watch_candidate`，R457 只有因子权重稳定性准入，R425/R451/R471/R510/R516/R523 反复明确“当前没有可部署策略”。
2. **最稳定的研究收获不是收益策略，而是负知识和少数统计/组合信号。** `value_quality`（PB+OCF/债务复合）、低波/残差波动、现金流稳定性、股息率和基金持仓低位具有统计或组合增量；但它们在组合层始终被近期 bootstrap 下尾、近一年表现、集中度或 PIT 口径卡住。
3. **R499/R506 不是“已验证策略”。** R499 的弱市 `value_quality` 降权在检验段表现很好，但训练平台和验证 bootstrap 失败，近一年 p05 仍为负；R506 的 cap-1 只在验证期 bootstrap 为正，检验和近一年 p05 都为负，正式判定是 `rejected`。
4. **轮动、风险预算和状态切换整体是负知识。** 防御 ETF 轮动、行业指数动量、T-1 regime 叠加、动态权重、现金/指数/波动率目标、回撤 guard、弱市暴露闸门都没有形成稳定增量。R514/R515 的“动态风险预算”还是在已模拟权益曲线上做 overlay，不是完整组合再平衡回测。
5. **严格 PIT 链仍未闭合。** 72/132 个 R400～R527 runner 直接调用 `current_symbols()`；R499、R506、R522 等把当前官方 HS300 名单回填历史。R381/R526 虽是更严肃的历史名单修复，但行业表只有 `effective_date`，不是完整公告 vintage；R527 的“同一名单”声明被 R528 明确判定无效，R528 只修正了日名单执行，仍未统一行业中性化映射。
6. **R526 数据重建提高了可追溯性，但没有制造出合格策略。** 它冻结了日名单、行业历史、扩展字段和五腿字段；R527 的 five-leg 没有真正按日名单执行，R528 修正后 five-leg 点估计显著改善，但 test/recent p05 仍为负；两家族均无合格 winner。R526 还存在报告/清单元数据旧值和 10 MiB gate 与实际 4 文件体积不一致的问题。
7. **当前标准下这些结果只能当“历史筛选/负知识”，不能当正式 promotion 证据。** 132 个 R400～R527 runner 都在 `research_contract_grandfather_2026-11-24.json` 中按 legacy 冻结；R400～R527 的结果 JSON 没有 `metrics.standard_validation`，也没有 post-contract 的 `formal_evidence`/schema v2 结果字段。R527/R528 的 formal evidence amendment 只转换了 runner，明确不追溯历史结果。

## 1. 审计方法与证据完整性

### 1.1 样本与完整性

- 编号 R400～R527 共 128 个号；**R461 没有任何脚本、预注册或结果产物**，实际可审计 127 个轮次。
- `scripts/research_r4*.py`、`scripts/research_r5*.py` 中属于 R400～R527 的 runner 共 **132** 个（包含 finalize/compose/neighbor 辅助 runner）。
- R400～R527 的结果文件（`.json`、`.md`、`.jsonl`、`.parquet`）共 **393** 个；逐一检查同名 `.sha256`，结果为 **0 个缺失 sidecar、0 个哈希不匹配**。预注册 JSON 的 sidecar 也全部存在。
- 但“哈希匹配”不等于“结论有效”。R527 的 sidecar 同样匹配，R528 仍明确将其 membership parity 声明判为无效；R526 的 payload 哈希匹配，原始 Markdown 元数据仍然过期。

### 1.2 分类口径

按最新 `research_asset_ledger_2026-12-03_v80.json` 的静态分类，R400～R527 的 127 个轮次大致为：

| 台账静态类型 | 轮次数 | 说明 |
| --- | ---: | --- |
| `project_formal` | 70 | 有项目回测/正式 helper 调用的轮次；不等于已通过 promotion |
| `statistical_screen_or_feasibility` | 23 | IC、相关性、覆盖率、准入、可行性 |
| `non_return_research` | 15 | 非收益研究/归因/审计 |
| `derived_analysis_only` | 9 | 冻结结果汇总、bootstrap、对账 |
| `diagnostic_custom_simulation` | 8 | 自写模拟、overlay、ETF 曲线等诊断 |
| `external_data_feasibility` / `external_data_diagnostic_simulation` | 2 | 外部行业指数可行性与诊断 |

这张表只说明“脚本如何被分类”，**不能理解为 70 个正式回测成果**。实际结果中大量 `project_formal` 轮次本身就是 `rejected`、`tail_comparison_complete_no_promotion`、`diagnostic_*` 或 `derived_analysis_only`，R514/R515 的风险预算也只是曲线 overlay。研究史汇报应优先引用结果状态和 gate，不应按 runner 数量计分。

### 1.3 当前治理状态

- `data/factor_research/research/research_asset_ledger_2026-12-03_v80.json` 自述是静态 inventory + AST metadata；其 548 `keep`、13 `keep_as_negative_knowledge` 是资产处置，不是策略胜率。
- `data/factor_research/research/research_conformance_audit_2026-11-23.json` 显示静态审计门禁为零未分类 runner、零无 guard 的正式调用；这并不证明每个回测通过了 PIT、尾部或近期门禁。
- R400～R527 全部落在 `research_contract_grandfather_2026-11-24.json` 的 legacy 冻结范围；结果文件中没有 `standard_validation`。因此本报告把这些结果作为**历史研究证据/负知识**，不把其数字当作当前合同下的可晋升正式证据。

## 2. R400～R527 研究脉络

### 2.1 阶段 A：Beta 补全、状态化、行业上限与历史名单（R400～R411）

- **R400 防守核心 + Beta 腿**：训练期 108 个点通过 40 个，验证期 27 个点只通过 1 个；只有 `core 9 + trend_efficiency` 的一个 10 仓/20 日单点通过验证。结论是“有提高绝对收益的潜力，但没有参数平台”，记为负知识。
- **R401 状态化 Beta**：runner 没有生成真正不同的 beta-on 曲线，所有规则标签共享 core-only 结果；结论是 `regime_composition_invalid_no_promotion`，**状态化没有被真正评估**。
- **R402 多维因子库**：10 仓/40 日的盲测年化 6.31%、Sharpe 1.00，但仍有当前 HS300 名单回填历史的幸存者偏差；这是库级扩容，不是最终策略。
- **R403 核心 + HS300 Beta**：60/40、70/30、80/20、90/10 的点估计看似都能通过；但 R404 对 70/80/90 三档做配对 moving-block bootstrap，所有盲测收益 p05、盲测超额 p05、近期收益 p05 都为负，全部拒绝。**Beta 点估计被尾部证据推翻。**
- **R405 下尾归因**：80/20 的组合有 7/19 个负收益月，最差 2026-06 为 -7.93%；训练/验证/测试/近期回撤都在 8%～11% 量级。
- **R406 状态化回撤防守**：baseline 和所有弱市/宽度/趋势/组合防守规则均未通过；防守规则降低收益、没有改善尾部。
- **R407/R408 行业集中度与行业上限**：R407 只能诊断，当前冻结执行路径没有选股时行业上限；R408 真回测中，无上限 test 21.70%/MDD -10.59%，上限 2 为 10.72%/-14.69%，上限 3 为 14.20%/-14.38%，**行业上限降低收益且没有改善回撤**。
- **R409 2026 回撤腿部归因**：所有变体在 2026 回撤窗口均为负；leave-one-out 只改变归一化，不是因果归因，不能据此选出可靠的“缺失腿”。
- **R410 历史 HS300 成分验证**：使用 r78 日名单后 test 21.46%、recent 12.28%，但仍受公告时点/回填口径限制；这不是严格 PIT。
- **R411 前瞻状态可行性**：引擎不暴露期末持仓，交易台账无法区分“期末强制平仓”和“仍持有”；本轮不输出目标持仓，结论是 blocker。

### 2.2 阶段 B：财报基础筛查、4 因子准入与尾部审计（R412～R424）

- **R412 财报基础字段增量筛查**：pb、ROE、毛利率、净利率、营收/净利同比、OCF/NI、应计、负债率、OCF/债务、现金资产比等 11 个字段均为 `statistical_rejected`；即使个别原始 IC 看起来为正，BH q 值也不支持准入。
- **R413 idio_vol 20 日替代**：训练年化从 19.93% 降到 18.26%，虽然测试略有改善，但“训练跑赢基线”失败，拒绝。
- **R414 R391 统计通过因子组合**：用 8 条统计通过因子重建，训练年化 0.47%、Sharpe 0.10，训练门槛和跑赢基线都失败；说明“统计通过”不能直接转成组合 alpha。
- **R415 防御腿替换**：drop dividend/holder 或同时 drop 的变体训练/验证更差，基线被保留，拒绝。
- **R416 情绪交互因子**：只有 `new_panic_reversal_5d` 统计通过（边际 IC 0.00118、NW p 0.0257、q 0.0772），另外两个因子拒绝；这只是统计筛查，不是可交易结论。
- **R417 恐慌反转组合替换**：基线被选中，选中的不是新因子，且训练/验证没有跑赢基线，拒绝。
- **R418 因子库严格准入**：初始严格准入 4 个：`dividend_yield`、`fund_holding_ratio_low`、`idio_vol_40d_low`、`vol_of_vol_60d_low`。`amihud`、holder 变化、LHB、short ratio、inventory turnover 等因年度同号/近期 IC/多重检验失败被拒绝。
- **R419 四因子准入组合**：10 仓/40 日成为 `watch_candidate`，test 年化 6.02%、Sharpe 0.53、MDD -12.06%，3× 5.00%；但 R420 的尾部审计把 compact 4f 和 current 8f 都判为拒绝。
- **R420 四因子 vs 八因子尾部**：compact 4f 的 test p05 -13.98%、recent p05 -12.74%，均不如 current 8f，且两项尾部门槛失败；**R419 的 watch 状态没有升级为可部署候选。**
- **R421 逆波动权重**：8 条腿的逆波动权重全部变成 12.50%，`weight_variation_exists=false`；这轮是 invalid，不是“逆波动无效”的完整策略结论。
- **R422 财报多周期中性化 IC**：PB、应计、OCF/债务等在部分周期有正 IC，但这是 IC 证据，不是组合收益；R423/R424 随后都没有通过组合确认。
- **R423 PB/OCF 财报腿替换**：所有替换都未跑赢基线，拒绝。
- **R424 纯低 PB 策略**：所有 10/20 仓×30/40 日组合在 test 都为负（例如 10/30 test 年化 -8.21%、Sharpe -0.53、MDD -32.71%），近期也负，拒绝。**低 PB 单因子已否定。**

### 2.3 阶段 C：尾部控制、价值质量、风险预算与防御 ETF（R425～R451）

- **R425 总账**：明确“没有可直接上线的无杠杆策略”；8 腿是最接近的候选，但尾部仍负；4 腿的 test 年化和尾部更差；PB/OCF 的 IC 成立但其独立组合和组合替换都失败；建议不再新增因子，先做组合尾部控制。
- **R426 八腿 + 指数/现金底仓**：8 种指数/现金混合中合格组合为 0；选中 30% 指数/10% 现金/60% 策略只是最不差，仍拒绝。
- **R427 状态动态权重**：动态版本 test 年化 3.66%、Sharpe 0.36、MDD -15.36%，static 为 7.06%/0.63/-13.28%；动态反而更差，拒绝。
- **R428 PB+OCF+低波**：全部组合 test 为负（最好 20/40 仍 -1.85%），3× 全部为负，拒绝。
- **R429/R430/R431 财报质量缺口**：FCF/收入、OCF/收入、应计、现金资产比等在中性化 IC 上部分通过，但对当前 8 腿的边际 IC 在 5/20/60 日全部不显著；FCF/OCF 替换和 OCF/收入替换均跑输基线，拒绝。
- **R432 MC 参数族交互**：MC 推荐的 idio 20、vol-of-vol 60 及同时替换，训练年化均低于基线（15.78%/15.07%/15.21% vs 17.85%），验证也下降，拒绝。**MC 推荐参数不等于组合最优。**
- **R433/R434 参数族审计与孤儿推荐**：62 个参数族全部有 MC 覆盖，但只有 11 个推荐、51 个拒绝；9 个“孤儿推荐”中只有 Amihud 同时统计通过，Amihud 120 替换训练从 17.85% 降到 13.61%，拒绝。
- **R435 双准入审计**：当前 8 腿只有 3 腿同时满足 P6 `portfolio_ready` 与 R418 `research_admitted`；vol-of-vol、margin、holder 缺严格准入，cash-flow/OCF 当时仍在 PIT 层 blocked。**治理合格因子数远少于 8。**
- **R436/R437 扩展财务 PIT**：`cash_flow_stability_4q_low`、`ocf_margin_4q` 的 builder PIT 和未来数据审计通过，前缀不变、法定截止日后生效、backward join；但边界明确“不审计 provider announcement timestamps”。
- **R438/R439 扩展财务准入与双准入复核**：`cash_flow_stability_4q_low` 在 60 日通过边际 IC 准入；`ocf_margin_4q` 未通过；双准入因子从 3 增至 4（cash-flow stability、dividend、fund holding、idio vol）。
- **R440/R441 vol-of-vol 与 margin 研究准入**：vol-of-vol 20 的三周期 IC、q、年度同号均不通过；margin_chg 的 5 日 p=0.032 但 q=0.096，年度同号仅 0.667，仍拒绝。
- **R442 双准入四因子组合**：10/40 点估计 test 11.28%、Sharpe 0.91，但 test p05 -10.59%、recent p05 -13.39%，训练/验证的选择也不稳定，拒绝。
- **R443/R444 四因子止损与非价格风险预算**：10% 止损、移动止损、现金 20/30%、指数+现金、10/15% 波动率目标都没有同时在训练+验证上胜出；baseline 被选中，尾部仍负，拒绝。**价格止损和简单风险预算都没有修复该组合的尾部。**
- **R445 防御指数可行性**：指数本地数据部分可用，但 ETF 本地历史只有 268 天，指数不是可交易 ETF 净值，且没有黄金/海外指数；这是可行性研究，不是策略收益。
- **R446 防御 ETF 轮动**：模拟器存在 open-to-open 时序错位，结论是旧数值无效；R447 用“月末信号、下一交易日开盘换仓”重算后仍拒绝（最好 momentum_20 test 11.97%、Sharpe 0.65、MDD -22.68、recent -8.67%，test p05 -23.02%、recent p05 -36.81%）。**先修正时序，再否定轮动。**
- **R448 防御 ETF 配置族**：修正后风险平价 vol60 test 年化 3.58%、Sharpe 0.81、MDD -4.91%、recent -0.69%，但 test p05 -4.48%、recent p05 -8.24%；相对六资产等权的四个窗口 bootstrap 下界全部为负，拒绝。**低回撤点估计不等于有增量证据。**
- **R449 五因子与行业中性化**：五因子 test 3.75%、Sharpe 0.35、MDD -15.00%，行业上限 2/3 后收益进一步压缩；test/recent p05 都为负，行业+规模中性信号不成立，拒绝。
- **R450 R418 中性化补充审计**：R418 原有 5 个严格准入中，只有 `cash_flow_stability_4q_low` 和 `vol_of_vol_60d_low` 通过行业+规模中性后的补充准入（2/5）；股息、基金持仓、idio vol 的补充准入不通过。
- **R451 前沿总账**：明确“没有通过无杠杆、正尾部、近一年为正三项要求的最终策略”；4 因子最佳点估计不是预注册选中项，不能推荐；ETF、止损、现金底仓、波动率目标和行业轮动均已证伪。

### 2.4 阶段 D：value_quality 近候选、MC、营运效率与事件因子（R452～R477）

- **R452 value_quality 统计复合**：`value_quality` 的 5/20/60 日中性 IC 为 0.0265/0.0410/0.0725，相对四因子 60 日增量 0.00547、NW p 6.2e-05、q 7.97e-05，统计通过；`value_quality_safety` 只部分通过；`value_cash` 拒绝。**这是 R400～R527 中最强、最可复现的统计发现之一。**
- **R453 value_quality 组合**：`four_plus_value_quality_10` 的 test 年化 17.27%、Sharpe 1.34、MDD -11.73%，但 test p05 -0.94%、recent -1.87%、recent p05 -22.42%，recent 和两条尾部都失败，拒绝。
- **R454 财报质量 + 防御资产混合**：混合可以降低部分回撤/改善近一年点估计，但选中 20/30、70% 股票/30% 债券黄金的 test MDD -21.60%，test p05 -12.92%、recent p05 -19.85%，拒绝。
- **R455 PB+OCF 消融**：PB 单腿 60 日中性 IC 0.0756，OCF/债务 0.0371；PB+OCF 0.08696，高于任一单腿，说明二者互补；低负债单腿单独不显著。**统计上支持 PB+OCF 核心，但不支持直接交易。**
- **R456 PB+OCF 紧凑组合**：`four_plus_compact_20` test 3.34%、Sharpe 0.32、MDD -14.57%，test/recent p05 -17.58%/-18.22%，拒绝。
- **R457 value_quality 权重稳定性**：231 个权重变体；中心 60 日中性 IC 0.08865，邻域中位 0.08812，5% 分位 0.08653，bootstrap 95% 下界 0.05864；全部正权变体为正，统计稳定性通过。这是 **IC/权重稳定性证据，不是组合策略证据**。
- **R458/R460 情绪与宏观条件**：R458 的同一个条件单元看似通过，但使用同月状态映射，存在前视；R460 改为月末计算、下一交易日生效后，通过单元为 0。**这是严格时间对齐修正后，情绪/宏观条件从“可能有效”变成“无证据”的典型。**
- **R459 前沿更新**：value_quality 统计信号和权重稳定性成立，但组合仍被近一年和 bootstrap 尾部否决；只有一个 20 日情绪条件单元，不能当择时开关。
- **R462 value_quality 现金缓冲**：训练/验证仍选 100% 股票暴露；降暴露可以等比降低回撤，但不能改变近一年负方向；选中的 100%/10 仓/30 日 test 17.32%、Sharpe 1.34、MDD -11.73%，test p05 -1.54%、recent p05 -22.55%，拒绝。
- **R463 value_quality 持有 25 日近候选**：`4 因子 + 10% value_quality` 的 10 仓/25 日：test 22.23%、Sharpe 1.57、MDD -11.46%、recent 9.59%；test p05 **+3.82%**，但 recent p05 **-12.80%**，仍拒绝。**这是 R400～R527 最接近可用的候选之一，但“近一年尾部”始终没有解决。**
- **R464 联合 MC**：101 个样本，训练+验证合格 62 个，但验证 bootstrap 正尾 0、邻域稳定 0；选中 seven_vq 的 test 8.09%、Sharpe 0.69、recent 1.90%，两条 p05 均负，拒绝。
- **R465 尾部诊断**：validation/test/recent 在 block=10/20/40 三档下 p05 都偏负，说明不是单一块长设置；是收益分布本身的下尾。
- **R466/R467 sleeve 风险预算**：160 个样本中训练+验证合格 157，但验证 bootstrap 正尾 0；排除 34 个退化样本后仍有 123 个合格样本，验证 bootstrap 正尾仍为 0。最小方差/风险平价没有形成尾部改善，拒绝。
- **R468 营运效率独立 sleeve**：`inventory_growth_minus_cogs_growth` 的 test 年化 37.81%、Sharpe 1.73、test p05 +2.20%，但 validation bootstrap 正尾 0、邻域稳定 0、recent p05 -19.75%，拒绝。**高检验收益不是可复现 alpha。**
- **R469 营运效率集中度**：164 笔交易、盈利 81/亏损 83；去掉最大 10 笔盈利后，总盈亏从约 59.5 万降到约 2.27 万（R471 概括为只剩约 2.3% 的总 PnL），说明收益高度依赖少数赢家。
- **R470 value_quality_safety 独立 sleeve**：test 17.07%、Sharpe 1.14，但 MDD -21.53%、test p05 -7.98%、recent p05 -21.91%，拒绝。
- **R471 对账**：再次确认 active_version 为 null、没有可用无杠杆最终策略；R463/R464/R468/R470 都因 validation bootstrap、近期尾部或集中度拒绝；明确不再重复现金缓冲、固定止损、简单 regime 防守、防御 ETF 混合和 sleeve 风险预算。
- **R472 营运效率 fresh-start**：5 个起点绝对收益均为正，但 5 个起点的 bootstrap p05 并非全正（2025-10 起点 -19.80%），拒绝。
- **R473 营运效率增量**：训练+验证合格 0，相对四因子 test 增量 -3.48%、recent 增量 -4.30%，拒绝。
- **R474 恐慌反转独立 sleeve**：test 年化 -28.52%、Sharpe -2.52、MDD -41.52%，所有门槛失败；**情绪反转组合彻底否决。**
- **R475 业绩预告/快报 PEAD 独立 sleeve**：test -6.82%、Sharpe -0.92、MDD -10.74%，所有收益/尾部门槛失败；**事件 PEAD 在本数据与口径下无可用增量。**
- **R476/R477 9 腿扩容与冻结诊断**：R476 的 9 腿扩容 test 3.11%、Sharpe 0.29、MDD -20.08%，验证 bootstrap 正尾 0；R477 冻结诊断显示 test/recent 点估计和尾部都不能支持晋级；R479 随后把基准从错误的上证 `000001.SH` 更正为 `000300.SH`，但策略仍然拒绝。

### 2.5 阶段 E：基准更正、赢家依赖、cap/overlay、严格五因子与 R499/R506（R478～R510）

- **R478 因子库 bootstrap 容忍度**：5 个样本正尾 0，只有 2 个“近零尾”（≥ -1%），但明确“近零不等于通过”；不改变 R476 拒绝结论。
- **R479 基准口径更正**：R477 原基准实际是上证 `000001.SH`；改为 HS300 后，test 超额从 +10.31% 变成 **-3.44%**，recent 从 -5.36% 变成 **+20.81%**。这说明基准/窗口口径可以显著改变叙述，但不改变 R476/R477 拒绝。
- **R480 赢家依赖与 8 腿子集**：4 个 8 腿子集，选中 `core8_no_ocf_margin`，test 6.16%、Sharpe 0.49、MDD -16.56%、recent 7.89%；test p05 -14.32%、recent p05 -8.88%，拒绝。top-5 正收益占比约 23%～28%，收益并不分散。
- **R481 入场/退出邻域**：9 个样本，选中 `p80_x30`，结果几乎与 R480 相同，bootstrap 仍然双负，拒绝。
- **R482 波动率缩放**：选中 `drawdown_guard`，test 1.55%、Sharpe 0.185、MDD -17.41%，test p05 -18.64%，拒绝；overlay 只能在现金/权益之间移动暴露，不能改善选股。
- **R483 T-1 状态叠加**：选中 baseline，说明所有状态规则都没有在训练+验证上胜出；test 6.17%、p05 -15.83%、recent p05 -8.73%，拒绝。**状态叠加没有形成可支持的动态切换。**
- **R484/R485 cap 与持有/暴露交互**：cap=1 的 test 10.08%、Sharpe 0.74、MDD -13.64%，但 test p05 -11.18%、recent p05 -12.31%；cap/hold/exposure 的 12 个组合仍拒绝。cap 延迟建仓，不改变因子排序，尾部没有解决。
- **R486 回撤簇诊断**：test 最深回撤 -13.64%、recent -13.07%，最差 20 日滚动 -8.26%；这是诊断，不重新选样，也不改变拒绝。
- **R487 持有/重入周期**：h40 test 10.08%、Sharpe 0.74、recent 6.94%，但 test/recent p05 仍负（-10.61%/-11.99%），拒绝。
- **R488 防御资产条件化**：7 个规则训练+验证合格 6 个，但选中 baseline；条件化国债/黄金并没有胜出，test p05 -10.80%、recent p05 -12.05%，拒绝。
- **R489 去相关 6～8 腿子集搜索**：37 个子集，24 个训练+验证合格；选中的 6 腿 test 15.62%、Sharpe 1.13、MDD -13.24%、recent 9.19%，但 test p05 -6.00%、recent p05 -11.20%，拒绝。**搜索能抬高 point estimate，不能修复尾部。**
- **R490/R491 六腿消融与权重质量**：去掉 idio vol 的 5 腿 test 16.10%、Sharpe 1.15、MDD -12.76%，test p05 -5.92%、recent p05 -10.65%；equal/IC 权重变体仍拒绝。**消融只识别依赖，不产生独立 alpha。**
- **R492 配对超额 Bootstrap**：test/recent 的绝对和超额 p05 均为负；超额稳健不能掩盖绝对亏损，R490 仍拒绝。
- **R493 资金/关注度增补**：加入 LHB 机构净买入 10% 后 test 13.56%、Sharpe 0.99，但 test/recent p05 仍负，拒绝；事件/资金维度再次无效。
- **R494 严格准入波动腿替换**：用 `vol_of_vol_60` 替换 `vol_of_vol_20`，test 6.67%、MDD -19.86%，test p05 -17.33%、recent p05 -11.95%，拒绝。
- **R495/R496/R497 严格准入五因子**：R495 test 14.33%、Sharpe 1.11、MDD -10.51%，但 recent p05 -15.16%、test p05 -4.37%，拒绝；R496 在 216 个执行参数点中选出 `p20_h50_e60_x50_c2`，test 6.76%、test p05 -12.45%，拒绝；R497 用新种子重跑仍 test/recent p05 -13.45%/-10.77%，拒绝。
- **R498 回撤簇条件归因**：值质量腿在验证弱市为负，五腿弱市贡献不稳定；判定未通过。**R499 的弱市 value_quality 阈值来自一个本身不稳定的归因。**
- **R499 弱市 value_quality 降权**：见第 3 节。
- **R500/R501/R502/R503/R504 R499 诊断链**：
  - R500 近一年最差月 2026-06 -11.67%，亏损月 dividend/fund/idio IC 为负，value_quality IC 也接近零；recent p05 -7.86%。
  - R501 行业+规模中性后，cash-flow、dividend、idio vol 多数窗口方向保持；fund holding 在 test 转负；value_quality 在 validation 方向反转但 test/recent 恢复。统计诊断不能替代组合。
  - R502 没有可晋级的行业+规模中性替换腿，保留 base 并拒绝。
  - R503 滚动一年正收益 15/15、正超额 12/15、自然年 5/5，但 recent 绝对 p05 -7.85%、超额 p05 -15.92%，仍拒绝；滚动窗口高度重叠。
  - R504 近一年 112 笔交易，去掉最大 1/5/10/20 笔后总盈亏分别为 111,396.97/52,384.48/836.10/-82,993.05；收益高度依赖少数赢家。
- **R505/R506/R507 cap-1 链**：
  - R505 选择 cap=2，但验证 p05 未过；属于选择不一致。
  - R506 固定 cap=1 作确认：validation p05 +4.68%，test 12.84%/Sharpe 1.03/MDD -10.27%，recent 15.42%/Sharpe 1.17/MDD -8.89%，但 test p05 **-4.83%**、recent p05 **-3.61%**，拒绝。
  - R507 弱市暴露闸门在训练/验证选中的是 **100% 暴露**，等于没有防守；test/recent p05 -5.18%/-4.06%，拒绝。
- **R508/R509/R510**：R508 的 16 个低权重增量候选无任何训练+验证合格项；R509 修正 Amihud 方向后仍无合格项；R510 汇总当前 235 个因子中统计通过 11 个、严格准入 5 个，但 R503/R506 的近期尾部仍负、R508/R509 增量均为 0，结论是继续在现有 235 个因子上做权重/邻域搜索收益递减。

### 2.6 阶段 F：成长/宏观/行业条件、行业指数轮动、fresh-start 与跨代 PIT（R511～R527）

- **R511/R512 成长加速度**：growth acceleration 和 quality-confirmed growth 在 5/20/60 日的中性 IC 部分为正，但 NW p 0.08～0.98、BH q 0.48～0.98，全部拒绝；R512 是显著性修正，不是新发现。
- **R513 行业动量条件化**：industry_mom、industry_rps、industry_breadth 对 admitted_core 和 value_quality_sleeve 的 5/20 日高低 IC，p/q 全部不通过；行业动量条件化无证据。
- **R514/R515 R506 动态风险预算**：选中 `drawdown_10_cash`（回撤 10% 后切到 0% 权益）；training p05 +10.07%、validation +4.51%，但 test p05 -6.71%、recent p05 -4.22%；R515 只修正确认分支，结论仍是拒绝。报告明确“overlay 缩放的是已模拟权益曲线，而不是重新平衡个股”，所以这是派生诊断，不是完整组合执行回测。
- **R516 前沿更新**：成长、行业条件、动态风险预算均无通过项；当前没有可晋级的新收益源或风控层。
- **R517 行业历史数据可行性**：1770 个 ETF 中只有 6 个长历史，0 个可识别行业标签；562 个指数中只有 5 个长历史，0 个可识别行业标签；本地数据不足以做 2018 年起的严格行业轮动，拒绝。
- **R518 宏观覆盖**：shibor、M1/M2、M2、term spread、credit spread、ERP 等部分长历史可用，但 PMI/CPI/PPI、northbound、margin、ETF share、IF net short 等存在过期或覆盖不足；覆盖不等于 alpha。
- **R519 宏观条件化 IC**：shibor、M1/M2、M2、term spread、credit spread、ERP 及其变化对两个 sleeve 的多个周期，q 大多 0.2～0.98，全部拒绝。**宏观条件化没有形成可用的择时规则。**
- **R520 行业指数可行性**：申万 31 个行业中 28 个有长历史，同花顺 2/2 样本可取；数据门槛通过，但指数不可直接交易，基金映射、跟踪误差和成本尚未验证。**数据可行性不是策略可行性。**
- **R521 行业指数动量**：24 个参数样本、28 个行业，选中 risk_adjusted_momentum_60_1；test 年化 -9.97%、Sharpe -0.082、MDD -41.80%、recent -7.34%，test/recent p05 -63.06%/-60.92%，所有门槛失败。**行业指数轮动在本数据上已被否定。**
- **R522 R506 fresh-start 一年审计**：5 个起点绝对收益 5/5、正超额 5/5、最差 MDD -10.46%，但 worst bootstrap p05 **-10.70%**，仍拒绝；窗口高度重叠，不能当独立样本。
- **R523 前沿复核**：235 个因子、11 个统计通过、5 个严格准入；28/28 申万行业有长历史；R506 fresh-start 5/5 正收益但 worst p05 -10.70%；结论仍是“R506 被完整 gate 拒绝”，且行业指数可行性不代表可交易。
- **R524 跨代证据对账**：R385/R386 使用修复后的历史逐日 HS300 名单 + 申万 effective-date 行业历史；R499/R506/R522 使用当前官方 HS300 名单回填历史；结论是 **不可直接排名**，不能把两代 headline returns 相互比较。
- **R525 名单口径泛化审计**：R385/R386 状态为 `candidate_for_paper_trading_review`；R506/R522 为 `rejected`；直接 winner 为 **null**，原因正是 membership vintage 和 industry vintage 不同；下一步必须在同一 PIT 输入重跑两代候选。
- **R526 统一 PIT 输入冻结包**：见下一节。
- **R527 统一 PIT 家族对照**：见下一节；R527 的 membership parity 声明已被 R528 明确判为无效。

## 3. R499/R506 的真实结论

### 3.1 R499：检验期漂亮，但验证/近期尾部未过

R499 固定 R463 五腿组合（四个严格准入袖 + 10% `value_quality`），只在弱市状态把 `value_quality` 权重降到 5%，其余四腿各 23.75%。选中的弱市权重为 5%。

| 窗口 | 年化 | Sharpe | MDD | bootstrap p05 |
| --- | ---: | ---: | ---: | ---: |
| train | 23.17% | 1.58 | -8.88% | — |
| validation | 23.10% | 1.15 | -9.94% | -1.47% |
| test | 23.79% | 1.71 | -11.42% | **+5.10%** |
| recent | 16.05% | 1.18 | -12.53% | **-7.49%** |

- gate：`training_platform_exists=false`、`validation_bootstrap_positive=false`、`recent_bootstrap_positive=false`；因此整体 `pass=false`、`status=rejected`。
- 这不是“没有信号”，而是“检验段有强信号，但验证平台和近期尾部仍不可接受”。报告也明确弱市阈值来自训练+验证历史，可能不持续。
- R500 进一步显示 recent 最差月为 2026-06 -11.67%，亏损月的 dividend/fund/idio IC 为负；R504 显示近一年 PnL 高度依赖少数交易（去掉前 10 笔只剩 836.10，去掉前 20 笔转负）。这支持“近期尾部不是随机噪声”的判断。

### 3.2 R506：cap-1 确认只在验证期通过

R506 不重新选样，只固定 R499 的 cap-1，使用 22.5%×4 + 5% value_quality 的权重。

| 窗口 | 年化 | Sharpe | MDD | bootstrap p05 |
| --- | ---: | ---: | ---: | ---: |
| validation | 30.52% | 1.54 | -7.37% | **+4.68%** |
| test | 12.84% | 1.03 | -10.27% | **-4.83%** |
| recent | 15.42% | 1.17 | -8.89% | **-3.61%** |

- gate：`validation_bootstrap_positive=true`，但 `test_bootstrap_positive=false`、`recent_bootstrap_positive=false`，整体 `status=rejected`。
- 所以 R506 不能表述为“通过 cap-1 确认”。更准确的表述是：**验证期尾部通过，检验期和近一年尾部没有通过。**
- R505 的 cap=2 选择本身还出现 `validation_bootstrap_positive=false`，R506 是对该选择不一致的修正确认；不是新的独立 alpha 发现。

### 3.3 后续状态/风险预算/轮动的真实结论

- **R507 弱市暴露闸门**：训练/验证选中的弱市暴露是 **100%**，等于没有降风险；test/recent p05 -5.18%/-4.06%，拒绝。弱市状态没有形成有效防守。
- **R514/R515 动态风险预算**：`drawdown_10_cash` 只是在回撤 10% 后把权益暴露切到 0，训练 p05 +10.07%、验证 +4.51%，但 test p05 -6.71%、recent p05 -4.22%；拒绝。并且它是曲线 overlay，不是逐股再平衡回测。
- **R427 动态状态权重**：静态组合 test 7.06%/Sharpe 0.63/MDD -13.28%，动态 3.66%/0.36/-15.36%，动态更差，拒绝。
- **R406/R483/R488**：状态化回撤防守、T-1 regime overlay、国债/黄金条件化防御都没有胜出；选中 baseline 或全部拒绝，尾部仍负。
- **R386（跨代基线）**：在 `.iterations` 的 hold-30 研究中，5 种状态切换规则在训练阶段全部没有晋级；`dynamic_platform_selection_supported=false`。这比“事后看某个 holdout 规则不错”更重要：训练阶段就不支持状态切换。
- **R446/R447/R448 防御 ETF 轮动**：R446 有时序 bug，旧结果无效；R447 修正后仍拒绝；R448 修正后的风险平价 vol60 test 3.58%、Sharpe 0.81、MDD -4.91%，但 recent -0.69%、test/recent p05 -4.48%/-8.24%，相对等权的四个窗口 bootstrap 下界全部为负。
- **R521 行业指数动量**：test -9.97%、MDD -41.80%、test p05 -63.06%，所有门槛失败；行业指数数据可行性不等于可交易轮动。
- **R513/R519 行业/宏观条件化**：行业动量、RPS、breadth、shibor、M1/M2、M2、term spread、credit spread、ERP 的条件 IC 经多重检验后均拒绝。

**这组结论可以概括为：R499/R506 的“收益点估计”没有被证伪到零，但它们的尾部/近期/验证平台不成立；R507、R514/R515 及所有状态切换/风险预算/轮动都没有把问题修好。**

## 4. 严格 PIT 链审计

### 4.1 当前名单回填历史是 R400～R527 的主污染源之一

- 72/132 个 R400～R527 runner 直接出现 `current_symbols()`；R499、R506、R522 都直接用它构建 panel：
  - `scripts/research_r499_weak_state_value_quality_tilt.py:202-204`
  - `scripts/research_r506_r499_cap1_confirmation.py:134-136`
  - `scripts/research_r505_r499_daily_entry_cap.py:142`
  - `scripts/research_r507_cap1_weak_state_exposure.py:175`
  - `scripts/research_r522_r506_fresh_start_year_audit.py:130`
  - `scripts/research_r514_r506_dynamic_risk_budget.py:206-208`
  - `scripts/research_r515_r506_risk_budget_correction.py:206-208`
- R499/R506/R522 的 known limits 都明确写“Current HS300 membership retains survivorship bias”。这不是轻微注释，而是足以改变历史收益与行业暴露的因果口径问题。
- R524 因此判定 R385/R386 与 R499/R506 **不可直接排名**；R525 的直接 winner 为 null。任何“R506 比 R385/R386 更好/更差”的 headline 比较，在没有共同 PIT 输入时都不成立。

### 4.2 R381/R385/R386 的历史名单修复是改进，但仍不是完整 PIT

R381/R382 的确做了重要修复：

- 用 BaoStock 补齐日名单尾部，回测窗口 2022-05-05～2026-11-05 共 1,093 个交易日，每日 300 只；缺失日、非 300 只日、未来更新日、重复行均为 0。
- R381 `daily_snapshots` 实际有 424,200 行、1,414 个观察日、460 个符号；窗口内 1,093 个交易日、327,900 行。
- B 袖行业使用 `StockClassifyUse_stock.xls` 的 `计入日期` 做 as-of 映射；日名单行业覆盖 99.09%，alt_hs300 历史并集覆盖 99.56%。

但 R381 自己列出的限制仍然有效：

- 申万 workbook 只有 `effective_date`，**没有完整 publication-vintage history**；
- 行业代码前两位只是 L1 代理；
- 行业组均值是在 459 只历史 HS300 并集上计算，不是严格同日成员子集；
- 封存窗口只有约 17 个月，且不是全新独立样本。

R385/R386 的 hold-30 是 `candidate_for_paper_trading_review`，不是生产；其自身也明确 “state switching” 在训练阶段没有晋级，holdout 只是披露后确认。R527 之所以要重跑，就是因为不能把 R385/R386 与 R499/R506 的旧 headline 直接相减。

### 4.3 行业中性化的 PIT 没有在 R527/R528 统一

- R526 的 `industry_history.parquet` 有 `symbol/effective_date/industry_pit`，没有 `available_at`；按 `docs/research-standard.md` §2.1，缺 `available_at` 的历史重建只能算 `reconstruction_proxy`，不能直接宣称为 `strict_pit`。
- R527/R528 都明确写：
  - `same_industry_neutralization_mapping=false`
  - R526 的申万 `industry_pit` 仅作 audit input
  - hold-30 的行业中性化仍是 `THS-current industry_l1 (unchanged)`
  - five-leg rank composite 不使用行业中性化
- 因此 R527/R528 不是“完整统一 PIT 行业口径”的对照，只是“名单同一化 + 两种不同行业处理”的对照。即使 R528 修好了 membership parity，行业中性化仍是 `false`。

### 4.4 财务 PIT 与公告时点

- R436/R437 对 `cash_flow_stability_4q_low`、`ocf_margin_4q` 做了 builder 级 PIT、法定截止日后生效、backward join、前缀不变检查，结论通过；但 R436 边界明确“不审计 provider announcement timestamps”，R437 也写“不是 provider timestamp audit”。
- R511/R512 显示成长因子的财务行约 78% 使用法定截止日 fallback，而不是真实公告日；这只能算代理时点，不能当作严格公告 PIT。
- R412 的财报基础筛查、R422/R429 的中性化 IC、R450/R451 的补充准入，都必须在“当前名单回填 + 行业当前快照/effective-date + 财务 fallback”的组合口径下阅读，不能视为严格 PIT 的最终结论。

### 4.5 明确的时间对齐/实现修复

- **R458 → R460**：R458 用同月状态映射，存在前视；R460 改为月末计算、下一交易日生效后，通过单元为 0。R458 的数值只作为历史负知识，不能引用为有效择时。
- **R446 → R447/R448**：R446 的 ETF 轮动有 open-to-open 时序错位；R447 修正为月末信号、下一交易日开盘换仓后仍拒绝；R448 继续修正风险平价配置，仍拒绝。
- **R401**：没有产生真正不同的 beta-on 曲线，所有规则标签共享 core-only 结果；状态化没有被评估，不是“状态化失败”的收益证据。
- **R421**：逆波动权重全部退化为 12.50%，`weight_variation_exists=false`；不是有效的逆波动对照。
- **R479**：R477 的错误基准 `000001.SH` 更正为 `000300.SH` 后，test 超额从 +10.31% 变 -3.44%，recent 从 -5.36% 变 +20.81%；基准口径会改变结论，必须先固定基准再比较。
- **R411**：引擎不暴露期末持仓，无法做 R499 的前瞻目标组合；这是基础设施 blocker，不是研究结论。
- **R470/R472**：营运效率的检验收益很高，但 validation bootstrap 正尾 0、recent p05 -19.75%、5 个 fresh start 并非全部 p05 为正；高 point estimate 不能替代可复现性。

## 5. R526 数据重建与 R527/R528 的真实影响

### 5.1 R526 实际冻结包

按 2026-11-30 的 R526 metadata amendment，实际 bundle 是：

- 4 个文件，13,320,498 bytes（约 12.70 MiB）
- `daily_snapshots.parquet`：424,200 行、1,414 个 session、460 个符号；窗口 2022-05-05～2026-11-05 为 1,093 个 session、327,900 行、每日 300 只
- `industry_history.parquet`：11,981 行，`effective_date` 最早 1990-01-01
- `alt_hs300_required_fields.parquet`：983,637 行、459 个符号
- `five_leg_required_fields.parquet`：983,637 行、459 个符号

R526 原始 Markdown 写“3 个文件、5,865,791 bytes、1,093 个交易日”，是旧元数据；2026-11-30 amendment 明确改为 4 个文件、13,320,498 bytes、424,200 行、1,414 个 session。使用 R526 时必须读 amendment，不能引用旧 Markdown 的数字。

### 5.2 R526 的 size gate 语义不一致

> 说明：R528 不在题设的 R400～R527 编号范围内；但它是当前仓库对 R527 的正式 supersession，直接决定 R527 的 membership parity 是否成立。因此本报告在讨论 R526/R527 影响时必须引用 R528，且不把 R528 当作 R400～R527 的自有成果。


R526 prereg 的 `bundle_size_under_mb=10`，原 runner 的 `files` 只来自 prereg 的 3 个输入（membership、industry、extension），所以 gate 通过。后来实际 bundle 加入了 `five_leg_required_fields.parquet`，实际 4 文件合计 12.70 MiB，**超过 10 MiB**；但 R526 manifest 的 `gate.checks.bundle_size_under_mb` 仍为 true，R527/R528 也没有重新执行这个 gate。这是**治理/元数据问题，不直接推翻数值，但说明“R526 all gates pass”不能按 4 文件 bundle 原样引用**。

### 5.3 R527 的 membership parity 声明无效

- R527 的 `run_five_leg_family` 用 `p5.load_candidate_panel(DATA, sorted(bundle_membership()["symbol"].unique()), [])`，然后只设置 `config.symbols = sorted(panel["symbol"].unique())`；它的 `run_with_evidence` 没有在 five-leg 上套用 `_hs300_membership_frame` 日名单 mask（`scripts/research_r527_unified_pit_family_comparison.py:553-559`）。
- 因此 R527 的 five-leg 实际是在 bundle 的 **全历史符号并集** 上运行，并未按每日 300 只 HS300 名单执行；其 JSON 中的 `same_membership_for_both=true` 不成立。
- R528 明确写：`R527 remains an invalidated historical comparison; R528 supersedes only its membership-parity claim`，并在 `scripts/research_r528_membership_parity_correction.py:601-603` 通过 `run_with_pinned_membership` 真正套用日名单。
- 结论：**不能把 R527 的 “hold30 点估计领先” 当作结果。R528 之前 R527 的 five-leg 数字不能用于比较。**

### 5.4 R527 与 R528 的数值对比

R527 原始（five-leg 未按日名单 mask）：

| 家族 | 窗口 | 年化 | Sharpe | MDD | p05 |
| --- | --- | ---: | ---: | ---: | ---: |
| hold30 | test | 16.99% | 1.572 | -7.34% | +5.47% |
| hold30 | recent | 8.75% | 0.796 | -7.34% | -5.31% |
| five_leg | test | 10.88% | 0.868 | -11.35% | -9.71% |
| five_leg | recent | 15.11% | 1.114 | -11.35% | -5.86% |

R527 报告写成 hold30 点估计领先，但该比较不合格。

R528 修正日名单后：

| 家族 | 窗口 | 年化 | Sharpe | MDD | p05 |
| --- | --- | ---: | ---: | ---: | ---: |
| hold30 | test | 16.98% | 1.572 | -7.36% | +5.48% |
| hold30 | recent | 8.75% | 0.796 | -7.36% | -5.30% |
| five_leg | test | 18.19% | 1.396 | -9.74% | -1.32% |
| five_leg | recent | 18.39% | 1.374 | -9.74% | -5.38% |

- R528 的点估计领先变成 five_leg，但 **两个家族的 recent p05 都为负**，`winner=null`，没有合格赢家。
- R528 仍保留 `same_industry_neutralization_mapping=false`：hold30 用当前 THS 行业，five-leg 不做行业中性化；R526 的申万行业表不做 score neutralization。因此 R528 也不是“完全统一 PIT 行业”的最终比较。
- 这说明 R526 重建确实会**显著改变 point estimate 和 point leader**（R527 hold30 领先 → R528 five_leg 领先），但稳定的结论仍是：**tail gate 不过、no winner、不可晋升。**

## 6. 明确失败原因、负知识与反复重试的坏模式

### 6.1 已否定的维度

| 维度 | 主要证据 | 结论 |
| --- | --- | --- |
| HS300 Beta / 指数底仓 | R400、R403、R404、R426 | 点估计可能有改善，但配对 bootstrap 的 p05 全负；指数/现金底仓合格组合 0 |
| 行业集中度/行业上限 | R407、R408、R449 | 行业上限降低收益；行业中性化压缩收益，未形成可用组合 |
| 纯低 PB | R424 | test 年化 -8.21%～-4.70%，全部拒绝 |
| 事件/情绪/PEAD | R416、R417、R458、R460、R474、R475 | 统计通过的恐慌反转无法组合化；T+1 修正后条件单元 0；独立 sleeve 大幅负收益 |
| 营运效率 | R468、R469、R472、R473 | 检验点估计很高但 validation bootstrap 0 正尾、recent p05 极负、收益集中在少数交易，增量组合也失败 |
| 成长加速度/质量确认成长 | R511、R512 | 中性 IC 看似正，但 NW p/q 不支持，全部拒绝 |
| 行业动量/行业指数轮动 | R513、R520、R521 | 条件 IC q 不通过；行业指数数据可行但策略 test -9.97%、MDD -41.80%、p05 -63.06% |
| 宏观条件化 | R518、R519 | 覆盖不等于 alpha；所有条件 IC 经多重检验后拒绝 |
| ETF 轮动/防御配置 | R446、R447、R448 | 时序 bug 修正后仍 MDD/p05 不合格；风险平价相对等权无稳定增量 |
| 状态切换/regime | R386、R401、R406、R427、R483、R488、R507、R514/R515 | R386 训练阶段无规则晋级；R401 无有效曲线；其余动态版本/overlay 均未改善尾部 |
| MC 参数推荐 | R432、R433、R434、R464、R466、R467、R496、R497 | MC 推荐参数不等于组合最优；验证 bootstrap 正尾 0 的情况反复出现 |

### 6.2 有效但不足以构成策略的维度

- **value_quality（PB + OCF/债务）**：统计 IC、增量 IC、权重稳定性都较扎实；R452/R455/R457 证据一致。但 R453/R463/R499/R506 的组合层均被近期尾部或验证平台卡住。
- **低波/残差波动/vol-of-vol**：R418/R419/R450/R494 有统计与组合作用，但严格准入和行业+规模中性后的完整性不足；R490 的消融和 R491 的权重变体仍不能解决尾部。
- **现金流稳定性**：R438/R439/R450 中相对最稳定，但历史起点较晚、早期暴露低，且其对组合的增量在 R473 等轮次不稳定。
- **股息率/基金持仓低位**：在严格准入和某些组合中有贡献，但行业+规模中性后补充准入不通过（R450），不能当作独立 alpha。
- **防御资产**：债券/黄金/红利 ETF 能改善某些点估计和回撤，但 R448/R454/R488 的 tail 和 recent 仍不合格；只能作为后续研究对象，不是已证实的解决层。

### 6.3 反复重试的坏模式

1. **Point estimate rescue**：R419、R453、R463、R468、R489、R499、R506 都有“检验/近期点估计看起来很好”，但随后的 test/recent p05 为负。报告已经多次写“point estimate 不是 selection rule”；后续仍反复从同一候选做局部换腿/换 cap/换弱市权重。
2. **同一因子池换腿**：R414/R415/R417/R423/R430/R432/R434/R442/R449/R489/R490/R493/R494 等不断从 8～9 腿池做单腿替换或子集搜索；大多数训练/验证已下降或最终 tail 不通过，属于收益递减的同族搜索。
3. **先做风险层，再要求 alpha**：R426、R443/R444、R453/R454、R462、R482/R483、R488、R507、R514/R515 都是试图用现金、指数、止损、波动率目标、回撤 guard、弱市暴露去修复一个尚未通过尾部的股票池。结果通常是“降低收益/降低暴露”，没有创造正尾部。
4. **重复使用已观察窗口**：R453/R463/R499/R506/R522/R527/R528 的 test/recent 大多在之前轮次已经观察过；R463 明确是 local hold-window neighborhood，不是 blind holdout；R522 的 fresh starts 高度重叠。没有真正的前向 OOS。
5. **把统计通过当组合 alpha**：R414、R418、R419、R422、R423、R450、R452、R455、R457、R463 都显示“IC/准入/权重稳定”与“组合通过”之间存在明显鸿沟；R414 的统计通过 8 腿训练只有 0.47% 年化就是典型反例。
6. **把 MC 推荐当最优参数**：R432/R496/R497 多次显示 MC 推荐参数替换后训练/验证下降；R433 的 11 个推荐只有少数与当前组合相关，9 个是 orphan recommendation。
7. **同一基线上的多重比较/过拟合**：R464/R466/R467/R489/R496 等使用大量相关样本；验证 bootstrap 正尾为 0 或邻域稳定为 0 时，仍继续在同一族上寻找 point estimate。
8. **基准/时序/实现错误后才发现**：R446 的 open-to-open 时序 bug；R479 的 `000001.SH` 错基准；R401 的曲线完全相同；R421 的权重无变化；R527 的 membership 未 mask。每次纠错都会改变 headline，但并未自动产生可晋升策略。
9. **元数据/台账与真实 payload 脱节**：R526 原始 Markdown 与实际 4 文件 bundle 不一致；R527 的 JSON `same_membership_for_both=true` 与代码实际 five-leg 未 mask 不一致；R527 需由 R528 显式 invalidate。说明只看报告/汇总字段会误判。

## 7. 至今仍未解决的问题

1. **没有合格最终策略**：R425/R451/R471/R510/R516/R523 以及 R527/R528 都指向同一状态：无杠杆、正尾部、近期为正的最终策略不存在；R419 只是 watch，R457 只是因子权重稳定性。
2. **严格 HS300 日名单仍未覆盖全部研究**：R381/R526 修复了日名单和日 300 只检查，但 R499/R506/R522 等大量轮次仍用 `current_symbols()`；R527 的 five-leg 还曾未按日名单执行，R528 才修正。
3. **严格行业 PIT 未解决**：R526 的 `industry_history` 只有 `effective_date`，没有 `available_at`；R381 明确不是完整 publication vintage；R527/R528 的行业中性化映射不同；行业组均值仍使用 459 只历史并集。
4. **财务公告 PIT 仍是代理**：R436/R437 只审计 builder timing，不审计 provider announcement timestamps；R511/R512 约 78% 财务行使用法定截止日 fallback。这里的 “PIT” 不能等同于严格公告可得时点。
5. **没有真正的前向 OOS**：test/recent 反复被观察；R522 的 fresh starts 高度重叠；R527/R528 的 holdout 只是已披露确认；没有在冻结时间之后、未参与过任何选择的前向样本上验证。
6. **R527 不能作为最终跨代结论**：R527 的 five-leg 没有按日名单执行，R528 已明确 invalid；R528 也仍不统一行业中性化。任何“R527 hold30 优于 five_leg”或“R528 five_leg 优于 hold30”的点估计叙述都不应被当作可晋升结论。
7. **R526 gate 与元数据仍有 stale 风险**：10 MiB gate 原始只覆盖 3 文件，实际 4 文件 12.70 MiB；原始 Markdown 的 3 文件/5.87MB/1093 session 已过期，必须读 2026-11-30 amendment。R527/R528 没有重新执行大小 gate。
8. **运营可行性不等于 alpha**：R381/R382 对 hold-30 的容量/执行审计很强（最大行业 26.84%、B 袖涨停买不进 4.81%、约 2.5 亿元容量），但 R527/R528 的近期 p05 仍负；容量和交易可行性不能替代统计尾部。
9. **行业 ETF/指数仍不可直接交易**：R520 只说 28/28 申万行业有历史、同花顺 2/2 可取；R521 的行业指数动量被拒绝；基金映射、跟踪误差、交易成本和流动性没有完成验证。
10. **研究台账不完整**：`data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/LEDGER.md` 的叙事结束于 R382，R400～R527 没有纳入同一份逐轮 ledger；R461 缺产物；只能从 `data/factor_research/research` 的分散结果和 `research_asset_ledger` 重建。需要补齐“逐轮结论/状态/证据”单一索引，否则后续很容易再次引用 invalidated R527 或 stale R526。
11. **R400～R527 不符合当前标准验证合同**：全部是 legacy grandfathered；没有 `metrics.standard_validation`。若后续要把其中任何候选带入新研究，必须按 `research-standard.md` 的 100 条 GBM 路径、参数 train/validation/confirm、PNG/JSON/Markdown/sidecar 和 schema v2 formal evidence 重新执行，而不是改写旧 JSON。

## 8. 审计结论

**R400～R527 是一段“找到了若干统计信号、但没有找到可部署策略”的研究史。** 最接近可用的是 value_quality / 低波组合，尤其 R463/R499 的检验期表现；但它们的近期 bootstrap 尾部、验证平台和 PIT 口径都不合格。R506 的 cap-1 也不能称为确认成功。Beta、行业上限、状态切换、风险预算、ETF 轮动、事件/情绪/PEAD、成长/宏观条件化和行业指数动量均没有形成稳定组合证据。

**最严重的不是某一个策略失败，而是研究流程的重复性：** 在未闭合 PIT、已观察窗口和同一 8～9 腿池上反复换腿/换 cap/换 overlay，得到新的 point estimate，再用新的尾部门槛否定。R527/R528 是这一问题的集中体现：数据重建、membership mask、行业口径三者不统一，导致 R527 的“同名单”声明无效；R528 修正日名单后仍 `same_industry_neutralization_mapping=false`，且两家族 recent p05 均负、no winner。

**建议的下一步（只作为审计建议，不是本次代码改动）**：
- 先冻结一份真正的 strict PIT bundle：日名单、行业 `available_at`/公告 vintage、财务公告日、扩展表和交易日历使用同一输入版本。
- 在同一份 bundle 上，用同一 runner、同一成本、同一窗口重跑 hold30 与 five_leg；不要把 R527 的旧结果或 R528 的点估计当作最终 alpha。
- 保留真正未观察的前向 OOS；停止在 test/recent 上做任何选择；把每个 trial family 关闭并进入 trial registry。
- 所有新候选必须区分 `project_formal`、`statistical_screen`、`diagnostic`、`feasibility`；只有正式链路 + schema v2/standard validation 才能进入 promotion。
- 若要继续研究 value_quality/低波，先把“统计信号”与“组合尾部”拆开：前者已有较多证据，后者尚未通过；不要把 R452/R457 的 IC/权重稳定性误写为策略可用。

## 附录 A：关键证据路径

### 研究总账与规范

- `CONTRIBUTING.md`
- `docs/research-standard.md`
- `docs/secondary-development.md`
- `scripts/audit_research_conformance.py`
- `scripts/audit_research_contract.py`
- `data/factor_research/research/research_conformance_audit_2026-11-23.json`
- `data/factor_research/research/research_contract_audit_2026-11-24.json`
- `data/factor_research/research/research_contract_grandfather_2026-11-24.json`
- `data/factor_research/research/research_asset_ledger_2026-12-03_v80.json`

### 关键综合报告

- `data/factor_research/research/r425_research_synthesis_2026-11-22.md`
- `data/factor_research/research/r451_frontier_synthesis_2026-11-22.md`
- `data/factor_research/research/r459_factor_library_frontier_update_2026-11-22.md`
- `data/factor_research/research/r471_frontier_reconciliation_2026-11-22.md`
- `data/factor_research/research/r510_factor_library_frontier_consolidation_2026-11-22.md`
- `data/factor_research/research/r516_frontier_update_2026-11-22.md`
- `data/factor_research/research/r523_frontier_audit_2026-11-23.md`

### R499/R506 及状态/风险预算

- `data/factor_research/research/r499_weak_state_value_quality_tilt_2026-11-22.md`
- `data/factor_research/research/r499_weak_state_value_quality_tilt_2026-11-22.json`
- `data/factor_research/research/r505_r499_daily_entry_cap_2026-11-22.md`
- `data/factor_research/research/r506_r499_cap1_confirmation_2026-11-22.md`
- `data/factor_research/research/r506_r499_cap1_confirmation_2026-11-22.json`
- `data/factor_research/research/r507_cap1_weak_state_exposure_2026-11-22.md`
- `data/factor_research/research/r514_r506_dynamic_risk_budget_2026-11-22.md`
- `data/factor_research/research/r515_r506_risk_budget_correction_2026-11-22.md`
- `data/factor_research/research/r522_r506_fresh_start_year_audit_2026-11-23.md`
- `data/factor_research/research/r500_r499_recent_tail_attribution_2026-11-22.md`
- `data/factor_research/research/r503_r499_rolling_year_regime_confirmation_2026-11-22.md`
- `data/factor_research/research/r504_r499_recent_relative_failure_attribution_2026-11-22.md`

### PIT 与跨代比较

- `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r381_pit_data_audit.json`
- `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r381_result.md`
- `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r382_result.md`
- `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r385_result.md`
- `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r386_result.md`
- `data/factor_research/research/r524_cross_generation_evidence_reconciliation_2026-11-23.md`
- `data/factor_research/research/r525_unified_membership_generality_audit_2026-11-23.md`
- `data/factor_research/research/r526_unified_pit_bundle_manifest_2026-11-23.md`
- `data/factor_research/research/r526_manifest_metadata_amendment_2026-11-30.json`
- `data/factor_research/research/r527_unified_pit_family_comparison_2026-11-23.md`
- `data/factor_research/research/r527_unified_pit_family_comparison_2026-11-23.json`
- `data/factor_research/research/r528_membership_parity_correction_2026-11-23.md`
- `data/factor_research/research/r528_membership_parity_correction_2026-11-23.json`
- `scripts/research_r527_unified_pit_family_comparison.py`
- `scripts/research_r528_membership_parity_correction.py`
- `scripts/research_r499_weak_state_value_quality_tilt.py`
- `scripts/research_r506_r499_cap1_confirmation.py`
- `scripts/research_r514_r506_dynamic_risk_budget.py`
- `scripts/research_r515_r506_risk_budget_correction.py`

### 关键负知识与实现修复

- `data/factor_research/research/r401_regime_beta_2026-11-22.md`
- `data/factor_research/research/r404_bootstrap_2026-11-22.md`
- `data/factor_research/research/r406_state_drawdown_2026-11-22.md`
- `data/factor_research/research/r408_industry_cap_backtest_2026-11-22.md`
- `data/factor_research/research/r418_factor_admission_audit_2026-11-22.md`
- `data/factor_research/research/r427_dynamic_regime_weights_2026-11-22.md`
- `data/factor_research/research/r446_defensive_etf_rotation_2026-11-22.md`
- `data/factor_research/research/r447_defensive_etf_rotation_corrected_2026-11-22.md`
- `data/factor_research/research/r448_defensive_etf_allocation_2026-11-22.md`
- `data/factor_research/research/r460_emotion_macro_t1_condition_2026-11-22.md`
- `data/factor_research/research/r463_hold25_confirm_2026-11-22.md`
- `data/factor_research/research/r468_operating_efficiency_sleeve_2026-11-22.md`
- `data/factor_research/research/r469_operating_efficiency_attribution_2026-11-22.md`
- `data/factor_research/research/r479_hs300_benchmark_correction_2026-11-22.md`
- `data/factor_research/research/r489_decorrelated_subset_search_2026-11-22.md`
- `data/factor_research/research/r495_admitted_five_factor_tail_confirmation_2026-11-22.md`
- `data/factor_research/research/r496_admitted_five_factor_platform_2026-11-22.md`
- `data/factor_research/research/r519_macro_conditioning_2026-11-22.md`
- `data/factor_research/research/r521_industry_index_momentum_2026-11-23.md`

---

本报告只读完成；未修改仓库文件，未提交。
