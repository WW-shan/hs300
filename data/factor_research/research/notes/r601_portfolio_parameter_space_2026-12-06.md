# R601 — R578 组合参数空间预研究

> 只读预研究：盘点既有参数研究并设计 R601/R602；不执行回测、不发布新结果、不修改 R578/R599。
> 代码基线：`934e5a09`；生成日期：2026-12-06。
> 结论上限：R601 即使通过，也只能是 `watch_only`；`active_version=null`，不生成订单、纸面目标或生产启用。

## 0. 结论摘要

| 问题 | 结论 |
| --- | --- |
| 既有参数扫描在哪 | R533A、R538、R539、R540、R541、R544、R545、R552C、R558 等，全部发生在 R533 六因子、13 因子扩展、stable7 或 R550 cash_safety 等旧评分族上 |
| R578 是否被扫描 | 没有。R578 固定 `max_positions=10`、`max_hold_days=60`、`industry_cap=3`、`stop_loss=-12%`、equal sizing；预注册明确 `parameter_mc=not_applicable` |
| R578 可直接分析的敏感性 | 只有成本 2x/3x/5x 和 equal vs 14% vol target；没有持仓数、持有期、行业上限、止损的敏感性结果 |
| 为什么不能补算 | 已发布 R578 结果经 `public()` 序列化时丢弃 `trades`/`curve`；`backtest_runs` manifest 的 `outputs={}` 且仅存 `result_summary`，无法还原逐日持仓、持有期、止损触发和换手 |
| 17.65% 口径 | 来自 R599 对 R578 训练窗（2022-05-05—2024-12-31）的 `r578_baseline` 复算；R578 已发布全样本 2x 年化超额为 12.23%，近期 10.76%，验证 -0.68% |
| 建议 | R601 做 27 点 `max_positions × industry_cap × max_hold_days` 训练选参/验证确认网格，BH q≤0.20，最终最多 `watch_only`；R602 仅在 R601 留下持有/止损歧义时做 9 点确认 |

## 1. 基线与已发布事实

### 1.1 R578 评分与执行参数

R578 的评分来自 R577A 的 73 个 confirmed pairs：13 个因子、18 个宏观状态变量。目标不是绝对收益，而是相对 HS300 的超额。预注册的权重规则写的是“support = active confirmed votes / non-null confirmed votes；support ≥ 0.5 才激活因子；active 因子等权；少于 2 个 active 时回退到全部因子”。

但实现有一个重要口径差异：`build_score_panel()` 对 vote 使用 `fill_null(0.0)` 和固定分母，实际是 null-as-zero，而不是严格 non-null 分母。R599 已把这个缺陷单独作为诊断研究审计；本报告第 5 节的 R601 设计必须显式冻结采用哪一种语义。

R578 冻结的执行参数：

```text
max_positions = 10
max_hold_days = 60
industry_cap = 3
stop_loss = -12%
trailing_stop = None
entry_score = 70
exit_score = 40
top_rank = 20
max_new_positions_per_day = None
position_sizing = equal
max_exposure_pct = 100%
matching = open_t+1
```

R578 预注册对 `parameter_mc` 的理由是“Factor weights, macro thresholds and pair set are frozen from R577A; no parameter search is run.” 因此 R578 不是参数平台，只有一个冻结基准点。

### 1.2 R578 已发布结果

`conditional_equal` 的已发布结果为：

| 窗口/成本 | 年化 | 年化超额（R578 口径） | Sharpe | MDD | 交易数 | 平均敞口 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| full 2x | 12.62% | 12.23% | 0.88 | -16.38% | 204 | 82.89% |
| full 3x | 11.94% | 11.54% | 0.84 | -16.88% | 204 | 82.88% |
| full 5x | 10.48% | 10.06% | 0.75 | -17.77% | 204 | 82.88% |
| recent 2x | 1.61% | 10.76% | 0.19 | -12.27% | 56 | 91.03% |
| recent 3x | 0.89% | 10.05% | 0.13 | -12.62% | 56 | 91.10% |
| recent 5x | -0.56% | 8.58% | 0.02 | -13.22% | 56 | 90.98% |
| validation 2x | 22.63% | -0.68% | 1.53 | -7.39% | 38 | 93.02% |

注：R578 的 `comparison` 块只对 2x 计算并复用；3x/5x 的年化超额是由 `stats.total_return - HS300 total_return` 再按 R578 `_annualize()` 复算，仅用于成本敏感性披露。R578 全样本超额 Sharpe 为 0.85，下行/上行捕获为 -0.62 / 1.24。

