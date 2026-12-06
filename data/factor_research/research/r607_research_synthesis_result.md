# R607 研究综合：正向资产、负知识与本地数据边界

> research_type=`derived_analysis_only`；conclusion=`diagnostic_only`。
> 本报告只读取 R576-R606 冻结结果，不重跑回测、不生成订单或生产配置。

## 结论

- 已读取并校验 53 个 result JSON，sidecar 与预注册绑定全部通过。
- 正向结论记录 14 条，负知识 37 条，诊断证据 2 条。
- 证据链 8 个环节、7 条上游绑定全部连续通过。
- **本地数据已穷尽**：日线、现有 ext/financial、宏观状态、参数、持有期、变换和数据修复范围内，没有变体改善 R578。
- **下一步是前向 OOS 监控**：R578 保持 `admitted_for_research`，等待独立前向窗口；补数据只在获得分钟/盘口/竞价/分析师/历史股本等新源后进行。

## 关键统计

| 指标 | 值 |
| --- | ---: |
| 已校验 result | 53 |
| 正向结论记录 | 14 |
| 负知识记录 | 37 |
| 诊断证据 | 2 |
| 负知识分类数 | 5 |
| 证据链长度 | 8 |
| ledger sequence（发布前） | 251 |

正向记录包含 6 个当前研究资产：R576、R577A、R578、R585、R595、R603；其余为证据控制、部分替代或已失效记录。

## 正向资产清单

