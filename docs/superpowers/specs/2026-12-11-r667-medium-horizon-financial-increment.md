# R667 设计：财务候选的中期横截面增量统计预检

## 目的与证据边界

R662–R664 已在当前 K7/cash-quality 0.25、p10/c3 基线上拒绝多组小权重增量组合；
R665/R666 的市场状态方向也未获 train 支持。本轮不复用这些失败轴、不改权重冒充新
研究，而检验两个已有但未纳入该 K7 增量组合的财务因子在不同持有期限下的增量信息。

R667 是 `statistical_screen`，只研究横截面相对排序，不是组合收益、可交易 alpha 或因果
证明。所有数据为截至 2026-11-05 的本地历史快照，不采集、同步、联网或新增定时任务。
固定当前成分有幸存者偏差，不能声称历史 PIT 股票池。管理费用率的 R393 旧统计血缘、
营收增长的相关历史结果必须保留；本轮只回答当前 K7 控制下的中期增量复验。

## 冻结研究对象

| 因子 | 方向（沿用 R661A train，禁止重选） | 定义指纹 | 说明 |
| --- | --- | --- | --- |
| `management_expense_ratio_ttm_low` | `high`（原 low 的反向） | `sha256:2460448b034476e7b662a729625d24ad9a16e2b3378b7dc33f9e93188791ecf7` | 管理费用率；R393 旧统计血缘需披露 |
| `revenue_yoy_latest` | `low`（原 high 的反向） | 从 R661A 冻结结果读取并逐字绑定 | 最新公告营收同比；不得用 validation 改向 |

收益增长/股息/应收等同族因子不进入本轮试验；不重复 R662–R664 已测 margin、industry、
inventory、volume/beta/holder、price-delay、payables/core-earnings，也不继续信用/ETF 状态。

## 数据与统计口径

- 复用 R661A 的真实项目数据加载、因子构建、固定 283 只当前成分和 R657A K7 基线评分。
- 基线字段按冻结评分数组 SHA-256 定位，不凭名称猜测；所有输入树、运行时与 helper 字节
  在预注册中绑定。复现绑定不成立则 fail-closed，不将新计算面板冒充冻结复现。
- 标签以全局不重复交易日历定位第 h=20/60 个交易日；按 `(symbol,label_end)` 取该日 close。
  目标日缺价或非正值时 label/label_end 置空，不顺延至下一可用行；t 与 label_end 均须落入窗口，
  窗口边界 purge；标签不是 t+1 开盘可交易收益。
- 因子、基线分数、标签必须有限；每日有效横截面至少 30，不填零。报告全窗、train、
  validation、recent 的覆盖率和 raw rank IC；validation/recent/full 仅披露。
- 每日 raw Spearman IC；partial IC 为因子 rank 与前瞻收益 rank 分别对基线 rank 回归后的
  Pearson 相关（与 R634A/R661A 相同双残差语义）。方向符号只使用上表冻结方向。
- 汇总窗口要求有效日至少 60；使用 `stats_v2.newey_west_t`，lag=h。列 directional mean、
  IR、win rate、双侧/单侧描述 p 值、平均横截面。所有 gate 和排序使用未舍入原值，JSON 展示值舍入；
  年度符号、重叠标签、财报向后携带仅披露。

## train-only 处置

四个固定检验（两个因子 × 两个期限），没有阈值/期限/方向网格。`train_eligible` 要求某因子
20 日和 60 日的 partial directional mean 都严格大于零、有效日至少 60 且两个 NW directional
t 都 >= 1.0。1.0 只是本轮是否值得组合复核的宽松预检，不是显著性或生产有效性证明。
月度盈利、单窗 MDD、bootstrap、集中度、validation/recent 正负均不得否决。

- 无 eligible：结论 `rejected`，保留负知识和未来独立研究用途，不跑组合。
- 至少一个 eligible：仅标 `watch_candidate`，按 train 20 日 partial t、再按 60 日 t、再按因子
  ID 确定性选至多一个供下一轮；必须另写预注册，只允许一个固定小权重 K7 组合诊断。
- 同族高相关仅标 residual/降权用途，不自动删除；原 reject/弱因子不删除、不覆盖历史证据。
- 四个检验属于披露的一个 family，不事后宣称进行了 BH 筛选；p 值为描述性而非硬门禁。

## 实施与验证

1. 主代理完成设计/计划；两名 DeepSeek 独立只读审查候选血缘与统计/时间边界。
2. DeepSeek 实现 R667 专用纯统计 helper 与测试；主代理独立审查后实现绑定、预注册、
   不可变 JSON/Markdown、ResearchLedger 发布。不得修改 R634/R661/R662 历史 runner 字节。
3. 在任何真实新统计之前冻结预注册与 sidecar。先 design/preflight，再运行；失败保留真实
   attempt，不改冻结证据，不反复试参。
4. 主代理用独立小样本/公式复算核心统计，DeepSeek 独立复核输出；运行聚焦 pytest、Ruff、
   三研究审计与 `git diff --check`。无 active、订单、纸面目标、生产启用或新正式回测。
5. 每阶段 signed commit 并推送；发布时升级资产清单和研究历史，保留失败谱系。

## 冻结前审查处置

- DeepSeek 血缘审查确认两项都是已有轴，K7×20/60 双残差只是新口径复验；管理费用率 high 为弱且与旧证据冲突的 falsification 假设，禁止再按 validation 改向。
- 冻结前统计审查发现每股行数顺延标签与舍入后 gate 两个 P1；冻结暂停，待 helper 修正、独立复核与测试通过后再冻结。
