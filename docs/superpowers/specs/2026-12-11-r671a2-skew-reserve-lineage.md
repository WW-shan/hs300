# R671A2 20 日低偏度储备因子统计复核修正版

R671A2 是干净的替代合同，绑定 R671A 已存在但未执行的预注册，使用独立 runner、
标准预注册和结果路径。只修正审计窗口起点及发布路径，不改变任何统计或准入语义。

R671A 只修正 R671 的审计窗口起点切片：日度序列已按窗口终点 purge，审计必须先
按 start/end 选择当前窗口，再检查边界。R671 原结果 `inconclusive`、结果 SHA
`0dc74b4579aea363d2bbf0264845e2eb0b92c63ac7bc0025cdea3d18b5411be5`、ledger
`lr_48454e1e2fb840493918f49f` 保持不可变。R671A 不修改统计值、方向、阈值或原始结果，
发布时以 `supersedes_record_id` 连接原记录；不自动生成后续组合或 active。

首个 R671A 预注册在执行前发现复制自 R671 的输出文件名错误，不可变保护拒绝覆盖
原结果；没有 R671A 结果或 ledger 写入。旧预注册保持不变，使用 v2 新预注册和
独立 result_v2 路径，只修输出路径，不改变任何研究/统计语义。

## 研究问题与证据边界

R670 已停止 K7 持有期扩展。R671 只回答：`ret_skew_20d low` 在固定当前 K7
评分控制下，20 日窗口的 train-only 横截面残差信息是否值得另写一次固定小权重
组合诊断。它是 `statistical_screen`，不产生组合收益、订单、纸面目标、active
因子集、生产启用或定时任务，不联网、同步或向前采集。只读截至 2026-11-05
的本地历史数据，固定当前 283 只成分有幸存者偏差。

## 负知识不是删除理由

- R661A 已给 weak diagnostic/candidate cap；raw train low NW t=2.592815、
  K7-partial=1.802051，validation partial=0.378553，方向必须冻结 low。
- R249 是非金融历史成分下的 60 日低偏度组合，执行与集中度均失败，不是
  当前 20 日因子/K7 组合的同一件事，但应作重要负证据。
- R261 是质量相对强度 + 低 `max_ret_20d` 的复合失败，不是偏度+最大收益
  复合；只能约束同族彩票/收益形态包装，不能冒充 20 日偏度本身的检验。
- R663 因 R249/R261 排除了 ret_skew_20d。R671 不抹去这一结论，而是独立
  核实期限、因子与组合语义差异，不允许用“高 train t”绕过历史失败。
- `cf_tail_risk_low` 是已测复合，不可将它或 low-vol 包装当成新因子。

## 固定对象和统计口径

唯一字段 `ret_skew_20d`，方向 `low`，定义指纹
`sha256:8af4dea72315e40dee73b52fbd58b111b9bc87b8ff391702f4c9e6555bb7fda6`。
不测试 high、60 日、其他窗口、权重、止损、持仓数或状态门控。

复用 R661A 的真实本地面板与 R657A K7 `r657_k7_cq_w0p25_source_score` 控制。
20 日 rolling skew 需独立从 close-to-close returns 重算，并与 R661A 面板的
因子列逐值比较；每个窗口必须有 20 个有效收益，缺失不填零。缺价使前后相邻
收益均为空，后续连续重新累计满 20 个有效收益后才恢复。核对 full/train/validation/
recent 覆盖，PIT clear、依赖 close、当前矩阵/表达式语义与 cutoff。

h=5 标签沿用 R661A 的 close-to-close 前瞻收益与 `label_end`；标签结束日是同一
股票向后第 5 条历史观测日期，不补未来缺失交易日，也不替换为全市场统一日历。
逐 `(symbol,date)` purge 跨窗口标签后才聚合当日 IC，禁止因为一只股票停牌导致
`label_end` 越过窗口末端就删除整个日度横截面。R661A 按每日最大 label_end 删除
整日的统计只作为历史参照，差异直接披露，不要求 R671 逐值复现旧结果。
它不是可交易的 T+1 组合收益。raw IC 是逐日 Spearman rank IC；partial IC 是
因子 rank 与 label rank 分别对 K7 rank 回归后的 Pearson 相关，逐日最小横截面
30，NW lag=20。报告 train/full/validation/recent，后三者只披露。

同时复算 train 内 `ret_skew_20d` 与 `max_ret_20d`、核心波动/换手相关轴的
逐日 rank 相关，作同族信息披露。R249 60 日偏度不得当作可重算的新变体。

## train-only watch 资格

数据完整性、覆盖与 PIT 是硬边界。full 因子覆盖至少 0.99、每日有效横截面
至少 30、重算最大绝对差不超过 1e-10、标签 purge 成立。

统计 watch 资格要求 train raw directional mean>0、partial directional mean>0、
两个有效日数至少 100、两个 directional NW t>=1.0。该 1.0 只是是否允许下一轮
预注册的宽松预检，不是显著性或生产有效性门槛。partial mean 不得填零；
partial t 缺失/非有限则 `inconclusive`，不通过。不要求每个年份或 validation
为正，不以月度、单窗回撤、bootstrap、集中度作一票否决。

通过时结论最多 `watch_only`，只授权另写固定小权重 K7 组合诊断的预注册，
不能自动决定 raw/residual 权重或创建因子集。未通过为 `rejected`，数据不足为
`inconclusive`，都保留负知识与未来独立复核用途。没有自动 R672。

## 实施与验收

先写方向、purge、有限值、同族血缘、负知识与无组合断言的失败测试，再实现独立
runner。冻结前只做 design/绑定检查、侧车/旧证据核验、聚焦测试、Ruff、三审计，
DCO 提交并推送；再冻结预注册单独提交推送。冻结后运行统计并独立复算原始列、
标签、raw/partial 与资格，发布不可变 JSON/Markdown/sidecar 和 ledger，更新研究史。
最后跑聚焦/全量后端、Ruff、三审计、ledger evidence 与 diff check。

DeepSeek 审查与主代理独立复算分别记录；未完成审查不计为通过。主代理独立审查、
复算并决定后续，不因 validation/recent 的事后结果改变方向或统计资格。

## 冻结前修正记录（不替代冻结后的正式结果）

- 缺失值与 PIT 血缘的独立 DeepSeek 审查已返回，指出应直接绑定前缀不变性与
  标签 purge，而非仅凭 `future_data_status=clear` 或研究记录存在判定通过。
- R661A 保存的 2024-06-28、2025-10-13 两个截点均对 `ret_skew_20d` 报告
  mismatches=0、null_mismatches=0、pass=true；这是有限抽样，不是全历史证明。
- 真实本地面板在预注册前仅做绑定/重算检查，522,385 行含预热的偏度
  mismatch_rows=0、最大绝对差 0；309,005 行研究区间、1,093 日、283 只，
  K7 有效覆盖 1.0，截止 2026-11-05。这里不记录或选择任何正式 IC 统计。
- 子代理曾自行运行一次冻结前的 `_metrics()` smoke，它不属于正式结果，也未
  发布。正式统计仍须在 runner 提交和预注册冻结之后重新生成。
