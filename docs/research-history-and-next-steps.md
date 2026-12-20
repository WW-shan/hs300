# HS300 研究全史与下一步路线

## 当前导航（2026-12-20 总收官检查点；覆盖下方历史快照）

- **2026-12-20 多轮持续研究总收官（ResearchLedger `#505`）**：详见 [2026-12-20 多轮持续研究总收官报告](research-audits/2026-12-20-multi-round-research-synthesis-and-frontier.md) 与 [Wave-1 结果汇总](research-audits/2026-12-20-r809-r812a-wave1-results.md)。本轮已完成底层 `alt_hs300_v9_sh_pit_2026_11_05` 数据修复（根治 `.SH` 历史 PIT 流通股本除权污染与非活跃日龙虎榜泄漏）、共享回测法定印花税时刻表接线，以及 `R809`、`R810`、`R811A`、`R812A`、`R813A`、`R814A` 共 **6 轮预注册研究（187 条正式回测路径 + 1 项元数据探针）**，`ResearchLedger` 推进至 **#505**（`sha256:ea6a979d8d4db0a80ec8164c96e995f54c90baf154c8510a3515a7cb872a5eea`），`TrialRegistry` 16 个正式试次家族全部闭环封账（`contract_errors = 0`，`unresolved = []`）。
- **固定 283 池（`current_constituent_research`）最新定格**：`R811A`/`R814A` 证明纯 `v9` PIT 流通股本修复（零新参数）使静态核心 `static13_cq_v9_pit` 全期 `2x` 净年化从 `16.42%` 跃升至 **`21.42%`**（官方全收益 `H00300` 超额 **`+19.41%/yr`**，Sharpe `1.398`，MDD **`-13.74%`**，`5x` 严苛成本 `19.18%`）；`strict_past_r775_v9_pit` 全期 `20.70%`（`validation` `19.31%`），`static13_cq_v9_pit + 0.05 * asset_turnover_ttm` 全期 `19.32%` 且在 `validation`（`16.79%`）与 `recent`（`11.30%`）双样本外窗口跑赢静态 `v9` 对照（BH-FDR `q = 0.0407`）。`R810` 股权激励公告配对率 `68.58% < 70.0%` 门槛，零回测试次诚实判为 `rejected`。
- **无幸存者偏差 422 股历史动态 HS300 PIT 池最新前沿（`R812A` / `R813A`）**：升级 `v9` 后动态全局对照 `dyn_v9_r714_global_p10_c3` 全期 `2x` 净年化达 **`17.04%`**（`H00300` 超额 `+13.48%/yr`，Sharpe `1.252`，MDD `-14.92%`）；严格过去 PIT 行业分散变体 **`dyn_v9_r714_global_pit_p15_c2`** 实现 **`15.38%/yr` 净收益、最浅回撤 `-12.35%`、最高 Calmar `1.246`，且 `2025–2026` 合并样本外超额对 `000300.SH`（`+7.01%`）与官方 `H00300`（`+1.77%`）双双转正**；半行业中性变体 **`dyn_v9_r714_half_neutral_pit_p15_c2`** 录得 **`15.76%/yr` 净收益、最高 `H00300` 信息比率 `0.772` 与 `-12.67%` 回撤**。法定历史印花税率（2023-08-28 前 `10bps`、后 `5bps`）年化影响仅 `-0.029%` 至 `-0.097%/yr`。
- **在线影子策略就绪与研究边界**：已交付自包含纯日 K 行业均衡质量影子策略 `data/strategies/paper_ready/paper_ready_hs300_sector_balanced_quality_v1.py`（`p15/c2` + 50/50 全局与行业内分位混合）。截至 `2026-11-05` 的本地历史样本挖掘已达帕累托完备边界，不再在同一历史样本上重复调参；维持 `active_version=null`，不自动建户、绑定或下单，后续唯一增量来自用户显式开启的真实未来交易日无订单前向影子观测。

### 早期检查点记录（2026-12-19 / 2026-12-20 法证快照）

- **修复后重放快照（#498/#499）**：[R807/R808 结果与方法边界](research-audits/2026-12-19-r807-r808-corrected-replay-results.md)已交付；R807 为 ledger #498、R808 为 #499，60/24 条路径，R714 fixed-283（`v8`）年化19.11%/MDD -15.59%；R808 原定义 R794 为25.50%/-14.04%，验证未确认，且仍保留全训练宏观中位数的已知前视（无前视修正版已由上方 R809/R814A 完成）。R806 的 `14,615 / 14,220` entry 差异已取证为 `preflight_r806_r630_signal_impact.py:425` 错误 patch instance 而非 static method 所致；提供 R613-D PIT `total_shares` 后，R802（#497）entry 计数 100% 匹配、经济信号漂移 0。详见[2026-12-20 法证审计](research-audits/2026-12-20-forensic-audit-and-architecture-remediation.md)。

- **2026-12-20 R806 取证更正**：此前 [R806 市值修正追加说明](research-audits/2026-12-19-r806-cap-filter-correction-amendment.md)报告的 entry 差异由无效 monkeypatch 产生，不是共享过滤带来的经济变化；准确判断见上方及[法证审计](research-audits/2026-12-20-forensic-audit-and-architecture-remediation.md)。修复后共享过滤的 fail-closed 行为与全局影响边界仍须以实际输入和对应测试为准。

> 本区是当前状态入口。以下历史章节保留其编写时状态，不因新证据改写；若出现“最高候选”“固定池已穷尽”“E2未完成”等旧描述，以本导航及最新审计为准。

- **项目全史**：R001–R399探索；R400–R527验证与PIT；R530–R578数据契约/宏观核心；R579–R651固定池及K6/K7；R652–R713负知识、财务/成交修复、贡献归因；R714–R795财务重放、核心消融、34项假设、负向再利用与收益风险前沿；R797–R801A补充历史价格、官方总收益基准、成分事件和幸存者偏差代理。17个原定阶段在当时证据范围内完成，但并不意味着所有经济机制已耗尽。
- **台账**：当前 ResearchLedger head 为 **#499**（sha256:c834a78b1e8922a81a83074f321d4f79694066ca8f41eccb982713352567d023）；R807 为 #498、R808 为 #499。R802 的 #497 是历史版本，不是当前 head。`active_version=null`；冻结记录不改写。
- **唯一研究对照定义**：R714修复财务口径后的R659A p10/c3，原固定283池；冻结2x年化19.11%、MDD −15.59%、Calmar 1.23。该收益在本轮末端结算修复前发布，R804C 同条件重放后保持不变。
- **最高冻结候选**：R794高向R775+资产周转率，24条路径，全期2x年化25.50%、MDD −14.04%、Calmar 1.82；训练入选但验证未确认。R775为23.01%/−14.34%/1.60，仍是其冻结定义的候选。R794原Markdown标题“低向”为勘误，JSON/公式/variant实际均为high；原始字节保留。R795规模低向已实际运行，训练未入选，不是未运行。
- **基准**：R798已完成官方H00300全收益指数核对，不能再写“官方总收益基准待补”。R801A固定池与历史全成员gross等权proxy相差约9.52pp/年；这是成员/缺价方法诊断，不得从R775/R794机械扣减，也不等价于动态成员策略重测。
- **已完成历史假设**：R779B真实首发日E2a价格延续已运行并关闭E2a/E2b同轴扩展；E3/E5仍需当时已公开的数值vintage而非公告日代理。A–F 34项有明确处置，但不能据此声称所有本地/未来经济机制不存在。
- **当前只读准备**：[R802覆盖预检](research-audits/2026-12-19-r802-coverage-preflight.md)和[设计](research-audits/2026-12-19-r802-dynamic-membership-recheck-design.md)已提交；422只历史成员包含139只当前固定池外扩展成员。随后[原283全轴评分复现与五截点实际引擎信号等价](research-audits/2026-12-19-r802-signal-equivalence-preflight.md)完成：R714/R775/R768/R769各七窗精确匹配，28阶段prefix和五截点entry/exit、顺序、分数、ID一致；主代理独立复跑与12项测试通过。批量轴1093日，不代表1093日实际引擎逐日全检；无收益、IC或正式回测。
- [R804C 影响测量](research-audits/2026-12-18-r804c-impact.md)已发布。修正后 R775 全期年化 16.742%，原 R775 和 R794 均有全训练阈值前视。
- [R802 动态成员结果](research-audits/2026-12-18-r802-dynamic-results.md)已发布。动态 R714 / 严格过去 R775 全期 2x 年化 12.652% / 13.704%，回撤 −18.208% / −14.450%。增强排序随池变化，仅保留观察。
- **模拟账户修复**：c3271038修复两个组合路径的期末倒置卖出；f999e8fd使未核验公司行动不改变股数/现金并阻止净值定版。相关专项/模块回归与最新前端构建通过，但公司行动缺登记/到账/上市/税款等来源，仍为pending而非完整结算；未建账户、未绑定、未生成订单、未激活策略。
- **研究优先级与边界**：固定283内相似参数网格边际价值低，不等于因子穷尽。已核对宏观修正、执行影响与动态成员，接下来核对模拟入口；R749修正现金流因子仅为有条件备选，先查定义与CQ/OCF独立性。首发财务数值vintage等只有来源实际可得且能证明新增信息时才继续。历史截止2026-11-05、无向前采集/定时/生产同步，active_version=null。


## R714–R762 阶段记录（2026-12-15 至 17）

[阶段 06 状态、处置、全库索引与历史证据核对](research-audits/2026-12-15-stage06-status-and-disposition.md)已完成；后续核心贡献与训练路径已由 R715/R716 交付。[R714 财务口径修复后的同条件重放](../data/factor_research/research/r714_financial_correction_replay_result.md)已发布至台账 #405。修复后的静态对照是唯一当前历史对照：2x 全期年化 19.11%、年化超额 18.79%、最大回撤 −15.59%。旧 19.20% 只保留为修复前参照。R710 仍训练入选但验证未确认，R711–R713 训练未入选。[阶段 02 财务选期](research-audits/2026-12-15-financial-period-order.md)、[阶段 03 季度口径](research-audits/2026-12-15-financial-ttm.md)和[阶段 04 台账分段](research-audits/2026-12-15-ledger-segments.md)均已完成；R749 已完成 R604 自有算法的 283 股配对并发布至台账 #440；旧 301 股拒绝结论仍只适用于旧实现，修正候选的 IC/收益尚未重测。

[R715 核心贡献](research-audits/2026-12-15-r715-core-ablation-results.md)在 R714 当前对照上完成 17 个变体、204 条路径。撤销买卖价差、股息率、低融券和波动率波动等会明显减少收益；撤销 40 日低特质波动全期多赚 1.56 个百分点并收窄回撤，但训练方向相反。关闭现金质量使全期少赚 2.56 个百分点且回撤加深；组合残差与 `ocf_ni` 相关 0.9996，低应计主要提供部分风险缓释。
[R716 训练路径归因](research-audits/2026-12-15-r716-training-path-results.md)已发布至台账 #407。R712 仅 6 笔新增和 6 笔剔除，连续训练仍少 6.61pp；R713 68 笔替换造成 15.11pp 路径差。R710 验证仍未确认，R711 保留风险互补线索，R691/R694 不因旧全期改善直接迁移。R717 已测试行业盈利改善广度 A1（台账 #408）：覆盖 89.44%，训练平均超额差 −1.52pp、复合差 −6.13pp，未入选；全期小幅多赚但验证和近期落后。R718B（台账 #409）显示 A1 与现金质量残差全期相关仅 0.058、与行业动量低至中等负相关，但与核心 Top20 原始排名重合 93.9%。暂不扩展 A2/A3，优先查重并设计 A4/A5。 R719（台账 #410）测试 A4 经营现金流改善广度，训练平均超额差 −1.14pp、复合差 −4.36pp，未入选；下一步只研究 A5 的独立经济机制，A6 另作基本面与价格联合假设。 R720（台账 #411）测试 A5 同行盈利改善与个股背离，训练平均超额差 −2.92pp、复合差 −8.65pp，未入选；A1/A4/A5 均未通过训练，A2/A3 暂停，下一步研究 F 组交易行为联合信息。 R721（台账 #412）测试 A6 盈利改善与行业价格背离，训练平均超额差 −2.14pp、复合差 −6.75pp，未入选；A 组暂停，下一步进入 B 组盈利改善加速度。 R722（台账 #413）测试 B1 营业利润改善加速度，训练入选但验证未确认；全期收益低于对照且回撤更深，下一步评估 B2 现金流加速度。 R723（台账 #414）测试 B2 经营现金流改善加速度，训练平均超额差 +0.36pp 但复合差 −0.05pp，未入选；下一步只检查 B3/B4 的独立字段。 R724（台账 #415）测试 B3 营业利润率改善加速度，训练平均超额差 −0.92pp、复合差 −4.39pp，未入选；下一步检查 B4 同步改善。 R725（台账 #416）测试 B4 盈利与现金流同步改善，训练入选但验证未确认，全期落后；B1/B4 均未确认，进入 C 组。 R726（台账 #417）测试 C1 券商关注增加与融资买盘下降，训练入选但验证未确认；全期收益下降、回撤收窄，下一步检查 C3。 R727（台账 #418）测试 C3 机构关注增加与股价滞后，训练入选但验证未确认，全期仍落后；C1/C3 都未确认，下一步核对重叠与 C4。 R728A（台账 #419）显示 C1 与 C3 日均相关 0.9999，不能作为两个独立证据；下一步只检查 C4 的评级与成交额机制。 R729（台账 #420）测试 C4 评级改善与成交额背离，训练平均超额差 −1.88pp、复合差 −5.93pp，未入选；C 组暂停，下一步进入 D 组股东结构。 R730（台账 #421）测试 D1 股东集中度变化，训练平均超额差 −0.28pp、复合差 −1.98pp，未入选；下一步检查 D2/D3。 R731（台账 #422）测试 D2 前十大股东内部持股分布变化，训练入选但验证未确认；下一步检查 D3。 R732 因冻结语义错配未运行；R732A 因编排函数查找错误未运行；R732B（台账 #423）修正后测试 D3 留存股东持股数量变化：训练三折与对照选股完全相同、训练未入选，全期 2x 年化 20.41%、最大回撤 −13.67%仅作探索性线索，验证期落后；下一步检查 D4 新进入股东持股规模。 R733（台账 #424）测试 D4 新进入股东持股规模：训练平均年化超额差 −0.25pp、复合差 +0.03pp，训练未入选；全期收益低于对照但回撤更浅，验证期落后；下一步检查 D5 退出股东持仓规模。 R734（台账 #425）测试 D5 退出股东持仓规模：训练平均年化超额差 −0.37pp、复合差 −0.31pp，训练未入选；全期收益和回撤均弱于对照；下一步检查 D6 股东稳定性与集中度联合变化。 R735（台账 #426）测试 D6 股东稳定性与集中度联合变化：训练平均年化超额差 +0.87pp、复合差 +2.66pp，训练入选但验证未确认；全期收益略低于对照、回撤接近；D 组已完成，下一步转向 F 组交易行为与基本面联合因子。 R736A（台账 #427）测试 F1 盈利改善与低成交拥挤：训练平均年化超额差约 0、复合差 −1.04pp，训练未入选；全期收益和回撤均弱于对照，下一步检查 F2 盈利改善与短期回撤联合信号。 R737（台账 #428）测试 F2 盈利改善与短期回撤：训练平均年化超额差 +0.46pp、复合差 +0.54pp，训练入选但验证未确认；全期收益和回撤均弱于对照，下一步检查 F3 高盈利质量与行业领涨联合信号。 R738A（台账 #429）测试 F3 盈利质量与行业领涨：训练平均年化超额差 +0.13pp、复合差 −0.12pp，训练未入选；全期收益和回撤均弱于对照，下一步检查 F4 低融资拥挤与价格突破联合信号。 R739（台账 #430）测试 F4 低融资拥挤与价格突破：训练平均年化超额差 −0.26pp、复合差 −1.31pp，训练未入选；全期收益和回撤均弱于对照，下一步检查 F5 盈利反转与成交额扩张联合信号。 R740（台账 #431）测试 F5 盈利改善与成交额扩张：训练平均年化超额差 +1.09pp、复合差 +3.82pp，训练入选但验证未确认；全期收益略低于对照但回撤明显收窄，下一步检查 F6 行业景气与个股相对弱势联合信号。 R741（台账 #432）测试 F6 行业相对领涨与个股相对弱势：训练平均年化超额差 +0.33pp、复合差 +0.14pp，训练入选但验证未确认；全期收益低于对照、回撤略浅，F 组六项假设已完成，下一步进入组合层面的收益增强与高收益进攻研究。 R742（台账 #433）测试 F5 与 F6 等权组合暴露（固定总权重 0.10）：训练平均年化超额差 +1.74pp、复合差 +4.75pp，训练入选但验证未确认；全期收益低于对照、回撤略深，下一步继续研究组合收益来源和权重分配，不直接晋级。 R743（台账 #434）测试依据训练期增量强度的 F5/F6 3:1 固定组合（总权重 0.10）：训练平均年化超额差 +1.73pp、复合差 +5.84pp，训练入选但验证未确认；全期 2x 年化 20.12%、回撤 −12.78%，但验证期仍落后，下一步继续做收益来源和权重稳健性研究，不直接晋级。 R744（台账 #435）测试 E1 盈利改善与近期价格反应差：训练平均年化超额差 +0.46pp、复合差 +0.54pp，训练入选但验证未确认；全期收益和回撤略弱于对照，下一步检查 E2 公告后价格延续的公告日期可算性。 E2 公告日期可算性复核显示本地日期不是可信首发公告时点，E2/E3/E5 暂不可计算；R745（台账 #436）测试 E4 财务改善与相对行业表现落后：训练平均年化超额差 +0.48pp、复合差 +0.65pp，训练入选但验证未确认；全期收益低于对照、回撤接近，下一步检查 E4 与 E1 的重叠并在组合研究中保留可复用线索。 E2 公告日期可算性复核显示本地日期不是可信首发公告时点，E2/E3/E5 暂不可计算；下一步检查 E4 财务改善与相对行业表现落后。 R746C（台账 #438）显示 E1/E4 彼此相关 0.99997、Top20 重合 99.4%，不能作为两个独立因子；它们与核心 Top20 重合约 94%，下一步停止重复叠加 E1/E4，优先做独立机制和组合风险互补研究。 R747（台账 #439）测试 R711 与 F5 固定风险互补组合（总权重 0.15）：训练平均年化超额差 +0.53pp、复合差 −0.14pp，训练未入选；全期收益低于对照、回撤接近，下一步停止堆叠组合权重，转入独立候选和收益来源复核。 R749（台账 #440）在冻结 283 股上完成 R604 私有 TTM/报告期与共享语义的数值和可见时点配对；前两项各 26,424 个股票日发生数值/空值变化、OCFPS 为 2,171 个，独立参考与便携复跑均通过。R714 当前链不调用该私有算法或三项因子，因此不因 R749 重放；本轮没有 IC、收益或因子晋升结论。 R750（台账 #441）按冻结方案运行 B5/B6 共 36 条正式路径：B5 训练平均年化超额差和复合差均为零、未入选；B6 训练平均年化超额差 +0.0529pp、复合差 +0.1849pp、训练入选但 validation 年化超额仍为 −15.26% 且增量为零，未确认。B5 full 2x 年化 19.27%、回撤 −15.44%，B6 full 2x 年化 18.99%、回撤 −15.56%，对照为 19.11%、−15.59%；不据此调权或晋级。 R751（台账 #442）在严格相邻月份与次交易日可见的 C2 新定义上运行 24 条路径：训练平均年化超额差 −1.2191pp、复合差 −3.8108pp，训练未入选；full 2x 年化 16.83%、回撤 −14.43%，对照 19.11%、−15.59%，保留为历史负知识。 R752（台账 #443）运行 C5 机构留存与低融资买盘拥挤 24 条路径：训练平均增量年化超额 +0.1572pp、复合差 −0.2408pp，训练未入选；full 2x 年化 17.54%、回撤 −15.96%，对照 19.11%、−15.59%，保留为历史负知识。 R753（台账 #444）比较两个训练贡献固定核心权重结构：两项正贡献增权在训练/全期均弱于基准；股东环比降权 full 回撤收窄但训练与验证收益下降，均不替代 R714 等权。
R713 在修正静态对照上复核低应计残差，训练两项增量均为负，保留 v10 定义，停止追加暴露。