| ID | 结论 | 当前状态 | 关键指标 | result hash |
| --- | --- | --- | --- | --- |
| R576 | admitted_for_research | retained_upstream_evidence_amended_by_r582 | pair_count=351, macro_count=27, finalist_count=116, max_abs_ic_diff=0.102225 | `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` |
| R577A | admitted_for_research | current_pair_universe_for_r578 | source_count=116, confirmed_count=73, rejected_finalist_count=43, pair_fdr_q_max=0.200000 | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` |
| R578 | admitted_for_research | current_core_research_candidate_forward_validation_pending | confirmed_pair_count=73, excess_hs300_annual=0.122335, recent_excess_hs300_annual=0.107578, recent_excess_hs300_total=0.110275, excess_sharpe=0.853047, max_drawdown_2x=-0.163800, stress_3x_excess_annual=0.115425, formal_evidence_all_passed=true, full_excess_hs300_total=0.649665 | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |
| R581-PC | admitted_for_research | audit_confirms_contamination_but_r578_unaffected | mainline_contamination_present=true, regime_contamination_present=true, r578_unaffected=true, data_mutation=false | `21830131068083fd8c594e775653f9ff3d1faaa882875d15cb0387d1acceb3e8` |
| R582 | watch_only | amendment_only_no_cascade_into_r577_r577a_r578 | passing_pairs_before=0, passing_pairs_after=6, source_bytes_unchanged=true, r578_confirmed_pair_count_73=true | `89ec5e464317a7784fb47072631bb2d57971830be2abb98ac9414d509f870fff` |
| R583-CASCADE | watch_only | cascade_not_required_r578_remains_73_pairs | cascade_required=false, r577_confirmed_count=0, r577a_confirmed_count=73, r578_pair_count=73 | `e5f940f20429fb6aa528a69f833622db340cd8bee15508e730097560fdc8add5` |
| R584A | watch_only | packaging_only_original_r584_remains_rejected | portfolio_metrics_changed=false, original_result_conclusion=rejected, original_result_sha256=5e2a479a1c82c2d8de7938fdd62cf8b9d27075abad743973a834507d9e3bc32a | `c982fb89d171b186c0452fbb7949059c9b15315abd02b3e3cf983df42fa32160` |
| R585 | admitted_for_research | candidate_pairs_only_portfolio_r586_rejected | candidate_count=6, confirmed_count=None, rejected_count=0, finalist_count=0, conditioner_count=None | `cccbaa05c9a110bff8c206b38f0ef1085972d55cf646e0a123a561a20fbeb53e` |
| R587A | admitted_for_research | invalidated_by_state_frame_amendment | candidate_count=None, confirmed_count=None, rejected_count=None, finalist_count=137, conditioner_count=13 | `ca389d1812d00043b2119092d4b2b87628860f54a0a41804a778d5ed69b93938` |
| R589 | admitted_for_research | partially_superseded_by_r595_oos | candidate_count=None, confirmed_count=59, rejected_count=45, finalist_count=59, conditioner_count=8 | `187a5397b635f4026f24e9ae723fe428ce188cca6ab84578247e0a11eb9b6fb9` |
| R594 | admitted_for_research | oos_rejected_by_r596 | candidate_count=None, confirmed_count=39, rejected_count=65, finalist_count=39, conditioner_count=8 | `f3140ba0eb2e66b8825d6536ff66e3916f8fa46043a34991023486e828eed5df` |
| R595 | admitted_for_research | conditioner_survivors_only_portfolio_r597_r598_rejected | candidate_count=59, confirmed_count=8, rejected_count=51, finalists_by_conditioner=ocf_debt=7, roe_latest=1, sign_reversal_pair_count=17 | `add4c5ba5413e67810f54cf71bfa3d97b1b2683e98b943f49bcb41fe1e79f857` |
| R601A | watch_only | packaging_only_original_r601_remains_rejected | portfolio_metrics_changed=false, original_result_conclusion=rejected, original_result_sha256=950b98a1a2f9bfdb3790de955cb0fd8cafdb1f4ea7647bddfb94c5f4813a81ed | `859928253adb42a09b5de35a09926f6925b5ab53a94673b6cca593519b995be8` |
| R603 | admitted_for_research | horizon_candidate_only_portfolio_r605_rejected | pair_count=702, confirmed_count=76, rejected_count=626, finalists_by_horizon=10=31, 20=45 | `337c4865b0af75cc42d1abc63d8ba18ddff0d36d8e12f4f350b8ebff3b695e4f` |

## 负知识分类

### IC 不显著（6）

- **R579**：7 个未测试价格因子均未通过 FDR、增量 IC 或验证稳定性，现有价格序列没有补出新 alpha。
- **R581**：19 个未测试因子无一同时通过覆盖、FDR、增量与验证门槛，覆盖率不足的财务字段也未能补位。
- **R583**：质押、存货和应收周转因子在 v3 数据上覆盖率和 FDR 不合格，没有最终候选。
- **R583A**：即使修复 v3 覆盖，三项周转因子仍未通过 FDR、增量与验证门槛。
- **R587C**：10 个新市场 conditioner 的 130 对测试无确认 pair，方向性 IC 差异在多重检验后消失。
- **R604**：三项现金流构成因子均未通过 FDR 与训练期增量门槛，现金流结构没有提供独立信号。

### OOS/确认失效（4）

- **R577**：R576 的 116 个候选在连续区块置换确认中全部降到 0，pair 显著性未能稳健复现。
- **R588**：扩展到 2026-12-02 后 R577A 的 73 对没有确认项，且 8 个宏观字段尾部缺失，窗口外稳健性失败。
- **R596**：R594 的 39 个新财务 conditioner pair 在严格 OOS 中确认 0 个，预筛选择未能迁移。
- **R606**：三个预注册变换均未通过训练增量与验证同号门槛，因子变换没有改善原信号。

### 组合层不迁移（7）

- **R584**：两项周转因子在 IC 已被拒后仍无法形成增量训练组合，组合层不迁移。
- **R586**：R585 六对候选的三种 sleeve 均被拒绝，pair 级统计证据不能转化为组合增量。
- **R590**：8 个财务 conditioner 的 59 对条件权重 sleeve 全部拒绝，训练期增量、FDR 与收益均不达门。
- **R597**：R595 仅存 8 对条件权重仍无法改善 stable7，训练增量收益为负或 q 不显著。
- **R598**：ocf_debt 7 对条件组合及 fallback 均被拒绝，OOS IC 存活不等于组合收益迁移。
- **R599**：null-aware 宏观投票未通过增量稳健性 gate，数据空值机制修正没有带来组合改善。
- **R602**：v5 宏观修复后 null-aware 组合仍无通过变体，修复数据管道本身不等于改善 R578。

### 数据缺口/口径缺陷（18）

- **R579-RF**：历史成分恢复可行性探针发现价格、复权和历史股本/工具主数据存在多处独立缺口。
- **R579-SB**：R578 的横截面是 r526 名单与 current-only K-line universe 的交集，存在幸存者偏差缺口。
- **R579-SB2**：幸存者偏差复审计修正了“逐日单调”表述，但历史缺失趋势与偏差披露仍然成立。
- **R579-WX**：R387 名单和所需字段止于 2026-11-05，无法把 11 个交易日延长包装为前向 OOS。
- **R579-WX2**：窗口延长复审计确认 11 个交易日只是近期覆盖，不是历史横截面完整或独立 OOS。
- **R579A**：K-line 完整性审计发现 2026-10-15 非交易日及 5 个全市场快照污染分区，不能直接用于研究。
- **R579A2**：K-line 完整性复审计确认 6 个已知污染分区，数据仍需修复后才能作为干净研究输入。
- **R579B**：26 个 ext 字段在最后分区停更，数据衰减使扩展字段无法继续支撑训练或前向检验。
- **R579B2**：扩展字段衰减复审计仍确认 26 个字段停更，未提供可用的本地重建结果。
- **R580-LA**：m1_m2_scissors_chg_1m 存成下一月差分，2150/2150 可解析样本含一个月前视。
- **R580-LA2**：前视复审计再次确认该 conditioner 为 next-month 差分，缺陷字段未进入 R578 但污染 R576。
- **R580-RP**：历史成分恢复计划确认价格与因子之外仍缺 instrument master 和股本历史，无法完成 PIT 恢复。
- **R580-RP2**：恢复计划 v2 仍受工具主数据和股本历史缺口约束，未形成可直接执行的数据修复。
- **R580-SF**：26 个陈旧字段受 45 天新鲜度过期、指数滞后和退役北向源约束，本地不可完整重建。
- **R580-SF2**：陈旧字段修复 v2 仍只能解释缺口，不能从现有本地数据恢复完整历史。
- **R581-LA**：R581 前视影响修订确认该 conditioner 缺陷会改变 R576 的 pair 计数，但不能直接改写冻结结果。
- **R587A_STATE_FRAME_AMENDMENT**：R587A 把 symbol×date 面板误作 date-level state frame，137 个 finalist 因口径缺陷全部失效。
- **R591**：官方 000300.SH 指数缺 2026-11-23 至 2026-12-02 的 8 个交易日，扩展窗口结论只能记为 data_gap。

### 参数不显著（2）

- **R601**：R578 参数网格的健康变体无法同时通过验证增量、默认对照与全期 3x 门槛，参数邻域不显著。
- **R605**：horizon 10/20 组合增强均未通过训练 FDR、增量收益或验证正超额，持有期变体不迁移。

## R578 组合当前证据链

| 环节 | 结论 | 上游绑定 | result hash | ledger record |
| --- | --- | --- | --- | --- |
| R576 | admitted_for_research | root | `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` | lr_e902c5fabda1260083b2f951 |
| R577 | rejected | bound `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` | `6fbc58f5096516e0b00a57be9fdb71d65172f9a6d708d05d40b3275f237681b2` | lr_af3f3c7684481328b32868c2 |
| R577A | admitted_for_research | bound `6fbc58f5096516e0b00a57be9fdb71d65172f9a6d708d05d40b3275f237681b2` | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` | lr_377a36fe04cc54752b906363 |
| R578 | admitted_for_research | bound `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` | lr_82873f848542b52ae373f29e |
| R592 | diagnostic_only | bound `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` | `2dbeb588b7ca6b856831350fcf41f2f2426318939923643fe8881a450aace50b` | lr_5529ac23d7f5ad0752fb24c3 |
| R593 | diagnostic_only | bound `2dbeb588b7ca6b856831350fcf41f2f2426318939923643fe8881a450aace50b` | `b2fa386a30eb39da9b704ab439f25426262747863a660d11e2e007cbea7b0bfd` | lr_678e9caa2dba0993794a337b |
| R599 | rejected | bound `b2fa386a30eb39da9b704ab439f25426262747863a660d11e2e007cbea7b0bfd` | `0c7c5e121e31a1f0020f66fd215aa6ea695758d17af4e2a2d880b09f28f715fe` | lr_7a7b0f468cfdadb4669318ea |
| R602 | rejected | bound `0c7c5e121e31a1f0020f66fd215aa6ea695758d17af4e2a2d880b09f28f715fe` | `4ca6d89e8661a547890c6c3dccd68728475fb950db53cf634fb7a5c24f12efb9` | lr_f6a7df369bdd958a9b550e93 |