R592 的扩展 recent 官方基准复测（`diagnostic_only`，非 PIT 名单扩展）给出 2x 年化超额 11.045%、3x 10.222%，超额 Sharpe 分别为 1.214 / 1.446，交易 60 次、277 个观测；它只作为 recent 诊断，不改变 R578 的原发布结果。

### 1.3 “train excess +17.65%/年”的出处

用户背景中的 17.65% 不是 R578 已发布全样本结果。它是 R599 `r578_baseline` 在训练窗 `2022-05-05..2024-12-31`、2x 成本下的 `train_excess_hs300_annual = 0.1765004685`，即 +17.65%/年；同一行的验证超额为 -0.68%，近期为 +10.76%。

引用时必须区分三个口径：

- R578 已发布 full 2x 年化超额：+12.23%；
- R578 已发布 recent 2x 年化超额：+10.76%；
- R599 复算 train 2x 年化超额：+17.65%。

## 2. 既有参数研究清单

本表只盘点 R530–R559 与当前 HS300 组合链直接相关的轮次；更早策略族的参数网格不直接适用于 R578。

| 轮次 | 评分族 | 扫描维度与网格 | 训练选点 | 结论 |
| --- | --- | --- | --- | --- |
| R534B | R533 六因子核心 | 6 条 T-1 市场状态规则（always_on / exclude_weak / exclude_weak_pair / score_min_20 / score_min_30 / exclude_weak_pair_min20） | exclude_weak_pair | rejected |
| R533A | R533 六因子核心 | 持仓 {10,20,30} × 持有 {20,30,60} | p10/h60 | rejected |
| R537C | 13 独立代表 | 无扫描；固定 p10/h60 | p10/h60 | rejected |
| R538 | 13 扩展代表 | 持仓 {10,20,30} × 持有 {20,30,60} × 行业上限 {3,6,9}（与持仓绑定，共 9 点） | p10/h60/cap3 | rejected |
| R539 | 同 R538 | 止损 {-5,-8,-12,-15,None}% + 移动止损组合 | -12%，无移动止损 | rejected |
| R540 | 同 R538 | 等权 / ICIR / top8 ICIR / top5 ICIR | 等权 | rejected |
| R541 | 同 R538 | 入场 {60,70,80} × 退出 {30,40,50} | 60/40 | rejected（阈值几乎不改变结果） |
| R544 | stable7 | 持仓 {10,15,20} × 持有 {40,60,80} × 行业上限 {2,3,4} × 止损 {-8,-10,-12,-15}% = 108 点 | p10/h80/cap3/stop-12 | rejected（full MDD -20.94%，validation -3.14%） |
| R545 | stable7 | 现金预算 {80,60,40}%、回撤预算 {10,15}%、vol target {10,12,12+dd10}% | vol10 | rejected |
| R546 | stable7 | 仅确认 vol12 | vol12 | watch_only |
| R552C | R550 cash_safety | 持仓 {8,10,12} × 持有 {40,60,80} × vol target {10,12,14}% = 27 点；stop -12/cap3 固定 | p10/h60/v14 | watch_only |
| R554 | cash_safety 行业中性 | 无网格；固定 p10/h60/cap3/stop-12/vol14，只改行业中性 | 行业中性 | rejected |
| R555B | 同 R554 | shrink {0,0.25,0.5,0.75,1.0} = 5 点 | 1.0 | rejected |
| R558 | R550 ready strategy | entry {60,70,80} × top_rank {10,20,30} × cap {2,3,5} = 27 点；p10/h60/stop-12 固定 | entry80/top30/cap2 | watch_only |
| R559 | R558 + T-1 regime | 6 条 regime gate | risk_on_combo | rejected |

补充说明：

- R552C 的 JSON 研究类型为 `statistical_screen`，虽然保存了组合曲线和 formal run 记录；按研究审计口径只能作为参数统计筛选，不应当作 schema-v2 `project_formal`。
- 所有轮次的 recent 窗口都已被反复观察，不能作为独立 OOS；上述“rejected/watch_only”只表示该轮合同状态。
- R544 是与 R578 执行参数最接近的前序研究（同样含 p/h/cap/stop 四轴），但评分族是 stable7，不能把它的选点直接迁移到 R578。

## 3. 参数维度覆盖矩阵

