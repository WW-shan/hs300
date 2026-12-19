# 研究标准化与证据门禁

本文是 `data/factor_research`、`scripts/research_*.py` 和后续因子研究的执行规范。它不替代 [`CONTRIBUTING.md`](../CONTRIBUTING.md) 的数据契约、测试和复审要求；两者同时适用。

> 本章中的“门禁”只指保证历史研究证据可信的必要约束，不是用月度盈亏、单窗回撤或某个比率机械筛掉因子。研究目标与方向以 §1.1、§1.2、§1.3 为准。

## 1. 五类研究

| 类型 | 用途 | 必须满足 |
| --- | --- | --- |
| `project_formal` | 产生组合收益、回撤、Sharpe 或策略结论 | 使用项目 `DataStore -> KlineRepository -> BacktestEngine -> StrategyBacktestService.run_with_evidence`；`persistence=saved`、`lookahead=passed`、`execution_timing=passed` |
| `statistical_screen` | 因子 IC、相关性、覆盖率、统计准入或参数稳定性 | 使用项目数据；写明输入哈希、统计方法和窗口；不得冒充组合收益结论 |
| `attribution` / `derived_analysis_only` | 解释已冻结结果、bootstrap、归因、综合审计 | 必须引用源结果哈希；只能读取冻结结果；不得重新选样或晋升版本 |
| `feasibility_probe` | 外部数据或覆盖可得性检查 | 明确外部来源；不得声明可交易性、收益或生产可用 |
| `diagnostic_simulation` | 外部数据或自写模拟，仅作诊断/负知识 | 明确 `active_version=null`、不生成订单/纸面目标；不得冒充项目正式回测 |

私有运行资产（`data/strategies/custom/`）属于 `private_runtime`，不进入公共研究证据台账。

## 1.1 收益目标、风险预算与因子再利用（2026-12-09 起）

本项目的首要研究目标是**长期、成本后可复现地跑赢 HS300，并在可承受风险内争取较高收益**。高收益候选可以伴随更高波动和回撤；评价的是风险是否获得足额收益补偿，而不是单纯追求低波动、每月盈利或每个子时段都为正。月度/季度正负、最差月份、bootstrap 正收益概率和 `time_concentrated` 只作风险披露，不得单独否决因子或组合。

- **统一收益—风险画像**：新因子和组合至少报告全窗/train/validation/recent 的年化绝对收益、年化超额、累计超额、Sharpe、超额 Sharpe、Sortino、Calmar、MDD、跟踪误差、平均盈亏比（平均盈利/平均亏损绝对值）、profit factor、胜率、上行/下行捕获及 2x/3x 成本表现；5x 仅作压力披露。缺数据须标 unknown，不得用单窗口或单一比率替代完整画像。
- **收益优先但要求风险补偿**：排序优先看成本后年化超额及其 Sharpe/Sortino，再看 Calmar、盈亏比和 MDD。高 MDD 不自动淘汰；只有收益不足以补偿风险、成本后优势消失、风险来自不可交易/前视/证据缺失时才淘汰。Pareto 前沿同时保留“较高收益”和“较低风险”候选，禁止只选最低回撤点。
- **train 选参、validation 确认**仍是证据分工；不得根据 validation/recent 结果回选参数。参数目标必须包含收益项，不能只最小化波动或回撤；单次 train Sharpe 选参需配合折内稳定性或 Pareto 诊断。
- **负信号不是废因子**：train/full 中持续为负的 IC 或增量收益可在新预注册中反向使用。因子集以 `direction=low` 表达反向 alpha；权重仍为非负暴露预算，真实带符号得分为 `sign(direction) × weight × factor_rank`。不得把“负权重”误写成杠杆或做空股票。
- **弱、reject、冗余不是删除理由**：分别评估直接加入、反向、降权、对核心因子残差化、按宏观/门控状态启停及行业内使用。高相关因子可降权或残差化；单窗口失效者可保留为状态化候选；覆盖不足者标 `not_computable`/`coverage_limited`，待本地数据条件满足后再评。所有处置及源结果哈希进入因子库和 ResearchLedger，不能只留在一次性脚本。
- **组合增量优先于孤立 IC**：因子是否进入研究因子集，主要看加入核心库后的成本后收益—风险增量、与核心的相关/残差信息和状态互补性；IC、BH-FDR 和月度稳健性是支持证据，不是笼统的一票否决项。
- **硬边界不放松**：无前视、数据/代码/矩阵哈希绑定、真实项目回测证据、成本与成交约束、不可变发布、无杠杆和 `active_version=null` 仍然强制执行。放宽收益筛选不等于放宽数据诚信或晋升纪律。


