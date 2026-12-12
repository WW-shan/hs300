# R673 v0.4.4 runtime K7 `score_weight` 执行倾斜诊断

## 问题与边界

上游 v0.4.4 修改了回测 runtime，旧 R659A/K7 正式 manifest 不再能在当前代码上
逐字节重放。R673 不复用旧曲线。它在当前 v0.4.4 runtime 上，用同一份冻结 K7
score 和固定 283 只历史股票池，先重新运行 `equal` 对照，再检验引擎原生
`score_weight` 是否能提高成本后收益并补偿新增风险。

R673 是 `diagnostic_simulation`，不是新因子、生产策略或 forward OOS。
active=null，不生成订单、纸面目标或生产启用。

只读取截至 `2026-11-05` 的本地历史数据，不联网、不同步、不向前采集、不创建
定时任务。固定池仍是 R661A 原 283 只，symbol hash
`ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`；
不能从当前可变成分缓存重新选样。固定池幸存者偏差继续披露。

## runtime 与 score 血缘

- R657A score 用 R661A 发布的 runtime receipt 加载：仅绕过 R630 旧 workspace
  runtime gate，R657A 对 `base_k6`/`k7_cq_w0p25` 全部 7 窗口的 score digest
  exact-match 仍必须通过。
- prepared matrix 由当前 v0.4.4 service 重新构建；预注册同时绑定当前 runtime
  全部 code files/current code digest 和旧 R657A published runtime digest。
- 当前 runtime `code_sha256` 在只读设计检查中为
  `467a2889fd70dfe988bb4194b377721f7afa4e0fccd0164ce8c82d3e980430ed`；
  旧 score receipt runtime digest 为
  `e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`。
- 两变体使用同一 score field `r657_k7_cq_w0p25_source_score`、同一 prepared
  axis/close hash、同一 top_rank=20/industry_cap=3/stop=-0.12/hold=60。
- `score_weight` 的真实实现位于
  `packages/tivelo-backtest/src/tivelo_backtest/legacy/simulator.py`，必须与
  backend runtime 一起进入预注册和执行前后哈希检查；只绑定 backend 不能证明
  分权实现未变化。当前 simulator SHA-256 为
  `4f613fafd11601855d265be5b44d893b7a73c61e7fb8ef7b2eb0096569fbae67`。
- R657A 发布 receipt/preregistration/result/markdown 的 sidecar 必须逐一验证；
  old runtime digest 除 score exact-match 外还必须与硬编码
  `e150c5f3...13ec` 相等。
- 预注册必须显式设置 `portfolio_binding_required=true`，让研究合同真正校验
  K-line tree、prepared matrix 和 backend runtime。

## 两个固定执行变体

| variant | position_sizing | 说明 |
| --- | --- | --- |
| `k7_equal_p10_c3_v044` | `equal` | 当前 runtime 新对照；不复用旧 manifest |
| `k7_score_weight_p10_c3_v044` | `score_weight` | 每槽选择后按当日 K7 score 比例分权 |

`score_weight` 使用引擎原生语义：selected raw scores 先归一化，再按单仓上限
分配；高于等权目标的权重仍会被单仓上限钳制，低 score 仓位降低。它不是杠杆，
不放大总敞口，也不是做空或负权重。单仓上限、现金、最大敞口和成交约束不变。

两变体都固定 top_rank=20、max_positions=10、industry_cap=3、max_hold_days=60、
stop_loss=-0.12、trailing_stop=null、equal/open_t+1 以外只改变
`position_sizing`、max_exposure_pct=1.0、无杠杆、hs300=false。

每个变体 12 条新正式历史回测，共 24 条；不复用旧 runtime manifest：
F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent 2x/3x。

## train-only 选择与确认

候选仅为 `score_weight`，`equal` 是对照，不参与候选选择。

- 资格：F1/F2/F3 2x candidate-minus-equal 的平均增量年化超额严格 >0，且复合
  增量收益严格 >0；缺失、bool、非有限值不得填零。