证据链聚合哈希：`bf2b7bea7b55e4f5d2dfe02c0549ca74608390654183fe2f3ac53ecdc4aa34b3`。

## 研究空间穷尽性

### 已探索

- **new_factor**：R579, R581, R604, R606；no candidate passed the local multi-gate screen。
- **new_conditioner**：R587A, R587A_STATE_FRAME_AMENDMENT, R587C, R589, R590, R594, R595, R596, R597, R598；only narrow conditional IC survivors remained; portfolio transfer failed。
- **parameter_variants**：R601, R601A；no parameter-neighborhood variant improved the frozen R578 gate set。
- **signal_horizon**：R603, R605；horizon 10/20 produced statistical finalists but no passing portfolio enhancement。
- **data_repair**：R579A, R579A2, R579B, R579B2, R579-SB, R579-SB2, R579-WX, R579-WX2, R580-LA, R580-LA2, R580-SF, R580-SF2, R581-LA, R582, R591, R592, R599, R602；repairs explained or disclosed defects but did not improve R578。
- **factor_transform**：R606；all three transforms failed incremental and validation gates。
- **portfolio_construction**：R578, R584, R586, R590, R597, R598, R599, R602, R605；R578 remains the only admitted portfolio baseline; all tested enhancements failed。

### 未探索，且必须依赖新数据源

