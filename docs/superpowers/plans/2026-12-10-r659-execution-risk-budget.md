# R659 cash-quality 高收益执行风险预算计划

## 背景

R657A 中 K7/w1.5 + cash-quality residual 0.25 全窗 2x 年化收益 22.17%、超额 21.89%、MDD -13.21%、excess Sharpe 1.351；R658 发现其全窗交易贡献较分散，但 validation 窗口 top1 约 20%、top5 约 63%、HHI 约 0.105，且 2025-11 起的最大回撤截至数据末端仍未恢复。

## 单一假设

在不改变 EP 与 cash-quality 评分的前提下，扩大持仓数和行业上限可能降低单票/行业贡献集中度并缩短回撤恢复时间。该实验只评价执行风险预算，不新增因子、不改变因子方向或权重。

## 固定四个变体

| variant | max_positions | industry_cap | 来源 |
|---|---:|---:|---|
| `p10_c3` | 10 | 3 | R657A selected 12 条复用 |
| `p15_c3` | 15 | 3 | 新增 12 |
| `p10_c5` | 10 | 5 | 新增 12 |
| `p15_c5` | 15 | 5 | 新增 12 |

其余执行参数冻结：`top_rank=20`、`max_hold_days=60`、`stop_loss=-0.12`、equal、open_t+1、无杠杆、max exposure=1.0、2x/3x/5x 成本轴。

## 评价

- train F1/F2/F3 2x 先构造收益 Pareto 前沿，再按 max-min excess Sharpe、三折总超额、冻结顺序选参。
- validation/recent/full 不参与选参；validation 只确认。
- 报告收益、超额、Sharpe、Sortino、Calmar、MDD、盈亏比、profit factor、胜率、tracking error、上下行捕获。
- 同时报告 symbol/industry top1/top5/HHI、最大回撤峰谷/恢复日；集中度和月度指标只作诊断。
- 若高收益变体风险变差但收益补偿充分，保留为高收益候选；不因单一 validation 回撤或月度亏损删除。
- 若扩仓只降低收益而没有降低集中度/回撤，记录负知识，不继续扩参数。

## 证据与边界

- `p10_c3` 复用 R657A 12 条 manifest；复用曲线 replay 必须 curve SHA、stats、trade_count 全部一致。
- 新跑 36 条，总计 48 条正式证据；1 条非证据 diagnostic 不计入。
- 固定当前 283 只 HS300 成分，`historical_pit_claim=false`，披露幸存者偏差。
- `active_version=null`，无订单、纸面目标、生产启用。
- 不联网、不采集、不同步、不定时。

## 因子库

R659 不修改 `research_ep_gated_v1@v2`。只有结果显示稳定的执行风险预算增量，才另行预注册因子集 v3；任何版本不得改写 v1/v2。