[六项旧因子复核](research-audits/2026-12-15-six-factor-review.md)已补登 R691、R694 至研究集 v15。R708 已由 R710 重测，R683 已由 R713 复核。

R712 券商持续覆盖度高向 0.05 未入选，已归档到研究集 v14。2x 训练年化超额差均值 +0.2136 个百分点，复合收益差 −0.0409 个百分点。全期年化少 0.88 个百分点，回撤收窄 0.72 个百分点。

R711 股东稳定性高向 0.05 未入选，定义已归档到研究集 v13。全期 2x 回撤收窄 2.13 个百分点，年化少 0.94 个百分点。保留降风险线索，收益增强仍以 R710 静态组为对照。

后续实验统一采用 [R714 修复财务口径后的静态对照](../data/factor_research/research/r714_financial_correction_replay_result.md)。关闭宏观开关，保留 13 项核心、现金质量残差和 p10/c3。全期两倍成本年化 19.11%，对沪深 300 年化超额 18.79%，最大回撤 −15.59%。R710 修正开盘顺序后的 19.20% 保留为修复前历史参照；低向融资流量仍训练入选、验证未确认，保留研究集 v12 定义。

早期研究对照是 R657A K7、R659A p10/c3 与 R673A 复原的等权执行。固定当前 283 只，历史截至 2026-11-05，存在幸存者与选择偏差。其全期 2x 年化收益 22.17%、最大回撤 −13.21%。复查沪深 300 收益日期后，2025 验证窗 K7 年化超额应按实际持仓收益日计为 −9.57%，旧区间口径为 −4.90%；下文仍引用的旧验证数值仅代表冻结研究原始口径，不能当成日期对齐后的基线。

R683 低应计保留观察，验证未确认。[R690–R694](research-audits/2026-12-14-r690-r694-results.md) 的成交额韧性和行业领涨参与度改善了全期收益与回撤，训练增量为负。R695–R699 仍未找到能增加训练期组合收益的新信号。[R700–R703](research-audits/2026-12-14-r700-r703-results.md) 和 [R704–R706](research-audits/2026-12-14-r704-r706-results.md) 显示，排序可以解释部分成交差异。R705、R706 全期平均盈亏比高于 K7，但胜率和利润因子下降，回撤加深。R700、R702、R705、R706 的训练平均年化超额差和复合收益差均为负，四项已归档至研究集 v11。观察版本仍为 v4，评分不变。

[R707](../data/factor_research/research/r707_macro_timing_result.md) 把全训练中位数换成信号日前最近 252 个有限观测的中位数，432/649 天的候选集合改变。旧 K7 保留为历史参照。[R708](../data/factor_research/research/r708_margin_flow_result.md) 固定两组同时关闭宏观开关，在静态回退组合上加入低向月末融资买入占比，训练复合收益差 −0.0309 个百分点，未入选。定义已归档到研究集 v12，观察评分仍为 v4。

[R709](../data/factor_research/research/r709_opening_capacity_result.md) 确认开盘买入使用了盘中卖出释放的现金和名额。R708 连续训练两组分别涉及 6 天和 7 天。旧结果只能解释原撮合顺序下的历史表现。撮合修正和同条件复测见文末 R710。

以下第 1–9 节保留 2026-12-04 的历史判断。其“只剩 R578”及前向安排已失效，后续按[现行规范](research-standard.md)只做本地历史研究。

> 性质：只读研究史收敛 + 路线建议。本文不产生新收益结论，不启用任何策略/因子版本，不生成订单或纸面目标。
> 证据基线：`main` @ `bbc5aec6`；研究结果 57 个；全量后端测试 6910 passed / 7 skipped / 1 xfailed。
> 审计来源：6 份只读审计报告已持久化到 [`docs/research-audits/2026-12-04/`](research-audits/2026-12-04/README.md)（含 SHA-256 sidecar 与索引），原始位置 `/tmp/sdd-reports/2026-12-04/` 为临时目录可能已失效。结论以主代理独立实测为准，冲突处见该 README。

---

## 1. 一句话结论

**项目已经用 578 轮研究证明：现有 258 个因子 + 现有历史样本，无法再通过"换门禁、换权重、换窗口、换子集"挖出可用的独立 alpha。**
剩下的唯一高价值动作不是继续挖因子，而是**让 R578 接受真正的新数据检验**。

---

## 2. 全历史五阶段（每一阶段的真实产出）

| 阶段 | 轮次 | 真正产出 | 主要失败原因 |
| --- | --- | --- | --- |
| 一、探索期 | R001–R399 | 低风险/小市值/低成交额、双袖风险平价、质量×行业相对强度等**候选** | 幸存者偏差、集中度、成本、近期失效、复现失败（R131 于 R264/R265 退役） |
| 二、严格验证期 | R400–R527 | 因子库前沿、五腿/八腿家族、R499/R506 状态切换 | 全部 test/recent bootstrap p05 为负；轮动/风险预算/状态门控整体为负知识 |
| 三、PIT 重建期 | R524–R528 | 冻结统一 PIT 输入包（4 文件 / 1414 session） | R527「同名单」声明被 R528 判为**无效历史对照**；行业仍无 publication vintage |
| 四、合同化期 | R530–R574 | 研究合同、试验注册表、标准验证套件、formal evidence guard | 19 个 project_formal 中 15 个 rejected、4 个 watch_only |
| 五、宏观门控期 | R575–R578 | **唯一 admitted_for_research 的组合线（R578）** | R577 严格块置换 0 confirmed；R577A 是同一样本门禁修订，非独立 OOS |

### 关键历史反转（必须记住，避免重犯）

1. **R527 → R528**：R527 声称两家族用同一份日名单，实际 five-leg 未按日名单执行，被判无效。**哈希匹配 ≠ 结论有效。**
2. **R397**：持有期 20/30/40 未生效（`holding_days` 被 `max_hold_days` override 覆盖）；R398 已改用正确参数。
3. **R398 → R399**：基准从 `000001.SH` 改为 `000300.SH`；17/25 正超额只是诊断计数，不是 OOS。
4. **R458 → R460**：同月状态映射存在前视，修正后通过数为 0；R458 数值只能作为负知识。
5. **R125**：Polars `unique` 不保序导致 holder 因子时间错位，污染 R98/R112/R113 结论。

---

## 3. [历史归档] 当前唯一活着的候选线：R578

**结论**：`admitted_for_research`（14/14 门禁通过，真实 `run_with_evidence` + `require_formal_evidence`）

| 指标 | 值 |
| --- | ---: |
| 全样本年化超额 vs HS300 | +12.23% |
| 近期年化超额 | +10.76% |
| 验证期年化超额 | **-0.68%**（在 -2% 噪声下限内） |
| 超额 Sharpe（代理） | 0.853 |
| 3x 压力年化超额 | +11.54% |
| NW 单侧 p | 0.0391 |
| 静态等权对照 | 全样本年化超额 +7.93% / 近期 +7.56% / 验证期 **-16.32%** |

**必须同时披露的四个限制**（来自结果文件 `known_limits`）：

1. 预冻结工程 smoke test 已观察条件/静态、等权/波动目标的聚合指标 → 不是盲测。
2. R577A 的 73 个 pair 来自**同一样本** → R578 不是独立样本外。
3. 宏观状态持续性 + 年度频率 capture 代理 → 非日度 tracking error。
4. GBM 只验证风险机制，不证明真实 alpha：R578 的 GBM 合成诊断中，2x/3x/5x 的 **median excess 分别为 -5.11% / -6.46% / -9.13%**，即合成行情下该组合并不产生正超额。

**次级变体未通过**：`conditional_vol14` 全样本年化 7.97%，低于 8% 超额门槛。

### 3.1 结构性退化（2026-12-04 主代理实测，此前未记录）

R578 的宏观门控依赖 18 个宏观字段，其中 **7 个最后非空日停在 2026-10-16**（`ah_premium_chg_1m`、`ah_premium_z`、`hs300_turnover_z`、`margin_safety_z`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`shibor_tightness_z`），在 2026-11-05 之后非空行数为 0。另有 3 个 `idio_vol_*` 因子停在 2026-11-20。

**对 73 个确认 pair 的影响：32 个（44%）依赖已停更的宏观输入，13 个因子中 11 个受影响。**

| 因子 | 依赖停更宏观的 pair 占比 |
| --- | ---: |
| `lhb_event_count_20d_low` | 3/3 = **100%** |
| `vol_of_vol_60d_low` | 4/5 = 80% |
| `dividend_yield` | 3/5 = 60% |
| `short_ratio_low` | 4/7 = 57% |
| `cs_spread_60d` | 4/8 = 50% |
| `vol_of_vol_20d_low` | 4/8 = 50% |
| `fund_holding_ratio_low` | 3/7 = 43% |
| `idio_vol_60d_low` | 2/6 = 33% |
| `idio_vol_40d_low` / `idio_vol_20d_low` | 2/7 = 29% |
| `holder_top10_share_chg_yoy` | 1/4 = 25% |
| `holder_top10_share_chg_qoq` / `lhb_inst_net_buy_ratio_20d` | 0% |

**活跃因子数的实际分布**（`build_score_panel()` 产出的 `active_factor_count`，1414 个交易日）：

| 窗口 | 交易日 | 均值 | 中位数 | 最小 | 最大 | n<4 的天数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train (2022-05-05…2024-12-31) | 649 | 7.02 | 7.0 | 1 | 13 | 111 |
| validation (2025-01-01…2025-10-13) | 186 | **3.07** | **2.0** | 1 | 9 | 121 |
| recent (2025-10-14…2026-11-05) | 258 | **4.10** | **3.0** | 1 | 8 | 143 |

**退化时间线**：最后一次 `n>=6` 是 2026-09-09，最后一次 `n>=4` 是 2026-09-23；2026-10 起稳定在 3，2026-11 只有 2–3。

**这意味着 R578 的「近期 +10.76% 超额」是在门控已基本失效（2–3 个因子）的状态下取得的，不能解读为门控机制在起作用。**

### 3.2 前向复验在结构上被锁死

`build_score_panel()` 产出的面板 `date_max = 2026-11-05`，**11-05 之后 0 行**。根因是它通过 `research_r547_incremental_factor_screen._load_membership()` 读取冻结的 `r526_unified_pit_bundle_window/daily_snapshots.parquet`，其 `query_date` 最大值就是 2026-11-05。

结论：**「等 30 个新交易日」不足以让 R578 获得前向证据。** 必须先补齐两件事：
1. 日度 HS300 成员名单需扩展到 2026-11-05 之后（`data/hs300/current_members.json` 只是当前快照，无日度历史）；
2. 7 个停更宏观输入需恢复到可用日期，或将前向起点限定在数据完整之后。

---

## 4. 为什么"继续挖因子"是死路（本次审计的核心发现）

### 4.1 目录里的 30 个"未测"财务因子不是新因子

`library_manifest_2026-12-03_v2.json` 中有 30 个 `catalog_only` + `stock_cross_sectional` + `future_data_status=clear` 的因子。逐个追溯 Git 与结果文件后确认：

- 其中 24 个是财务类（`accrual`、`roe_latest`、`pb_latest`、`ocf_ni`、`debt_ratio_latest` 等，PIT `verified`）；
- **全部已在 R102–R574 的旧轮次中被检验过**（`pb_latest` 出现在 131 个文件、`debt_ratio_latest` 111 个、`ocf_debt` 116 个、`ocf_ni` 99 个；`net_margin_stability_8q_low` 虽未出现在 R569–R575 的单因子轮次，但 R568 已以 `cf_r568_net_margin_stability_8q` 复合形式检验并 `rejected`）；
- 只有 R569–R574 的 6 个因子（`cash_buffer_improvement_yoy`、`net_debt_to_equity_improvement_yoy`、`cash_to_liabilities_latest`、`roa_ttm`、`ep_latest`、`operating_margin_ttm`）在当前统一口径下被单独重跑，全部 `rejected`。

**结论：把 `catalog_only` 当作"未测因子"是错误的进度叙事。**

### 4.2 R575 已穷尽扩展表

- 80 个未测扩展字段：33 个股票级实际检验（0 finalist）、42 个市场级转入 R576、5 个竞价字段等待 40 日审计窗；
- 高 raw-IC 的 `idio_vol_60d/20d_low`、`cs_spread_60d` 与 stable7 相关 0.64–0.79，无独立增量；
- `holder_net_buy_count_90d` / `holder_net_buy_ratio_90d` 显著**反增量**（q=0.0021/0.0202）→ 负知识；
- 11 个候选因覆盖率不足列为数据缺口（`goodwill_ratio_low`、`insider_*`、`sga_ratio_4q_*` 等）。

### 4.3 R577 的严格检验给出了否定的独立确认

对 R576 的 116 对做 block permutation（block=5，1000 次），**pair+macro 双重门禁下 0 confirmed**。R577A 改用 pair-level BH 得到 73/116，但那是对同一冻结 p 值的**门禁口径修订**，不是新证据。**73 个确认中有 36 个的 `block_perm_p > 0.05`**（block p 中位数 0.050、pair q 中位数 0.153），因此不能把「73 个确认」表述为 5% 显著性的独立确认。

---

## 5. 硬阻塞（任何新研究都会撞上）

| 阻塞 | 事实 | 来源 |
| --- | --- | --- |
| 严格 PIT = 0 | 17 个资产中 10 个 `reconstruction_proxy`、7 个 `declared`、0 个 `strict_pit` | `research_data_manifest_2026-12-03_v7.json` |
| 历史成员非 vintage | CSIndex 带日期 URL 返回 404；本地成员仅有 query/update 日期 | `pit_source_availability_probe_2026-12-03.json` |
| 行业无发布时点 | 申万表只有 `effective_date` | 同上 |
| 财务缺重述 vintage | 只有公告日 + 法定截止日 fallback + T+1 | 同上 |
| 北向净买额已退役 | 2024-08-16 起为空，禁止补零/前向填充 | `northbound_source_retirement_2026-12-03.json` |
| 竞价样本 1/40 | 只有 `date=2026-12-03` 一个分区，5 个字段 `audit_failed` | `latest_ext_auction_scan_summary.json` |
| 行业快照陈旧 | THS 快照停在 2026-10-16，缺 Fuyao Key | 治理基线 §10.8 |
| 无 active 版本 | `core_v1`/`multi_dimension_v1` 均 `watch`，`active_version=null` | `sets/*/head.json` |
| ~~legacy 正式证据仅部分绑定~~ **已修复** | 19 个 legacy `project_formal` 结果内部共 **632** 个唯一 run_id（局部求和；全局去重 **617**）；2026-12-03 amendment 只绑定 19 个。**2026-12-04 补绑完成**（`legacy_formal_manifest_binding_completion_amendment_2026-12-04.json`）：598 个 run 全部绑定 manifest 哈希，实测 598/598 匹配、零交集、`bound ∪ new == 617`。617 个 manifest 全部含 `config_sha256`/`reproducibility_sha256`/`execution_timing=passed`/`lookahead=passed`/`persistence=saved` | 两个 amendment + 主代理实测 |

---

## 6. 下一步路线（按"能否产生新证据"排序）

### P0 — 修复 R578 的数据前提（这是当前真正的瓶颈，不是"等交易日"）

**常见误判**：以为只要再等 11 个交易日（`MIN_NEW_TRADING_DAYS=30`，现有 19 个新分区）就能验证 R578。**实测证明这是错的**，见 §3.2：
- 评分面板在 2026-11-05 之后产出 0 行（成员名单冻结）；
- 7 个宏观输入自 2026-10-16 起为空，44% 的 pair 依赖它们；
- 即使补齐数据，2026-10 之后活跃因子也只有 3 个。

**因此 P0 的正确顺序是：**

1. **先补数据前提**（不改动 R578 冻结定义）：
   - 日度 HS300 成员名单扩展到 2026-11-05 之后；
   - 7 个停更宏观输入恢复到可用日期，或明确将前向起点限定在数据完整之后。