| 维度 | 旧因子集上是否扫描 | R578 状态 |
| --- | --- | --- |
| max_positions | 是：R533A、R538、R544、R552C | 固定 10，未扫描 |
| max_hold_days | 是：R533A、R538、R544、R552C | 固定 60，未扫描 |
| industry_cap | 是：R538、R544、R558；R552C 固定 3 | 固定 3，未扫描 |
| stop_loss | 是：R539、R544 | 固定 -12%，未扫描 |
| trailing_stop | 是：R539 | 固定 None，未扫描 |
| entry/exit score | 是：R541；R558 扫 entry_score | 固定 70/40，未扫描 |
| factor weighting | 是：R540 | equal，未扫描 |
| vol targeting / cash / DD budget | 是：R545、R546、R552C | 只有 equal vs vol14 的工程 smoke，不是正式网格 |
| neutralization / shrink | 是：R554、R555B | R578 未使用 |
| top_rank | 是：R558 | 固定 20，未扫描 |
| max_new_positions_per_day | 未见显式扫描 | null，未扫描 |
| support threshold 0.5 | 未见 | 固定 0.5，未扫描 |
| MIN_ACTIVE_FACTORS=2 | 未见 | 固定 2，未扫描 |
| regime gate | 是：R534B、R559 | R578 的宏观门控在评分内，不是执行层 regime gate；未扫描 |
| cost multiplier | 是：多轮 2x/3x/5x | 2x/3x/5x 已披露，可做成本敏感性 |
| concentration / cash allocation | 部分：R545、R558 | 未扫描 |

简言之，R578 未扫描的执行参数是 `max_positions`、`max_hold_days`、`industry_cap`、`stop_loss`、`trailing_stop`、`entry/exit score`、`top_rank`、`max_new_positions_per_day`；未扫描的评分参数是 `support threshold`、`MIN_ACTIVE_FACTORS`、factor weighting。R578 唯一测过的执行轴是成本 2x/3x/5x 和 equal vs 14% vol target sizing。

## 4. R578 的仓位、持有与成本敏感性

### 4.1 成本敏感性

R578 的成本轴是 2x 基线、3x 压力、5x 仅警告。`conditional_equal` 的三档结果见 1.2 表；主要变化为：

- full 2x→5x：年化 12.62%→10.48%（-2.14pp），年化超额 12.23%→10.06%（-2.17pp），Sharpe 0.88→0.75，MDD -16.38%→-17.77%（-1.39pp）。
- recent 2x→5x：年化 1.61%→-0.56%（-2.17pp），年化超额 10.76%→8.58%（-2.17pp），Sharpe 0.19→0.02，MDD -12.27%→-13.22%（-0.95pp）。
- 3x 位于两端之间，且收益随成本单调下降、MDD 随成本单调恶化；5x 按项目政策是 warning-only，不是硬否决。

结论：R578 对交易成本有敏感但不致命，成本轴已经证明 2x 基线相对稳健；更重要的是，当前没有在 R578 上测过“更换仓位数/持有期/行业上限/止损会如何改变换手，从而改变成本暴露”。这正好是 R601 要补的空白。

### 4.2 Sizing 敏感性

R578 唯一的正式 sizing 对照是 `conditional_equal` vs `conditional_vol14`：

| 口径 | full 2x 年化超额 | recent 2x 年化超额 | validation 2x 年化超额 | full Sharpe | full MDD | full 平均敞口 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_equal | 12.23% | 10.76% | -0.68% | 0.88 | -16.38% | 82.89% |
| conditional_vol14 | 7.51% | 9.14% | -10.91% | 0.80 | -12.14% | 59.68% |

vol14 把 full MDD 改善 4.24pp、平均敞口降低 23.21pp，但 full 年化超额少 4.72pp、recent 少 1.62pp，validation 超额恶化到 -10.91%。在“相对 HS300 超额”目标下，equal sizing 明显更适合作为 R601 基准；vol14 只能作为风险预算的备选，不应进入 R601 主网格。

### 4.3 不能从已发布 R578 计算的内容

以下指标全部不可得，不能从现有 `r578_macro_gated_portfolio_result.json` 或 backtest manifest 反推：

- 每日持仓数分布；
- `max_positions=10` 的 binding 频率；
- 行业上限 3 的 binding 频率和行业集中度分布；
- 持有期分布、60 日上限的 binding 频率；
- 止损 -12% 的触发次数、触发日期和退出原因分布；
- 实际换手率、成交额、按原因分解的交易成本；
- `top_rank=20` 或 `max_new_positions_per_day` 是否 binding。

