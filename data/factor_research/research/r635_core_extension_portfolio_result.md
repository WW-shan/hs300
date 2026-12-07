# R635 — 13 核心因子 + 新候选因子的组合扩展验证

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`。

## 结论摘要

- 固定池直接复用 R630：283 只；symbol hash `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`。
- R630 static13 control 9-run 逐位一致性：`True`。
- `static13_plus_ep_roe_pb`：14 条 gate 12 通过 / 2 失败；结论 `rejected`。
- `static13_plus_volume_price`：14 条 gate 10 通过 / 4 失败；结论 `rejected`。
- `static14_plus_both`：14 条 gate 12 通过 / 2 失败；结论 `rejected`。

## 4 variant × 窗口 × 成本数字

| variant | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_hs300_recent | validation_excess_hs300_annual | excess_sharpe | downside_capture | upside_capture |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| static13_control | full | 2x | +85.34% | +15.29% | +1.0800 | -16.08% | +14.93% | null | null | +1.0547 | -1.2910 | +1.0898 |
| static13_control | full | 3x | +80.35% | +14.56% | +1.0400 | -16.53% | +14.20% | null | null | +1.0142 | -1.2294 | +1.0419 |
| static13_control | full | 5x | +70.55% | +13.10% | +0.9400 | -17.51% | +12.71% | null | null | +0.9124 | -1.1001 | +0.9509 |
| static13_control | train | 2x | +81.58% | +26.06% | +1.6100 | -13.37% | +26.62% | null | null | +1.6443 | -2.2535 | +2.2864 |
| static13_control | train | 3x | +78.38% | +25.20% | +1.5700 | -13.59% | +25.75% | null | null | +1.6044 | -2.1778 | +2.2118 |
| static13_control | validation | 2x | +6.00% | +8.22% | +0.7300 | -6.13% | -14.35% | null | null | -1.2744 | null | +0.3398 |
| static13_control | validation | 3x | +5.40% | +7.39% | +0.6700 | -6.15% | -15.13% | null | null | -1.3721 | null | +0.3059 |
| static13_control | recent | 2x | -2.02% | -1.98% | -0.1000 | -15.49% | +7.21% | null | null | null | -0.1168 | -0.1859 |
| static13_control | recent | 3x | -2.70% | -2.64% | -0.1500 | -15.76% | +6.54% | null | null | null | -0.0594 | -0.1889 |
| static13_plus_ep_roe_pb | full | 2x | +92.61% | +16.31% | +1.1000 | -19.68% | +15.97% | null | null | +1.0771 | -1.3494 | +1.2335 |
| static13_plus_ep_roe_pb | full | 3x | +87.60% | +15.61% | +1.0600 | -20.20% | +15.26% | null | null | +1.0361 | -1.2892 | +1.1876 |
| static13_plus_ep_roe_pb | full | 5x | +77.61% | +14.16% | +0.9700 | -21.18% | +13.79% | null | null | +0.9447 | -1.1603 | +1.0982 |
| static13_plus_ep_roe_pb | train | 2x | +94.15% | +29.38% | +1.7200 | -12.74% | +29.92% | null | null | +1.7517 | -2.3150 | +2.8358 |
| static13_plus_ep_roe_pb | train | 3x | +91.09% | +28.59% | +1.6800 | -12.93% | +29.13% | null | null | +1.7116 | -2.2462 | +2.7665 |
| static13_plus_ep_roe_pb | validation | 2x | +8.62% | +11.85% | +0.9600 | -6.61% | -10.91% | null | null | -0.8836 | null | +0.4878 |
| static13_plus_ep_roe_pb | validation | 3x | +8.03% | +11.04% | +0.9000 | -6.63% | -11.69% | null | null | -0.9527 | null | +0.4548 |
| static13_plus_ep_roe_pb | recent | 2x | -2.62% | -2.56% | -0.1500 | -15.58% | +6.62% | null | null | null | -0.2249 | -0.2833 |
| static13_plus_ep_roe_pb | recent | 3x | -3.26% | -3.18% | -0.2000 | -15.82% | +6.00% | null | null | null | -0.1701 | -0.2864 |
| static13_plus_volume_price | full | 2x | +58.72% | +11.24% | +0.8100 | -18.36% | +10.83% | null | null | +0.7805 | -0.7906 | +0.9005 |
| static13_plus_volume_price | full | 3x | +54.35% | +10.53% | +0.7600 | -18.78% | +10.11% | null | null | +0.7295 | -0.7256 | +0.8575 |
| static13_plus_volume_price | full | 5x | +46.31% | +9.17% | +0.6800 | -19.51% | +8.73% | null | null | +0.6476 | -0.6087 | +0.7704 |
| static13_plus_volume_price | train | 2x | +46.29% | +15.92% | +1.0300 | -13.99% | +16.52% | null | null | +1.0689 | -1.0296 | +1.7895 |
| static13_plus_volume_price | train | 3x | +43.80% | +15.15% | +0.9900 | -14.21% | +15.76% | null | null | +1.0296 | -0.9588 | +1.7260 |
| static13_plus_volume_price | validation | 2x | +2.80% | +3.81% | +0.3600 | -6.75% | -18.51% | null | null | -1.7486 | null | +0.1584 |
| static13_plus_volume_price | validation | 3x | +2.25% | +3.06% | +0.3000 | -6.83% | -19.21% | null | null | -1.8838 | null | +0.1272 |
| static13_plus_volume_price | recent | 2x | +0.58% | +0.56% | +0.1100 | -16.31% | +9.75% | null | null | +1.9161 | -0.2768 | -0.1379 |
| static13_plus_volume_price | recent | 3x | -0.12% | -0.12% | +0.0500 | -16.53% | +9.07% | null | null | null | -0.2179 | -0.1410 |
| static14_plus_both | full | 2x | +77.67% | +14.17% | +0.9800 | -15.74% | +13.80% | null | null | +0.9544 | -1.1319 | +1.0291 |
| static14_plus_both | full | 3x | +73.26% | +13.51% | +0.9400 | -15.92% | +13.13% | null | null | +0.9137 | -1.0698 | +0.9910 |
| static14_plus_both | full | 5x | +63.96% | +12.07% | +0.8500 | -16.60% | +11.68% | null | null | +0.8224 | -0.9445 | +0.9005 |
| static14_plus_both | train | 2x | +63.38% | +21.00% | +1.2900 | -15.74% | +21.57% | null | null | +1.3253 | -1.6606 | +2.0249 |
| static14_plus_both | train | 3x | +60.76% | +20.24% | +1.2500 | -15.92% | +20.82% | null | null | +1.2859 | -1.5866 | +1.9680 |
| static14_plus_both | validation | 2x | +6.37% | +8.72% | +0.7300 | -6.61% | -13.87% | null | null | -1.1608 | null | +0.3605 |
| static14_plus_both | validation | 3x | +5.79% | +7.92% | +0.6800 | -6.63% | -14.62% | null | null | -1.2557 | null | +0.3278 |
| static14_plus_both | recent | 2x | +0.35% | +0.34% | +0.0900 | -14.00% | +9.53% | null | null | +2.5225 | -0.2930 | -0.1602 |
| static14_plus_both | recent | 3x | -0.34% | -0.33% | +0.0300 | -14.30% | +8.85% | null | null | null | -0.2350 | -0.1633 |

## 逐 variant 14 gate 判定

### static13_plus_ep_roe_pb

| check | value | threshold | operator | result |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -1.3494 | 1.0 | < | PASS |
| excess_sharpe_min | +1.0771 | 0.4 | >= | PASS |
| formal_evidence_all_passed | true | True | == | PASS |
| full_beats_static13_control | +15.97% vs +14.93% (spread +1.04%) | 0.0 | spread> | PASS |
| full_excess_annual_min | +15.97% | 0.08 | >= | PASS |
| no_leverage_max_exposure | 0.9856 | 1.0 | <= | PASS |
| primary_core_excess | true | True | == | PASS |
| primary_symmetric_capture_diagnostic | true | True | == | PASS |
| recent_beats_static13_control | +6.62% vs +7.21% (spread -0.59%) | 0.0 | spread> | FAIL |
| recent_excess_annual_positive | +6.62% | 0.0 | > | PASS |
| stress_3x_excess_annual_min | +15.26% | 0.06 | >= | PASS |
| upside_capture_min_defensive | +1.2335 | 0.0 | > | PASS |
| validation_beats_static13_control | -10.91% vs -14.35% (spread +3.44%) | 0.0 | spread> | PASS |
| validation_excess_noise_floor | -10.91% | -0.02 | >= | FAIL |

### static13_plus_volume_price

| check | value | threshold | operator | result |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -0.7906 | 1.0 | < | PASS |
| excess_sharpe_min | +0.7805 | 0.4 | >= | PASS |
| formal_evidence_all_passed | true | True | == | PASS |
| full_beats_static13_control | +10.83% vs +14.93% (spread -4.10%) | 0.0 | spread> | FAIL |
| full_excess_annual_min | +10.83% | 0.08 | >= | PASS |
| no_leverage_max_exposure | 0.9856 | 1.0 | <= | PASS |
| primary_core_excess | true | True | == | PASS |
| primary_symmetric_capture_diagnostic | false | True | == | FAIL |
| recent_beats_static13_control | +9.75% vs +7.21% (spread +2.55%) | 0.0 | spread> | PASS |
| recent_excess_annual_positive | +9.75% | 0.0 | > | PASS |
| stress_3x_excess_annual_min | +10.11% | 0.06 | >= | PASS |
| upside_capture_min_defensive | +0.9005 | 0.0 | > | PASS |
| validation_beats_static13_control | -18.51% vs -14.35% (spread -4.16%) | 0.0 | spread> | FAIL |
| validation_excess_noise_floor | -18.51% | -0.02 | >= | FAIL |

### static14_plus_both

| check | value | threshold | operator | result |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -1.1319 | 1.0 | < | PASS |
| excess_sharpe_min | +0.9544 | 0.4 | >= | PASS |
| formal_evidence_all_passed | true | True | == | PASS |
| full_beats_static13_control | +13.80% vs +14.93% (spread -1.13%) | 0.0 | spread> | FAIL |
| full_excess_annual_min | +13.80% | 0.08 | >= | PASS |
| no_leverage_max_exposure | 0.9856 | 1.0 | <= | PASS |
| primary_core_excess | true | True | == | PASS |
| primary_symmetric_capture_diagnostic | true | True | == | PASS |
| recent_beats_static13_control | +9.53% vs +7.21% (spread +2.32%) | 0.0 | spread> | PASS |
| recent_excess_annual_positive | +9.53% | 0.0 | > | PASS |
| stress_3x_excess_annual_min | +13.13% | 0.06 | >= | PASS |
| upside_capture_min_defensive | +1.0291 | 0.0 | > | PASS |
| validation_beats_static13_control | -13.87% vs -14.35% (spread +0.48%) | 0.0 | spread> | PASS |
| validation_excess_noise_floor | -13.87% | -0.02 | >= | FAIL |

## 与 R630 static13 对照（2x 基础成本）

| variant | window | window_excess_hs300_annual | r630_static_window_excess | delta |
| --- | --- | ---: | ---: | ---: |
| static13_control | full | +14.93% | +14.93% | +0.00% |
| static13_control | train | +26.62% | +26.62% | +0.00% |
| static13_control | validation | -14.35% | -14.35% | +0.00% |
| static13_control | recent | +7.21% | +7.21% | +0.00% |
| static13_plus_ep_roe_pb | full | +15.97% | +14.93% | +1.04% |
| static13_plus_ep_roe_pb | train | +29.92% | +26.62% | +3.31% |
| static13_plus_ep_roe_pb | validation | -10.91% | -14.35% | +3.44% |
| static13_plus_ep_roe_pb | recent | +6.62% | +7.21% | -0.59% |
| static13_plus_volume_price | full | +10.83% | +14.93% | -4.10% |
| static13_plus_volume_price | train | +16.52% | +26.62% | -10.09% |
| static13_plus_volume_price | validation | -18.51% | -14.35% | -4.16% |
| static13_plus_volume_price | recent | +9.75% | +7.21% | +2.55% |
| static14_plus_both | full | +13.80% | +14.93% | -1.13% |
| static14_plus_both | train | +21.57% | +26.62% | -5.04% |
| static14_plus_both | validation | -13.87% | -14.35% | +0.48% |
| static14_plus_both | recent | +9.53% | +7.21% | +2.32% |

## 控制一致性

- R630 static_equal 9 run 对比：pass=True，mismatches=[]。
- 13 因子 core_score 重算：null_mismatch=0，max_abs_diff=4.263256414560601e-14。

## 哈希与证据

- prereg runner SHA-256：`23e532e3c980995f568bac70b5b973a4d4e22fdc88604ac72ea71c4b6fd8215f`。
- prepared matrix close：`fce34220b6aff42c35547d6d8c7e05c5eb0c1c053013635a7f15bc46dd45d7cf`。
- 36 个 run manifest 已写入 `metrics.run_manifests`。

## 已知限制

- R635 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。
- 两个候选来自 R632B statistical_screen；R635 只验证固定池组合路径，不重新选择因子、不重新定向、不调参。uf_ep_roe_pb 方向 high；cf_volume_price_structure 的 declared_direction=none，按 R632B 已冻结 orientation_sign=-1（train_sign）使用 low。
- 候选因子定义与逐因子文件哈希绑定 R632B factor definition bundle 593f26e922b93eaee7b5a22e5c7544134e23520cde3cfa2f38e6b9a01059d535；扩展因子与核心因子使用同一 (rank-1)/(n-1) 逐日截面 rank percentile 和 mean_horizontal null-skip 语义。
- 所有 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- R630 static13 control 必须与 R630 已发布 static_equal 的 9 个 run 逐位一致；任何不一致即 fail-closed，不发布扩展结论。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。

## 负知识

- static13_plus_ep_roe_pb rejected: recent_beats_static13_control=+6.62% vs +7.21% (spread -0.59%) (FAIL by -0.0059); validation_excess_noise_floor=-10.91% (FAIL by -0.0891)
- static13_plus_volume_price rejected: full_beats_static13_control=+10.83% vs +14.93% (spread -4.10%) (FAIL by -0.0410); primary_symmetric_capture_diagnostic=false (FAIL); validation_beats_static13_control=-18.51% vs -14.35% (spread -4.16%) (FAIL by -0.0416); validation_excess_noise_floor=-18.51% (FAIL by -0.1651)
- static14_plus_both rejected: full_beats_static13_control=+13.80% vs +14.93% (spread -1.13%) (FAIL by -0.0113); validation_excess_noise_floor=-13.87% (FAIL by -0.1187)
- mirror static13_control vs static13_plus_ep_roe_pb: full_beats_extension_control=+14.93% vs +15.97% (spread -1.04%) (FAIL by -0.0104); validation_beats_extension_control=-14.35% vs -10.91% (spread -3.44%) (FAIL by -0.0344); validation_excess_noise_floor=-14.35% (FAIL by -0.1235)
- mirror static13_control vs static13_plus_volume_price: recent_beats_extension_control=+7.21% vs +9.75% (spread -2.55%) (FAIL by -0.0255); validation_excess_noise_floor=-14.35% (FAIL by -0.1235)
- mirror static13_control vs static14_plus_both: recent_beats_extension_control=+7.21% vs +9.53% (spread -2.32%) (FAIL by -0.0232); validation_beats_extension_control=-14.35% vs -13.87% (spread -0.48%) (FAIL by -0.0048); validation_excess_noise_floor=-14.35% (FAIL by -0.1235)
