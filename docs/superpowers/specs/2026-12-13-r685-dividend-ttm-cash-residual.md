# R685 低现金股息 TTM rank-core-residual 固定机制假设（设计）

## 研究问题

R661A 将 `ext_alt_hs300_dividend_ttm_cash`（每股现金分红 TTM 合计）标为
`state_candidate`：train/full/validation/recent partial NW t（selected orientation）
为 `1.669893 / 1.080735 / 0.600740 / -1.004750`，源因子
full/train/validation/recent coverage 为
`0.945613 / 0.941057 / 0.955720 / 0.949789`，PIT `verified`，
`future_data_status=clear`，`lookahead_blocked=false`，baseline signed mean corr
`0.153215`（abs `0.153215`），`max_abs_candidate_corr=0.018694`，axis 为 `{}`
（无 `peer_to`）。该因子是 `state_candidate / not_validated`，
`candidate_eligible=true`，`candidate_decision=weak_diagnostic`，
`candidate_decision_reason=candidate_cap_reached`，
`candidate_ineligibility_reason=null`；它不是已验证的 state alpha。

`direction=low` 来自 R661A 的 train-only reversed orientation：原 declared
direction 为 `high`（`original_sign=+1`，original train partial NW t
`-1.669893`），反向 selected orientation 的 `selected_sign=-1`、selected train
partial NW t `1.669893`，`base_orientation_source=declared_high`。validation
`0.600740`、recent `-1.004750` 仅披露，不参与回选。

R685 只提出一个新的固定机制假设：低现金股息 TTM 水平（低分红/再投资倾向）在每日
`rank(core_score)` 残差化后，是否能在 K7/R659A equal p10/c3 基线上提供成本后
train 收益增量。R685 不继承、验证或晋升 R661A 的 posthoc state 标签。

股息家族存在旧负知识：R581 untested factor screen 被拒绝；R634A core
orthogonality screen 记录 `dividend_ttm_cash` 与 `dividend_yield` 的 train max
abs correlation `0.559251`；R663C 是候选复审的已发布参考。R661A 的
`max_abs_candidate_corr=0.018694` 也说明不能声称完全独立于股息/价值拥挤。
R661A baseline signed mean corr 为 `0.153215`（abs `0.153215`）。binding-check
实测 raw/residual 日均 rank 相关 mean/mean_abs/max_abs 为
`0.9791886726519529 / 0.9791886726519529 / 0.99995244215573`，说明残差化后排序
仍与原始低股息排序高度接近；该事实必须在 payload/result 中披露。

R684/R683/R682/R681/R680/R679/R678/R677A/R676V5/R661A/R673A/R657A/R581/R634A
（以及 R663C 候选复审参考）作为 prior watch/negative/lineage binding 完整绑定；
R661A 的 `admitted_for_research` 不表示 R685 得到验证。

## 固定实验

- 因子：`ext_alt_hs300_dividend_ttm_cash`，方向 `low`，模式
  `rank-core-residual`，权重 `0.05`。
- `CANDIDATE_VARIANT=dividend_ttm_cash_low_rank_core_residual_w0p05`。
- `SCORE_FIELD=r685_dividend_ttm_cash_low_rank_core_residual_w0p05_score`。
- `RAW_RANK_FIELD=_r685_dividend_ttm_cash_low_raw_rank`。
- `RESIDUAL_RAW_FIELD=_r685_dividend_ttm_cash_rank_core_residual_raw`。
- `RESIDUAL_RANK_FIELD=_r685_dividend_ttm_cash_rank_core_residual_rank`。
- residual：每日 candidate low percentile rank 对 `rank(core_score)` 带截距 OLS，
  残差再 high percentile；最小横截面 30。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score。
- 控制：R673 equal 的 12 条已保存 manifest，确定性非证据 replay。
- 候选：12 条新正式历史 run（F1/F2/F3 2x；full 2x/3x/5x；
  train/validation/recent 2x/3x）。
- 执行：equal p10/c3、top20、industry cap3、hold60、stop -0.12、trailing none、
  open_t+1、最大敞口 1.0、无杠杆。
- 固定 283 当前成分池，`hs300=False`，历史只读截至 `2026-11-05`；不联网、不
  采集、不创建定时任务、不生成订单/纸面目标/active。

缺失、NaN、非有限值不填零；候选缺失时同时跳过分子和分母。R661A 的 state 标签
只作为血缘披露，且必须如实记录 `candidate_eligible=true`、
`candidate_decision=weak_diagnostic`、
`candidate_decision_reason=candidate_cap_reached`、`axis={}` 与
`candidate_ineligibility_reason=null`。

coverage 不是 1.0：R661A 源因子 full/train/validation/recent 为
`0.945613/0.941057/0.955720/0.949789`；binding-check 的实际 candidate 窗口
coverage 为 full/train/validation/recent/f1/f2/f3 =
`0.945613/0.941057/0.955720/0.949789/0.936547/0.942417/0.942769`，最低为 f1
`0.936547`。没有窗口低于 `0.90`；`MIN_EVENT_SPARSE_WINDOW_COVERAGE` 固定为实际
最低窗口 coverage `0.936547` 作为确定性 no-drift 阈值。任何低于 1.0 的窗口都显式
记录为 coverage-limited，缺失不零填充。

## 选择与确认

train F1/F2/F3 2x candidate-minus-control 只要求平均增量年化超额 >0 且三折复合
增量收益 >0；缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度、单月/单窗只披露，不单独否决。无 winner 时 `selected_variant=null`，
validation `not_run`，不进入确认。

有 winner 时 validation 只确认 selected 绝对年化超额和相对控制增量同时 >0；
recent 只披露。无 winner 停止 dividend_ttm_cash 同轴，不扩 raw、high、0.10、
blend、state gate、期限或权重网格。

## 发布与复用边界

R685 只做薄编排，复用 R677A 已稳定的 K7 prepared、formal guard、control replay、
runtime adapter、parameter artifact 和 publisher 链；发布操作为
`r685_dividend_ttm_cash_published`，参数图 artifact prefix 为
`r685_dividend_ttm_cash`。不修改 R684/R683/R682/R681/R680/R679/R678/R677/R677A
的冻结 runner、prereg、result 或 attempt，不新建另一套回测/评分/因子库。

negative_knowledge 必须按实际 selection/validation 结果条件生成：无 winner 才能
写停止轴；train winner 但 validation not_confirmed 必须写 watch candidate；
validation confirmed 也只能写 diagnostic candidate，不能写成生产 alpha。

本设计阶段不创建 R685 预注册或结果文件，不冻结预注册，不运行正式收益。
