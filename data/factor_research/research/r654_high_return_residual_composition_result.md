# R654 — 高收益底座下的 EP 残差混合与 cash_quality 小权重组合

> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。
> 规范：`docs/research-standard.md` §1.1（2026-12-09）。月度/bootstrap/time_concentrated/高相关只作诊断，不作单指标否决。
> primary：`b6__ep_raw`；validation confirmation=`True`；结论：`diagnostic_only`。

## 1. 结论摘要

- 8 变体 × 9 outer = **72 outer runs**；8 变体 × 3 train folds = **24 fold runs**；合计 **96 runs**。
- b6 EP raw 对 R645 K6/w1.5 9-run 结构：`True`；mismatches=`[]`。
- b7 EP raw 对 R649C selected_outer 9-run 结构：`True`；mismatches=`[]`。
- b6 train 选中：`b6__ep_raw`；b7 train 选中：`b7__ep_raw`。
- primary validation 2x 年化超额：`+0.27%`；相对同底座 EP raw `+0.00%`；未回选。
- primary 14 gate：通过 `14` / 14；`selected_variant_passed_all_14_checks_diagnostic_only`。
- 8 变体处置计数：`{'reference_control': 2, 'retain_high_return': 0, 'retain_balanced': 4, 'watch_stateful': 2, 'reverse_followup': 0, 'coverage_limited': 0, 'duplicate_exposure': 0}`。

## 2. 双底座 train-only 选择

### b6

- 三折收益 Pareto：`['b6__ep_mix50', 'b6__ep_raw']`；选中 `b6__ep_raw`。
| variant | F1 excess | F2 excess | F3 excess | min excess Sharpe | total excess | Pareto | selected |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `b6__ep_raw` | +28.06% | +23.56% | +26.18% | +1.0969 | +78.61% | True | True |
| `b6__ep_residual` | +17.84% | +18.60% | +22.79% | +0.9980 | +58.25% | False | False |
| `b6__ep_mix50` | +23.62% | +18.58% | +26.95% | +1.0959 | +67.98% | True | False |
| `b6__ep_mix50_cq_w0p10` | +26.29% | +21.33% | +24.33% | +1.0425 | +71.47% | False | False |

### b7

- 三折收益 Pareto：`['b7__ep_raw']`；选中 `b7__ep_raw`。
| variant | F1 excess | F2 excess | F3 excess | min excess Sharpe | total excess | Pareto | selected |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `b7__ep_raw` | +33.28% | +22.09% | +37.49% | +1.5117 | +94.84% | True | True |
| `b7__ep_residual` | +19.34% | +20.96% | +31.17% | +1.3136 | +72.26% | False | False |
| `b7__ep_mix50` | +24.96% | +18.52% | +31.64% | +1.3131 | +74.39% | False | False |
| `b7__ep_mix50_cq_w0p10` | +28.77% | +21.18% | +26.42% | +1.1387 | +75.94% | False | False |

### EP-only 诊断（A/B/C，不产生 score 字段，不替代 D）

- b6：`b6__ep_raw`；b7：`b7__ep_raw`。

## 3. BH-FDR（8 点、三折 pooled NW20，排除跨折协方差）

| variant | p | q | q<=0.20 |
| --- | --- | --- | --- |
| `b6__ep_raw` | 0.0004829691 | 0.0005639210 | True |
| `b6__ep_residual` | 0.0028393074 | 0.0028393074 | True |
| `b6__ep_mix50` | 0.0004934309 | 0.0005639210 | True |
| `b6__ep_mix50_cq_w0p10` | 0.0003662698 | 0.0005639210 | True |
| `b7__ep_raw` | 0.0000653869 | 0.0004872760 | True |
| `b7__ep_residual` | 0.0002775443 | 0.0005550886 | True |
| `b7__ep_mix50` | 0.0001827285 | 0.0004872760 | True |
| `b7__ep_mix50_cq_w0p10` | 0.0001467415 | 0.0004872760 | True |

## 4. 8 变体全窗口成本后年化超额

> 数值为 R651 口径 annualized_excess；full 含 5x 压力披露，train/validation/recent 为 2x/3x。

