# R663C 弱因子复用与增量验证诊断

> 研究类型：`diagnostic_simulation`；仅作历史诊断和负知识，不是前向 OOS，不激活策略、不生成订单或纸面目标。

## 结论

- train-only 选择：无赢家（`selected_variant=null`）
- validation 确认：`not_run`；所有已运行 validation/recent 网格只是诊断披露，不是确认，且不回选
- 无赢家原因：`all_frontier_points_nonpositive_incremental_return_or_min_sharpe`
- 恢复执行预算：新增正式 0 条；复用原候选 84 条、base 12 条；确定性 replay 96 条。
- `active_version=null`，无订单、无纸面目标、无生产启用。

## 候选

| 候选 | 方向 | 全窗覆盖 | PIT | 处置 |
| --- | --- | ---: | --- | --- |
| `vol_trend_5_60` | low | 100.00% | not_applicable | weak_diagnostic |
| `ext_alt_hs300_beta_asymmetry_120d` | low | 99.96% | not_applicable | weak_diagnostic |
| `ext_alt_hs300_holder_net_buy_count_90d` | low | 100.00% | declared | weak_diagnostic |

> 三个候选均来自 R661A `weak_diagnostic`；holder_events 的源零值表示无事件并原样保留，所有 null/NaN 保持缺失，不填零。raw blend 使用可用候选等权均值，总候选权重固定 0.10。

## 全窗 2x 画像

