# R684 经营现金流/净利润高值 rank-core-residual 固定机制假设（设计）

## 研究问题

R661A 将 `ocf_ni`（经营现金流/净利润 TTM）标为 `state_candidate`：
train/full/validation/recent partial NW t（selected orientation）为
`2.462092 / 1.976643 / -1.815417 / 1.590442`，源因子
full/train/validation/recent coverage 为
`0.937538 / 0.940059 / 0.934227 / 0.933582`，PIT `verified`，
`future_data_status=clear`，`lookahead_blocked=false`，baseline signed mean corr
`0.201015`（abs `0.201015`），axis 为 `cash_quality`（`peer_to=uf_cash_quality`）。
该因子是 `state_candidate / not_validated`，`candidate_eligible=false`，
`candidate_ineligibility_reason=same_axis_prior_component:uf_cash_quality`，
`candidate_decision=null`，`candidate_decision_reason=null`；它不是已验证的
state alpha。`direction=high` 来自 R661A 的 `declared_high`
（`selected_sign=+1`，train-only selection basis）；validation `-1.815417`、recent
`1.590442` 仅披露，不参与回选。

R683 的 `accrual` low rank-core-residual 0.05 是 prior watch candidate：
train winner（`selection_eligible=true`）但 validation `not_confirmed`；它不是
negative/no-winner 知识。R683 发布结果中的静态 negative_knowledge 含过期文案，
R684 不重用该文案。

R684 只提出一个新的固定机制假设：经营现金流/净利润高（现金转换质量高）在每日
`rank(core_score)` 残差化后，是否能在 K7/R659A equal p10/c3 基线上提供成本后
train 收益增量。R684 不继承、验证或晋升 R661A 的 posthoc state 标签。

R684 与 `uf_cash_quality` 及 R659A p10/c3 基线中的 R657A K7 cash-quality
residual 0.25 分量同轴，不是独立确认样本；baseline signed mean corr 为
`0.201015`（abs `0.201015`）。raw/residual 日均 rank 相关必须从实际物化面板
披露。R683/R682/R681/R680/R679/R678/R677A/R676V5/R661A/R673A/R657A 作为
prior watch/negative/lineage binding 完整绑定；R661A 的 `admitted_for_research`
不表示 R684 得到验证。

## 固定实验

- 因子：`ocf_ni`，方向 `high`，模式 `rank-core-residual`，权重 `0.05`。
- `CANDIDATE_VARIANT=ocf_ni_high_rank_core_residual_w0p05`。
- `SCORE_FIELD=r684_ocf_ni_high_rank_core_residual_w0p05_score`。
- `RAW_RANK_FIELD=_r684_ocf_ni_high_raw_rank`。
- `RESIDUAL_RAW_FIELD=_r684_ocf_ni_rank_core_residual_raw`。
- `RESIDUAL_RANK_FIELD=_r684_ocf_ni_rank_core_residual_rank`。
- residual：每日 high percentile rank 对 `rank(core_score)` 带截距 OLS，残差再
  high percentile；最小横截面 30。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score。
- 控制：R673 equal 的 12 条已保存 manifest，确定性非证据 replay。
- 候选：12 条新正式历史 run（F1/F2/F3 2x；full 2x/3x/5x；
  train/validation/recent 2x/3x）。
- 执行：equal p10/c3、top20、industry cap3、hold60、stop -0.12、trailing none、
  open_t+1、最大敞口 1.0、无杠杆。
- 固定 283 当前成分池，`hs300=False`，历史只读截至 `2026-11-05`；不联网、不
  采集、不创建定时任务、不生成订单/纸面目标/active。

缺失、NaN、非有限值不填零；候选缺失时同时跳过分子和分母。R661A 的 state 标签
只作为血缘披露，且必须如实记录 `candidate_eligible=false`、
`candidate_decision=null`、`candidate_decision_reason=null` 与
`same_axis_prior_component:uf_cash_quality`。

coverage 不是 1.0：R661A 源因子 full/train/validation/recent 为
`0.937538/0.940059/0.934227/0.933582`；实际 candidate 窗口 coverage 由
binding-check 决定。`MIN_EVENT_SPARSE_WINDOW_COVERAGE` 固定为实际最低窗口
coverage `0.933582`；任何低于 1.0 的窗口都显式记录为 coverage-limited，若低于
0.90 也继续显式披露，不零填充。

## 选择与确认

train F1/F2/F3 2x candidate-minus-control 只要求平均增量年化超额 >0 且三折复合
增量收益 >0；缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度、单月/单窗只披露，不单独否决。无 winner 时 `selected_variant=null`，
validation `not_run`，不进入确认。

有 winner 时 validation 只确认 selected 绝对年化超额和相对控制增量同时 >0；
recent 只披露。无 winner 停止 ocf_ni 同轴，不扩 raw、low、0.10、blend、
state gate、期限或权重网格。

## 发布与复用边界

R684 只做薄编排，复用 R677A 已稳定的 K7 prepared、formal guard、control replay、
runtime adapter、parameter artifact 和 publisher 链；发布操作为
`r684_ocf_ni_published`，参数图 artifact prefix 为 `r684_ocf_ni`。不修改
R683/R682/R681/R680/R679/R678/R677/R677A 的冻结 runner、prereg、result 或
attempt，不新建另一套回测/评分/因子库。

negative_knowledge 必须按实际 selection/validation 结果条件生成：无 winner 才能
写停止轴；train winner 但 validation not_confirmed 必须写 watch candidate；
validation confirmed 也只能写 diagnostic candidate，不能写成生产 alpha。

本设计阶段不创建 R684 预注册或结果文件，不冻结预注册，不运行正式收益。
