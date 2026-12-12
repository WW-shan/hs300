# R674 K7 `stop_loss=-0.12` / no-stop 单机制消融

## 问题与边界

R669 的交易归因显示，K7 p10/c3 full 的 21 笔 `stop_loss` 退出合计是负贡献，但
交易归因不能代替反事实回测。R674 只检验一个问题：在当前 v0.4.4 runtime、固定
K7 score、equal p10/c3、固定 283 池和相同成本/成交约束下，把唯一的
`stop_loss=-0.12` 设为 `None` 是否产生成本后 train 增量收益，并补偿正常市场亏损。

这是 `diagnostic_simulation`，不是新因子、生产策略或 forward OOS。active=null，
不生成订单、纸面目标或生产启用。只读取截至 `2026-11-05` 的本地历史数据，不联网、
不同步、不采集、不创建定时任务。固定 283 池的幸存者/选择偏差继续披露。

## 固定变体

| variant | position_sizing | stop_loss | 角色 |
| --- | --- | --- | --- |
| `k7_equal_p10_c3_v044` | equal | -0.12 | R673 已保存 control manifest，确定性非证据 replay |
| `k7_equal_nostop_p10_c3_v044` | equal | null | 唯一候选，新增 12 条正式历史回测 |

候选除 `stop_loss=None` 外逐字段保持：同一 K7 score/high、top_rank=20、
max_positions=10、industry_cap=3、max_hold_days=60、trailing_stop=None、
matching=open_t+1、max_exposure=1.0、无 leverage/policy、hs300=false、同一
prepared axis/close/score、同一 2x/3x/5x 成本档。

## 运行预算

- control replay：12 条 R673 equal manifest（F1/F2/F3 2x；full 2x/3x/5x；
  train/validation/recent 2x/3x），不生成新 run_id 或 manifest。
- candidate formal：12 条新 run，同窗口/成本。
- 不新增窗口、成本档、stop 阈值、trailing、持有期、仓位、权重、方向、状态门控。

## 选择与确认

train 只用 F1/F2/F3 2x candidate-minus-control：

- 资格：平均增量年化超额 >0，且三折复合增量收益 >0。
- 缺失、bool、NaN/Inf 不得填零；不设 min-Sharpe、单月、单窗 MDD、bootstrap 或
  集中度一票否决，风险画像只披露。
- validation 2x 仅在 candidate 绝对年化超额 >0 且 candidate-minus-control >0 时
  `confirmed_positive`；否则只披露。recent/full 不参与选择或确认。
- 完整风险画像保留收益、超额、Sharpe/excess Sharpe、Sortino、Calmar、MDD、
  跟踪误差、盈亏比、profit factor、胜率、上下行捕获和 2x/3x，full 5x 只作压力。
- 无 winner 时 selected_variant=null、validation not_run_as_confirmation。

## 证据门禁

- control 12 条必须来自 R673A 绑定 attempt 的 equal 子集，逐条匹配 run_id、
  manifest hash、config、result_summary、trade count；不混入 score_weight。
- candidate 12 条必须走 `run_with_evidence` + `require_formal_evidence`，saved/
  lookahead/execution timing 全通过，manifest runtime/current config、
  `portfolio_binding_required=true`。
- candidate manifest `stop_loss` 必须显式 null；trades 中 stop_loss exit 数必须 0。
- typed config 与 manifest config 需核对等价字段、成本、matching、hold、cap、
  score、prepared signature。
- 12 个 candidate run_id/manifest hash/path 唯一，且与 R673 control 24 manifest 零交集。
- 发布前独立重算 selection/validation/manifest/metrics；缺失或篡改 fail-closed。
- 结果 JSON/Markdown/3 PNG/sidecars 与 ResearchLedger 不可覆盖。结论只能是
  `diagnostic_only`，不能称生产 alpha 或独立 OOS。

## 停止规则

若 train 两项收益资格不成立，停止 no-stop 轴，不扩其他止损值或组合网格。
若 validation 双正确认，也只进入下一次独立历史确认/机制归因，不直接 active。
