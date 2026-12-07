# R623 — R578 因子聚合函数形式对比（二值等权 vs 连续 support 加权）

> research_type：`diagnostic_simulation`；纯历史 PIT 诊断，不是 project_formal、策略准入或交易建议。
> 5 个冻结 variant 全部保留 73 pair、null-as-zero 投票、rank percentile、FACTOR_DIRECTIONS 与 fallback 全 13 因子等权语义。
> 主成本 2x，3x 压力；55 run = 5×3×2 主窗口 + 5×5 子时段。PIT 截止 2026-11-05。

## 结论

- 合同结论：`rejected`
- research gate：`rejected`
- 候选数量：0 / 4 个非 baseline variant
- 实际 run：55 / 55（30 主窗口 + 25 子时段）
- 执行完整性：`True`；失败项：无
- Primary：无
- 结论：**二值等权未被 4 种连续加权超越。**

## 1. 哈希与快照

| 输入 | SHA-256 |
|---|---|
| KLINE tree | `5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b` |
| v3 timeseries tree | `735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f` |
| 73-pair set | `913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c` |
| R578 runner | `11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3` |
| R618 runner | `73e009a2bc6ce71191647a34ea7fb9f267321dcf5d4f0352eeb070da9e797c7a` |
| R619 runner | `982388ea43470bfb9ddb4c5d57061cd7f8a1da223ed32cd2e576cac1d2124c1f` |
| R620 runner | `cf744348b59fcebabfae7491f163fe0e5e3d8fece1ea0f9848a090a764ff3753` |
| R621 runner | `c278400bd0796dd0aae684077e36fd2474999f118383e8df41333fc390ed6514` |
| R622 runner | `ab320331469f0c785fc8cf307f51ad8f716a74e2ff75d99f36d80b46473d409a` |
| R578 result | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |
| R618 result | `4b14e95e78a4493b9534e66ff0ce1a92f365dfbac341ea7d0f4f121c935e7596` |
| R619 result | `2c6ddb6ae86410bd51a33d4ca56be3a9099711205c4a459317ab0a5c3f416e99` |
| R620 result | `453061678084afeb2cd9cd2cff2581e64d20ccd2da157800bed5a899a43f68a0` |
| R621 result | `28218912f70c46f8b07d6a7924ba9a2480b207f3fd0d5e77a609a998baf8a8fb` |
| R622 result | `df1b4de9f428a36ec993e1c44ce8fde08a02a5e360145cb4fe2a8756500d8c73` |

## 2. Baseline 一致性

| 检查 | 结果 |
|---|---:|
| R578 score max abs diff | `0.000e+00` |
| R578 core_score max abs diff | `0.000e+00` |
| active_factor_count 全等 | `True` |
| R578 published coverage 全等 | `True` |
| R622 2x/3x/子时段复现 max abs delta | `0.000e+00` |
| R622 复现通过 | `True` |

## 3. 2x 主表（三窗口年化 HS300 超额）

| variant | train | validation | recent | Δtrain | NW20 p1+ | NW20 p2 | BH q | corr(train) | beta pooled | beta p2 | 子时段正超额 | status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `binary_equal` | +23.20% | -6.09% | +2.59% | +0.00% | n/a | n/a | n/a | 1.0000 | -0.4406 | 0.000005 | 4/5 | baseline |
| `continuous_support` | +16.26% | -16.06% | +5.46% | -6.93% | 0.88362 | 0.23276 | 0.88362 | 0.9356 | -0.5131 | 0.000000 | 4/5 | reject |
| `support_squared` | +19.80% | -10.10% | +1.80% | -3.40% | 0.71315 | 0.57371 | 0.88362 | 0.9401 | -0.4440 | 0.000003 | 4/5 | reject |
| `support_gated_continuous` | +19.07% | -7.03% | +7.65% | -4.13% | 0.85794 | 0.28412 | 0.88362 | 0.9570 | -0.4450 | 0.000002 | 4/5 | reject |
| `support_minus_half` | +17.12% | +0.14% | +7.72% | -6.07% | 0.85944 | 0.28111 | 0.88362 | 0.9215 | -0.4160 | 0.000002 | 5/5 | reject |

