# R681 净负债权益比同比改善反向固定机制假设（设计）

## 研究问题

R661A 将 `net_debt_to_equity_improvement_yoy`（净负债权益比同比改善）标为
`state_candidate`：selected partial NW t 为 train/full/validation/recent
`+2.276400 / +1.409771 / +1.729098 / -1.915742`；declared direction 为 `high`，
train-only 选择得到 `selected_sign=-1`、`selected_orientation=reversed`、
`base_orientation_source=declared_high`。R661A 同时给出
`candidate_eligible=false`、`candidate_ineligibility_reason=same_axis_prior_component:uf_merton_dd`、
`candidate_decision=null`、`candidate_decision_reason=null`、
`state_alpha_status=not_validated`，axis 为
`merton_distance_to_default` / `peer_to=uf_merton_dd`。baseline signed/abs mean corr
为 `-0.029819 / 0.029819`。

该因子是 coverage-limited 财务因子诊断：full/train/validation/recent coverage 为
`0.926542 / 0.876298 / 1.0 / 1.0`，full 与 train 各有 `71` 个
`constant_or_single_dates`，PIT `verified`，future-data `clear`，lookahead 未阻断。
缺失值保持 null，绝不填零。

R681 只提出一个新的预先声明机制假设：净负债权益比同比改善反向（低改善/恶化）在
K7/R659A equal p10/c3 基线上可能提供杠杆/困境风险补偿增量。`direction=low` 来自
R661A 的 train-only reversed orientation，不是 validation/recent 回选；validation
`+1.729098` 与 recent `-1.915742` 仅披露。R681 与 `uf_merton_dd` 同轴，不是独立
确认样本；也不继承、验证或晋升 R661A 的 posthoc state 标签。

## 固定实验

- 因子：`net_debt_to_equity_improvement_yoy`，方向 `low`，模式 `raw`，权重 `0.05`。
- 候选目录名：`net_debt_to_equity_improvement_low_raw_w0p05`。
- 候选评分字段：`r681_net_debt_improvement_low_raw_w0p05_score`。
- raw rank 字段：`_r681_net_debt_improvement_low_raw_rank`。
- 候选评分：每日 low-direction percentile rank；缺失、NaN、非有限值保持 null，
  不填零；最小横截面沿用既有 rank 管道（30）。
- 基线：R659A p10/c3 + R657A K7 cash-quality 0.25 prepared score。
- 控制：R673 equal 的 12 条已保存 manifest，确定性非证据 replay。
- 候选：12 条新正式历史 run（F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent
  2x/3x）。
- 执行：equal p10/c3、top20、industry cap3、hold60、stop -0.12、trailing none、
  open_t+1、最大敞口 1.0、无杠杆。
- 固定 283 当前成分池，`hs300=False`，历史只读截至 `2026-11-05`；不联网、不
  采集、不创建定时任务、不生成订单/纸面目标/active。

## 覆盖与事件稀疏边界

R661A 的源因子 non-null 覆盖 full/train/validation/recent 为
`0.926542 / 0.876298 / 1.0 / 1.0`；full/train 两窗的
`constant_or_single_dates` 均为 `71`。R675 candidate-rank 后的实际研究窗口覆盖为：
f1 `0.514485`、f2 `0.997692`、f3 `0.998889`、full `0.925972`、train `0.875339`、
validation `1.0`、recent `1.0`。最低值 f1 `0.514485` 低于初始候选阈值 `0.80`，
因此按实际最低值设 `MIN_EVENT_SPARSE_WINDOW_COVERAGE=0.514485`，不得零填充，也不得
为了过检抬高阈值。载荷、结果与限制必须同时披露源因子覆盖与 candidate-rank 覆盖。

## 选择与确认

train F1/F2/F3 2x candidate-minus-control 只要求平均增量年化超额 >0 且三折复合
增量收益 >0；缺失、bool、非有限值不填零、不合格。Sharpe、MDD、bootstrap、
集中度、单月/单窗只披露，不单独否决。无 winner 时 `selected_variant=null`，
validation 不进入确认。

有 winner 时 validation 只确认 selected 绝对年化超额和相对控制增量同时 >0；
recent 只披露。无 winner 停止 net-debt-to-equity 同轴，不扩 residual/high/0.10/
blend/state gate/horizon/weight 网格。

## R570 旧负知识

R570 的 `net_debt_to_equity_improvement` 统计筛选结论为 `rejected`，但采用旧口径：
同时要求 train 与 validation IC 为正，并要求行业/规模中性化门禁，属于非组合统计
筛选。R681 只把 R570 作为 prior negative knowledge，并硬绑定其 result/prereg/
runner 哈希；不得声称 R570 验证或否证本假设，也不得把旧结论作为本轮选择依据。

## 发布与复用边界

R681 只做薄编排，复用 R680 的完整发布链、raw scoring、parameter artifact、
event-sparse loader、preflight 和 R675 的 raw `candidate_rank_frame` /
`_materialize_candidate_scores` 评分链；同时按 R679 先例记录
`candidate_eligible=false` / `same_axis_prior_component` 与 `candidate_decision=null`。
发布 operation 为 `r681_net_debt_improvement_published`，参数图 prefix 为
`r681_net_debt_improvement`。

只新增 R681 runner、测试、spec、plan；不修改 R680/R679/R678/R677A/R676V5/R661A/
R673A/R657A/R570 的既有 runner、prereg、result、attempt、ledger 或共享模块。设计
阶段不冻结 prereg、不运行正式收益、不生成 R681 result/prereg/attempt，不 commit、
不 push。