原因是 `research_r578_macro_gated_portfolio.py` 的 `public()` 只保留 `label`、`start`、`end`、`cost`、`stats`、`trade_count`、`formal_evidence` 和 `comparison`，明确丢弃了 `trades` 与 `curve`。结果 JSON 中也没有 `trades` 或 `curve` 数组；对应的 `data/backtest_runs/*.json` manifest 一律 `outputs: {}`，`result_summary` 只有 annual_return、max_drawdown、n_trades、sharpe、total_return、win_rate 六项。

唯一可用的近似代理是平均敞口和交易数：

| 窗口 | 平均敞口 | 交易数 |
| --- | ---: | ---: |
| full 2x | 82.89% | 204 |
| recent 2x | 91.03% | 56 |
| validation 2x | 93.02% | 38 |

平均敞口可以说明组合并非始终满仓，但不能区分“现金缓冲”与“持仓数不足”，也不能证明 max_positions 或行业上限是否 binding。交易数只能说明成交次数，不能替代持有期、换手和止损分布。

### 4.4 R601 必须补齐的观测

R601 的 runner 必须在每个候选运行中保存以下字段，否则参数敏感性仍然不可解释：

- 日级：`date`、`equity`、`cash`、`exposure`、`n_positions`、`n_candidates`、`n_entries`、`n_exits`、`n_industry_max`、`blocked_by_max_positions`、`blocked_by_industry_cap`、`blocked_by_top_rank`。
- 交易级：`symbol`、`entry_date`、`exit_date`、`holding_days`、`entry_reason`、`exit_reason`（`max_hold` / `stop_loss` / `exit_score` / `end`）、`pnl_pct`、`notional`、`cost`。
- 聚合级：持有期 p50/p90/p95/max、止损触发次数、到期退出次数、换手率、行业集中度最大值、满仓天数、各约束 binding 天数。

## 5. R601 设计

### 5.1 研究问题与假设

**问题**：在冻结 R578 的 73-pair 宏观门控评分和 equal sizing 下，`max_positions`、`industry_cap`、`max_hold_days` 是否存在一个训练期可识别、验证期可确认的参数平台，使相对 HS300 超额优于 R578 默认 p10/h60/cap3？

**主假设**：更宽的持仓数/行业上限与更长持有期只在训练期改善收益，验证期不能保持；因此最优区域应是一个邻域平台，而不是单点最优。

### 5.2 冻结基线

```text
research_type = project_formal
research_id = R601
trial_family = r601_r578_position_cap_hold_v1
base_score = R578 build_score_panel, score_field=score
score_semantics = r578_null_as_zero（默认）
universe = R526 PIT HS300 membership / industry mapping（与 R578 一致）
train = 2022-05-05 .. 2024-12-31
validation = 2025-01-01 .. 2025-10-13
recent = 2025-10-14 .. 2026-11-05（仅披露）
execution = open_t+1, no leverage, max_exposure_pct=100%
```

`score_semantics` 必须在预注册中写成显式字段。默认使用 R578 的 `r578_null_as_zero`，因为 R578 仍是当前唯一 `admitted_for_research` 的基准，R599 null-aware 结果为 `rejected` 且未改写 R578。如果 R601 启动前 R599 被正式提升为 canonical，则改用 `r599_null_aware` 并全网格重跑，不能在同一网格混合两种语义。

由于 R599 的污染段只落在 recent（2026-10-19—2026-11-05），train/validation 在两种语义下应完全一致；选择结果不受影响，但 recent 披露必须标明采用的是哪一种 score。

### 5.3 网格

| 维度 | 值 | R578 默认 | 选择理由 |
| --- | --- | ---: | --- |
| max_positions | 5, 10, 15 | 10 | 5 更集中、15 更分散；20/30 在 R533A/R538 旧证据中普遍更差 |
| industry_cap | 2, 3, 4 | 3 | 2 更严、4 更松；R538 的 cap 6/9 无优势 |
| max_hold_days | 40, 60, 80 | 60 | 40 更快、80 更慢；R544 的 h80 是过拟合警示 |
| stop_loss | 固定 -12% | -12% | R539/R544 均选中 -12%；固定以控制网格并保留可解释性 |
| trailing_stop | 固定 None | None | R539 的移动止损未胜出 |
| position_sizing | 固定 equal | equal | R578 的 vol14 在超额目标下明显更差 |
| entry_score / exit_score | 固定 70 / 40 | 70 / 40 | R541 显示阈值对结果几乎无影响 |
| top_rank | 固定 20 | 20 | 留给后续研究，避免与 max_positions 混淆 |
| max_new_positions_per_day | 固定 None | None | 当前没有扫描证据 |
| support threshold | 固定 0.5 | 0.5 | 无历史网格证据 |
| MIN_ACTIVE_FACTORS | 固定 2 | 2 | 无历史网格证据 |