| variant | full2x | full3x | full5x | train2x | train3x | val2x | val3x | recent2x | recent3x |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `b6__ep_raw` | +18.91% | +18.10% | +16.47% | +33.18% | +32.30% | +0.27% | -0.58% | +7.50% | +6.79% |
| `b6__ep_residual` | +10.24% | +9.52% | +8.00% | +19.11% | +18.26% | +0.27% | -0.58% | +2.19% | +1.55% |
| `b6__ep_mix50` | +13.95% | +13.14% | +11.66% | +24.71% | +23.86% | +0.27% | -0.58% | +8.64% | +7.98% |
| `b6__ep_mix50_cq_w0p10` | +16.65% | +15.84% | +14.23% | +26.04% | +25.19% | -4.98% | -5.85% | +4.48% | +3.84% |
| `b7__ep_raw` | +16.86% | +16.09% | +14.53% | +27.46% | +26.68% | +0.27% | -0.58% | +8.67% | +7.94% |
| `b7__ep_residual` | +11.82% | +11.03% | +9.47% | +22.04% | +21.19% | +0.27% | -0.58% | +4.39% | +3.75% |
| `b7__ep_mix50` | +9.75% | +8.99% | +7.48% | +19.70% | +18.90% | +0.27% | -0.58% | +10.03% | +9.39% |
| `b7__ep_mix50_cq_w0p10` | +18.68% | +17.86% | +16.24% | +30.29% | +29.44% | -4.98% | -5.85% | +8.83% | +8.20% |

## 5. 8 变体 full 2x 风险收益画像

| variant | annual return | annual excess | Sharpe | excess Sharpe | Sortino | Calmar | MDD | TE | avg win/loss | PF | win rate | downside | upside |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `b6__ep_raw` | +19.22% | +18.91% | +1.2441 | +1.1865 | +1.9397 | +0.9661 | -19.90% | +14.01% | +2.011 | +2.343 | +57.62% | +0.3866 | +0.5663 |
| `b6__ep_residual` | +10.66% | +10.24% | +0.7607 | +0.6781 | +1.1425 | +0.5570 | -19.14% | +13.44% | +1.548 | +1.674 | +54.25% | +0.4488 | +0.5519 |
| `b6__ep_mix50` | +14.32% | +13.95% | +0.9696 | +0.9119 | +1.4949 | +0.8158 | -17.55% | +13.60% | +1.638 | +2.016 | +57.82% | +0.4161 | +0.5529 |
| `b6__ep_mix50_cq_w0p10` | +16.99% | +16.65% | +1.1335 | +1.0512 | +1.7362 | +1.0736 | -15.82% | +13.98% | +1.727 | +2.206 | +58.60% | +0.4062 | +0.5661 |
| `b7__ep_raw` | +17.19% | +16.86% | +1.1399 | +1.0891 | +1.7475 | +0.9686 | -17.75% | +13.66% | +1.826 | +2.256 | +58.10% | +0.4136 | +0.5752 |
| `b7__ep_residual` | +12.21% | +11.82% | +0.8560 | +0.7692 | +1.3396 | +0.6155 | -19.84% | +13.65% | +1.554 | +1.785 | +55.56% | +0.4199 | +0.5375 |
| `b7__ep_mix50` | +10.17% | +9.75% | +0.7321 | +0.6330 | +1.1113 | +0.5282 | -19.26% | +13.69% | +1.433 | +1.636 | +55.56% | +0.4278 | +0.5268 |
| `b7__ep_mix50_cq_w0p10` | +18.99% | +18.68% | +1.2339 | +1.1988 | +1.9051 | +1.3737 | -13.83% | +13.70% | +1.782 | +2.322 | +59.45% | +0.4137 | +0.5908 |

## 6. 14 gate（历史对照，全部 8 变体）

| variant | pass | failed gates |
| --- | --- | --- |
| `b6__ep_raw` | True | [] |
| `b6__ep_residual` | False | ['full_beats_static_control', 'recent_beats_static_control'] |
| `b6__ep_mix50` | False | ['full_beats_static_control'] |
| `b6__ep_mix50_cq_w0p10` | False | ['recent_beats_static_control', 'validation_excess_noise_floor'] |
| `b7__ep_raw` | True | [] |
| `b7__ep_residual` | False | ['full_beats_static_control', 'recent_beats_static_control'] |
| `b7__ep_mix50` | False | ['full_beats_static_control', 'primary_symmetric_capture_diagnostic'] |
| `b7__ep_mix50_cq_w0p10` | False | ['validation_excess_noise_floor'] |