- **minute/full_minute**：事件时点、日内反转、成交微结构与更精确的成交约束是否提供增量 alpha；需要 完整分钟历史、PIT 成分和可审计的复权/成交口径。
- **depth5/orderbook**：盘口深度、买卖不平衡和冲击成本是否改善选股或执行；需要 连续五档快照历史及稳定的时间戳/单位契约。
- **auction**：集合竞价、开盘/收盘竞价的量价信息是否具有独立预测力；需要 竞价阶段逐笔或快照历史、正式发布时点与交易约束。
- **analyst_expectations**：分析师预期、修正和分歧度是否改善基本面条件信号；需要 带公告时间戳的 PIT 一致预期历史，防止未来信息泄漏。
- **historical_share_capital**：历史股本、换手和流通市值是否能修正横截面与交易容量；需要 公告日不晚于目标交易日的历史股本与工具主数据。

在 R576-R606 已使用的日线价格、当前可得的 ext/financial 字段、r526 PIT 名单、现有宏观状态、固定参数/持有期和已验证数据修复范围内，本地数据可支持的研究空间已穷尽；继续在同一数据上做变体重挖只会增加多重检验和过拟合。

## 下一步建议

- 决策：`freeze_local_search_forward_oos_monitor_and_require_new_data_for_reopen`。
- 立即动作：**前向 OOS 监控**，仅 shadow observation frozen R578；不生成订单或纸面目标。
- 新数据动作：**补数据后再研究**；优先分钟/全量分钟与竞价、五档盘口、分析师 PIT 预期、历史股本。
- 停止规则：不再在现有局部数据上新增 factor/conditioner/transform/parameter/horizon 变体。
- 前向 OOS 失效时停止 R578 扩展，不以新参数救援。

## 校验与边界

- source result sidecar：50 个有直接 ledger evidence ref；['R581-LA', 'R581-PC', 'R601A'] 个仅按冻结文件/侧车校验。
- source preregistration：53 个唯一预注册哈希。
- standard_validation：GBM=`not_applicable`，parameter_mc=`not_applicable`。

### Known limits

- R607 是 derived_analysis_only 综合，不生成新的收益路径、因子、参数或交易结论。
- R578 与扩展窗口诊断继承非 PIT 近期成分扩展和幸存者偏差限制，不能当作独立前向 OOS。
- 历史结果中的部分 runner 已被后续 packaging amendment 更新；R607 校验冻结 result/preregistration 哈希，不要求当前 runner 字节等于历史预注册。
- R581-LA、R581-PC、R601A 没有直接 research evidence ledger ref；本综合不补写历史台账。
- R579A/R579B 等审计只分类或解释数据问题，不修复底层数据，也不改写冻结结果。
- 本地数据已穷尽的边界仅适用于 R576-R606 已使用的数据与规则空间，不覆盖分钟、盘口、竞价、分析师和历史股本等新数据源。