2. **再做披露式前向复验**：用**原冻结参数**在新窗口上跑一次（`derived_analysis_only`，不参与选参）；
3. 复验结果无论正负都作为 R578 的前向证据写入新 amendment，不改原结果字节。

**在 P0-1 完成前，任何"R578 前向验证"都只能是同样本重跑，不产生新证据。**

### P0.5 — R558 cash-safety：唯一不需要新外部数据源、但需新增前向实现的候选（需用户决策）

实测确认 R558 **不受** R578 的两个锁死点影响（详见
`docs/superpowers/specs/2026-12-04-r578-forward-prerequisite-design.md` §3A）：

- `data/strategies/ai/ai_hs300_cash_safety_v14.py` 是**真实策略文件**，不是 runner 内部评分；
  只用单复合因子 `uf_r550_cash_safety_rank`，不触及 `factor_rank_research` 的 `_MAX_FACTORS=8` 上限；
- 9 个成分在**研究面板与历史回测路径**中全部可用（扩展字段最后非空日 2026-12-02），
  **完全不依赖那 7 个停更宏观字段**；但**实时/前向路径的 `kline_daily_enriched` 只有 15 列
  （纯价量），缺 7 财务 + 3 扩展 + `total_shares` 共 11 列**（§3A.14），
  因此「成分可用」不等于「前向链路可取到这些列」；
- 实时引擎 `_hs300_membership_frame()` 把当前名单 `effective_date` 设为 `1900-01-01`，
  对所有交易日生效，**不需要日度成员历史**（代价：整段用当前成分，有幸存者偏差）；
- `StrategyEngine` 实测：`load_errors()` 为空、`research_only=True`、
  R558 冻结参数正确解析（`entry_score=80` / `top_rank=30` / `max_industry_positions=2` / `exit_score=40`）。

**两条路径必须严格区分（2026-12-04 实测）**：

- **历史回测路径完全可运行**：`StrategyDependencyResolver._resolve_matrix_native()` 对 R558 返回
  `fundamental_columns` = 7 个财务列、`ext_columns` = 3 个扩展列、`instrument_columns` 含 `total_shares`、
  `warmup_bars=121`、`full_feature_fallback=False`。R557C/R558/R559 的研究结果正是走这条路径。
- **实时/前向路径不可运行**：`data/kline_daily_enriched` 只有 15 列（纯价量），
  缺 7 财务 + 3 扩展 + `total_shares`，`matrix_feature()` 会抛 `unsupported matrix feature: accrual`；
  叠加 paper 闸门 L134/L158 拒绝与 guardian 无档案。

**guardian 与 paper 闸门 2 是同一根本问题（2026-12-04 实测）**：
`guardian_runtime.py::_evaluate_windows()`（L530-544）构造 `StrategyBacktestConfig` 时
**不传 `position_sizing` / `position_policy`**，而这两个字段的默认值是 `'equal'` / `None`。
因此即使 guardian 的 30 日数据门槛满足，R558 也会以 `equal` 仓位运行，
而不是其结论所依赖的 `up_vol_target_14`。`walkforward_stream` / `optimize_robust_stream`
同样如此（`_OPT_BT_FIELDS` 含 `position_sizing` 但不含 `position_policy`）。

**结论**：所有非历史回测路径都无法承载 `up_vol_target_14`。任何用 `equal` 仓位跑出的前向结果
都**不能**称为 R558 的验证，必须作为新研究版本单独预注册。
唯一同时接受 `research_only` 与 `position_policy` 的入口是
`api/backtest.py::strategy_run()`（历史回测，不产生纸面目标）。

因此「R558 可历史回测」不等于「R558 可前向运行」——现有研究结论全部来自历史回测，
不构成任何前向证据。因子链在 DSL 层可解析（需用 `load_runtime_registry()`；
用 `load_into_registry()` 会因扩展列未同步而注册失败，是错误入口导致的假象）。

**不得夸大的状态**：R558 原始结论 `watch_only`；excess gate amendment 在核心+防御口径通过，
但 **validation 超额 -21.39%**；R559（同一策略的 T-1 门控）已 `rejected`；R558 是 post-R557 参数搜索，
**不是独立样本**。

**重大修正（2026-12-04 实测）**：R558 具备**数据前提**，但**不具备现有 paper 链路的运行前提**。
`backend/app/custom/paper_execution/snapshot.py::make_snapshot()` 有 5 道闸门，R558 被 2 道拒绝：

1. L134 `s.meta.get("research_only")` → R558 为 `True` → 拒绝；
2. L158 `raw.get("position_policy")` → R558 用 `position_sizing="policy"` + `position_policy="up_vol_target_14"` → 拒绝。

**关键点：即使把 `research_only` 翻转为 `false`，闸门 2 仍会拒绝它**，因为 paper 只支持
`equal` / `score_weight`；若强行改成 `equal`，得到的是**另一个策略**，不是 R558 的验证。
guardian 链路同样不可用：`data/user_data/strategy_guardian/` 不存在、`guardian/runs` 为空，
且 `plan_new_data_window()` 对基线 2026-11-05 与 2026-11-20 均返回 `None`（分别差 11 天与 22 天）。

**需你决策**：启动 R558 前向验证需要**新增实现**（不是配置开关）——新增一条能承载
`research_only` + 波动目标仓位的研究用前向链路，或接受「改成 equal 仓位」作为**新研究版本**
（不得声称是 R558 的验证）。详见 `docs/superpowers/specs/2026-12-04-r578-forward-prerequisite-design.md` §3A.8–3A.9。

### P1 — R578 的前向可运行化（需用户决策）

R578 的评分在研究 runner 内部构造（`scripts/research_r578_macro_gated_portfolio.py::build_score_panel`），**不是** `backend/app/strategy` 中可被 API/前端调用的策略。
要让 R578 可前向运行，最小改动是把它接到既有 `research_only` 策略入口，而不是新建框架。**这需要你决定是否允许把 R578 转为可前向运行的研究策略草稿。**

### P2 — 竞价因子：等待，不催熟

需要 40 个真实有效日。当前 1/40。禁止回填、禁止复制首日数据、禁止降低门槛。预计需约 39 个新交易日。

### P3 — 数据治理（长期，但不阻塞 P0）

- THS 行业快照刷新需要 `fuyao_api_key`（用户侧凭据决策，不索取密钥）；
- 严格 PIT 无法从当前公开源达成，已在探针文件中明确记录 → **不要再为此投入研究轮次**。

### 明确不做（只会重复历史）

- ❌ 在 2022-05-05..2026-11-05 这段样本上再换门禁/权重/窗口/子集；
- ❌ 把 `catalog_only` 当作"未测因子"再跑一轮增量筛选；
- ❌ 把 R577A 的 73 个 pair 当作独立发现；
- ❌ 用 R578 的 runner 证据声称"已有可前向运行的生产策略"。

---

## 7. 本次审计发现的证据链缺陷（需 amendment，不可改原结果字节）

| # | 缺陷 | 实测证据 | 建议处置 |
| --- | --- | --- | --- |
| 1 | **R578 结果内部自相矛盾**：`metrics.design.standard_validation.gbm.status = "planned"`，但 `metrics.standard_validation.gbm.status = "complete"`（100 路径、4 情景、beta 0/0.7、成本 2/3/5、约束 `errors=[]`） | `r578_macro_gated_portfolio_result.json` | 新增 amendment 记录 design 文字与实际回执的差异；以 `metrics.standard_validation` 与 PNG sidecar 为准 |
| 2 | **R575 lineage 不闭合**：`design.baseline` 声明 "stable7 rank-percentile composite from R547"，但 `source_result_hashes` 只有 2 项，指向 R543 与 R530，**不含 R547**（R547 实际 SHA-256 为 `16d8e02c680f8cd25d1d21cd701416d4dfd357f44172f7330ba1e4e138325195`） | `r575_untapped_incremental_screen_result.json` vs `r547_incremental_factor_screen_result.json` | 新增 amendment 补绑 R547 哈希；不改 R575 原字节 |
| 3 | **R552C 分类异常**：声明 `research_type = "statistical_screen"`，但携带 `formal_evidence`（run_id `a4d397a561`、persistence/lookahead/execution_timing 均 passed）与 `selected_full/selected_validation/selected_recent` 组合收益 | `r552c_cash_safety_parameter_mc_result.json` | 新增声明 amendment 明确其口径；不得自动升格为 `project_formal` |
| 4 | **legacy 正式证据仅部分绑定**：19 个 legacy `project_formal` 结果内部共 632 个唯一 run_id（局部求和；全局去重 617），amendment 只绑定 19 个（每结果 1 个顶层 run），其余 613（局部）/ 598（全局）status-only | `legacy_formal_manifest_binding_amendment_2026-12-03.json`（`scope=legacy_project_formal_manifest_binding`、19 行）+ 主代理实测 | 明确披露为已知限制；如需完整复核，需新增逐 run 绑定 amendment |

> 处置原则（`docs/research-standard.md` §4）：历史结果不可原地改写。以上全部只能新增带日期的 amendment，并引用原结果哈希。

### 7.1 已完成（2026-12-04，提交 `65ed9222`）

| # | 缺陷 | 处置 | amendment 文件 |
| --- | --- | --- | --- |
| 1 | R578 design GBM 状态矛盾 | ✅ 已发布 | `r578_standard_validation_status_amendment_2026-12-04.json`（`c74b0f9d…`） |
| 2 | R575 baseline 未绑定 R547 哈希 | ✅ 已发布 | `r575_baseline_lineage_amendment_2026-12-04.json`（`ee819b29…`） |
| 3 | R552C 类型声明异常 | ✅ 已发布 | `r552c_research_type_declaration_amendment_2026-12-04.json`（`9111a7b6…`） |
| 4 | legacy 正式证据仅部分绑定 | ✅ 已发布（提交 `d9cdd819`） | `legacy_formal_manifest_binding_completion_amendment_2026-12-04.json`（`5e0a23e3…`）补绑剩余 **598** 个 run，使 617 个 legacy run 全部可哈希核验；每行含 `manifest_sha256`/`config_sha256`/`reproducibility_sha256`/config 窗口与成本/`result_research_ids`。实测：598 个哈希全部匹配、与原 19 个零交集、无重复、`bound ∪ new == 617`、`result_research_ids` 零错。台账 seq 199 |
| 5 | **R578 null 票语义与声明矛盾（代码级）** | ⏸ 仅披露 | `build_score_panel()` 用 `fill_null(0.0)` + 分母 `len(factor_pairs)`，把 null 宏观票计为 0；而 `support_fraction()` 与预注册 `state_rule` 都声明「null 不计票」。实测：17 个交易日有 null 宏观、124 个 factor-day 数值不同、**38 个 active 状态会翻转**、15 天活跃因子数不同；train/validation **零差异**，差异全在 recent 最后 12 天（声明语义均值 4.2248 vs 已发布 4.0969）。**amendment 不能修代码**，按声明语义重算必须是新研究版本。详见 `docs/superpowers/specs/2026-12-04-r578-forward-prerequisite-design.md` §3B |

三个 amendment 均已独立验证：sidecar 哈希与格式、`original.sha256` 与真实文件一致、
每个字段值与真实结果文件逐项匹配（R578 的 10 个 GBM 回执字段全部 match；
R575 的 `baseline_members_match = true` 与实测一致）。合同审计 0 errors、hygiene 0 修复、
研究回归 64 passed。原结论全部保留，`active_version` 仍为 null。

---

## 8. 治理基线修正（本次实测）

| 项目 | 旧文档值 | 实测值 |
| --- | ---: | ---: |
| 研究结果文件数 | 56 | **57** |
| `project_formal` 结果数 | 19 | **20** |
| `admitted_for_research` | 4 | **5** |
| 合同审计 contract-valid | 55 | **56** |
| 关闭 trial family | 4 | **9** |
| 资产台账 keep | 547 | **548** |
| trial 记录总数 | 144 | **159**（75 registered / 63 result / 12 aborted / 9 family_closed） |
| 后端全量测试 | 6844 passed | **6910 passed / 7 skipped / 1 xfailed** |
| PNG 研究图 | 28 | **30** |

四项治理审计（合同 / conformance / 资产 / hygiene）本轮实跑：0 errors、0 invalid、0 sidecar 修复、legacy orphans 21 条已记录。

---

## 9. 两份审计报告的 11 条建议处置状态（2026-12-04 核实）

早期（R001–R399）与中期（R400–R527）审计共提出 11 条建议。主代理逐条独立核实后，
其中 4 条已在本轮前段完成（见 §7.1），其余 7 条状态如下。

| # | 建议 | 状态 | 证据 |
| --- | --- | --- | --- |
| 1 | R385/R386 只做前向纸面验证，不做参数再优化 | **已过时** | R385/R386 均为 `candidate_for_paper_trading_review`；R387 `decision.blind_test_claim_supported=false`（11 天只是数据新鲜度观察）；R388 `attribution_complete_no_decision`。R528 用同一 bundle 重跑两家族后 `winner=null`，R578 才是当前唯一活线 |
| 2 | R221/R232/R257 保留为「财务质量血缘 + 集中度负知识」 | **仍待办** | 32 个证据文件仍在 `data/strategies/ai/.iterations/.../evidence/`；R530–R575 未直接覆盖这 3 轮的集中度负知识 |
| 3 | 旧轮次按类型补充分类，勿把 legacy `service_run` 混入 current formal chain | **已解决** | `legacy_backtest_disposition_2026-11-24.json`：190 条 = 166 `deleted_after_no_retained_reference_audit` + 24 `keep_and_normalize`；`service_run=120`、`run_with_evidence=0`。v80 台账 `project_chain_with_formal_evidence=104`，`method` 明确「静态库存…不是重跑结果」 |
| 4 | 先冻结一份真正的 strict PIT bundle | **仍待办（已探明不可得）** | `pit_source_availability_probe_2026-12-03.json`：`strict_pit_asset_count=0`、`status=strict_pit_not_available_from_current_public_sources`。manifest v7 的 17 个资产 = 10 `reconstruction_proxy` + 7 `declared` |
| 5 | 在同一 bundle 上用同一 runner/成本/窗口重跑 hold30 与 five_leg | **已解决** | R528 已做（`decision.status=r528_unified_pit_family_comparison_complete`）；结论 `winner=null`、`point_estimate_leader=five_leg`，R527 的 membership parity 声明被 invalidate |
| 6 | 保留真正未观察的前向 OOS；关闭每个 trial family | **部分解决** | family 关闭已制度化：159 条 trial 记录中 9 条 `family_closed`、`registry_epoch=2026-11-30`、历史结果明确排除在 FDR scope 外。**但前向 OOS 仍缺失**：R578/R558 都不是独立 OOS |
| 7 | 把「统计信号」与「组合尾部」拆开 | **已解决** | R452 `admitted_candidates=['value_quality','value_quality_safety']` 但 `no_promotion`；R457 `weight_stability_admitted_no_portfolio_promotion`；R532 稳定性门、R543 stable IC subset 延续该分层 |

### 9.1 三条「仍待办」的真实含义

1. **#2（R221/R232/R257 财务质量血缘）**：这 3 轮的集中度负知识尚未汇总进当前研究文档。
   它们不构成新研究任务（结论是负知识），但应作为「不要再用同一历史样本做权重/止盈/持有期救火」
   的显式记录，避免后续轮次重复踩坑。

#### 9.1.1 R221/R232/R257 的集中度负知识（避免重复踩坑）

- **R221（`r221_sga_nonfin_quality.json`）**：D1/D2 + G1–G8 全过，全样本年化 2.14%、Sharpe 0.206、MDD -32.97%；但 `r237_r221_stress.json` 的 `all_pass=false`，4×/3× 最差年化 **-10.21%**、MDD **-40.74%**。
- **R232（`r232_sga_ocf_gm_composite.json`）**：`all_pass=false`，仅 G1=false，全样本年化 1.63%、Sharpe 0.1852、MDD -43.27%；`r241_r232_concentration.json` 的 C2/C3/C4 全为 false，`top1_net_share=0.893262`（89.33%）、`top3_net_share=2.225416`（222.54%）、`top5_net_share=3.180744`（318.07%）。
- **R257（`r257_quality_relative_strength.json`）**：D1–D4/I1–I2/G1–G9 通过，但 C2/C3/C4 全为 false，全样本年化 13.03%、Sharpe 0.6676、MDD -22.85%，top1/top3/top5 净收益占比 27.95%/64.08%/94.43%。
- **与 §4.1 的关系**：`library_manifest_2026-12-03_v2.json` 中 §4.1 所列的 24 个 `catalog_only` 财务因子**不包含** `sga_ratio_4q_low`、`research_composite_sga_ocf_gm_trend`、`quality_relative_strength_min_rank` 这三条复合线；R575 只重筛了组件 `sga_ratio_4q_low`（覆盖率 64.54%、增量 IC **+0.001165**、q 0.581）、`gross_margin_yoy_improvement_q`（覆盖率 66.25%、增量 IC **-0.000625**、q 0.603）、`ocf_margin_4q`（覆盖率 80.73%、增量 IC **+0.001498**、q 0.856），**没有重做 R221/R232/R257 的组合**。
- **行动含义**：这 3 轮的失败模式是**集中度与成本压力**，不是因子无预测性；因此后续若要重启财务质量线，必须先写清集中度与成本门槛，而不是在同一历史样本上做权重/止盈/持有期救火。

2. **#4（strict PIT）**：**已探明当前公开源不可得**（`decision` 明确「Do not upgrade any historical
   asset to strict_pit」）。因此这不是可执行的待办，而是需要外部数据采购的决策项 —— 见 §6 P3。
3. **#6（前向 OOS）**：trial family 关闭机制已完成，但**真正的未观察前向 OOS 仍不存在**。
   这与 §6 P0/P0.5 是同一件事：R578 数据前提锁死、R558 链路前提锁死，两条线都无法产生前向 OOS。

> 本节结论的完整核实报告已持久化到 [`docs/research-audits/2026-12-04/audit_recommendations_status.md`](research-audits/2026-12-04/audit_recommendations_status.md)（含逐条证据路径与数字）。