## 4. 3x 压力表（三窗口年化 HS300 超额）

| variant | train | Δtrain | train p1+ | train p2 | corr | validation | Δval | recent | Δrecent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `binary_equal` | +22.44% | +0.00% | n/a | n/a | 1.0000 | -6.91% | +0.00% | +2.01% | +0.00% |
| `continuous_support` | +15.48% | -6.96% | 0.88515 | 0.22970 | 0.9352 | -16.82% | -9.92% | +4.83% | +2.82% |
| `support_squared` | +18.99% | -3.45% | 0.71692 | 0.56615 | 0.9399 | -10.91% | -4.00% | +1.20% | -0.81% |
| `support_gated_continuous` | +18.34% | -4.10% | 0.85607 | 0.28786 | 0.9566 | -7.84% | -0.93% | +6.98% | +4.97% |
| `support_minus_half` | +16.16% | -6.28% | 0.86779 | 0.26442 | 0.9212 | -1.16% | +5.75% | +6.80% | +4.79% |

## 5. 防御性 beta（2x，日超额 ~ HS300 日收益，NW20 HAC OLS）

| variant | train beta | train p2 | validation beta | validation p2 | recent beta | recent p2 | pooled beta | pooled p2 | 显著为负 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `binary_equal` | -0.2502 | 0.003542 | -0.4997 | 0.000000 | -0.8905 | 0.000000 | -0.4406 | 0.000005 | True |
| `continuous_support` | -0.3223 | 0.000000 | -0.5581 | 0.000000 | -0.9699 | 0.000000 | -0.5131 | 0.000000 | True |
| `support_squared` | -0.2314 | 0.001745 | -0.5395 | 0.000000 | -0.9311 | 0.000000 | -0.4440 | 0.000003 | True |
| `support_gated_continuous` | -0.2442 | 0.000740 | -0.5088 | 0.000000 | -0.9184 | 0.000000 | -0.4450 | 0.000002 | True |
| `support_minus_half` | -0.2260 | 0.001026 | -0.5588 | 0.000000 | -0.8226 | 0.000000 | -0.4160 | 0.000002 | True |

## 6. 子时段年化 HS300 超额（2x，独立重跑）

| variant | 2022H2 | 2023 | 2024 | 2025 | 2026YTD | 正超额数 |
|---|---:|---:|---:|---:|---:|---:|
| `binary_equal` | +19.51% | +31.09% | +37.96% | -6.43% | +9.68% | 4/5 |
| `continuous_support` | +15.96% | +25.86% | +28.31% | -16.63% | +15.31% | 4/5 |
| `support_squared` | +6.71% | +22.55% | +29.95% | -11.21% | +9.13% | 4/5 |
| `support_gated_continuous` | +14.15% | +23.35% | +27.72% | -8.24% | +6.54% | 4/5 |
| `support_minus_half` | +8.84% | +31.49% | +10.79% | +0.14% | +7.49% | 5/5 |

### 6.1 子时段相对 baseline 的年化超额差（2x）

| variant | 2022H2 | 2023 | 2024 | 2025 | 2026YTD |
|---|---:|---:|---:|---:|---:|
| `binary_equal` | 0.00% | 0.00% | 0.00% | 0.00% | 0.00% |
| `continuous_support` | -3.55% | -5.23% | -9.66% | -10.20% | +5.64% |
| `support_squared` | -12.80% | -8.54% | -8.01% | -4.78% | -0.55% |
| `support_gated_continuous` | -5.35% | -7.73% | -10.24% | -1.81% | -3.13% |
| `support_minus_half` | -10.67% | +0.40% | -27.17% | +6.57% | -2.19% |