网格总数为 `3 × 3 × 3 = 27` 点，包含默认点 p10/h60/cap3；默认点只作为基准参照。

### 5.4 统计协议

1. 预注册网格、窗口、score 语义、base result 哈希和 trial family；训练期只跑 2x。
2. 对每个非默认候选，计算训练期日收益与冻结默认的日收益差；用 Newey-West lag 20 的单侧检验，原假设为“增量均值 ≤ 0”，备择为“> 0”。
3. BH-FDR family 固定为 27 个网格点；默认点自比较的 p 值固定为 1.0，因此有效非退化检验为 26 个。报告 BH q 值，`q ≤ 0.20` 才进入候选。
4. 候选资格：训练期年化超额 > 0、训练期 MDD ≥ -18%、训练期交易数 ≥ 30、BH q ≤ 0.20。
5. 平台排序：对每个合格候选，计算网格中面相邻邻居（最多 6 个）的 `neighbor_pass_rate`（满足训练经济资格——超额 > 0、MDD ≥ -18%、交易数 ≥ 30——的邻居比例；BH q 只约束候选自身）、邻居 Sharpe 中位数、邻居超额中位数；按 `neighbor_pass_rate`、邻居 Sharpe 中位数、邻居超额中位数、候选自身 Sharpe、候选自身超额、到默认点距离依次降序/升序排列，选一个 primary。
6. 只允许在验证期确认这个 primary；验证期不得重新选点。验证门槛：验证期 2x 年化超额 > 0，且高于冻结默认的 -0.68%。
7. 验证通过后，再跑 selected 与 default 的 full 2x/3x/5x、recent 2x/3x/5x；3x full 年化超额 ≥ 6% 作为压力门槛，5x 仅披露。recent 只披露，不参与选择。
8. 最终结论上限 `watch_only`；`active_version=null`，不生成订单或纸面目标。

### 5.5 交付物与计算预算

R601 必须发布：

- 参数路径图（网格点到训练/验证指标的路径）；
- 收益-MDD Pareto 图；
- 选中候选真实权益曲线的 moving-block bootstrap（block=20，路径=2000，seed=601）；
- 100 路径、4 情景、2 个 beta、2x/3x/5x 成本轴的 GBM 风险压力；
- JSON、Markdown、PNG 及 sidecar，并绑定 ResearchLedger。

R578 的 backtest manifest 没有记录运行墙钟时间，因此不能引用“R578 实际耗时”。规划估算：面板构建一次；27 个训练 2x 运行（含默认点）+ 选中候选 full 3 档 + validation 1 档 + recent 3 档，合计约 34 个回测；不含 GBM 约 3–10 分钟，含 100 路径 GBM 约 5–15 分钟，按机器和缓存状态浮动。该数字是计划预算，不是已测结果。

### 5.6 失败规则

- 若没有任何候选达到 BH q ≤ 0.20：R601 `rejected`，不进入 validation，不再用 validation 反向搜索。
- 若 primary 验证期超额 ≤ 0 或未超过默认：R601 `rejected`，不得从剩余网格中另选一个“验证期更好”的点。
- 若 primary 验证通过但 full 3x 超额 < 6%：R601 `rejected`（压力门槛失败），只保留负知识。
- 若 primary 在 validation 和 full 3x 均通过：R601 `watch_only`，等待前向 OOS/纸面验证。

## 6. R602 设计

R602 是低优先级确认研究，只在 R601 留下持有期/止损歧义时启动，不能与 R601 同时在同一 trial family 内运行。

```text
research_type = project_formal
research_id = R602
trial_family = r602_r578_hold_stop_confirmation_v1
fixed = R601 selected max_positions and industry_cap
grid = max_hold_days {40,60,80} × stop_loss {-8%,-12%,-16%}
grid_size = 9
```

