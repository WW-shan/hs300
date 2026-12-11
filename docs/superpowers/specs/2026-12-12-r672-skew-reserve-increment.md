# R672 低偏度储备因子的固定小权重 K7 组合诊断

## 研究问题与边界

R671A2 仅证明 `ret_skew_20d low` 在固定 K7 排名控制下的 5 日横截面统计值得
watch，不证明组合收益。R672 只回答：该 reserve 因子以 raw 或 K7-rank-residual
固定 0.05 加入同一 K7/R659A 基线后，成本后收益增量是否足以补偿风险。它是
`diagnostic_simulation`，不是新生产因子、独立 OOS、自动调权或 active 晋升。

只使用截至 `2026-11-05` 的本地历史数据和 R661A 固定 283 只，继续披露幸存者
偏差；`hs300=False`，不读取可变 current-members 缓存重新选样。无联网、同步、
向前采集、定时任务、订单、纸面目标或生产启用。沿用现有评分、回测、因子集、
证据发布链，不新建工作台或通用门禁。R668 的冻结 runner 字节不改；R672 只在运行时
替换研究定义和纯函数，执行、replay、风险画像与发布仍调用冻结共享函数。

## 冻结对象与历史负知识

- 唯一因子：`ret_skew_20d`，方向 `low`，定义指纹
  `sha256:8af4dea72315e40dee73b52fbd58b111b9bc87b8ff391702f4c9e6555bb7fda6`。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score，字段
  `r657_k7_cq_w0p25_source_score`。
- R661A cap 外 weak reserve、R671A2 watch、R249 60 日低偏度、R261 低 max-ret
  复合、R663 彩票形态排除均保留。与 `max_ret_20d` 的 train rank 相关均值
  0.569223，不宣称独立彩票形态新轴。
- R662R5 负增量入选、R663C 单折排除、R664B/R668 的 0.05 负知识是选择协议
  的历史输入，不是本轮收益证据；必须绑定其 result/preregistration。

## 两个备择与评分

| variant | 定义 | 权重 |
| --- | --- | ---: |
| `ret_skew_raw_w0p05` | 每日 `low` average-percentile rank | 0.05 |
| `ret_skew_residual_w0p05` | low rank 对每日 `rank(core_score)` 带截距 OLS，残差再 high percentile rank | 0.05 |

有效横截面至少 30；null、NaN、非有限值保持缺失，候选缺失时同时跳过评分分子
和分母，保留基线权重。真实源 0 不是缺失。low 只反向 rank，不是负股票权重、
做空或杠杆。残差明确称 `ranked_core_score_residual`，与 R671A2 partial IC
的 K7-rank 控制一致；不得用旧 `core_score/100` 残差冒充。披露 raw/residual 的
日度相关及残差正交诊断，两者是两个备择而非独立确认样本。

## 执行预算

两个变体各 12 条，共 24 条新正式历史回测；基线 12 条只读确定性 replay：
F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent 2x/3x。固定 top_rank=20、
max_hold_days=60、stop_loss=-0.12、industry_cap=3、equal、open_t+1、最大敞口
1.0、无杠杆。所有新回测走既有 `run_with_evidence` 和 `require_formal_evidence`，
manifest saved/lookahead/execution timing 全通过；基线 replay 非空且精确匹配
prepared signature、curve、stats 和交易数，不冒充新证据。

## 收益优先的选择与确认

仅使用 F1/F2/F3 2x candidate-minus-base：

1. 资格：平均增量年化超额严格为正、复合增量收益严格为正；缺失、bool、非有限
   不填零、不合格。最低折 Sharpe、月度收益、单窗 MDD、bootstrap、集中度不否决。
2. 在合格点按 `(mean_incremental_excess_annual, mean_incremental_sharpe,
   worst_fold_max_drawdown)` 构造全最大化 Pareto。
3. 前沿内依次最大化平均增量年化超额、复合增量收益、平均增量 Sharpe、最差折
   MDD，最后冻结 variant 顺序打破平局。
4. 若两项收益资格无人满足，`selected_variant=null`，不能选“最不差”的负收益点。

validation 只确认、recent 只披露，不回选。有 winner 时 selected validation 2x 的
绝对年化超额和 candidate-minus-base 同时为正才为 `confirmed_positive`；否则
`not_confirmed`。无 winner 时状态 `not_run_as_confirmation`，但已运行的 validation/
recent 诊断网格仍完整披露，不能误写成没有运行。

至少输出 full/train/validation/recent 的绝对/超额年化与累计收益、Sharpe、超额
Sharpe、Sortino、Calmar、MDD、跟踪误差、平均盈亏比、profit factor、胜率、上下行
捕获、2x/3x 及 full 5x；月度、集中度和回撤 episodes 只披露。真实权益曲线的
moving-block bootstrap 只描述 train winner，无 winner 不伪造 bootstrap。

## 因子集与执行顺序

因子集只新增 `research_ep_gated_v1@v9` research-only watch 分支，parent=v4；
universe 明确 `fixed_r661a_283`，不移动 watch head，active=null。分别绑定 catalog/
manifest definition 与 resolver fingerprint，不能把二者混称。

1. 先完成设计、纯评分/选择测试、注册器、薄 runner 和独立审查；冻结前只做定义、
   覆盖、基线重构、分数指纹与非收益 design/preflight，不先计算正式组合收益。
2. 先提交并推送 runner、测试和 spec/plan，确认 R668 冻结 SHA 未变。随后单独
   冻结预注册及 sidecar，signed commit/push；未冻结前不运行正式收益统计。
3. 冻结后按 preflight、非证据 sample、24 条正式历史回测、12 条 replay 顺序执行；
   失败保留 attempt，不换权重/方向/期限或隐藏结果。
4. 主代理独立复算三折选择与至少一条新正式及一条 base replay，DeepSeek 独立复核
   研究语义；发布不可变 JSON/Markdown/PNG/sidecar 与 ResearchLedger。
5. 全量验证后 signed commit/push。无 winner 停止低偏度同轴，不扩 high、60 日、
   0.10、blend 或状态门控；即使有 winner，也只是历史诊断，不直接 active。