## 1.2 统一研究链与研究执行边界（2026-12-12 起）

- **只有一个研究工作台**：评分、回测、因子登记、因子集和证据发布继续复用现有共享模块与既有 K7/R659A 基线；不新建平行工作台、生产评分分支、回测框架或另一套因子库。每轮只新增本研究的薄 runner、必要测试和研究文档，不把研究问题扩张成通用门禁或重复基础设施。已有通用数据质量、缓存和调度能力保持原职责，不为研究临时改造。
- **研究候选不等于模拟盘策略**：`admitted_for_research`、`watch_only` 或 `diagnostic_only` 均不代表可绑定 paper。模拟盘必须具备正式 active 版本、当前输入可见且不陈旧、可被 paper 入口加载的策略对象，并通过无订单 shadow 观察与执行压力验证；paper 闸门拒绝的 `research_only`、自定义仓位或缺失策略代码不得通过改配置或放宽闸门绕过，先记录为不可运行候选，再决定是否另立研究版本。
- **只做本地历史研究与经批准的历史数据补齐**：当前冻结对照使用283只样本，截止日为 `2026-11-05`；经批准的历史成员敏感性按§1.7另轮预注册股票池，不受固定283的定义限制。明确幸存者偏差，不冒充历史PIT或独立OOS。不向前采集、不同步、不创建定时任务，不生成订单、纸面目标或active版本；通用调度功能不删除，但研究runner不得隐式触发。历史数据补齐须经用户明确批准，按§1.7执行。
- **研究流程保持轻量**：先写研究问题与少量候选，冻结输入和评价口径，再做统计或组合回测；冻结前只准做定义、覆盖、绑定及非收益 smoke，不准先跑正式 IC/组合收益再补预注册。历史 runner、预注册和结果不可原地修改，失败只追加 amendment 或新版本。
- **train 负责选择，validation 只确认，recent 只披露**：不得根据 full、validation 或 recent 回选方向、因子、权重、期限或状态阈值。没有赢家是有效结果，不为了产生赢家追加同轴后缀。
- **解释路径差异**：已有分折与连续训练结果时并列披露，注明初始现金、跨年持仓和期末结算差异。必要时按股票和实际建仓日核对两条路径的重合度。连续训练与重合度仅用于解释，不改变分折选择，不单独否决候选。
- **选择必须先看收益增量，再看风险补偿**：train 候选至少需要平均增量年化超额和复合增量收益同时严格为正；缺失、布尔或非有限值不能填零冒充通过。然后在 `(平均增量年化超额, 平均增量 Sharpe, 最差折 MDD)` 上做收益—风险 Pareto，并按平均增量年化超额、复合增量收益、平均增量 Sharpe、最差折 MDD、冻结顺序排序。最低折 Sharpe 仅披露，不作硬资格；MDD 只作为 Pareto 维度和风险画像，不能独立否决。不能从负收益点里选“最不差”的点，也不能只最大化最小 Sharpe 而牺牲收益目标。
- **确认不偷换概念**：无 train winner 时，validation/recent 的既定网格仍可作为诊断披露，但 `not_run_as_confirmation` 只表示没有进入确认，不表示这些网格没运行。有 winner 时，仅当 selected 的 validation 绝对年化超额与相对基线增量都为正，才称 `confirmed_positive`；处于旧 `-2pp/-1pp` 容差但仍为负只能保留 `not_confirmed`/watch，不能包装成确认。
- **残差语义必须一致**：与 R661A/R671A2 统计血缘对应的 residual，控制变量是每日 `rank(core_score)` 的带截距 OLS；使用原始 `core_score/100` 时必须另称 `raw_core_score_residual`，不能声称等价。raw/residual 的相关性需要披露，不能当成两个独立确认样本。
- **先复用冻结结果，再新增回测**：对旧候选先做直接、反向、降权、残差、状态化和负知识的处置复核。full/recent 只能用于描述和机制归因，不能反过来改写原 train 选择。只有尚未被冻结结果回答的明确假设，才值得少量新运行；不因因子未入选、某折为负或覆盖不足而删除它。
- **停止同轴扩张**：raw→residual、0.05→0.10、blend、40/60/80、止损、持仓数、状态开关不是独立新信息轴。没有新的经济字段、信息集或 train 内可证伪机制，不重复大网格；优先少量预注册备择和已有资产的收益—风险重估。
- **研究与子代理边界**：经授权的 DeepSeek 和 GPT 可承担只读审查、独立复算和薄 runner 实现，主代理必须核实实际指令、工作区改动与结果，等待并整合仍在运行的任务；不得把断线、密文未读或一句“完成”冒称为审查通过。
- **复现与无前视分开证明**：原始评分、默认基础筛选、历史预热、最终归一化和离散候选均属于策略定义，接入现有引擎时必须追踪实际调用。用原全训练校准固定后比较历史prefix，只证明同一校准的代码一致；不能证明校准在训练早期已可获得。发现原链与既定PIT修复不一致时保留冻结定义，另立最小修正版本，不通过改口径追求指纹匹配。
- **修正影响按单一差异解释**：若共享修复有多个彼此独立的影响轴，先定义可识别的条件性比较。末端执行影响固定原评分与成员；信号校准影响固定撮合与成员。只有研究假设需要估计交互时才预注册额外组合单元，不为归因默认扩成完整因子网格。