---

## 2026-12-04 至 12-09 从 R578 到固定池路线（R579–R651）

- R584 财务周转组合与 R604 现金流构成统计筛查均无入选者。R625 发现 R578 没有绑定原始价格树。R626D 用当时快照重验未通过旧准入，不能把两次绝对收益直接比较。
- R630 从当时 300 只成分中取 297 只有行情、283 只达到覆盖要求的股票。静态和条件等权均未通过旧规则，此后固定样本用于同口径诊断，不声称还原历史成分。
- R644–R649C 研究盈利收益率门控、现金质量与训练分折选参。R651 将 K6/w1.5 作为观察组合，2x 全期年化 19.22%、最大回撤 −19.90%。后续 K7 使用同一路线。

## 2026-12-09 增量检查点（R652–R655）

R652A 完成 12 个旧因子变体处置，R653A 完成高收益风险预算网格，R654 完成 96 条 EP 残差/混合正式历史回测。结论是：EP raw 仍是训练期首选；EP residual 保留正交化候选，cash-quality 0.10 仅保留状态化观察。R655 状态化设计及 12/12 基座曲线复用通过，但执行适配器链未收敛，未发布状态因子结果，不再继续后缀堆叠。完整摘要见 `docs/research-audits/2026-12-09-r652-r655-research-checkpoint.md`。

### 2026-12-10 R656A 状态化只读归因

R655G 的 36 条 orphan manifests 已做只读归因并与 R653A base 对比。低成交额、Merton、组合三个状态变体的全窗 2x 收益和回撤均劣于 base，训练选择仍为 `base_ref`；状态化因子只保留为 `state_tested_not_promoted`。正式 envelope 与合同已发布，`active_version=null`。

### 2026-12-10 R657 因子库与预注册计划

将 R652A `cash_quality_residual_w0p25` 登记为 `research_ep_gated_v1@v2` 的 watch/research-only 候选，保留 v1 不修改。下一轮只测试 K6/w1.5 上 cash-quality 0.10/0.25 的增量，复用 R645 K6 与 R652A K7+cash0.25 各 12 条，总证据 48 条、新增 24 条；不扩状态与大参数网格。

### 2026-12-10 R657A K6/K7 cash-quality 高收益结果

R657A 新增 24 条、复用 24 条，共 48 条正式证据。K7 cash0.25 被 train Pareto 选中，full 2x 年化收益 22.17%、超额 21.89%、MDD -13.21%、excess Sharpe 1.35；K6 cash0.25 为 21.45% / 21.16% / -15.24% / 1.297。两者 validation 年化超额约 -4.9%，只作为风险披露；不激活、不生成订单，继续 watch/research-only。

### 2026-12-10 R658 高收益归因

6 次确定性 replay 全部匹配 R657A。K6/K7 cash-quality 0.25 全窗收益集中度较低，但 validation 的交易集中度明显升高，且两套候选自 2025 年末开始的回撤到截止日仍未恢复。K7 仍为高收益首选，K6 为平衡替代；不晋升、不激活。

### 2026-12-10 R659A 执行风险预算

R659A 新增 36 条、复用 12 条正式证据。p15/c3 在 train 选中且按旧容差确认（按现行验证双正标准未确认）：full 2x 年化 20.32%、超额 20.02%、MDD -12.36%，validation 超额 -0.95%；p10/c3 仍是 22.17% 的高收益首选。执行预算降低集中度并改善 validation，但牺牲约 1.85pp 年化收益，已登记为 `research_ep_gated_v1@v3` watch 候选。v3 字节保持不变；当前 watch head 为 `@v4`，仅修复 resolver 注册路径后成员定义指纹的合规差异（`uf_cash_quality` 成员指纹 `4c5ee632…` → `70fea9fc…`），因子 ID、方向、权重、状态、研究证据和结论均未改变，`active_version=null`。

### 2026-12-10 R660 执行预算归因

p15/c3 通过持仓数增加显著降低单票集中度、改善 validation，并使 full 最差回撤在 66 个交易日内恢复；但 full 年化收益下降 1.85pp、excess Sharpe 略降。因此 p10/c3 仍是绝对收益首选，p15/c3 保留为条件 watch，不晋升。

### 2026-12-10 R661/R661A 全库增量统计筛选

首版 R661 经独立复核发现 5 个 P1：2 个可物化涨停计数因子被误判不可计算、`coverage_limited` 被后续处置覆盖、已 `statistical_pass` 的存货周转同比改善被重复当作新轴、5 日前瞻标签未按 `label_end` purge、posthoc state 标签语义不清。原 R661 字节保持冻结并发布 invalidation amendment，不得用于 R662；修正版 R661A 重新预注册、运行和发布。

R661A 对 library manifest 全部 258 个因子逐一处置，固定 R657A `K7 cash-quality 0.25` prepared score 为基线控制变量，并以 `label_end <= window_end` purge 跨窗口 5 日标签。最终处置：`already_tested_component=45`、`coverage_limited=11`、`direct_candidate=1`、`inverse_candidate=1`、`state_candidate=120`（仅 posthoc 负知识）、`redundant=2`、`not_computable=5`、`weak_diagnostic=73`。5 个不可计算因子均为只有截止日后 `2026-12-03` 分区、无历史 prefix 的竞价字段。

R662 统计候选最多 3 个，按 train-only partial NW t 排序，并披露 validation/recent：

| 候选 | 方向 | train partial NW t | validation partial IC | recent partial IC | 处置 |
| --- | --- | ---: | ---: | ---: | --- |
| `ext_alt_hs300_margin_chg_1m_low` | high | 2.32 | -0.77% | +1.04% | direct candidate；validation 负值仅披露，不参与回选 |
| `ext_alt_hs300_industry_mom_20d` | low（反向） | 2.03 | -1.36% | -1.22% | inverse candidate；high 原始方向 train partial t 为负，反向仅由 train 决定 |
| `inventory_growth_minus_cogs_growth` | low | 1.89 | -0.01% | +1.70% | coverage_limited=63.39%；不得填零，旧组合负知识保留 |

`inventory_growth_minus_cogs_growth` 并非从未做过组合测试：R468 的 operating-efficiency sleeve 在该历史配置下已拒绝。R661A 仅说明它在**当前 K7 cash-quality 0.25 基线**下仍值得一次固定小权重/残差增量检验，不等于推翻 R468；也不把它包装成全新信息轴。

R661A 的 prior-component provenance 另有 label-only amendment；原 result/Markdown/Runner 字节不改。静态 asset ledger 只保留 runner/strategy/factor 代码清单；prereg/result/Markdown 的权威证据和 R661 → R661A 替代关系记录在 ResearchLedger。

R661A Markdown 的 “Lookahead all pass=true” 只表示候选/已选路线的数据完整性检查通过；全库仍有 60 个 `future_data_status=unknown`，它们只作统计披露、不得进入 R662 candidate。不得把该布尔值解释为 258 个因子全部 clear。

R661 失效关系已写入独立 ResearchLedger 记录（`supersedes_record_id=lr_29ae…`，replacement=`lr_80e1…`），R662 读取时应以修订链而非原 `admitted_for_research` 字符串为准。R661A 另有 label-only amendment 修正 35 个 prior-component provenance（25 个 R632B weak/reject/candidate + 10 个 baseline/core），以及 auction-scan 输入绑定，证明 5 个不可计算字段只有 cutoff 后 `2026-12-03` 分区。上述 amendment 均不改原 result/Markdown 字节。

auction amendment 的 `auction_timeseries_tree_sha256` 使用显式规则 `sha256(join(sorted(relative_path:file_sha256), "\n"))`，同时保留单分区文件 SHA；它不是 R630 prepared matrix 的另一种 tree hash，不能混用。

`inventory_turnover_improvement_yoy` 的 manifest `incremental_status=statistical_pass`，属于已确认增量组件；R661A 保持其 `coverage_limited` 主处置但不把它当作新 R662 轴。`amihud_20d` 同样作为 prior component 排除。R661A 只表示值得进入 R662 做固定小权重/残差组合增量测试，不是收益、执行或 active 结论；`active_version=null`，无订单、纸面目标和生产启用。


### 2026-12-11 R662/R662R5 增量因子组合恢复结果

R662 原计划对 R661A 的三个 train-only 候选做固定小权重组合检验：margin 原始/残差、industry 反向原始/残差、inventory 反向原始/残差、available-candidate raw blend。84 条原始 manifest 已生成并有 `persistence=saved`、`lookahead=passed`、`execution_timing=passed`，但报告渲染先后发生 `run_budget`、typed config、缺失 replay metrics、依赖绑定与恢复预算语义问题。各失败字节和预注册均保留为不可变负知识，R662R5 只恢复发布，不修改原 runner 或结果。

R662R5 完成 84 条原 manifest replay + 12 条 base replay；84 条仅核对原摘要和成交数（manifest 不含原曲线），12 条 base 另核对原曲线 SHA。所有检查通过；本轮新增正式回测 0，恢复发布证据 96 条，ResearchLedger 记录 `lr_4d3c4cded3c537607500df21`，结果 SHA-256 `5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3`。

| 变体（full 2x） | 年化收益 | 年化超额 | 相对 K7 基准年化超额 | MDD | 超额 Sharpe | validation 超额 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| K7 cash-quality 0.25 p10/c3 base | 22.17% | 21.89% | 0 | -13.21% | 1.351 | -4.90% |
| margin raw 0.10 | 21.89% | 21.60% | -0.29pp | -15.49% | 1.305 | -10.49% |
| margin residual 0.10 | 21.54% | 21.25% | -0.63pp | -15.12% | 1.297 | -10.49% |
| industry raw low 0.10 | 19.97% | 19.66% | -2.23pp | -11.45% | 1.241 | +0.24% |
| industry residual low 0.10 | 19.48% | 19.17% | -2.72pp | -13.08% | 1.238 | +0.85% |
| inventory raw low 0.10 | 21.77% | 21.48% | -0.40pp | -15.80% | 1.335 | -5.81% |
| inventory residual low 0.10 | 21.36% | 21.07% | -0.82pp | -18.26% | 1.304 | -5.81% |
| available-candidate blend | 20.93% | 20.64% | -1.25pp | -15.68% | 1.284 | -1.53% |

train-only 选中 `margin_raw_w0p10`，但 validation 比基准少 5.59pp，未确认且不回选；train 增量 NW/BH 也仅诊断，不能证明独立增量。行业反向的较低 MDD 和 validation 正值只作平衡候选披露，不以牺牲收益换取晋升；inventory 仍为 coverage_limited，禁止填零。所有变体均未删除、未设月度盈利或单一 MDD 硬门禁，`active_version=null`，无订单、纸面目标或生产启用。行业当前快照回填和固定当前 283 只成分的限制继续有效。

工程复核另发现旧资产台账的三条 attribution 行将文本中的 `run_with_evidence` 误当真实调用。旧 v176–v179 保留，v180 依据 conformance 的实际 `formal_run_with_evidence=false` 修正并连续两次生成一致；不改变回测结果。

下一轮不再重复调这三条轴，而以 R661A 的全库处置为输入，在独立信息轴内按 train-only 方向固定少量直接/反向/残差/行业内增量候选，再验证收益—风险补偿；详情见 `docs/superpowers/plans/2026-12-11-r663-factor-reuse-and-incremental-validation.md`。

### 2026-12-11 R663/R663A/R663B → R663C 因子复用恢复结果

R663 原 runner 在正式网格前的 base sample 缺 start/end；R663A 完成 84 条候选正式回测和 12 条 base replay，但在汇总 recent/3x `excess_sharpe=None` 时执行 `float(None)` 而失败。R663B 冻结后真实 base replay 又暴露原 manifest 的旧评分字段不在恢复矩阵；其预注册与失败 attempt 均保留，未执行完整 `--run`。R663C 是相同冻结科学设计的最后恢复轮，不根据结果重选轴或参数。

R663C 对 96 条原 manifest 全部确定性 replay 通过：84 个候选核对原摘要、成交数和 prepared 签名；12 个 base 另核对已发布曲线 SHA。恢复轮新增正式回测 0，ResearchLedger 为 `lr_0b3763a54a8bced4c1490d6e`，结果 SHA-256 为 `0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297`。

| full 2x 变体 | 年化收益 | 年化超额 | 相对基准年化超额 | MDD | 超额 Sharpe |
| --- | ---: | ---: | ---: | ---: | ---: |
| K7 cash-quality base | 22.17% | 21.89% | 0 | -13.21% | 1.351 |
| volume raw low 0.05 | 20.28% | 19.98% | -1.91pp | -13.01% | 1.253 |
| volume residual low 0.05 | 21.82% | 21.53% | -0.35pp | -11.76% | 1.344 |
| beta asymmetry raw low 0.05 | 19.38% | 19.07% | -2.82pp | -13.58% | 1.213 |
| beta asymmetry residual low 0.05 | 19.61% | 19.30% | -2.59pp | -15.97% | 1.213 |
| holder raw low 0.05 | 21.46% | 21.17% | -0.72pp | -12.90% | 1.315 |
| holder residual low 0.05 | 19.56% | 19.25% | -2.64pp | -12.20% | 1.178 |
| blend | 18.90% | 18.58% | -3.31pp | -13.52% | 1.151 |

train 没有满足全部增量收益/最低增量 Sharpe 条件的前沿点，因此 `selected_variant=null`，validation `not_run` 且不回选。beta raw 的 train 平均和复合增量收益为正，但最低折内增量 Sharpe 为负，不能因此晋升；其他变体也不因单月或单期回撤被机械删除。volume residual 和 holder raw 的全窗增量较小，保留为成本后负知识与将来状态/残差审计材料；recent/3x 缺超额 Sharpe 保持 null，不填零。所有变体均为 research-only，`active_version=null`，无订单、纸面目标或生产启用。

下一轮计划见 `docs/superpowers/plans/2026-12-11-r664-independent-factor-increment.md`：优先审计价格延迟、波动状态和核心利润占比三个非基线轴。它们仅是由既有统计结果得到的研究候选，尚无本轮组合收益结论；先验证定义、方向、覆盖和重复性，再冻结与回测。若波动状态与 R663 量趋势轴重复性不可接受，将缩小为两个独立候选，不为跑满网格而保留同轴包装。

结果 `gate_results.published_evidence_records=96` 表示发布记录所引用的恢复证据数，不是 R663C 新增正式证据；其 `new_formal_run_count=0`、每条 `formal_evidence` 均指向 R663A/R659A 的原 manifest。该说明不改已发布 JSON/Markdown 字节。

### 2026-12-11 R664 候选审计与因子集预注册准备（尚未回测）

R664 从 R661A 的未选/弱候选继续复用研究资产，但不再把“未占用轴”和“同轴复核”混为一谈。固定候选为 `ext_alt_hs300_price_delay_60d`（low）、`payables_to_cogs_ttm`（low）和 `core_earnings_ratio`（high）。前两项是未占用轴；core-earnings 与已测 `uf_core_earnings_quality` 底层公式相同，仅作同轴 weak 组合复核，不能宣称新 alpha 或第三独立轴。R209 high-delay、R634A weak、R393/R429/R431 统计先验均保留为非阻断披露。

已注册 `research_ep_gated_v1@v7`，parent=v4；三候选均为 research-only/watch，raw/residual 单轴名义预算 0.05，available-candidate raw blend 总预算 0.10。v1–v6 字节、watch head v4、active=null 与旧 ledger 均未改变。price-delay 的扩展因子 resolver 必须在正确 data root 下显式物化注册，不能与 catalog/manifest 指纹混用；三条候选的独立 resolver 交叉核验一致。

计划保持 R659A p10/c3 执行和 R657A K7 cash-quality 0.25 prepared baseline；如进入正式执行，将生成 7 个新变体 × 12 = 84 条新正式历史回测，并精确 replay 12 条 base。该预算不同于 R663C 恢复轮的“新增 0”。完成前必须验证 candidate sample、null 不填零、prepared 签名、正式 manifest 和三张标准参数图的真实附件/ledger 绑定。预注册已按当前 runner SHA-256 `764a4e6df16f8c9aa2eddd239e942775448e23c5056897ec279267c506fe8ed9` 冻结；真实 preflight 已通过，但仍没有收益结果、active 版本、订单或生产启用，不联网采集、不向前同步、不新增定时任务。

详见 `docs/superpowers/plans/2026-12-11-r664-independent-factor-increment.md`、`docs/research-audits/2026-12-11-r664-candidate-binding.md` 和 `docs/research-audits/2026-12-11-r664-controller-review.md`。

### 2026-12-11 R664/R664A/R664B 三候选增量结果与下一阶段转向

R664 的 84 条新正式历史回测及 12 条 base 精确复放均已完成；原 runner 在发布前 Markdown 预算键处失败，R664A 在 96 条只读恢复复放后又在布尔聚合处失败。两条不可变 attempt 均已保存并推送。R664B 仅修复报告组装，不改变 R664 的候选、评分、执行参数或 R664A 已冻结的 train-only 收益—风险 Pareto 选择协议；最终发布 `r664b_factor_reuse_result.json` SHA-256 `dba0728b16cc80e379c137d0eb6f9d8da7cf1bc0ff16ba6901305f39013263e5`，96 条 replay 全部精确，ResearchLedger 为 `lr_8b4e74da77380e066a33ff3f`，active=null，无订单或生产启用。

**结果不是“因子绝对收益都差”，而是相对既有高收益 K7 基线没有增量。** 基线 full 2x 年化收益 22.17%、年化超额 21.89%、MDD -13.21%、盈亏比 1.622、profit factor 2.606。price-delay raw/residual 年化 19.46%/20.25%，core-earnings 两者均为 21.57%，payables raw/residual 为 18.38%/19.62%，blend 为 20.55%；全部低于基线。train F1/F2/F3 的七个候选均同时为非正平均增量超额、非正 compounded incremental return 和负 min incremental Sharpe，因此无 eligible、`selected_variant=null`；validation 不作赢家确认，也没有回选参数。core-earnings 相对基线 full 年化超额仅 -0.61pp，但 MDD 扩至 -15.25%，validation 超额 -5.60%，不足以替代基线；payables 的负增量更大。它们保留为负知识/状态化候选，不删除，不凭单月、最低 MDD 或 bootstrap 一票否决；当前证据也不支持立刻把同一组合负增量机械反向再包装成 alpha。