- primary gate table：
| gate | value | threshold | pass | gap |
| --- | --- | --- | --- | --- |
| downside_capture_max | -1.4403 | +1.000000 | True | PASS by +2.4403 |
| excess_sharpe_min | +1.2201 | +0.400000 | True | PASS by +0.8201 |
| formal_evidence_all_passed | true | true | True | PASS |
| full_beats_static_control | +18.91% vs +14.93% (spread +3.98%) | +0.000000 | True | PASS by +0.0398 |
| full_excess_annual_min | +18.91% | +0.080000 | True | PASS by +0.1091 |
| no_leverage_max_exposure | 0.9853 | +1.000000 | True | PASS by +0.0147 |
| primary_core_excess | true | true | True | PASS |
| primary_symmetric_capture_diagnostic | true | true | True | PASS |
| recent_beats_static_control | +7.49% vs +7.21% (spread +0.28%) | +0.000000 | True | PASS by +0.0028 |
| recent_excess_annual_positive | +7.49% | +0.000000 | True | PASS by +0.0749 |
| stress_3x_excess_annual_min | +18.11% | +0.060000 | True | PASS by +0.1211 |
| upside_capture_min_defensive | +1.5559 | +0.000000 | True | PASS by +1.5559 |
| validation_beats_static_control | +0.27% vs -14.35% (spread +14.62%) | +0.000000 | True | PASS by +0.1462 |
| validation_excess_noise_floor | +0.27% | -0.020000 | True | PASS by +0.0227 |

## 7. cash_quality 增量与相关诊断

- cash-quality train 与 EP 最大绝对相关：`0.2009503619`；above_0.85=`False`；hard_gate=`False`，不删除。
- cash_quality_raw_vs_ep_raw: max_abs=`+0.2010`, mean_abs=`+0.0845`
- cash_quality_raw_vs_ep_residual: max_abs=`+0.1495`, mean_abs=`+0.0495`
- cash_quality_raw_vs_dividend_yield: max_abs=`+0.2873`, mean_abs=`+0.1135`
- cash_quality_residual_vs_ep_raw: max_abs=`+0.1720`, mean_abs=`+0.0622`
- cash_quality_residual_vs_ep_residual: max_abs=`+0.1356`, mean_abs=`+0.0470`
- cash_quality_residual_vs_core_score: max_abs=`+0.0300`, mean_abs=`+0.0148`

### D 相对同底座 C 的增量（full 2x）

| variant | annualized excess delta | excess Sharpe delta | MDD delta |
| --- | --- | --- | --- |
| `b6__ep_mix50_cq_w0p10` | +2.70% | +0.1393 | +0.0173 |
| `b7__ep_mix50_cq_w0p10` | +8.93% | +0.5658 | +0.0543 |

## 8. 8 变体处置

| variant | status | selected | full excess | val excess | correlation | reason |
| --- | --- | --- | --- | --- | --- | --- |
| `b6__ep_raw` | `reference_control` | True | +18.91% | +0.27% | null | EP raw 是各底座的结构对照，并逐位复现已发布 base。 |
| `b6__ep_residual` | `retain_balanced` | False | +10.24% | +0.27% | null | EP residual 即使单独收益低于 raw，只要正交性改善或成本后收益非负即保留平衡候选。 max_core_corr raw=0.709564395066, residual=0.185192092781. |
| `b6__ep_mix50` | `retain_balanced` | False | +13.95% | +0.27% | null | EP mix50 是唯一预注册桥点；按 train 三折和 outer 风险收益画像保留/状态化，不删除。 |
| `b6__ep_mix50_cq_w0p10` | `watch_stateful` | False | +16.65% | -4.98% | +0.200950 | cash-quality 变体 train 为正但 validation 翻转，保留状态化观察。 |
| `b7__ep_raw` | `reference_control` | True | +16.86% | +0.27% | null | EP raw 是各底座的结构对照，并逐位复现已发布 base。 |
| `b7__ep_residual` | `retain_balanced` | False | +11.82% | +0.27% | null | EP residual 即使单独收益低于 raw，只要正交性改善或成本后收益非负即保留平衡候选。 max_core_corr raw=0.709564395066, residual=0.185192092781. |
| `b7__ep_mix50` | `retain_balanced` | False | +9.75% | +0.27% | null | EP mix50 是唯一预注册桥点；按 train 三折和 outer 风险收益画像保留/状态化，不删除。 |
| `b7__ep_mix50_cq_w0p10` | `watch_stateful` | False | +18.68% | -4.98% | +0.200950 | cash-quality 变体 train 为正但 validation 翻转，保留状态化观察。 |