## 1.3 历史路径与当前统一研究线

- R656–R671A2 的逐轮复核见 `research-audits/2026-12-12-r656-r671a2-research-direction-audit.md`。其中 R662 的负增量入选、R663/R664/R668/R670 的单折 Sharpe 硬资格、R661A `state_candidate` 被 R667/R668 当普通组合候选，以及 R671 的冻结前统计 smoke，均属于需要停止沿用的偏差；不得复制到新研究。
- R661A 的 `state_candidate` 是 posthoc 负知识，`state_alpha_status=not_validated`，只能在一个预先声明且可证伪的状态假设下研究；不能直接当作普通固定权重候选。若确有新的经济或期限假设，必须明确说明它不是对原标签的默认继承，并单独预注册。
- §3 的 `excess-v1`、防御 profile 与前向 OOS 是旧历史路径的冻结契约，不是当前高收益研究线的新筛选规则。当前只做历史诊断，旧门槛不得重新引入，也不以历史结果替代前向 OOS；任何生产晋升均不在当前研究范围内。
- §2 的标准验证沿用现有合同与模块，不另行扩展 GBM、manifest、hash 或预注册门禁来代替研究。统计预检、IC 和 bootstrap 是支持证据，不是收益目标本身。

## 1.4 唯一当前研究对照

当前研究对照定义仍是 [R714 修复财务口径后的静态组合](../data/factor_research/research/r714_financial_correction_replay_result.md)：固定 R630 的 283 只股票，R659A p10/c3，关闭宏观和 EP，13 项核心有效排名等权，加现金质量残差 0.25。R804C 与 R807 在 fixed-283 口径复现约 19.11% 年化、−15.59% 最大回撤；R802 的 dynamic-422 敏感性下，R714 为 12.652% 年化、−18.208% MDD。动态结果不是 fixed-283 基准的替代版本，不同宇宙不可直接比较或混称为同一收益。新因子和组合研究仍应与固定对照比较，并在研究问题涉及成分变化时另列动态敏感性。