R664A 预冻结审查发现的 return-only Pareto 潜在漏选、增量指标 null 崩溃、validation 未确认标签和真实 0 排序问题已在 R664A 纯函数及合成边界测试中修正；R664B 的最终选择没有赢家并非沿用旧 return-only 过滤造成。恢复轮新增正式回测为 0，所有新正式身份属于 R664，不能重复计为 R664A/R664B 新证据。

**下一阶段不再继续股票横截面 0.05/0.10、残差、blend 轮换。** R661A 的 258 因子与后续 R662–R664 已覆盖最后一批可测试轴；同轴包装没有创造新信息。优先考虑 R665 单一市场状态统计筛选：`ext_alt_hs300_credit_spread_5y_low` 只作为市场级风险状态，不冒充选股 alpha。必须先审查 PIT/vintage、T-1 rolling 状态、覆盖、ERP/成交额控制与陈旧度；若采用，仅固定过去 252 交易日中位数状态，先对既有 K7/R659A 曲线做 train-only 条件收益统计，validation/recent 只披露。只有训练期存在经控制变量和成本仍值得研究的风险补偿，才另预注册一个固定 `state_gate_0p5` 组合诊断，不搜索阈值或权重。ETF 份额 1 个月变化仅列第二优先级，需先控制换手/成交额；若状态轴也不能提供增量，则转回 K7 高收益候选的归因与独立确认，而非继续堆叠后缀。

所有后续工作仍只使用截至 2026-11-05 的本地历史数据，不向前采集、不联网同步、不新增定时任务。现有固定当前成分有幸存者偏差；任何 diagnostic/统计结果都不等于前向 OOS 或可生产交易结论。

### 2026-12-11 R665/R665A 单一信用利差状态统计

R665 在条件收益计算前因 helper 绑定元数据不符合审计器 schema 而失败，原 runner/预注册和
不可变 attempt 均保留。审计器对 malformed helper 的失败谱系崩溃与同文件 owner/helper 的
哈希混淆已修复并覆盖回归。R665A 在不改变统计 helper、T-1 状态、20/60 标签或 train-only
处置的前提下重新冻结，并发布 `r665a_credit_state_screen_result.json`，SHA-256
`11dfcce4079f22cf14679e66534427ac92164bd10988cc95cd205fceaf56122a`，ledger
`lr_b9fedf11d97eaf631055cdf9`。详见 `docs/research-audits/2026-12-11-r665a-credit-state-results.md`。

原 K7 full 2x manifest `24ac4ccc15.json` 的唯一只读 replay 精确匹配曲线、统计和 209 笔
交易；新增正式回测 0。train 20 日 high−low 累计差 +0.00447、控制后日系数 +0.000580，
但 HAC/置换仅描述性弱支持；60 日条件差 -0.00956、控制后日系数 -0.000202，转负。
因此 `conclusion=rejected`、不支持后续 overlay，而不是按 validation/recent 选方向。
信用状态保留为负知识，不做同轴反向或阈值后缀。recent low 组只有 27 个，低于预注册 30，
条件汇总和未控制 HAC 保留 null；完整样本控制回归仅披露、不参与选择。PIT/vintage、固定当前成分幸存者偏差与非独立重叠样本限制仍成立。

下一轮按既定第二优先级检验 ETF 份额月度变化的市场状态：单独预注册 T-1、20/60 日
条件超额和 ERP/换手控制；不先执行仓位或动态 gate。若市场状态仍不支持，回到 K7 的
归因与独立确认，不再重复横截面或市场状态后缀。全部继续只使用本地历史数据。

### 2026-12-11 R666 → R666F ETF 份额状态结果

R666 的唯一 ETF 份额月度状态研究最终由 R666F 发布。各恢复失败均保留，R666B 的短暂
runner SHA 漂移也单独记录，没有改写预注册或伪称同哈希。最终 JSON SHA-256
`5178cc311662a93e8e4fd269bb1f34bfe5ea2eba1a4230175986c9b0bfed53de`，ledger
`lr_5ed487770fbb68825c08eb54`，新增正式回测 0。K7/R659A full 2x replay 的曲线、统计和
209 笔成交精确一致，1092 个日超额交易日，active/order/paper/production 全关闭。

train 20 日 high/low 为 213/151，条件累计差 -0.009285，控制后日系数 -0.000474；
60 日为 195/129，条件差 -0.030800，控制后日系数 -0.000500。因此按冻结 train-only 规则
`rejected`，不反向、不搜阈值、不做 3 个月后缀或 overlay。没有按单月盈利、单窗回撤、
bootstrap 或集中度一票否决。55 个不同月度快照值不构成独立日样本，PIT/vintage 与固定
当前成分偏差继续保留。

共享发布器的结果 JSON 与 ledger metrics 已统一为 JSON 模式，日期表示一致且回滚无残留；
合同审计 0 errors，DeepSeek 独立复核与主代理独立统计一致。详见
`docs/research-audits/2026-12-11-r666-etf-state-results.md`。资产清单升级为 v191，
R662 历史 runner 的测试改用 Git 中 SHA 已核验的历史字节快照，不回退生产 loader。

下一步不再沿市场状态追加后缀，回到未占用横截面信息轴与 K7 归因/独立确认。优先寻找能
提高收益且风险有补偿的少量固定候选；允许反向或残差研究，但必须另行预注册、train-only
选择、validation 仅确认，不因近期单月亏损或单独 MDD 机械删除。

### 2026-12-11 R667 → R667C 中期财务增量统计

R667C 以 R661A train 固定方向复验管理费用率 high 与营收增长 low 的 20/60 日 K7 双残差
增量信息，结果为 `watch_only`，不是组合或生产证据。结果 SHA-256
`8b535e879b9c38f1a64ec1b6aad1ad4741c8726cbd658a5b243c2e62531824ec`，ledger
`lr_c7585e065c25492faf1838e4`。营收增长 low train IC/t 分别为 0.046702/2.925503 与
0.107561/4.576162，但 validation 为 -0.112898/-0.132391，recent 亦为负；管理费用率
20 日 t=0.972039 未达预检。没有据此回选方向或宣称稳定 alpha。

全局交易日标签与未舍入 gate 两个 P1 经 DeepSeek 独立复核关闭；主代理复算统计、序列
哈希和 ledger 一致。失败链保留，R667C 不生成正式回测、订单、纸面目标、active 或定时
任务。后续仅可另行预注册一个固定小权重营收增长 K7 组合诊断，重点检查成本后收益能否
补偿风险；不能忽略 validation/recent 的反向表现。详见
`docs/research-audits/2026-12-11-r667c-results-and-recovery.md`。资产清单升级 v192。

补充审计 `docs/research-audits/2026-12-11-r667-test-byte-and-runtime-drift-amendment.md`
保留了 R667B 测试字节恢复与 2026-12-11 13:31 当前成分运行时缓存刷新事件。缓存新字节不进入
R667C 历史统计，也不伪称原冻结快照；后续组合研究固定 283-symbol prepared matrix，
`hs300=False`，测试默认当前成分读取只读本地缓存，不触发后台或同步刷新。

### 2026-12-11 R668 营收增长小权重组合诊断

R668 已在冻结预注册后完成 24 条新正式回测与 12 条基线 replay，结果 SHA-256
`ef599402c0c568074f2bbb88f9ca56357350f4d9fd6d53f49902da45e63fa70f`，ledger
`lr_2563645cd3e6c424affab093`。raw 0.05 的 train F1/F2/F3 增量年化超额为
+1.1316/+0.3804/-8.4910pp，residual 为 +0.4049/-0.8135/-8.4910pp；两者平均、复合与
最低增量 Sharpe 均未满足正值资格，故无 winner、无确认 bootstrap，不以 full/recent 回选。

raw full 2x 年化超额 22.0165%，略高于基线 21.8867%，但 MDD -14.3774% 高于基线
-13.2072%，不能抵消 train 失效；residual 年化超额 20.0669%、MDD -16.7268%，更弱。
结果仅 `diagnostic_only`，不是稳定 alpha；保留全部直接/反向/残差负知识与 v8 血缘，
watch head 仍 v4、active=null。三审计、36 manifest 和 333 条 ledger 独立核验通过。
主代理复放完整风险画像精确一致，独立运行身份差异已披露；DeepSeek `r668_result_audit_resumed`
最终只读证据审计无 P0/P1/P2，详见结果审计。

下一轮停止营收增长同轴后缀，转向未占用横截面轴与 K7 高收益归因；允许直接、反向、降权、
残差备择，但必须先固定少量设计并预注册。继续偏好有足额风险补偿的高收益，不因单月亏损、
单窗回撤、bootstrap 或集中度机械否决。只用截至 2026-11-05 的既有本地历史数据。

### 2026-12-11 R669 K7 交易生命周期归因

R669 用四次确定性非证据 replay 解释 p10/p15 full/validation 2x，结果 SHA-256
`17a81d293f91f5ed67a785e5f6bbb783eec4838cd7abc99c12ca445dae7fbc2c`，ledger
`lr_b121409da41ee2338bbb1a1d`。209/40/314/62 笔交易的曲线、统计、数量、持有期与
分组 PnL 全对账；零新正式回测/run_id、零重选/晋升，active=null。

p10 full 有 91 个股票、62 个正贡献股票，正贡献 top1/top3/top5 为 5.56%/15.94%/24.07%，
不是单票偶然；但行业 top3 为 63.24%，2024 超额约 +35.85pp、2025 约 -6.95pp，风险继续披露。
196 笔 21–60 日交易净贡献 1,427,604.73，152 笔 max_hold 贡献 1,145,518.28，21 笔止损
合计 -448,116.86。这是机制线索，不是直接延长期限或删除止损的收益证明。

p15 full 的净 PnL 差 -152,516.08 可分解为共同交易 -202,497.99、added +877,906.95、
removed +827,925.04 被移出；added 仍为正贡献，不能说“新增股票都差”。LOO/交易集合只做
会计归因，不生成替代可交易曲线。validation 集中度上升但绝对收益仍为正，不设月度/单窗
MDD/bootstrap/集中度一票否决。

下一轮优先 R670 有界持有期/退出机制假说：固定 K7 评分、p10/c3、固定池和成本，只预注册
少量机制控制，train-only 选择、validation 只确认、recent 只披露。若无 train 增量，再审计
`ret_skew_20d low` 等储备血缘，不启动宽泛因子/权重/期限网格。DeepSeek 最终调用受 OfficeAce
401 限制，最终数值、合同和 334 条 ledger 由主代理独立复核；详见 R669 结果审计。

### 2026-12-11 R670 K7 单轴持有期诊断

R670 固定 K7 评分、p10/c3、283 固定池、止损与成本，仅比较 `max_hold_days=40/60/80`。
40/80 各 12 条新正式历史回测，共 24 条；60 日仅 replay 12 条基线。结果 SHA-256
`689efb3b990863993c45ab73704677fcbadd9d7dc39e9db74c3b1c121da290da`，ledger
`lr_78cb8f2560281bf2ad4f8db8`，sequence 335。所有 manifest、曲线、统计、
交易数与三折逐日增量均由主代理独立重放复算，active=null。

40/80 train 平均增量年化超额为 -12.9002/-2.5189pp，复合增量 -46.5997/-4.9561pp，
最低折内增量 Sharpe -2.6387/-2.0162，均无资格；h80 只有 F2 为正，不当作稳定改善。
无 train winner，validation `not_run_as_confirmation`，停止期限扩展。full 2x 年化超额
h40/h60/h80 为 17.91%/21.89%/20.05%，绝对跑赢基准不等于相对 60 日有增量；h80
较高 PF 2.7332 也不能用于事后回选。R397/R539/R544 负知识保留，不再叠止损/期限网格。

下一轮先做 `ret_skew_20d low` 独立血缘/负知识审查。R661A 虽覆盖全、前视检查
clear、低核心相关，但 train partial NW t 约 1.802、validation 约 0.379，只是 cap
外 weak diagnostic；先复算 train-only 方向、PIT、同轴和残差增量，再决定是否允许
一次固定小权重组合诊断。继续只用截至 2026-11-05 的本地历史数据，不联网采集、
不新增定时任务、不生成订单或生产目标。DeepSeek 401 未提供复核，详见 R670 审计。

### 2026-12-11 R671/R671A2 低偏度储备血缘

R671 首次发布因窗口审计错误为 `inconclusive`，结果 SHA-256
`0dc74b4579aea363d2bbf0264845e2eb0b92c63ac7bc0025cdea3d18b5411be5`、ledger
sequence 336；其审计误把已按终点 purge 的 validation 序列中 train 历史当作越界。
R671A 在执行前因继承旧结果路径被不可变保护拒绝，原预注册、attempt 与 runner drift
均保留。R671A2 是干净替代，结果 SHA-256
`3cb0b01173258af3f6fbe22b77e2391238aba956f1b3a5a3a3af66d9555ca345`、ledger 337，
显式 supersede 原记录，未覆盖任何冻结证据。

R671A2 对 `ret_skew_20d low` 的 train raw directional mean/NW t 为 0.017406/2.592815，
K7-partial 为 0.011041/1.802051，均 644 日，完整性、重算、标签审计通过，结论
`watch_only`。validation partial t=0.378553，近期/full 不回选；与 max_ret_20d
的 train rank 相关均值 0.569223，彩票形态重叠仍需披露。主代理从原始行独立重算四窗口
raw/partial 日数、均值、NW t、p 值，全部精确一致。

下一轮仅允许另写固定小权重 K7 组合诊断，不自动创建因子集、订单或 active。若进行，
预先固定少量 raw/residual 权重与 train 收益—风险选择协议，validation 只确认，禁止
根据 validation 回选；月度亏损、单窗 MDD、bootstrap 或集中度不单独否决，重点看
成本后相对 K7 的收益增量是否有足额风险补偿。继续只使用截至 2026-11-05 的本地历史
数据，不联网采集或创建定时任务。

### 2026-12-12 R656–R671A2 研究规范复核与统一路线

对前一日研究的复核结论是“不能称全部符合”，而不是“测试与合同通过所以研究都合规”。
R662 的选择器在收益 Pareto 后只最大化最低折增量 Sharpe，选中平均增量年化超额
-2.218190pp、复合增量 -8.694320% 的 margin raw；R663/R664/R668/R670 则把最低折
Sharpe 作为单折硬资格。R667/R668 还将 R661A 明确标为 posthoc/not-validated 的
state_candidate 营收增长用作普通固定组合候选；R671 存在冻结前统计 smoke。以上只追加
审计，不改旧 runner、预注册、结果或标签，也不把历史候选重新包装成赢家。

已有候选按完整收益—风险重新处置：R663 beta raw train 微正但 full 增量 -2.816770pp，
不放大；R668 revenue raw full 微正、MDD 增幅有限，但 train/validation 不成立且原处置
为 posthoc state，不回选；R662 industry low 的低回撤和 R663 volume residual 的残差/
状态用途保留，均不代替高收益基线。详细逐轮证据见
`research-audits/2026-12-12-r656-r671a2-research-direction-audit.md`。

后续统一 `docs/research-standard.md` §1.2/§1.3：只有现有评分、回测、因子登记、因子集
和证据发布链，每轮仅薄 runner 与必要测试，不另建工作台或通用门禁。train 先要求平均
增量年化超额与复合增量同时为正，再以平均收益/平均增量 Sharpe/最差折 MDD 做 Pareto；
最低折 Sharpe、月亏损、单窗 MDD、bootstrap 和集中度只披露。validation 仅确认、recent
仅披露，rank-core residual 与 R661A/R671A2 血缘对齐。冻结前禁止正式收益统计 smoke。

R672 若继续，只关闭 ret_skew low 的组合 reserve 问题：raw 0.05 与 rank-core-residual
0.05，24 条新历史回测+12 条 base replay，不再复制 min-Sharpe 门槛或 raw-core 语义。
无赢家停止低偏度同轴；之后以收益/交易归因提出新的经济或持有机制，不重复 258 因子
大扫库或 raw/residual/blend/期限/状态大网格。仍只读截止 2026-11-05 的本地历史，
不联网、不向前采集、不创建定时任务、订单、纸面目标或 active。

### 2026-12-12 R672 低偏度储备组合诊断

R672 按统一规范只检验 `ret_skew_20d low` 的 raw 0.05 与 ranked-core-residual
0.05，完成 24 条新历史正式回测和 12 条 K7/R659A base replay。结果 SHA-256
`40c57f0919a40455c9835668196fb4af00e01ccffea683cdc83b5059f41bfa8b`，ledger
`lr_25241ceedbfb99a8f8a4e7ca`，预注册 SHA
`a2c2993fc46922cf7a7a28ce7673740c2222f41a74918ec0997aa35fad5bc30f`。

两个变体 train 平均增量年化超额均为 -2.340528pp、复合增量 -8.808946%，
资格为空、Pareto 前沿为空，`selected_variant=null`，validation 不进入确认。
full 2x 年化超额 raw 20.8140%、residual 20.6373%，均低于 base 21.8867%；
full 增量为 -1.0727/-1.2495pp。validation 增量虽为 +0.4414pp，但绝对超额仍为
-4.4559%，recent 增量为 -2.5306pp，只作披露。月度、单窗 MDD、bootstrap 和
集中度没有作为独立否决条件，淘汰依据是成本后 train 收益增量不成立。

raw 与 residual 分数和成交记录不同，但每日 top20 完全相同的日期占 92.79%，
持仓集合相同，故组合曲线相同；这不是运行时未切换变体。独立复算选择、36 个
manifest 和非证据 F1 replay 均通过。结果发布后才由 DeepSeek 指出的 R668
result/preregistration 固定哈希遗漏，已用 amendment
`r672_r668_lineage_amendment_2026-12-12.json`（SHA `553fd7a4…a6ce`、ledger
`lr_6f447a8c6f24f72f0e4f0285`）补录，未修改冻结预注册/结果。