## 9. 标准验证与绑定

- parameter MC：真调 `select_standard_parameter`，selected=`{'parameter': 'b7__ep_raw', 'params': {'variant': 'b7__ep_raw', 'factor_id': 'uf_ep_roe_pb', 'direction': 'high', 'mode': 'raw', 'weight': 1.5}, 'train': {'stats': {'annual_return': 0.3005333333333333, 'max_drawdown': -0.1339}, 'metrics': {'excess_hs300_annual': 0.30952475, 'excess_sharpe': 1.51170305}, 'trade_count': 137}, 'validation': {'stats': {'annual_return': 0.3005333333333333, 'max_drawdown': -0.1339}, 'metrics': {'excess_hs300_annual': 0.30952475, 'excess_sharpe': 1.51170305}, 'trade_count': 137}, 'recent': None, 'eligible': True}`；仅诊断。
- bootstrap：block=20，paths=2000；不设门槛。
- helper binding：`49e30bd1ea7def653bd859da19c4045efbff1f53d92d28b0502ef2bf6e2da767`。
- prepared windows：`['full', 'train', 'validation', 'recent', 'f1', 'f2', 'f3']`。
- runtime code sha256：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`。

## 10. 已知限制与负知识

- R654 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；当前成分回溯存在选池前视/幸存者偏差。
- 两个底座固定为 b6 K6/w1.5 与 b7 K7/w1.5；不在本轮回搜 K、EP 权重、收缩权重或 fallback。b6 为 primary，b7 为预先固定的 robustness base。
- 8 个变体固定为 b6/b7 × ep_raw/ep_residual/ep_mix50/ep_mix50_cq_w0p10；cash_quality 仅 w0.10，0.25/0.50 只是本轮不扩网格，不是永久否定。
- EP residual 严格复用 R650A 的逐日 EP rank 对 dividend rank 带截距 OLS，残差再逐日 rank；cash residual 严格复用 R652A 的 cash-quality rank 对 core_score/100 的逐日 OLS。
- 所有分数在冻结前物化；7 个窗口 prepared matrix、score binding、runtime code、source artifact、candidate factor 与 helper hashes 均先行绑定。
- 96 个 run = 72 outer + 24 train folds；全部经 R578._run_window -> StrategyBacktestService.run_with_evidence，persistence=saved、lookahead=passed、execution_timing=passed。
- 选择只用 F1/F2/F3 的 2x 三折收益 Pareto 前沿与 max-min excess Sharpe；validation/recent/full/BH 不参与选择。
- validation 只确认 primary b6 选中变体：2x 年化超额 >= -2%，且不得比同底座 EP raw 低超过 1pp；失败只写 validation_not_confirmed，不回选。
- 14 gate 仅作历史对照；月度、bootstrap、time_concentrated 只作诊断，不作单指标否决。
- cash_quality 与 EP raw/residual 的 train rank 相关若超过 0.85，只标 duplicate_exposure/watch_stateful 并保留报告；不是选择硬门禁，也不删除变体。
- 没有前向 OOS；所有结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。
- 数据截止 2026-11-05；不联网、不采集、不同步、不定时。

- primary b6__ep_raw: all 14 checks passed (diagnostic only)
- all 8 variants retained with dispositions: {'reference_control': 2, 'retain_high_return': 0, 'retain_balanced': 4, 'watch_stateful': 2, 'reverse_followup': 0, 'coverage_limited': 0, 'duplicate_exposure': 0}
- primary BH-FDR q=0.0005639210; statistical support only, not a selection gate.

- 生成时间：`2026-12-09T21:42:08+08:00`。
- `active_version=null`，不生成订单、纸面目标或生产启用；不构成前向 OOS。