上述数字是财务修复后、2026-12-18末端撮合修复前的冻结参照，不是新执行版本已复现的成绩。共享评分、财务或撮合修复后，先核对实际依赖和历史影响：能证明不受影响的路径沿用原证据；受影响或末端状态未知的路径另轮预注册同条件测量。对照定义不因修复自动更换，但新旧执行版本的收益不能直接排名。受阻末端持仓估值必须与真实卖出、现金、已实现交易分开披露，不能将估值记录计数解释为成交数。

历史基准继续保留原结果，但不参与当前排名：早期核心和 R578 用于核心因子筛选；K6/K7 用于盈利收益率门控和高收益因子研究；R710 静态组合用于确认开盘撮合修复后的表现，现因财务计算统一而退出当前对照；旧宏观门控组合只解释当时机制。只有明确预注册且说明原因的研究假设才能改变当前对照。不同撮合、评分或财务版本的结果不能直接排名。

## 1.5 状态与风险收益披露

新报告分别记录运行、训练选择、验证确认和研究处置，不复用单个 `validation_status` 代替四件事。`not_run` 只表示未进入确认程序；已经运行的验证、近期和全期窗口必须如实披露。

每项因子研究至少保留名称、经济假设、公式、字段、可见时点、方向、权重、排名或残差方式、轮次、训练与验证结果、成本后收益和回撤变化、失败原因、可复用方向、证据路径及当前处置。登记定义、研究集成员、实际评分成员和观察版本分别表达。

风险收益画像同时列出收益、风险、交易和资金使用。回撤恢复时间、连续亏损、收益集中度、换手率、仓位与现金利用率无法从冻结证据得到时写 `unknown`，不得填零或作为机械淘汰条件。补充指标用于解释收益能否补偿风险，不改变预注册选择规则。

## 1.6 候选前沿与处置（2026-12-17 起）

- **唯一对照不随候选改变。** 当前对照固定为 R714 `static13_cq`。R765、R767、R768、R769 是研究候选或前沿参照，不能成为新研究的默认基线，也不能替代 R714。
- **候选角色分开记录。** 每项候选必须标明研究角色：最高收益进攻、风险互补、收益/回撤折中、高收益单腿参照或已关闭。角色不因单窗或全期表现自动变化。
- **验证未确认不得改写。** 训练入选但 validation 绝对超额或增量未同时为正时，只能称“训练入选、验证未确认”。full-only 或连续路径改善只能作路径证据，不能称独立确认。
- **无前向数据时不冒充 OOS。** 按用户约束不向前采集、不扩展截止日；历史数据补齐按 §1.7 执行。不得把历史 full 路径或重复 validation 称为前向样本外。
- **执行集中度只做单一预注册备择。** 同一评分下只允许一个事先声明的 max_positions/industry_cap 备择；失败即关闭该备择，不扩展 p9/p7、cap1、止损或持有期网格。
- **候选处置进入台账。** 角色、验证状态、禁用条件和下一阶段优先级必须写入研究全史和 ResearchLedger；正负结果都保留，删除或静默弃用不允许。

## 1.7 历史数据补齐（2026-12-18 用户批准）

- **范围**：经用户明确批准后，可为补齐本地历史研究前提联网获取**历史**数据：历史成分成员及其价格、官方全收益指数、真实首发公告时点。仍然禁止向前/实时采集、定时任务、生产同步、生成订单或自动激活任何版本。
- **每次补齐必须记录**：数据源、接口与请求参数、抓取时间、原始文件 SHA-256、覆盖区间、缺失原因；作为独立本地快照存储，不覆盖已有快照。
- **不得改写冻结证据**：补齐数据只能用于新的预注册研究，或对既有结论的新版本复验；已冻结预注册、结果和台账记录保持原字节。
- **补齐后必须重新评估受影响的历史结论**，例如 R790 固定池幸存者偏差、R793 剔除成员价格覆盖、R789 全收益基准，并按各自新预注册执行。
- **补齐不能替代独立前向 OOS**：历史数据再完整也只是历史样本修正，不构成前向样本外确认。

## 2. 标准验证套件

新增或字节变化的研究必须按 `docs/superpowers/specs/2026-11-28-standard-research-validation-design.md` 提供 `metrics.standard_validation`：