## 7. 8 条优越性 gate 逐条披露（BH family=4）

| variant | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | 全过 | 失败项 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `continuous_support` | FAIL | FAIL | FAIL | FAIL | PASS | PASS | FAIL | PASS | False | train_excess_delta_gt_0, train_nw20_one_sided_positive_p_le_0_05, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005, stress_3x_train_excess_delta_ge_0 |
| `support_squared` | FAIL | FAIL | FAIL | FAIL | FAIL | PASS | FAIL | PASS | False | train_excess_delta_gt_0, train_nw20_one_sided_positive_p_le_0_05, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005, recent_excess_ge_baseline_minus_0_005, stress_3x_train_excess_delta_ge_0 |
| `support_gated_continuous` | FAIL | FAIL | FAIL | FAIL | PASS | PASS | FAIL | PASS | False | train_excess_delta_gt_0, train_nw20_one_sided_positive_p_le_0_05, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005, stress_3x_train_excess_delta_ge_0 |
| `support_minus_half` | FAIL | FAIL | FAIL | PASS | PASS | PASS | FAIL | PASS | False | train_excess_delta_gt_0, train_nw20_one_sided_positive_p_le_0_05, bh_q_le_0_20, stress_3x_train_excess_delta_ge_0 |

Gate 规则：G1 train Δ>0；G2 train NW20 单侧正向 p≤0.05；G3 BH q≤0.20；G4/G5 validation/recent 非劣下界 baseline−0.005（不设改善上限）；G6 pooled 防御 beta 双侧 p<0.05 且 β<0；G7 3x train Δ≥0；G8 子时段正超额≥4/5。

## 8. 选择与限制

- BH family：continuous_support, support_squared, support_gated_continuous, support_minus_half
- 候选：无
- Primary：无
- 多候选按 train 2x excess 降序；并列按 train 单侧 p、冻结 variant 顺序。
- 即使 primary 通过全部门槛，本轮仍为 `diagnostic_only`；`research_gate_conclusion` 只是研究级 admitted_for_research，不是 active/生产准入。

### Known limits

- R623 是 diagnostic_simulation，不是 project_formal 证据，不是策略准入、交易建议或可生产策略。
- 本轮探索性网格用 BH family=4 控多重比较；validation/recent 仅作非劣下界，不设改善上限。
- 即使 primary 通过全部 8 条预注册 gate，它也只是同一段历史样本上的聚合形式网格最优，不是独立 OOS；不得据此升级 active/生产或生成执行输出。
- R578/R618/R619/R620/R621/R622 与 R623 共用同一段历史价格路径；train/validation/recent 不是独立样本外验证。
- 5 个子时段为独立重跑窗口，起始持仓与预热状态和连续全窗口不同，不能与连续切片收益直接混用。
- 防御性 beta 是把 train/validation/recent 三个独立窗口的 2x 日超额与 HS300 日收益拼接后做 NW20 HAC OLS；拼接不是一条连续权益曲线，仅作近似复核。
- 73 对来自 R577A 在同一历史因子与宏观样本上的确认结果，不是独立 OOS；BH q 只用于研究筛选，不构成 active 准入。
- HS300 成分与行业历史是重建代理，不是严格交易所 vintage PIT；存在幸存者偏差与重建偏差。
- R623 保留 R578 的 null-as-zero 投票、完整 factor-pair 分母、rank percentile、FACTOR_DIRECTIONS 与 fallback 全 13 因子等权；唯一变化是 support 到 factor weight 的映射。
- 仅报告 2x 主成本与 3x 压力；没有 5x、容量、冲击成本或流动性结论。
- 2026-11-05 为冻结 PIT 终点；不进行前向采集、同步、定时任务、网络抓取或生产输出。

## 9. 输出政策

- active_version：`None`
- orders_generated：`False`
- paper_target_generated：`False`
- production_enabled：`False`
- PIT 终点：`2026-11-05`
