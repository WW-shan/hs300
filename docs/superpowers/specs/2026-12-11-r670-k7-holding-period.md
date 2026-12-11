# R670 K7 单轴持有期诊断设计

## 目标与边界

R669 表明 p10/c3 的到期退出净贡献较大，但交易级归因不能替代组合回测。
R670 只检验当前 K7 评分下 `max_hold_days=40/60/80` 的增量收益与风险补偿。
60 日是 R659A p10/c3 既有基线，40/80 日是两个固定备择。不是止损、持仓数、
行业上限、评分权重或期限的多维救火搜索。

本轮是 `diagnostic_simulation`，只读截至 2026-11-05 的本地历史数据；固定
当前 283 只成分，继续披露幸存者偏差。无联网、同步、向前采集、定时、订单、
纸面目标、生产启用或 active 因子集。不得修改 R669 或更早冻结证据。

## 冻结变体与执行

| variant | max_hold_days | 证据来源 |
| --- | ---: | --- |
| `p10_c3_h60` | 60 | R659A/R657A 12 条正式来源的确定性 replay，不产生新 run_id |
| `p10_c3_h40` | 40 | 12 条新正式历史回测 |
| `p10_c3_h80` | 80 | 12 条新正式历史回测 |

三变体共享唯一 `r657_k7_cq_w0p25_source_score`，p10/c3、top_rank=20、
stop_loss=-0.12、trailing_stop=null、equal sizing、T+1 开盘、无杠杆、
最大敞口 1.0 和固定成本口径。不得使用动态当前名单重新筛选，`hs300=false`。
期限是实际交易日计数，沿用矩阵撮合语义，不与 `holding_days` 混用。

每变体窗口与成本：F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent
2x/3x。总计 24 条新正式 manifest 加 12 条基线 replay。每条新回测必须
经过 `run_with_evidence()` 和 `require_formal_evidence()`，saved、lookahead、
execution_timing 全通过，并逐条绑定 run_id、manifest SHA-256、typed config、
prepared signature。manifest 的 `overrides.max_hold_days` 必须等于变体期限；
分数、起止日、成交时点、成本、持仓数及行业上限也逐项核对。
期限同时影响 prepared signature 和 full-mode 尾部语义。40/80 日必须经项目
`prepare_matrix_optimization(..., market_data_override=固定本地历史矩阵)` 重建各自
prepared 对象，不能给 60 日矩阵换标签。共同日期的价格、可交易性和 K7 score
必须完全一致；本地数据于 2026-11-05 截止，不伪造截止日之后行情。

## 选择与风险预算

只用 F1/F2/F3 2x 的 candidate-minus-base 选择，不读取 full/validation/recent
来挑期限。R670 独立协议 `r670_holding_period_canonical_v1` 的资格为：

- 三折平均增量年化超额 >0；
- 三折复合增量收益 >0；
- 最低折内逐日收益差的增量 Sharpe >0；
- 缺失、bool 或非有限值一律不合格，不填零。

资格先于 `(mean incremental annual excess, min incremental Sharpe,
worst-fold MDD)` 收益—风险 Pareto；前沿内再依次最大化平均增量年化超额、
最低/平均增量 Sharpe、复合增量收益，最后按冻结变体顺序打破平局。
月度亏损、单窗 MDD、bootstrap、集中度不单独否决。高收益但风险未获补偿、
成本后优势消失或证据不可信才是不保留理由。

有 train winner 时 validation 沿用 R659A 既定确认口径：绝对年化超额不低于
-2pp，且相对基线不差于 -1pp；只确认、不回选。recent 仅披露。无 winner 时
validation 为 `not_run_as_confirmation`，完整变体仍作诊断披露，不确认或晋升。

至少发布 full/train/validation/recent 和 fold 的年化收益/超额、累计超额、
Sharpe/excess Sharpe、Sortino、Calmar、MDD、跟踪误差、盈亏比、profit factor、
胜率、上下行捕获、2x/3x 和 full 5x、月度/集中度/回撤 episodes。真实权益曲线
对 train winner 做固定 20 日 moving-block、2000 路径 bootstrap；只披露不作门禁。
输出参数路径、收益—MDD Pareto、bootstrap PNG 及 sidecar。GBM 不适用，不能以
合成市场代替历史组合证据。

## 负知识与后续

R397 的期限字段混用、R539 退出网格、R544 旧 stable-7 期限×止损网格均保留；
旧结果不能外推当前 K7，也不恢复大网格。本轮若 40/80 均无 train 增量，停止期限
扩展并保留全部负知识；下一轮只审查 `ret_skew_20d low` 等储备的血缘、PIT、
覆盖和同轴历史，不直接启动权重或期限网格。无论结果如何都不移动 watch head v4
或 active=null，不自动创建新因子集。

## 验收

先以缺失 runner 的失败测试证明变体/预算、期限传递、基线精确 replay、选择协议、
非有限值、manifest 防漂移、失败留痕均有回归覆盖。实现后完成 design/binding、
非证据基线及 40/80 样本、三审计和聚焦测试，DCO 提交并推送；再冻结预注册并独立
提交推送。冻结后才运行 24 条正式回测。最终独立复算三折、风险画像与 manifest，
不可变发布 JSON/Markdown/PNG/sidecar 并写 ledger，更新研究史和审计，跑聚焦与全量
测试、Ruff、三审计、ledger verify、`git diff --check` 后 DCO 提交推送。