- `project_formal` / `synthetic_market_stress`：GBM 必须完成至少 100 条路径、4 个情景、2 个相关性和 2x/3x/5x 成本轴，必须有同路径等权基准、无杠杆、确定性重放和至少两张 PNG。
- 参数搜索：必须使用 `train_select_validation_confirm`，训练期选参、验证期确认，近期/测试只披露；必须输出参数路径图、收益-MDD Pareto 图和 bootstrap 图。Bootstrap 必须由选中候选的真实权益曲线做确定性 moving-block 重采样，记录 block size、路径数和 seed；不得用收益/MDD 加减乘除伪造分位区间。
- 图像与 JSON/Markdown 一样必须有 sidecar、进入 ResearchLedger，并使用不可覆盖发布。
- 历史结果按 grandfather hash 保持原样；新结果没有标准验证回执时合同审计 fail-closed。

## 2.1 数据准入、标签窗口与全库试验

- 研究输入清单由 `app.factor_research.research_data_manifest` 生成；`strict_pit` 必须提供 `available_at`，缺少发布时间的历史重建只能标为 `reconstruction_proxy`。
- 扩展表审计必须同时绑定配置哈希、数据集路径、分区数和最后分区；任一变化都标为 `audit_stale`，缺少数据集状态标为 `audit_unverifiable`。
- P6 必须按扩展表 `config_id` 分别加载最新审计，不能让最后一份审计覆盖其他扩展表的上下文。
- `event_sparse` 扩展字段必须使用显式 taxonomy（数据类别、PIT 提示、零值语义、每日最小有效标的数），并满足 40 个有效日；09:25 竞价扫描只按命中行落盘，不得把过滤后的 19 行冒充全市场横截面。
- `audit_stale` 也必须进入 P6 的 blocked `factor_audit` 任务；陈旧审计不得因为“没有新分类”而从待办中消失。
- 预测标签必须记录 `label_end`，训练和验证按标签完成日切分；跨边界标签进入 purge 区，recent 只能披露。
- 正式试验进入 `app.factor_research.trial_registry`。一个 `trial_family` 完成后必须关闭，关闭后不得再加入新候选；审计重算该 family 的 BH-FDR 与 scope hash。

### 2.2 幸存者偏差披露（2026-12-17 起）

- 当前 R630 固定 283 池结果必须标注 `current_constituent_research`，不得直接称为可交易历史 alpha。
- R790 审计显示：当前 283 池等权年化 14.48%，R381 历史全成员等权 8.92%，偏差约 +5.56pp/年；历史∩当前 9.11%，偏差约 +5.37pp/年。
- R797补价后的[R801A复核](research-audits/2026-12-19-r800-r801a-results.md)为gross等权方法诊断：固定池14.4814%、历史全成员4.9588%、交集9.1113%，前两者差9.5225pp/年。缺价内连接重分配、跨缺口收益及停牌/退市处理不完整，不能把差值当作因果偏差或从策略收益直接扣减；R790原字节保留。策略敏感性须独立预注册，并在逐日历史成员内重新计算排名、残差和混合，不能只对固定池最终信号作成员过滤。
- 规模、流动性、质量、低波等可能受成分选择影响的因子，若没有历史成员动态池敏感性，只能用于机制研究，不得用于实盘权重决策。
- 后续优先建立历史成员动态池的因子重算能力，而不是继续在固定池上调参。详见 [R790 审计](research-audits/2026-12-17-r790-survivorship-audit-results.md)。

## 3. 正式回测的硬门禁

`backend/app/factor_research/evidence_guard.py` 的 `require_formal_evidence()` 必须直接跟在 `run_with_evidence()` 之后调用。除 `evidence`、持久化、前视和执行时点检查外，还必须验证实际 `data/backtest_runs/<run_id>.json` 的 SHA-256。合同生效后的 `project_formal` 结果使用 `formal_evidence.schema_version=2` 并携带 `manifest_path`、`manifest_sha256`。

5x 成本是压力诊断，不是硬否决条件；没有杠杆时，最大敞口不得超过 100%，`active_version` 必须为空。

### 3.1 超额收益门禁（目标 B：相对 HS300 超额）