低偏度同轴至此停止：不扩 high、60 日、0.10、blend、止损/持有期/状态后缀。
下一轮转向已有收益—交易归因提出的新经济或持有机制，只做少量预注册备择；继续
本地历史-only，不联网、不向前采集、不建定时任务、不生成订单或 active。

最终验证为全量后端 `7955 passed, 12 skipped, 2 xfailed`（1330.70 秒）。首次全量
6 个失败均来自 current-members 缓存再次刷新后测试夹具的旧 observed SHA；仅更新测试
观察值后，R667 系列聚焦回归与全量均通过。R672 历史回测继续绑定固定 283 prepared
matrix，不受当前 300 只缓存影响。

### 2026-12-12 R673/R673A score_weight 执行倾斜恢复

R673 按统一规范在当前 v0.4.4 runtime 固定 283 池上比较 equal 与原生
`score_weight`，使用 24 条新正式历史回测。24 条 run 完成后，runner-local Sharpe
检查使用了与引擎不同的年化口径，导致在发布前失败；原 attempt 与全部 manifest
保留，未改写。R673A 从这 24 个 manifest 的 config 做确定性非证据 replay，
逐条匹配 `result_summary`、stats、trade count 和 hash，不创建新 run_id/manifest，
不重选参数。两次恢复实现失败 attempt 均保留。

R673A 结果 SHA-256
`0b33acdb49ea097ba0a5b8538eaf0841d2dd718721a31bb60bd5179d7b9d8a88`，ledger
`lr_3a62e11120b9dbf3d1a68532`，conclusion=`diagnostic_only`。full 2x equal 的
年化收益/超额/Sharpe/MDD 为 22.1701%/21.8867%/1.4066/-13.2072%，score_weight 为
22.1460%/21.8625%/1.4079/-13.1553%。train 平均增量年化超额 `-0.3575pp`、复合
增量 `-1.4081%`，收益资格为空，`selected_variant=null`，validation 不进入确认。
score_weight 的略浅 MDD 和略高 Sharpe 不抵消收益下降，不晋升 active。

执行轴同轴到此停止，不再扩 weight 强度、持仓数、行业 cap、止损/持有期或状态门控。
后续优先把 R669 已观察到的 `stop_loss` 负贡献做一次固定 no-stop 机制消融，或转向
新的经济信息轴；仍只读截至 2026-11-05 的本地历史数据，不采集、不定时、不生成
订单/纸面目标/active。资产台账升级为 v211。

### 2026-12-12 R674/R674A K7 no-stop 机制消融

R674 在 R673 equal p10/c3 固定 K7 基线上只移除 `stop_loss=-0.12`，完成 12 条
no-stop 正式历史 run；发布前标准分析路径因 `_cost_view` 引用错误失败，attempt
与 manifest 保留。R674A 对 12 条 candidate manifest 和 12 条 R673 equal control
manifest 做确定性非证据 replay，不新增正式 run，结果 SHA-256
`9a564a44827f6193e46f0df65cbdfa576dd01e14f362a5b3470e47674c9672c2`，ledger
`lr_e05d1011c9e444c69223fb51`，conclusion=`diagnostic_only`。

full 2x equal stop-12% 的年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，no-stop 为
20.8380%/20.5418%/1.3109/-17.0832%。train 平均增量年化超额 `-0.1903pp`、复合
增量 `-0.9289%`，无 winner，validation 不进入确认。R669 止损负贡献假说未能
转化为可接受的高收益/风险补偿；停止 no-stop 同轴，不再扩止损或机制网格。

### 2026-12-12 R675/R675A vwap_bias low raw 0.05

R675 完成 12 条 vwap_bias low raw 0.05 正式历史 run 后，发布前标准分析路径因
共享 helper 引用错误失败；R675A 从保存的 12 条候选 manifest 和 12 条 R673 equal
control manifest 做确定性非证据 replay，结果 SHA-256
`827a075efeab8a7646e82d1be8f2250dd9c23084806c11577b0324dfcbc789c7`，ledger
`lr_0db07ace0780466ea974a354`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，vwap_bias low raw 0.05 为
21.0278%/20.7334%/1.3546/-13.7525%；train 平均增量年化超额 `-4.0207pp`、复合
增量 `-14.8074%`，无 winner，validation 不进入确认。停止 vwap_bias 轴，不扩
high、0.10、残差、blend 或状态后缀；下一步转向未占用的 `vol_price_corr_20d`
负向/残差固定候选。

### 2026-12-13 R676–R676V5 vol_price_corr_20d residual 0.05

R676 固定检验 `vol_price_corr_20d direction=low rank-core-residual weight=0.05`
在 K7/R659A equal p10/c3 基线上的组合增量。原 runner 与 V2–V4 恢复层先后暴露
private R675 `_formal_run` 递归、R673 `_cost_view` 缺失、prereg 文件名后缀不合法、
R673 parameter artifact prefix 与既有产物冲突四个 runtime/contract 错误；所有
attempt、冻结 prereg 和 runner 均保留，均未产生 result 或可晋升证据。V5 只修
runtime/contract 适配，不重选因子、方向、残差模式、权重、窗口、执行或选择口径。

R676V5 结果 SHA-256
`e39226ab2591f63b067115d16d04fd5b30810e9c7357e3ec51162d83f586973d`，ledger
`lr_7b40e3f5916dda7189045808`，conclusion=`diagnostic_only`。full 2x equal
control 年化收益/超额/Sharpe/MDD 为 22.1701%/21.8867%/1.4066/-13.2072%，
residual 候选为 18.0795%/17.7547%/1.1952/-17.5692%；train 平均增量年化超额
`-2.3182pp`、复合增量 `-8.7459%`，F1/F2/F3 增量全负，无 winner，validation
不进入确认。residual 与 raw rank 日均相关约 0.9766，不能当作独立确认样本。

停止 `vol_price_corr_20d` residual 轴，不扩 raw、high、0.10、blend、state gate、
期限或权重网格；不新增因子集版本、active、订单或纸面目标。下一步转向
`net_debt_to_equity_improvement_yoy low raw 0.05` 或
`ext_alt_hs300_cash_flow_stability_4q_low high residual 0.05` 的固定小权重检验。

### 2026-12-13 R677/R677A turnover_z_60d residual 0.05

R677 固定检验 `turnover_z_60d direction=low rank-core-residual weight=0.05`。首次
preflight 因 `prepare_candidate_bindings` 从 R676 base 而非私有 R675 runner
取函数而失败，未产生正式 run；R677A 只修该 adapter，preflight 通过后完成 12 条
候选正式 run + 12 条 R673 equal control replay。结果 SHA-256
`eda383e28bf9d1e3044de4e1b510b70f867bed50bbbc61c9097f023a4b4912ff`，ledger
`lr_db5e7f8cb430bcf066dbe6e4`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，turnover residual 候选为
20.8822%/20.5864%/1.3377/-13.6431%；train 平均增量年化超额 `-0.7248pp`、复合
增量 `-2.9867%`，F1 略正、F2/F3 为负，无 train winner，validation 不进入确认。
residual 与 raw rank 日均相关约 0.9815，且与已测 vol_trend_5_60 相关约 0.6636。
停止 turnover_z_60d residual 轴，不扩 raw/high/0.10/vol_trend blend/state suffix；
不新增因子集版本、active、订单或纸面目标。

### 2026-12-13 R678 analyst rating change residual 0.05

R678 固定检验 `ext_alt_hs300_analyst_rating_change_20d direction=high
rank-core-residual weight=0.05`。R661A 的 `state_candidate / not_validated` 只作
血缘披露，R678 是新的预声明机制假设。结果 SHA-256
`6a84e1d026dee02ea3bd668cf377c14469f0df3a007084014f1c9dfe4242bb40`，ledger
`lr_29d3efa6600517ba593eafac`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，analyst rating residual 候选为
22.7519%/22.4740%/1.4247/-12.8802%，full 增量略正；但 train 平均增量年化超额
`-2.1582pp`、复合增量 `-8.3421%`，三折全负，无 train winner，validation 不进入
确认。residual/raw 日均相关约 0.3805，研究窗口最低 coverage 0.9831。停止 analyst
rating 同轴，不扩 raw/low/0.10/blend/state suffix；不新增因子集版本、active、订单
或纸面目标。

### 2026-12-13 R679 cash-flow-stability residual 0.05

R679 固定检验 `ext_alt_hs300_cash_flow_stability_4q_low direction=high
rank-core-residual weight=0.05`。R661A 的 `state_candidate / not_validated` 与
`candidate_eligible=false`（`same_axis_prior_component:uf_cash_quality`）只作血缘
披露，R679 是新的预声明机制假设。结果 SHA-256
`ecea81da263aac8af9994e4f7b38cfd1985396ce8e06d8b7616835ccec321d26`，ledger
`lr_0fd547ffe1be692cf54d9db9`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，cash-flow-stability residual 候选为
16.4013%/16.0579%/1.0976/-16.5373%；train 平均增量年化超额 `-0.8136pp`、复合
增量 `-2.8526%`，F1/F2 为负、F3 略正，无 train winner，validation 不进入确认。
residual/raw 日均相关约 0.9911，研究窗口最低 coverage 0.9945。停止
cash-flow-stability 同轴，不扩 raw/low/0.10/blend/state suffix；不新增因子集
版本、active、订单或纸面目标。

### 2026-12-13 R680 momentum_20d low raw 0.05

R680 固定检验 `momentum_20d direction=low raw weight=0.05`。R661A 的
`state_candidate / not_validated`、`candidate_eligible=true`、
`weak_diagnostic(candidate_cap_reached)` 只作血缘披露；direction=low 来自
train-only `selected_orientation=train_raw_ic`，不是 validation/recent 回选。
结果 SHA-256 `05fad9003041a34e9efa03494d2112e13cddb5863d69a3cd205f3dc6610f4a73`，
ledger `lr_c06e6955d5ea87fd9b00f28e`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，momentum low raw 候选为
20.1963%/19.8936%/1.3186/-14.8528%；train 平均增量年化超额 `-1.0652pp`、复合
增量 `-3.6572%`，F1/F2 为正、F3 显著为负，无 train winner，validation 不进入
确认。研究窗口 coverage 1.0，`max_abs_candidate_corr=0.5647`。停止 momentum_20d
同轴，不扩 residual/high/0.10/blend/state suffix；不新增因子集版本、active、
订单或纸面目标。

### 2026-12-13 R681 net-debt-to-equity improvement low raw 0.05

R681 固定检验 `net_debt_to_equity_improvement_yoy direction=low raw weight=0.05`。
R661A 的 `state_candidate / not_validated`、`candidate_eligible=false`
（`same_axis_prior_component:uf_merton_dd`）、`candidate_decision=null` 只作血缘
披露；direction=low 来自 train-only reversed orientation。R570 旧统计筛选
`rejected` 仅作 prior negative knowledge，采用旧口径且不参与本轮选择。结果
SHA-256 `065aec2cffba78c5019bb55a4226d783ecf535842fe147aef3e0458cfc243970`，
ledger `lr_6b1842f19f598936edd2b4a8`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，net-debt improvement low raw 候选为
21.0973%/20.8036%/1.3424/-13.2648%；train 平均增量年化超额 `-1.5782pp`、复合
增量 `-6.1517%`，F2/F3 为负、F1 零增量，无 train winner，validation 不进入确认。
该因子是 coverage-limited 诊断：源因子 train coverage 0.8763、candidate-rank
F1 coverage 0.5145，缺失保持 null 不填零。停止 net-debt-to-equity 同轴，不扩
residual/high/0.10/blend/state suffix；不新增因子集版本、active、订单或纸面目标。

### 2026-12-13 R682 log_amount low rank-core-residual 0.05

R682 固定检验 `log_amount direction=low rank-core-residual weight=0.05`。R661A 的
`state_candidate / not_validated`、`candidate_eligible=false`
（`same_axis_prior_component:uf_low_amount`）、`candidate_decision=null` 只作血缘
披露；direction=low 来自 train-only `train_raw_ic`。R652A 的 low_amount 轴负知识
作为 prior negative binding。结果 SHA-256
`132f1d3cea6ca22061e879a9630da77483f76132494d4d953d1284c77ee5ceb5`，ledger
`lr_81b052f072ae109f698f5bde`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，log_amount low residual 候选为
20.3414%/20.0402%/1.3116/-12.7979%；train 平均增量年化超额 `-3.2872pp`、复合
增量 `-12.8799%`，F1/F2 为正、F3 显著为负，无 train winner，validation 不进入
确认。raw/residual 日均相关约 0.9355，MDD 小幅改善但收益不足。停止 log_amount/
low_amount 同轴，不扩 raw/high/0.10/blend/state suffix；不新增因子集版本、
active、订单或纸面目标。

### 2026-12-13 R683 accrual low rank-core-residual 0.05

R683 固定检验 `accrual direction=low rank-core-residual weight=0.05`。R661A 的
`state_candidate / not_validated`、`candidate_eligible=false`
（`same_axis_prior_component:uf_cash_quality`）、`candidate_decision=null` 只作血缘
披露；direction=low 为 declared_low。结果 SHA-256
`40f84164dc0d4b708d4b830688cb65cac98122c79111ad794e017a07bff3c133`，ledger
`lr_ab61efa8939b0f6fe7c44ff4`，conclusion=`diagnostic_only`。

这是本轮首个 train winner：train 平均增量年化超额 `+1.1834pp`、复合增量
`+4.3116%`，F1/F2/F3 均正；full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，accrual residual 候选为
23.1970%/22.9232%/1.4579/-11.0904%。但 validation gate 口径 selected 绝对年化超额
`-4.2786%`（control `-4.8974%`，相对 `+0.6188pp`；profile 精确曲线口径为
`-4.2732% / -4.8973%`，差 `+0.6241pp`），因此
`validation_status=not_confirmed`，不能包装成 confirmed positive；recent 仅披露。
raw/residual 日均相关约 0.9969，且与 uf_cash_quality/K7 cash-quality 同轴。
result JSON 的 `negative_knowledge` 静态模板仍含 `No winner stops...`，与实际
selection 矛盾，已作为文案缺陷记录；权威状态以 gate/selection 为准。R683 作为
watch candidate，不新增 active、订单或纸面目标。

### 2026-12-13 R684 ocf_ni high rank-core-residual 0.05

R684 固定检验 `ocf_ni direction=high rank-core-residual weight=0.05`。R661A 的
`state_candidate / not_validated`、`candidate_eligible=false`
（`same_axis_prior_component:uf_cash_quality`）、`candidate_decision=null` 只作血缘
披露；direction=high 为 declared_high。R683 accrual 作为 prior watch candidate
（train winner、validation not_confirmed）绑定，其静态 no-winner 文案已由
amendment 澄清，不作为 R684 负知识。结果 SHA-256
`6911a65f1a690efc128cf88bd44578da5c2b755d10f2887767d4fd4e984c2398`，ledger
`lr_6ce7dc41bd37634255af4a05`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，ocf_ni high residual 候选为
23.9382%/23.6712%/1.5231/-13.4142%；train 平均增量年化超额 `-4.8639pp`、复合
增量 `-18.4587%`，F1 略正、F2/F3 为负，无 train winner，validation 不进入确认。
candidate coverage 约 0.9336–0.9461，raw/residual 日均相关约 0.9865。停止
ocf_ni 同轴，不扩 raw/low/0.10/blend/state suffix；不新增因子集版本、active、
订单或纸面目标。

### 2026-12-13 R683 watch 因子集 v10 与 ledger 修复

R683 作为首个 train winner（validation not_confirmed）登记为
`research_ep_gated_v1@v10` research-only watch 分支：parent=v4，成员为
`uf_ep_roe_pb` 1.5 high、`uf_cash_quality` 0.25 high、`accrual` 0.05 low
（rank-core-residual）。v10 `content_sha256`
`sha256:2d52d9f192e02cb63e12df92eedd9b0ae73cb0c071fc19322162e2c2471bde9b`，
ledger `lr_1fc75f58bc2f13ae96336a35`；head 仍为 watch v4、active_version=null。
同时用 append-only 控制脚本补齐 v5-v9 缺失的 `set_version_created` 记录
（ledger seq 352-356），未改任何 version 文件或 head 字节。

### 2026-12-14 R685 dividend_ttm_cash low rank-core-residual 0.05

R685 固定检验 `ext_alt_hs300_dividend_ttm_cash direction=low
rank-core-residual weight=0.05`。R661A 的 `state_candidate / not_validated`、
`candidate_eligible=true`、`weak_diagnostic(candidate_cap_reached)` 只作血缘披露；
direction=low 来自 train-only reversed orientation。R581/R634A 的股息家族 prior
negative 与 dividend_yield 约 0.5593 的旧相关均已绑定披露。结果 SHA-256
`ea605fe5b512369130ae6ce5852ce904bd66f4184afb470dd909bda30afb34ab`，ledger
`lr_d4859b9c0757e264d98ab96b`，conclusion=`diagnostic_only`。

full 2x equal control 年化收益/超额/Sharpe/MDD 为
22.1701%/21.8867%/1.4066/-13.2072%，dividend_ttm_cash low residual 候选为
21.5854%/21.2965%/1.3825/-12.4660%；train 平均增量年化超额 `-4.7696pp`、复合
增量 `-18.6814%`，F1 正、F2/F3 负，无 train winner，validation 不进入确认。
candidate coverage 约 0.9365–0.9557，raw/residual 日均相关约 0.9792。停止股息
水平轴，不扩 raw/high/0.10/blend/state suffix；不新增因子集版本、active、订单
或纸面目标。

### 2026-12-14 R686–R689 收益与持仓路径

R686 峰值回撤修复未带来训练增量。R687 对照 11 轮的独立折与连续持有。R688、R689 进一步定位 R683 的建仓替换差额，否定两年均主要集中于年初首个持有周期的解释。[联合复盘](research-audits/2026-12-14-r686-r689-results.md)列出交易贡献、限制和旧图更正。

### 2026-12-14 R690–R694 行业信号与交易替换