| 变体 | 年化收益 | 年化超额 | 相对基准年化差 | 相对基准 Sharpe | MDD | 超额 Sharpe | validation 超额 | 分数覆盖 | 平均有效候选权重 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base_k7_cq_w0p25_p10_c3` | 22.17% | 21.89% | None | None | -13.21% | 1.351 | -4.90% | 100.00% | 0.0000 |
| `volume_raw_w0p05` | 20.28% | 19.98% | -1.91pp | -0.098 | -13.01% | 1.253 | -4.68% | 100.00% | 0.0114 |
| `volume_residual_w0p05` | 21.82% | 21.53% | -0.35pp | -0.006 | -11.76% | 1.344 | -4.68% | 100.00% | 0.0114 |
| `beta_asymmetry_raw_w0p05` | 19.38% | 19.07% | -2.82pp | -0.138 | -13.58% | 1.213 | -5.66% | 100.00% | 0.0114 |
| `beta_asymmetry_residual_w0p05` | 19.61% | 19.30% | -2.59pp | -0.138 | -15.97% | 1.213 | -5.66% | 100.00% | 0.0114 |
| `holder_events_raw_w0p05` | 21.46% | 21.17% | -0.72pp | -0.036 | -12.90% | 1.315 | -4.90% | 100.00% | 0.0114 |
| `holder_events_residual_w0p05` | 19.56% | 19.25% | -2.64pp | -0.173 | -12.20% | 1.178 | -5.12% | 100.00% | 0.0114 |
| `blend_raw_w0p10` | 18.90% | 18.58% | -3.31pp | -0.200 | -13.52% | 1.151 | -4.69% | 100.00% | 0.0224 |

## 成本压力（全窗）

| 变体 | 2x 年化 | 3x 年化 | 5x 年化 | 3x 超额变化 | 5x 超额变化 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `base_k7_cq_w0p25_p10_c3` | 22.17% | 21.35% | 19.76% | -0.83pp | -2.43pp |
| `volume_raw_w0p05` | 20.28% | 19.41% | 17.89% | -0.88pp | -2.41pp |
| `volume_residual_w0p05` | 21.82% | 20.91% | 19.35% | -0.92pp | -2.49pp |
| `beta_asymmetry_raw_w0p05` | 19.38% | 18.55% | 16.96% | -0.84pp | -2.45pp |
| `beta_asymmetry_residual_w0p05` | 19.61% | 18.74% | 17.17% | -0.87pp | -2.47pp |
| `holder_events_raw_w0p05` | 21.46% | 20.68% | 19.11% | -0.79pp | -2.38pp |
| `holder_events_residual_w0p05` | 19.56% | 18.72% | 17.12% | -0.84pp | -2.46pp |
| `blend_raw_w0p10` | 18.90% | 18.10% | 16.46% | -0.80pp | -2.46pp |

## 选择与确认

- 基准：`base_k7_cq_w0p25_p10_c3` 仅作 reference control，不参与赢家选择。
- 选择规则：`train_internal_three_fold_incremental_excess_pareto_then_per_point_positive_return_and_min_sharpe_then_max_min_sharpe`
- 增量指标：逐折年化超额差、累计收益差，以及候选减基准日收益的增量 Sharpe。
- train 增量 Pareto：`beta_asymmetry_raw_w0p05`, `beta_asymmetry_residual_w0p05`, `blend_raw_w0p10`
- validation 确认：`status=not_run`，`not_run_as_confirmation=true`；全部 validation 网格仍是所有变体的诊断披露，不是确认，不回选。
- 无赢家规则：`all_frontier_points_nonpositive_incremental_return_or_min_sharpe`；无入选点不会触发 bootstrap 或 validation 确认。

## 已知限制

- R663C 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。
- 基线为 R659A p10/c3，评分固定复用 R657A K7/w1.5 cash-quality residual 0.25 prepared score；R663C 不重估基线。
- 三个候选均来自 R661A weak_diagnostic；vol_trend_5_60 继承 R579 reject，beta_asymmetry 继承 R634A weak，holder_events 继承 R575 adverse orientation。
- R662 的 margin/industry/inventory 三轴及其 blend 只作为 prior-negative 排除与平衡参照，不作为 R663C 新轴。
- holder_events 全窗 85.7595% 行为源数据零值；零值表示无事件并原样保留，null/NaN 仍保持缺失且不填零。
- beta_asymmetry 与 holder_events 使用 train-only low 反向；权重仍为非负暴露预算，不是负权重或做空。
- 单轴 raw/residual 固定 0.05，raw blend 固定总预算 0.10；不搜索权重，不根据 validation/recent 调整。
- 原 R663A 设计的 84 条候选与 12 条 base 均已留下正式 manifest；本恢复轮不新增正式证据。
- train frontier 的每个点分别要求三折年化增量超额均值>0、compounded_incremental_return>0、min_incremental_sharpe>0；若全部排除则 selected_variant=null。
- 无赢家时 validation_confirmation.status=not_run、not_run_as_confirmation=true；已运行的 validation/recent 网格只作诊断披露，不是确认。
- 5x 成本只在 full 窗提供压力披露；train/validation/recent 为 2x/3x。
- R663C 是 R663A 的纯恢复轮：新增正式回测 0，复用候选 84 条与 base 12 条原 manifest，确定性 replay 96 条。
- R662R5 result 的原 validation 指标是历史负知识，只用于轴排除与预算边界；R663C 不复用它们作为确认，也不把本轮的 diagnostic validation 网格改写成确认。
- R663C 继承 R663 的冻结设计，但 R663 sample-only 在正式网格前失败；R663 只能由主代理登记为失败预注册与 attempt，R663C 不复用失败的正式证据。
- R659A 与 R661A 的输入哈希分开命名空间绑定；current_members 原始文件哈希若不同，双方哈希和比较结果都在预注册中披露，不静默覆盖。
- 没有前向 OOS；结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。
- 数据截止 2026-11-05；不联网、不采集、不同步、不定时。

## 负知识

- R662 margin/industry/inventory axes and the available-candidate blend remain excluded prior-negative knowledge.
- holder_events has 85.7595% source-zero rows; source zero means no event and is preserved, while null/NaN stays missing.
- raw blend renormalizes across available candidates; it is not a fixed three-factor equal blend.
- the base p10/c3 variant is a reference control and is excluded from incremental winner selection.
- validation and recent were already observed; their full grids are diagnostic disclosure only and are never used for confirmation when selected_variant=null.
- R662R5 original validation metrics remain historical negative knowledge and are not copied or reused as R663C confirmation evidence.
- a train frontier point must independently satisfy positive mean incremental excess, positive compounded incremental return, and positive min incremental Sharpe.
- no active version, orders, paper targets, or production enablement are produced.
- R663C recovers R663A saved manifests with zero new formal runs; original design budgets are not recovery execution counts.
- Nonfinite or absent report metrics remain null with unknown_reasons; they are not zero-filled or treated as selection evidence.

- 生成时间：`2026-12-11T04:33:55+08:00`