当研究目标是相对 HS300 的持续超额收益，而不是组合绝对收益时，使用独立超额门禁：

```python
from app.research.gate_policy_excess import evaluate_gate_policy_excess

result = evaluate_gate_policy_excess({
    "id": "candidate_id",
    "relative_metrics": {
        "excess_hs300_annual": 0.085,
        "excess_hs300_recent": 0.05,
        "excess_sharpe": 0.45,
        "downside_capture": 0.85,
        "upside_capture": 1.15,
    },
})
```

- 模块：`backend/app/research/gate_policy_excess.py`；策略版本 `excess-v1`；`target_type="excess"`。发布证据时用 `policy_document()` 取得可序列化策略文档，用 `policy_sha256()` 绑定策略指纹。
- 基准：主基准 `hs300_index`，辅助基准 `hs300_equal_weight`。
- 指标口径：`excess_hs300_annual` 为年化超额收益；`excess_hs300_recent` 为近端窗口超额收益；`excess_sharpe` 为年化超额收益 / 跟踪误差；`downside_capture` 为策略下跌日收益 / HS300 下跌日收益；`upside_capture` 为策略上涨日收益 / HS300 上涨日收益。
- 硬门槛（全部满足才返回 `qualified_for_excess_review`；默认 `capture_profile="symmetric"`）：
  - `excess_hs300_annual >= 0.08`
  - `excess_hs300_recent > 0`
  - `excess_sharpe >= 0.4`
  - `downside_capture < 1.0`
  - `upside_capture > 1.0`
- 防御型低波候选可使用 `capture_profile="defensive"`：仍要求前三项核心超额门槛和 `downside_capture < 1.0`，但 `upside_capture` 只要求 `> 0`。该 profile 只改变评估语义，不修改冻结的 `POLICY` 文档或 `policy_sha256()`；结果会同时报告 `capture_profile` 与 `evaluation_profile_version`。防御 profile 仍不允许 active、订单或生产启用，正式晋升前必须有前向 OOS。
- 缺失、布尔或非有限数值一律 fail-closed；失败项写入 `failed_reasons`，不得回退到绝对收益门禁。
- `qualified_for_excess_review` 只表示可继续研究复核，不等于 active、订单、纸面目标或生产启用；正式晋升前仍需前向 OOS。
- 数据完整性、正式证据和 no-leverage 规则仍由研究合同与 `require_formal_evidence()` 执行，本门禁不替代它们。
- 该模块独立于 `gate_policy_v2`：v2 模块、策略 JSON、审计脚本和审计测试的字节被 R369 对账证据绑定，不得为新增模式原地改写；绝对收益路径继续使用 `evaluate_gate_policy_v2()`。

## 3.2 基准口径（2026-12-17 起）

- 主基准 `hs300_index` 是 `000300.SH` 价格指数 close，不含股息再投资；使用该基准的超额必须明确标记为 `price_index_excess`，不得直接称为全收益超额。
- 若研究结论声称“全收益超额”，必须使用官方 HS300 全收益指数；没有官方数据时，只能用股息率代理做敏感性披露，并明确代理字段、覆盖和不是官方指数。
- R789 已给出当前代理口径：等权股息率约 2.40%、中位 1.85%；价格指数下 R775/R714 年化超额 22.74%/18.79%，等权代理下降至 21.40%/17.30%，3.0% 压力下 21.04%/16.89%。详见 [R789 审计](research-audits/2026-12-17-r789-hs300-total-return-audit-results.md)。
- R798已补齐官方H00300全收益指数：同一冻结full 2x路径，R775/R714对官方全收益的年化超额为21.09%/16.95%。R789仅保留代理敏感性的历史用途，不再将官方基准缺失列为当前待办；这些超额不证明本轮末端修复后的组合已复现。
- 基准口径改变不自动改写冻结结果；新结果必须同时披露价格指数和可用的全收益代理/官方口径。

## 4. 结果、哈希和不可变规则