三项独立候选中，R691 和 R694 全期年化分别为 22.69%、22.81%，均未取得正的训练增量。R692 和 R693 表明，替换掉 K7 盈利建仓的代价很大，最大拖累行业随路径变化。保留候选与负结果，不据此删行业。[复盘及 R694 文字勘误](research-audits/2026-12-14-r690-r694-results.md)。

### 2026-12-14 R695 分窗重启

[已发布的十五组对比](../data/factor_research/research/r695_window_reset_result.md)显示，早期十二组中连续全期领先的 R678、R683 和 R684，在三个独立窗口净值倍数连乘后均落后于 K7。单列的 R691 累计收益差从 +4.41 变为 −11.59 个百分点，R694 从 +5.49 变为 −7.39 个百分点。重启同时改变持仓、费用、资金规模和交易机会。R683 维持观察，继续按训练协议研究新信息。

### 2026-12-14 R696–R698 盈亏比、净收益与持仓重合

[两项独立增量实验](research-audits/2026-12-14-r696-r697-results.md)各向 K7 加入 5% 的候选。跳空收复的全期胜率降至 56.54%，年化降至 17.15%。毛利资金效率改善的全期盈亏比为 1.97，年化为 22.25%，最大回撤为 −12.50%。提高到 5x 成本后收益优势消失。两项三折平均年化超额差、复合收益差及连续训练增量均为负。保留研究结果，不升版。

[R698](../data/factor_research/research/r698_holding_overlap_result.md)回到 R693 的四组比较。对未匹配到同股同日建仓的 K7 盈利单，按同股持有日重合至少一半的整笔盈利计，R690 训练与第三折分别占 62.35%、36.08%，R691 分别占 34.92%、29.24%。时段重合不能衡量实际捕获的利润。

下一步优先查重本地可观察的交易事件。暂停沿同类财务字段扩展。现有表缺合同负债，[R604 可行性记录](../data/factor_research/research/notes/r604_new_factor_family_feasibility_2026-12-06.md)中预收对资产、营收的覆盖率分别只有 40.46%、38.87%，单列预收无法代表客户预付总额。继续按既有流程独立检验新增信息对组合净收益和风险的影响。

### 2026-12-14 R699 月初相对表现的跨月重复性

[计划](research-audits/2026-12-14-r699-month-open-plan.md)和[结果](../data/factor_research/research/r699_month_open_result.md)记录了过去十二个完整月的月初相对强势检验。训练期间与 K7 的日均秩相关为 0.130，与月初和其余日分量分别为 0.838 和 −0.247。第二折有改善，三折平均年化超额差 −1.16 个百分点，复合收益差 −3.38 个百分点。全期 2x 年化 18.36%，最大回撤 −13.65%，胜率 62.15%，平均盈亏比 1.54，利润因子 2.29。验证与近期年化超额分别较 K7 提高 0.85、0.52 个百分点，验证仍落后指数 4.05 个百分点。两窗仅作诊断。保留本轮结果，停止扩展月初天数和调权。

本批已完成 R690 至 R699。继续保留 R683 观察和 K7 对照。关于行业、建仓替换及窗口重启的归因只用于解释收益，不能用事后盈利名单保留交易。后续新假设应先说明本地可见的信息、与既有结果的区别和可证伪条件，再按原工作台流程研究。

### 2026-12-14 R700–R703 交易信号与持仓路径

[两项回测与两项归因](research-audits/2026-12-14-r700-r703-results.md)均已发布。R700 全期 2x 年化 22.61%，回撤 −12.80%。R702 低向复用旧弱因子，盈亏比 1.85，年化 21.99%。均未入选，保留成本和收益风险记录。R700 缺母库定义，R702 仅有旧定义，两项研究变体的登记需另行核对补齐。不得借补登记移动观察版本或激活策略。

后续归因只关注 R703 当日补满的交易。先检查现有撮合记录能否还原当时可见的排名、行业余量与可用现金，再预注册可证伪的比较，同时报告盈利和亏损。若只能观察收盘仓位，则保留原因未明。不得用事后盈利调整持仓上限或保留个股。

### 2026-12-14 R704–R706 排名归因、组合候选与基准日期

[联合复盘](research-audits/2026-12-14-r704-r706-results.md)显示，R704 的四组当日补满交易中，K7 独有的盈利和亏损替换交易都进入候选池且低于实际新买入评分。这解释路径差异，但没有证明增加仓位或调整排序可改善结果。R705 估算的持仓浮盈和 R706 公司行动后的成交参与度，分别提高全期平均盈亏比至 1.85 和 2.04，但训练三折平均年化超额差及复合收益差皆负；利润因子和胜率下降、全期最大回撤分别扩大到 −16.35% 与 −15.25%。均保留为负知识，不调权、不升版。

R700、R702、R705、R706 共 56 条 2x 路径重新匹配实际策略收益日期，35 个运行清单和日期摘要均核对通过。R577A 的 73 组配对曾用训练加验证样本筛选，R576 又以全训练窗中位数处理滞后宏观信号；K7 验证期不能视为独立样本外。同期基准复算令 K7 验证年化超额从旧口径 −4.90% 降为 −9.57%，没有改变候选训练选择。R705 绑定阶段共享加载链还计算了被下游丢弃的旧核心 IC；R706 在加载时跳过这项统计，未改变共享模块。

四项研究变体已写入 research_ep_gated_v1 v11，并逐项绑定候选和版本文件。观察 head 仍为 v4，active 仍为空，K7 原有 1.5 / 0.25 评分保持不变；三项没有正式解析器的定义只进入研究候选归档，不冒充 258 项生产母库中的因子。

下一轮先以 R707 固定 73 个既有配对、方向与投票规则，仅将阈值改为严格早于信号日的滚动历史中位数，衡量训练期每日收盘候选集合变化；不计算 IC、收益、回测或因子结论。由于配对本身已见过验证期，这项研究只衡量门控时点敏感性，不恢复独立 OOS。之后核验本地月末融资买入 / 成交额低向信号的原始覆盖、时点和金额单位；数据可用性得到确认前，不计算新分数。组合回测之前须先解决 ResearchLedger 剩余约 1 MB 的单文件容量，且保留原始哈希链与冻结记录。

### 2026-12-14 R707 宏观中位数的时点影响

[冻结方案](research-audits/2026-12-14-r707-macro-timing-plan.md)和[三折结果](../data/factor_research/research/r707_macro_timing_result.md)显示，第一折 138/165 天、第二折 173/242 天、第三折 121/242 天的入场候选集合改变，三折均超过 10%。EP 开关共改变 148 天。复原旧评分的最大绝对误差为零。另用独立的滚动队列和整数投票复算，逐折指标一致。只比较收盘信号，未做 IC 或收益评价。变化同时反映使用历史信息和估计窗口长度不同，无法单独量化前视对收益的影响。

R577A 的 73 组配对使用过验证样本。仅从训练起点累计标签，各折开始前都不足 R576 的 500 个成熟观测日。为隔离旧门控对新信号的影响，下一轮两组同时沿用 K7 回退时的全部 13 项静态核心，关闭 EP，保留现金质量残差 0.25 和相同执行预算。该对照只用于测量新信号的贡献，不参与基线择优，不能恢复独立样本外验证。

### 2026-12-15 R708 融资买盘与后续收益

[方案](research-audits/2026-12-15-r708-margin-flow-plan.md)与[结果](../data/factor_research/research/r708_margin_flow_result.json)比较两组各 12 条工作台路径。融资信号用月末单日买入额除以当日成交额，交易所内排序，下一个交易日收盘起生效。低向权重 0.05，缺失保留对照分。融资快照缺少原始发布时间，全期覆盖率 98.61%。与静态对照的训练日均秩相关仅 0.005。

两倍成本下，三折年化超额差为 +0.5958、−0.3753、0 个百分点。平均差 +0.0735 个百分点。重置资金后的三折复合收益由 70.9322% 降至 70.9013%。连续训练保留跨年持仓，累计收益差 −18.32 个百分点，年化超额差 −4.65 个百分点。验证路径净值摘要相同，两组年化超额均为 −15.60%，只作诊断。研究单独绑定 1,093 个沪深 300 收盘价，原始清单中的上证指数不参与超额评价。

全期年化由 21.14% 降到 16.11%，最大回撤由 −11.96% 加深到 −16.23%。平均盈亏比由 2.16 降至 1.70，利润因子由 2.82 降至 2.10。三倍与五倍成本下年化也落后。近期两组绝对收益均为负，年化超额仍为 +7.97% 和 +7.61%。研究处置取决于预设训练复合收益差，保留[定义](../data/factor_research/candidates/r708/r708_raw.json)，不据全期差额反选方向。v12 仅归档，保持 v4 成员和观察评分。台账 390 为发布，391 为版本创建摘要，392 为归档。原报告末尾多一空行，保留已绑定的原始字节。

### 2026-12-15 R709 开盘买单的资金来源

按[冻结方案](research-audits/2026-12-15-r709-opening-capacity-plan.md)重放 R708 两组七窗的两倍成本路径，逐条核对净值摘要、风险画像、逐日现金和持仓数。[结果明细](../data/factor_research/research/r709_opening_capacity_result.json)显示，连续训练有 6 个静态对照缺口日和 7 个融资组合缺口日。两组都在 2022-09-26 首次出现，静态对照少一个仓位和 90,440.84 元。融资组另有 2024-07-08。全期独立路径分别出现 13 天和 15 天，融资组另排除 3 个计划卖出重叠日。每个计入日期同时缺少持仓名额和现金。日数不跨窗相加，不能用资金差额估计盈亏。

## 2026-12-15 R710 开盘资源修正与同条件重测

按[冻结方案](research-audits/2026-12-15-r710-opening-retest-plan.md)，共享撮合器先处理开盘退出，开盘买入后再处理盘中触线。R708 的 24 条旧净值及画像全部重现，14 条旧资源记录匹配。修正后 14 条两倍成本路径的可识别资金和仓位缺口均为零，新路径无排除日。旧路径排除日逐窗见[新旧表](../data/factor_research/research/r710_opening_retest_result.md)。日线无法验证每笔可成交性。

全期两倍成本对照年化从 21.14% 降至 19.20%，最大回撤从 −11.96% 扩至 −15.59%。按[逐笔配对](../data/factor_research/research/r710_opening_retest_trade_changes.csv)，新增 91 笔净赚 53.98 万元，移除 92 笔原赚 68.56 万元，共同持仓少赚 0.95 万元，合计少赚 15.53 万元。融资组合新增、移除各 108 笔，净多赚 7.80 万元。长路径差异包括后续现金、仓位和跨年持仓变化。

融资组合的三折平均增量年化超额 +0.1595 个百分点、复合收益差 +0.2351 个百分点。优势来自第一折，连续训练差 −1.4038 个百分点。验证两组年化超额均为 −15.26%，无增量。融资全期 2x、3x、5x 年化 17.18%、16.46%、15.01%，均低于对照 19.20%、18.44%、17.01%。2x 回撤深至 −19.58%，平均盈亏比 1.77 对 1.90，利润因子 2.24 对 2.63。额外风险缺少收益补偿，暂不加入。保留观察 v4，未激活。下一步依次检验股东稳定性和券商持续覆盖度。

## R711 前十大流通股东身份稳定性（2026-12-15）

[方案](research-audits/2026-12-15-r711-holder-retention-plan.md)在 82d8bb69 冻结。[结果与完整画像](../data/factor_research/research/r711_holder_retention_result.md)见台账 #395，24 份清单均通过证据检查，12 条对照净值、交易和画像复现 R710。相邻完整季度按唯一姓名交集除以 10，取较晚公告后的首个交易日收盘，次日开盘。以披露期限限制旧名单沿用，最后 4 个信号日缺值。6,947 对完整季度，网格覆盖 99.04%，训练与核心平均秩相关 0.181。公告可见性属历史重建，名称变化和持股门槛会影响匹配。

三折平均增量年化超额 +0.0743 个百分点，复合收益差 −1.2205 个百分点，未入选。逐折独立结算，连续训练保留跨年仓位，年化超额差 −2.9028 个百分点。验证仅诊断，2025-04-08 从 601009.SH 换为 601288.SH，少赚 678.24 元。全期 2x 新增与剔除各 134 笔，另 40 笔有变，共少赚 72,370.50 元。601688.SH 从 2024-08-20 提前到 07-30，少赚 16,140.31 元，新增 08-29 的 600104.SH 赚 58,792.85 元。交易差异含后续资金路径效应。全期 2x、3x、5x 年化 18.26%、17.50%、16.07%。2x 盈亏比 1.90 升至 2.03，Calmar 1.23 升至 1.36，胜率 61.54% 降至 58.97%。降回撤伴随年化超额损失 0.95 个百分点，保留观察，不据此反向或调权。

[r711_raw](../data/factor_research/candidates/r711/r711_raw.json) 已按结果摘要 fa8aee78… 登记至研究集 v13，台账 #396–397。沿用 v4 成员和评分，观察头不变，未激活。下一步按两个 60 交易日窗口检验券商持续覆盖度。

## R712 券商持续覆盖度（2026-12-15）

[方案](research-audits/2026-12-15-r712-analyst-retention-plan.md)在 2b42e3ac 冻结。[结果和风险画像](../data/factor_research/research/r712_analyst_retention_result.md)见台账 #398。24 份清单通过证据检查，12 条对照与 R710 一致。按信号日前两个 60 交易日窗口算机构留存率。原清单 1,301 日沪深均有记录，后续只有深市，最后 14 个信号日缺值。覆盖 93.35%，含 36,338 个有效零，前窗无人覆盖和采集不明均保留对照分。查询日重建无法证明原始发布时间和逐笔完整性。训练与核心日均秩相关 −0.060，尚未单独排除研报密度效应。

2x 三折独立结算，平均年化超额增量 +0.2136 个百分点，复合差 −0.0409 个百分点，未入选。连续训练跨年持仓，年化超额差 −1.7175 个百分点，验证仅诊断。全期 2x、3x、5x 年化 18.32%、17.63%、16.19%。2x 回撤 −14.87%，盈亏比 1.85，利润因子 2.60，Calmar 与对照均约 1.23。新增和剔除各 12 笔，另 144 笔有变。2023-02-03 换出 600028.SH、换入 000157.SZ，少赚 39,902.94 元。全期替换净少赚 44,054.39 元，共同交易少赚 23,695.03 元，合计少赚 67,749.42 元。回撤略有缓解，收益增强依据不足，不改方向或追调权重。

[r712_raw](../data/factor_research/candidates/r712/r712_raw.json) 绑定原结果 9f4c925d… 和研究集 v14，台账 #399–400，仍沿用观察 v4 评分，未激活。随后逐项复核六个旧方向。

## 六项旧定义和六个后备假设（2026-12-15）

[复核表、来源摘要和后备优先级](research-audits/2026-12-15-six-factor-review.md)逐项记录直接加入、反向、降权、残差、行业和状态依据。R691、R694 旧全期均改善，分折训练均未入选。原高向 0.05 两次独立试验已补入 v15，台账 #401–403，观察 v4 不变。R705 需区分动量，R706 需区分事件性质，R708 同条件重测见 R710。R683 按资产缩放的应计信息值得按原权重复核，避免将已有现金质量重复当成独立证据。后备优先核对同行盈利扩散和单季盈利改善加速度。新增机构身份暂不可算，财报事件日严格匹配缺训练期依据。

## R713 低应计残差复核（2026-12-15）

[方案](research-audits/2026-12-15-r713-accrual-retest-plan.md)冻结于 ca1f29eb。[结果、画像和逐笔差异](../data/factor_research/research/r713_accrual_retest_result.md)已发布至台账 #404。24 份运行清单通过，12 条对照复现 R710。沿用研究集 v10 的 accrual，先做低向排名，对核心日排名做带截距回归，再给高残差 0.05。覆盖 100%。训练原始和残差秩日均相关 0.9967，残差与现金质量相关 0.8688，与核心相关 0.0035。它仍与现金质量高度重叠。

训练三折平均年化超额差 −0.2469 个百分点，复合差 −1.2705 个百分点，未入选。逐折独立结算，连续训练跨年持仓，年化超额差 −4.2978 个百分点。验证仅诊断。全期 2x、3x、5x 年化 16.44%、15.72%、14.28%。2x 回撤只收窄 0.20 个百分点，平均盈亏比 1.81、利润因子 2.34，均低于对照。新增 132 笔、移除 131 笔、共同交易变动 39 笔，少赚 207,022.19 元。其中 000617.SZ 从 2024-09-20 提前一天建仓，少赚 6,600.38 元。保留原登记和本次结果，不调权、不与融资拼接。281 只股票的旧年报应计生效晚于一季报，近期可能回用旧值，近期两条 2x 路径交易相同。观察 v4 未变。

## R710–R713 阶段交付（2026-12-15）

[同条件收益风险、交易差异与证据](research-audits/2026-12-15-r710-r713-stage-results.md)汇总截至台账 #404 的研究。核对 96 份运行清单，四轮对照净值、交易和画像均一致。2x 静态对照年化 19.20%，超额 18.89%，最大回撤 −15.59%。没有历史确认的增强项，低融资增加回撤且收益下降，低应计与现金质量重叠。未追加混合回测，联合作用未知。研究集登记至 v15，观察仍为 v4，未激活。后备方向只完成查重和字段检查。历史严格审计仍未通过，详见阶段报告。

## 阶段 02 财务选期（2026-12-15）

[逐字段复核](research-audits/2026-12-15-financial-period-order.md)显示，原序下 15 项共 755,016 格差异消除，含 PB、EP 的 30 项均与独立参考在容差内一致。R710–R713 的共同现金质量输入涉及应计，收益影响待阶段 05 评估。未新增回测或台账记录。

## 阶段 03 季度口径（2026-12-15）

[四表分量与覆盖](research-audits/2026-12-15-financial-ttm.md)复核发现，投资现金流从年内累计改为连续四季后，自由现金流代理改变 4,243 个股票季。其余 29 个财务因子在阶段 02 基础上日频值保持不变。19.20% 仍只作历史参照。

## 阶段 04 台账分段（2026-12-15）

[验收与恢复说明](research-audits/2026-12-15-ledger-segments.md)记录跨段追加、登记及审计结果。原始台账 404 条未改，下次发布从第二段继续。未新增收益研究。