- 其余参数保持 R578/R601 冻结：equal sizing、entry 70、exit 40、top_rank 20、max_new_positions_per_day null、support 0.5、MIN_ACTIVE_FACTORS 2。
- 训练期跑 9 点 2x；BH family m=9，Newey-West lag 20，单侧正向检验，q ≤ 0.20。
- 训练选择、验证确认、recent 仅披露；最终同样最多 `watch_only`。
- R544 的前车之鉴必须写入 R602 预注册：它在 stable7 上选中 p10/h80/cap3/stop-12，训练看似强，但 full MDD -20.94%、validation -3.14%，最终 rejected。因此 R602 只适合做“持有/止损局部确认”，不能当作重新发现 alpha 的搜索。

## 7. 证据索引

| 文件 | 用途 | SHA-256 |
| --- | --- | --- |
| `data/factor_research/research/r578_macro_gated_portfolio_result.json` | R578 主结果 | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |
| `data/factor_research/research/r578_macro_gated_portfolio_result.md` | R578 摘要 | `02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a` |
| `data/factor_research/research/r578_macro_gated_portfolio_preregistration.json` | R578 冻结参数与 `parameter_mc=not_applicable` | `4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e` |
| `scripts/research_r578_macro_gated_portfolio.py` | `public()`、`build_score_panel()`、固定常量 | — |
| `data/factor_research/research/r599_null_aware_macro_voting_result.json` | null-aware 对照与 17.65% train 复算 | `0c7c5e121e31a1f0020f66fd215aa6ea695758d17af4e2a2d880b09f28f715fe` |
| `data/factor_research/research/r592_r578_extended_recent_official_benchmark_result.json` | 扩展 recent 官方基准诊断 | `2dbeb588b7ca6b856831350fcf41f2f2426318939923643fe8881a450aace50b` |
| `data/factor_research/research/r533a_core_formal_portfolio_result.md` | R533A 9 点扫描 | — |
| `data/factor_research/research/r538_expanded_portfolio_execution_grid_result.md` | R538 9 点扫描 | — |
| `data/factor_research/research/r539_exit_risk_grid_result.md` | R539 止损/移动止损网格 | — |
| `data/factor_research/research/r544_stable7_parameter_mc_result.md` | R544 108 点平台 | — |
| `data/factor_research/research/r552c_cash_safety_parameter_mc_result.md` | R552C 27 点平台 | — |
| `data/factor_research/research/r558_ready_parameter_mc_result.md` | R558 27 点平台 | — |
| `data/factor_research/research/r559_ready_regime_gate_result.md` | R559 6 条 regime gate | — |

关键源码位置：

- `scripts/research_r578_macro_gated_portfolio.py:83-88`：`MAX_POSITIONS`、`MAX_HOLD_DAYS`、`INDUSTRY_CAP`、`STOP_LOSS`、`MIN_ACTIVE_FACTORS`。
- `scripts/research_r578_macro_gated_portfolio.py:329-333`：`parameter_mc` 明确 `not_applicable`，理由是无参数搜索。
- `scripts/research_r578_macro_gated_portfolio.py:1355-1365`：`public()` 丢弃 `trades` 和 `curve`。
- `scripts/research_r578_macro_gated_portfolio.py:517-542`：`fill_null(0.0)` 与固定分母的 null-as-zero 实现。
- `data/backtest_runs/a3c29c0353.json`：R578 `conditional_equal` 的 formal manifest，`outputs={}`，`result_summary` 仅六项。

## 8. 边界与风险

- 本报告是只读预研究，不运行 R601/R602，不发布参数结果，也不修改 R578/R599 或既有台账。
- R578 的 R577A pair 集来自同一历史样本，R578 不是独立 OOS；R578 自述有 pre-freeze engineering smoke，进一步降低了盲性。
- 所有 prior rounds 的 recent 窗口都已被观察；R601 的 validation 只是同一条历史面板上的时间切分，不是独立样本外验证。
- HS300 成员和行业历史是重建 proxy，不是严格 PIT vintages；R601 必须沿用 R578 的同一数据边界，不得把当前成员回填到训练期。
- R601/R602 的最终结论最多 `watch_only`；生产晋升仍需要前向纸面/OOS、数据修复（R600）和 Guardian/正式发布链路。
- 5x 成本按项目政策 warning-only；无杠杆、最大敞口 100% 的约束不得放松。

## 9. 一句话建议

先在冻结的 R578 73-pair 宏观门控评分上做 27 点 `max_positions × industry_cap × max_hold_days` 训练选参、验证确认网格（stop -12%、equal sizing、support 0.5、MIN_ACTIVE_FACTORS 2 固定，BH q ≤ 0.20，最终最多 `watch_only`），只把 R602 的 9 点持有/止损确认作为条件式后续。