- 每个研究 JSON/Markdown 都应有同名 `.sha256` sidecar。
- 历史结果不可原地改写。类型修正、口径修正或证据补录必须新增带日期的 amendment / 新版本，并引用原结果哈希。
- 历史 `project_formal` 结果可通过 amendment 绑定实际 `data/backtest_runs/<run_id>.json` 的 SHA-256，但不得把原结果追溯改写成 schema v2，也不得据此晋升 active 版本。
- 研究台账必须记录 runner、状态、标准类型、处置和文件哈希；审计器不得用未版本化的 LEDGER 覆盖已有台账。
- 删除只适用于可证明无用的临时目录、缓存、重复中间台账；被删除项必须可从审计记录或 Git 历史追溯，不得删除已冻结的正式证据。

### 4.1 组合回测预注册的可复现性绑定

自 `2026-12-08T00:00:00Z` 起创建的 `project_formal` / `diagnostic_simulation` 预注册，只要 `parameters.portfolio_binding_required=true` 或 `gates` 含 `excess` / `beat` 类键，即视为组合回测类，必须在冻结前同时绑定：

- `input_hashes` 中每个窗口的 kline tree hash（R630 风格 `kline_daily_enriched_window_<window>` 或 `kline_tree_<window>`）与完整树 hash（`kline_daily_enriched_full` / `kline_tree_full`）。
- `parameters.prepared_matrix_binding.windows.<window>`（或等价 input_hashes 指纹）中的 `symbols`、`dates`、`rows`、`close_sha256`。
- `parameters.runtime_code_binding.code_sha256` 及 `files` 中 `backtest/engine.py`、`backtest/strategy.py`、`backtest/matrix.py`、`strategy/engine.py`、`strategy/scoring.py` 五个文件的逐文件哈希。

缺少任一类或任一键时 `ResearchPreregistration` 必须 fail-closed；生效时间前创建的预注册按 grandfather 原样解析，不受该门禁影响。

## 5. 入口与分类规则

- 新增 `scripts/research_*.py` 前先确定五类研究之一，并在结果中写入 `research_type` 或登记到审计映射。
- 直接调用 `service.run()` 不产生正式证据，不能作为收益结论入口；应改用 `run_with_evidence()` 并调用 guard。
- 间接调用已有正式 helper 时，helper 本身必须包含 guard；审计器只把带 guard 的 helper 回执视为正式链路。
- 自写 `simulate()`、ETF 曲线、overlay 或自定义收益路径，无论是否读取项目数据，都不能自动算作项目正式回测；只能是诊断模拟并明确限制。
- 只读取冻结结果的汇总、归因和综合报告必须引用源哈希，不能重新选择参数或产生新的可晋升结论。

## 6. 审计与未来研究

提交前必须运行：

```bash
python3 scripts/audit_research_conformance.py
python3 scripts/audit_research_research_assets.py
python3 scripts/audit_research_contract.py
cd backend
uv run --frozen pytest tests/test_research_conformance_contract.py tests/test_research_hygiene.py tests/test_research_contract.py -q
cd ..
git diff --check
```

审计结果中不允许出现未分类 runner、缺少 sidecar、`project_chain_without_formal_evidence` 或 `non_project_backtest_or_custom_simulation`。若某项确实只能做诊断，应显式标为 `diagnostic_*` 并保留为负知识，而不是把状态改成正式回测。

静态资产台账（`scripts/audit_research_research_assets.py` 生成）只盘点 runner/strategy/factor 等代码资产是否保留；研究 prereg/result/Markdown 的证据身份、哈希和替代关系以 append-only `ResearchLedger` 为权威，不在静态台账中重复复制全部研究产物行。需要研究结果谱系时必须查询 ledger，而不是把静态 runner 台账当作结果证据台账。

研究流程为先预注册评价口径与风险预算、再跑、再登记台账；未达到某一历史口径的结论保留为负知识，但必须按第 1.1–1.3 节复核反向、降权、残差化和状态化用途，不得把筛选失败等同于因子无用。新增因子及研究变体必须进入既有因子库/研究因子集流程，而不是用一次性脚本替代登记、覆盖率和后续可复现性检查；薄 runner 只编排本轮研究，不建立平行工作台。