- 最低折 Sharpe、单月收益、单窗 MDD、bootstrap、集中度只披露，不作单独否决。
- 资格成立后记录 `(mean incremental annual excess, mean incremental Sharpe,
  worst-fold MDD)` 三维收益—风险画像；仅一个固定候选，不扩权重网格。
- 无资格时 `selected_variant=null`，validation 为 `not_run_as_confirmation`，
  recent 仅披露。
- 有 train winner 时 validation 只确认：selected 绝对年化超额 >0 且
  selected-minus-equal >0 才 `confirmed_positive`；否则 `not_confirmed`。

完整风险画像包含 full/train/validation/recent 的绝对与超额年化收益、累计超额、
Sharpe、超额 Sharpe、Sortino、Calmar、MDD、跟踪误差、平均盈亏比、profit
factor、胜率、上下行捕获、2x/3x 成本；full 5x 只作压力披露。

## 标准验证与输出

`parameter_mc` 为 `fixed_frozen`，只有两个冻结执行变体，不做参数搜索。
GBM `not_applicable`。有 winner 时对真实权益曲线做确定性 moving-block bootstrap；
无 winner 时明确 `not_run_as_confirmation`，不得伪造分布。输出参数路径、收益-MDD
Pareto 和 bootstrap 三张 PNG + sidecars。

结果 JSON/Markdown/sidecars 与 PNG 进入 append-only ResearchLedger。所有 24 条
新 run 必须经 `run_with_evidence` + `require_formal_evidence`，saved/lookahead/
execution timing 全通过，manifest runtime 必须等于预注册当前 runtime；typed
config 与 manifest config 都必须逐项核对 `equal`/`score_weight`、top20、p10、
行业 cap3、hold60、stop -0.12、无 trailing、`open_t+1`、无 policy、成本档和
hs300=false。

每条 run 记录必须包含 phase/start/end/run_id/metrics/score_weight_implementation，
并在发布前用 runner 内独立公式重算一次 train 选择、validation 状态，用独立
moving-block 实现重算 selected full 的确定性 bootstrap，同时核对至少一条 equal
与一条 score_weight 的 manifest hash、run id、config、result_summary 和 metrics。
每条 run 在调用共享 metrics 前必须确认原始 formal stats 的 total_return、
annual_return、sharpe 均为有限值；manifest result_summary 必须与 run stats 对齐。
独立复算不复用产生原始数值的共享函数，也不重新选样或生成新 run；任何缺失
total_return、annual_return、sharpe 或基准观测必须 fail-closed，不得先填零。
发布前还必须断言 24 个 run_id、manifest sha256 和 manifest path 各自唯一，且与
R657A 旧 manifest 集零交集。即使 validation 双正，研究结论仍只能是
`diagnostic_only`；不得使用 `diagnostic_simulation` 不允许的 `watch_only`。

## 停止规则

无论 winner 与否都不激活。若 train 无正增量，停止 score-weight 执行倾斜，不扩
weight 强度、持仓数、行业 cap、止损、持有期或状态门控。若 train/validation
均确认，下一轮只允许做机制归因或独立历史数据确认，不直接生产化。

## 实施顺序

1. 先写纯选择/确认/run-plan/config 测试；主代理复核。
2. 实现 R673 专用薄 runner，复用 R657A score receipt、R533 config、R578 正式链、
   R664 risk profile、标准参数图与 ResearchLedger；不修改冻结历史 runner。
3. design-check/binding-check 只验证定义、固定池、score exact、当前 runtime 和
   prepared signatures，不运行组合收益。
4. 提交/推送实现后，单独冻结预注册并 push；preflight 通过后才运行 24 条正式
   历史回测。
5. 独立复算选择、至少一条 equal/score_weight manifest 和 bootstrap；发布结果、
   ledger、审计与研究史；跑全量后端、审计、Ruff、diff check 后签名提交推送。