## R754–R762 后续负知识与独立候选复核（2026-12-17）

R754（台账 `lr_2c1fc84e4c8b68932f6c9027`）运行前十流通股东自然人持股比例相邻完整季度变化的低向 0.05 候选，24 条正式路径覆盖 99.0395%；训练平均年化超额差 +0.0803pp、复合差 −0.1688pp，训练未入选、验证未运行，full 2x 年化 15.74%、回撤 −18.53%，弱于 R714 对照。保留为历史负知识，不调权、不晋级、不扩展类别或状态网格。
 R755（台账 `lr_96a141b2c15bd79d30d8d5dc`）运行现金分红 TTM 增长率低向 0.05 复用候选，24 条正式路径覆盖 88.5041%；训练平均年化超额差 −1.3946pp、复合差 −3.6031pp，训练未入选、验证未运行，full 2x 年化 18.33%、回撤 −12.56%，收益弱于 R714 对照但回撤略浅，保留为历史负知识，不调权、不晋级、不扩展股息轴网格。
 R756（台账 `lr_53abdcc0adba8c0d1d281815`）运行股权融资供给 180 日低拥挤高向 0.05 复用候选，24 条正式路径覆盖 100%；训练平均年化超额差 +0.2625pp、复合差 −0.2768pp，训练未入选、验证未运行，full 2x 年化 17.22%、回撤 −13.19%，收益弱于 R714 对照但回撤略浅，保留为历史负知识，不调权、不晋级、不扩展资本配置轴网格。
 R757（台账 `lr_46d9c35353bfed4c47546bb4`）运行 R711 股东留存与 F6 行业相对领涨/个股弱势的固定风险互补组合（等权、总权重 0.15），24 条正式路径覆盖 99.8985%；训练平均年化超额差 +0.7220pp、复合差 +2.1434pp，训练入选；validation 相对增量 +0.6557pp 但绝对超额仍为 −14.60%，未确认。full 2x 年化 17.28%、回撤 −13.46%，保留为风险互补候选，不激活、不调权、不扩展权重网格。
 R758（台账 `lr_e37858f96bed24acf9ef3c27`）运行固定 ERP 风险预算 overlay（T-1 低 ERP 40 分位时暴露 0.75，否则 1.0），ERP 覆盖 100%；24 条正式路径与 R714 对照完全相同，训练和全期增量均为零。结论是当前等权链只使用排名，评分绝对值缩放不会改变仓位、现金或成交路径；真正的风险预算需另立仓位/现金暴露执行研究，不能把评分缩放当成已降低暴露。
 R759（台账 `lr_0c55e7dae714947be952d3a2`）在评分与 R714 完全相同的前提下，仅将执行层改为内置 `up_vol_target_14`（60日、14%目标、50%下限，只缩不放），24 条正式路径真实改变权益曲线；训练平均年化超额差 −1.3977pp、复合差 −4.4472pp，未入选。full 2x 年化 16.46%、回撤 −14.27%，收益下降大于回撤改善，保留为执行层负知识，不调 target/lookback/floor 网格。
 阶段 17 最终验收见 `docs/research-audits/2026-12-17-stage17-final-acceptance.md`：ResearchLedger #450，17 个阶段已完成到当前证据允许边界；R754–R759 保留负知识/风险互补结果；active 仍为 null。研究目标保持 active，后续继续新因子与负向复用。
 R760（台账 `lr_552822b627765dcc014ddf86`）测试 40 日低特质波动核心权重固定 0.75 降权：24 条正式路径，training 年化差 −2.06pp、validation −2.34pp，full 少赚 1.53pp、回撤仅收窄 0.37pp，未入选。R715 的“全期剔除改善”不能直接等价为“保留但降权改善”，保留为历史负知识，不再扩 0.5/0.9 权重网格。
 R761（台账 `lr_c89f641428212c4b74183bc1`）将月末融资买入额/成交额的低向排名对核心日排名做 OLS 残差化，固定残差高向 0.05；残差覆盖 98.51%，training 年化差 −0.6120pp、复合差 −2.4842pp，未入选；full 17.20%、回撤 −19.58%，弱于 R714。残差化没有把融资流量变成独立 alpha，保留为历史负知识，不扩窗口/方向/权重网格。
 R762（台账 `lr_71ef54b9e89482a06a4f498e`）测试重要股东增持公告的180日金额×月度持续性（公告日盘后生效，高向0.05，24条正式路径，因子覆盖100%）。训练平均年化超额差 −0.7947pp、复合差 −2.7795pp，训练未入选、验证未运行；full 2x 年化 17.75%、回撤 −17.84%，弱于 R714 对照。F1/F2 与对照选股完全相同，F3 出现替换并落后。保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。
 R763（台账 `lr_c156cd018d8979671d3a75cf`）测试总资产同比扩张低向（投资/稀释机制，高向0.05，24条正式路径，窗口覆盖99.93%）。训练平均年化超额差 −0.4832pp、复合差 −2.2498pp，训练未入选、验证未运行；full 2x 年化 19.10%、回撤 −16.89%，收益与对照基本持平但回撤更深。F1/F3 与对照选股完全相同，F2 出现替换并落后。保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。
 R765（台账 `lr_05bb3d5f5ace6b87b9283727`）用修正财务模块重放旧 K7/w1.5 + cash-quality 0.25：训练平均年化超额差 +1.0079pp、复合差 +4.7905pp，训练入选；validation 绝对超额 −9.37%（相对对照 +5.88pp）仍为负，未确认。full 2x 年化 19.92%、回撤 −15.19%、Sharpe 1.31、Calmar 1.31，均优于 R714 对照；3x 19.10%、5x 17.53%。保留为高收益进攻/收益增强候选，不激活、不替代对照、不扩展参数网格。
 R766（台账 `lr_de05bca860b824e04c87ff15`）测试12-1动量高向（12个月形成、跳过最近1个月，高向0.05，24条正式路径，覆盖99.70%）。训练平均年化超额差 −2.2904pp、复合差 −7.4080pp，训练未入选、验证未运行；full 2x 年化 14.07%、回撤 −17.78%，弱于 R714 对照。F1/F2 落后，F3 与对照选股相同。保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。
 R767（台账 `lr_5111a681385943bf90429c19`）用修正财务模块重放旧 K6/w1.5 + cash-quality 0.25：训练平均年化超额差 +1.2732pp、复合差 +6.3502pp，训练入选；validation 绝对超额 −9.02%（相对对照 +6.24pp）仍为负，未确认。full 2x 年化 20.86%、回撤 −16.74%、Sharpe 1.34、Calmar 1.25；3x 19.99%、5x 18.44%。与 R765 的 K7（19.92%/−15.19%/Calmar 1.31）形成收益/回撤前沿，保留为高收益进攻候选，不激活、不替代对照、不扩展参数网格。
 R768（台账 `lr_c3b3fc58b6c935c9fd31eeab`）在修正 K6 上加 R711 股东留存 0.05 风险互补：训练平均年化超额差 +1.5642pp、复合差 +7.0192pp，训练入选；validation 绝对超额 −9.02%（相对对照 +6.24pp）仍为负，未确认。full 2x 年化 19.58%、回撤 −12.51%、Calmar 1.57、盈亏比 1.98、利润因子 2.47；3x 18.79%、5x 17.19%。保留为风险互补候选（最低回撤/最高 Calmar），不激活、不替代对照、不扩展权重网格。
 R769（台账 `lr_b3b11fd80ceac156b171d760`）在修正 K7 上加 R711 股东留存 0.05 风险互补：训练平均年化超额差 +1.0984pp、复合差 +5.0741pp，训练入选；validation 绝对超额 −9.37%（相对对照 +5.88pp）仍为负，未确认。full 2x 年化 **21.83%**、回撤 **−14.51%**、Sharpe 1.37、Calmar 1.51、盈亏比 1.82、利润因子 2.67；3x 20.98%、5x 19.34%。保留为最高收益进攻候选，收益与回撤同时优于 R714 对照，但仍不激活、不替代对照、不扩展权重网格。
 R770（台账 `lr_6d9f8a366af7993ee9635ac4`）对 R769 vs R765 做只读归因：full 2x/3x/5x 收益 +1.91/+1.89/+1.81pp、回撤改善 +0.69/+0.84/+1.27pp；validation 与 R765 完全相同、recent −0.94pp、F3 −0.83pp。结论是 full 增益来自连续路径状态，不是验证期新信息；交易级归因因曲线/成交未保存而不可得。R769 仍为高收益进攻候选，R768 仍为风险互补候选，均不激活。
 R771（台账 `lr_ee1e2f03b5a2563c4d70d8f8`，叙述修正 `lr_d7d6a7a9fe62136f3ab7eed6`）对 R768 vs R767 做只读归因：full 2x/3x/5x 收益 −1.27/−1.20/−1.24pp、回撤改善 +4.23/+4.29/+4.20pp、Calmar +0.32/+0.30/+0.23；validation 与 R767 完全相同、recent −0.92pp、F3 −1.21pp。结论是 R768 为“以收益换回撤”的风险互补候选，不是收益增强；原始 Markdown 的模板叙述已由 append-only amendment 修正。
 R772（台账 `lr_f6be5fd2a0c94b6744419180`）对 R769 vs R765 做 2 条 full 2x 确定性交易级重放：曲线与成交 SHA 全部匹配，K7 208 笔 vs K7+R711 214 笔；共同 85、新增 129、移除 123，持仓重合率 25.22%；共同 PnL −8,252.50、新增 +944,232.97、移除 779,601.22、净差 +156,379.25；新增交易利润因子 3.08/盈亏比 2.01，移除交易 2.53/1.31。结论是 R769 的增益来自广泛交易替换，不是一两笔异常；但仍不能解释未实现路径或验证期负超额，R769 仍为高收益进攻候选。
 R773A（台账 `lr_f424f30148cc09aea97f7e53`；R773 失败尝试 `r773_r769_p8c2_attempt1_failure.json`）在 R769 评分不变下测试 p8/c2：训练 +2.5451pp/+5.6226pp 入选，但 full 19.17%/−16.36%、validation −18.14%（增量 −8.77pp）、recent −1.47%，全面弱于 p10/c3 的 21.83%/−14.51%。p8/c2 关闭，不加入高收益进攻前沿。
 R774（台账 `lr_13d0a774c0f61075eb29031c`）发布候选前沿处置：R714 仍唯一对照；R769 为最高收益进攻候选（21.83%/−14.51%/Calmar 1.51），R768 为风险互补候选（19.58%/−12.51%/Calmar 1.57），R767/R765 为参照；全部训练入选、验证未确认、active=null。下一阶段只寻找能改善 validation 绝对超额和 recent 的独立新信息，不重复同轴权重/残差/执行网格。
 R775（台账 `lr_e91bc1c9253d9ace0846b0c2`）测试 R769/R768 的 50/50 等权评分混合：训练 +2.2675pp/+9.5974pp 入选；full 2x 23.01%、回撤 −14.34%、Sharpe 1.46、Calmar 1.60、盈亏比 2.11、利润因子 2.89；3x 22.24%、5x 20.60%。收益与 Calmar 均超过两条单腿，validation −9.02% 仍未确认。保留为最高收益/最高 Calmar 的收益增强候选，不激活、不替代对照、不扩展混合权重网格。R774 前沿已由 `lr_37489c2265efd4043ed12fe0` 追加修正，将 R775 加入候选前沿。
 R776（台账 `lr_862bc564e7fdce59d1559090`）对 R775 做 2 条 full 2x 确定性年度/滚动归因：2022/2023/2024/2026 分别跑赢 HS300 +20.24/+31.47/+29.31/+15.87pp，2025 仅落后 −1.55pp（绝对 +16.11%）；252 日滚动超额正比例 74.67%，中位 +17.73pp；最深回撤 −14.34%、121 个交易日恢复。仍是同一历史路径披露，不改变 validation 未确认和 active=null。

### 2026-12-18 R791 流程失效与 R792 事后审计

R791 原始预注册、结果和 Markdown 字节全部保留；台账 #481 因冻结命令实际执行了收益回测、运行入口未先校验预注册而追加 #482/#483 失效记录，不得用于 R775 的晋级、否决或独立确认。详见[流程失效记录](research-audits/2026-12-17-r791-process-invalidation.md)。

R792 已先提交并推送纯设计预注册 `479b9028…`，随后运行 1 条 50/50 确定性重放和 2 条固定 full 2x 扰动；台账 #484。`frozen_full_2x_result_variants` 同族 N=82，抽样离散度 DSR 0.7135，观测族离散度 DSR 0.9944；45/55、55/45 的曲线、年化、回撤和 Calmar 都与 50/50 相同。该结果为 post-hoc diagnostic，不能解释为独立确认。R714 仍是唯一当前对照，R775 仍训练入选、验证未确认、active=null。

下一阶段不再重复 DSR、同轴权重或固定池内无依据的因子后缀。优先寻找新的独立经济信息；若只能在当前固定 283 池上做已有字段的残差/权重变体，默认不预注册。当前已知明确关闭的方向包括利润率水平、营收/净利润增长、日内短期反转、规模、现金转换周期、营业杠杆与 ROE/价值同轴；资产周转率只保留 risk_complement_only。

### 2026-12-18 R793 历史成分重组事件：覆盖受限

R793 以 R381 historical membership snapshots 在研究区间内 14 个成员变更日，识别纳入 136、剔除 136；按下一交易日开盘到 5/10/20 日后开盘、事件前成员等权基准计算统计。由于本地 Kline 对剔除成员覆盖不足，20 日有效纳入 101、剔除仅 10（剔除仅 5 个事件日），低于预注册的每类 20 事件边界。[结果与处置](research-audits/2026-12-18-r793-index-reconstitution-event-results.md)追加台账 #486 coverage-limited amendment，原始结果保留但不作因子或 alpha 推断；不得事后只测纳入或降低门槛。只有补齐完整历史成员价格后，才允许以新预注册 reopen。

### 2026-12-18 R794 / R795：绑定修复后补齐最后两个组合假设

R788（R775+资产周转率 0.05）与 R785/R785A（R775+规模 0.05）此前仅因引擎模块 `CONTROL_VARIANT` 未绑定 R775 而失败。本轮在 runner `_module()` 中显式设置 `arm.engine.CONTROL_VARIANT = CONTROL` 后单独预注册重开：R794 训练 +0.7542pp/+2.9501% 入选，full 2x 25.50%/−14.04%/Calmar 1.82（对照 R775 23.01%/−14.34%/1.60），validation −15.98% 未确认；R795 训练 −7.4237pp/−25.1724% 未入选，full 18.49%，规模轴正式关闭。台账 #487–#488。固定 283 池内已无未测试的本地独立假设，详见[研究是否到极致评估](research-audits/2026-12-18-research-exhaustion-assessment.md)。

### 2026-12-19 模拟盘前全链路收口（R804C / R802 / R805 / R806 与本地独立信息复核）

- **R804C 影响测量（台账 #496）**：精确复现 24 条旧端路径，并隔离撮合修复与宏观校准两类条件影响；同分数下新旧撮合 24 路径不变，固定池严格过去 252 观测宏观校准版 R775 全期 2x 为 16.742%/−14.988%，低于唯一当前对照 R714（19.107%/−15.587%）。早前未提交草稿 R804/A/B 按台账 #495 禁止执行并留存说明。详见[R804C 影响测量](research-audits/2026-12-18-r804c-impact.md)。
- **R802 历史动态成员敏感性（台账 #497）**：复用 R804C 24 条固定池路径，在 R381 422 只历史成员每日 300 股口径上新增 24 条路径。动态 full 2x：R714 为 12.652%/−18.208%（官方全收益超额 +10.023%），严格过去 R775 为 13.704%/−14.450%（+11.161%）；但两者在验证期全收益超额均为负、近期年化均为负且 3x 超额转负，均未获得样本外确认。详见[R802 动态成员结果](research-audits/2026-12-18-r802-dynamic-results.md)。
- **R805 历史无账户影子信号与输入截断预检**：只读预检通过临时目录隔离矩阵磁盘缓存（`data/` 0 写入）；R714 固定 5 截点与动态 1,169 交易日逐日真实 `StrategyEngine` 对照 0 漂移（14 个成分移出日共 136 次移出含 4 次缺价均精确匹配），动态 5 截点从原始输入截断重算全部 18 个评分阶段最大差为 0。同时核验 `paper_ready_hs300_liquidity_anchor_v1` 仅为执行锚（固定 2026-12-07 成分快照至 2027-01-06，不代表 alpha），R714 尚未迁移至在线 `paper_ready`，并逐项列出最低佣金 5 元、次日开盘盘后记账、整笔/冲击成本及公司行动 `pending` 边界。详见[R805 影子信号与模拟盘边界](research-audits/2026-12-19-r805-shadow-signals.md)。
- **R806 R802 股本遗漏复核**：R802 初始动态矩阵未接入本地 R613-D 历史股本（`total_shares` 全 NaN）；补入严格 PIT 总股本后，327,900/327,900 成员日 100% 覆盖，真实未复权总市值最小 135.07 亿元（共享 `close` 口径最小 76.29 亿元），高于 10 亿元门槛，entry 计数与 R802 #497 100% 匹配、经济信号漂移 0。另行影响脚本曾报告 `14,615 / 14,220` entry 差异，但 `preflight_r806_r630_signal_impact.py:425` 错误 patch 实例而非 static 方法，导致 `legacy_entries=0`，该差异是假阳性而非真实市值过滤影响。历史审计结果不改写；准确更正见[2026-12-20 法证审计](research-audits/2026-12-20-forensic-audit-and-architecture-remediation.md)。
- **本地独立信息复核与重启门槛**：明确当前本地缺乏可靠逐版本首发财务数值与分析师盈利预测修订链；R749 修正现金流重启须先独立预注册覆盖/相关性/核心残差诊断；§1.7 获批范围限于历史成员价格、官方全收益指数与真实首发公告时点。详见[本地独立信息复核与重启条件](research-audits/2026-12-18-local-information-review.md)。
- **当前状态**：`active_version=null`，未创建模拟账户、未绑定策略、无定时任务、无前向采集；等待用户批准下一阶段决策。
