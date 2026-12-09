# R657A — K6 高收益 cash-quality 增量

> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，存在幸存者偏差。
> 新增 24 条正式 run + 复用 24 条 = 48 条证据；另含 1 条非证据诊断与 24 条复用曲线 replay。
> 选中 `k7_cq_w0p25`；validation confirmation=`False`；`active_version=null`。

## 结论摘要

- 7 窗口 score fingerprint：`46f970197ed9553262f77989b383550878d9165a9a258dc2521ed804bbb62d33`。
- K6 base 7/7 与 R652A E 7/7 score digest 逐位一致。
- 24 条复用曲线 replay：curve/stats/trade_count 全匹配=`True`。
- 选中变体 full 2x 年化收益=`22.17%`，年化超额=`21.89%`，MDD=`-13.21%`，excess Sharpe=`1.3508`。
- 三折 Pareto frontier：`['k6_cq_w0p25', 'k7_cq_w0p25']`。

## Train-only 选择

| variant | F1 excess | F2 excess | F3 excess | min excess Sharpe | total excess | selected |
|---|---:|---:|---:|---:|---:|:---:|
| `base_k6` | 28.06% | 23.56% | 26.18% | 1.0969 | 78.61% | False |
| `k6_cq_w0p10` | 28.35% | 26.05% | 25.47% | 1.1295 | 81.75% | False |
| `k6_cq_w0p25` | 28.05% | 28.01% | 25.53% | 1.1240 | 84.48% | False |
| `k7_cq_w0p25` | 30.52% | 27.18% | 29.85% | 1.2484 | 90.97% | True |

## 4 变体 full 2x 风险收益画像

| variant | annual return | annual excess | Sharpe | excess Sharpe | Sortino | Calmar | MDD | TE | win/loss | PF | win rate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `k7_cq_w0p25` | 22.17% | 21.89% | 1.4066 | 1.3508 | 2.1771 | 1.6786 | -13.21% | 14.12% | 1.622 | 2.606 | 64.59% |
| `k6_cq_w0p25` | 21.45% | 21.16% | 1.3638 | 1.2975 | 2.1184 | 1.4069 | -15.24% | 14.24% | 1.931 | 2.618 | 60.10% |
| `base_k6` | 19.22% | 18.91% | 1.2441 | 1.1865 | 1.9397 | 0.9661 | -19.90% | 14.01% | 2.011 | 2.343 | 57.62% |
| `k6_cq_w0p10` | 16.97% | 16.63% | 1.1420 | 1.0254 | 1.7579 | 1.0091 | -16.82% | 14.29% | 1.724 | 2.177 | 58.80% |

## 处置与边界

| variant | status | selected | validation confirmed |
|---|---|:---:|:---:|
| `base_k6` | `reference_control` | False | None |
| `k6_cq_w0p10` | `retain_balanced` | False | None |
| `k6_cq_w0p25` | `retain_balanced` | False | None |
| `k7_cq_w0p25` | `retain_high_return` | True | False |

## 已知限制

- R657A 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。
- 新增正式回测仅 k6_cq_w0p10 与 k6_cq_w0p25 各 12 条；base_k6 与 R652A slot E 各 12 条只复用已发布证据，并做 24 条确定性非证据曲线 replay。
- K6 底座固定为 n_active>=6 时 EP weight=1.5，否则 0；fallback EP=0；不搜索 K、EP 权重或收缩参数。
- cash-quality 只使用 R652A 的逐日 rank 对 core_score/100 带截距 OLS 残差后再 rank，最小横截面 30，不使用未来收益或 pooled OLS。
- 执行固定为 top_rank=20、max_positions=10、industry_cap=3、hold=60、stop=-0.12、equal、open_t+1、无杠杆、max_exposure=1.0。
- 选择只用 F1/F2/F3 的 2x train 三折收益 Pareto 前沿与 max-min excess Sharpe；validation 只确认、不回选。
- 月度、bootstrap、time_concentrated、相关性与 5x 成本只作诊断/压力披露，不设硬否决门禁。
- 没有前向 OOS；结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。
- 数据截止 2026-11-05；不联网、不采集、不同步、不定时。

## 负知识

- validation_not_confirmed: ['validation_excess_below_-2pp', 'validation_shortfall_vs_base_below_-1pp']; no reselection performed.
- monthly/bootstrap/time_concentrated/correlation are diagnostic only and cannot veto.
- one non-evidence diagnostic run is excluded from the published 48 evidence records.
- no forward OOS; active_version remains null.

- 生成时间：`2026-12-10T02:16:47+08:00`。
- `active_version=null`，不生成订单、纸面目标或生产启用。
