# R621 — R578 门控阈值敏感性网格（support × min_active）

> research_type：`diagnostic_simulation`；纯历史 PIT 诊断，不是 project_formal、策略准入或交易建议。
> 12 点网格 = support_threshold {0.3,0.4,0.5,0.6} × min_active {2,3,4}；默认点 (0.5,2) 为 baseline。

## 结论

- 合同结论：`rejected`
- research gate：`rejected`
- 候选数量：11 个非默认点中 0 个通过全部预注册条件
- Primary：无
- 结论：**阈值 0.5/2 在历史网格上未被超越。**
- 实际 run：44 / 44（36 主网格 + 8 子时段）
- 执行完整性：`True`；失败项：无

## 1. 基线一致性

| 项目 | 值 |
|---|---|
| R578 score 最大绝对差 | `0.0` |
| R578 core_score 最大绝对差 | `0.0` |
| active_factor_count 逐值一致 | `True` |
| R578 发布 coverage 一致 | `True` |
| R618 同快照 baseline 一致 | `True`（max delta=0.0） |
| KLINE tree | `5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b` |
| v3 tree | `735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f` |
| 73 pair hash | `913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c` |

## 2. 12 点主表（2x，年化相对 HS300）

| point | train excess | validation excess | recent excess | train Δ vs base | train NW p | BH q | corr train | beta pooled | beta p | active mean | fallback | status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `support_0.3_min_2` | 19.95% | -14.87% | 0.12% | -3.25% | 0.50288 | 0.50288 | 0.9337 | -0.4892 | 0.000000 | 8.560 | 0.00% | reject |
| `support_0.3_min_3` | 19.95% | -14.42% | 0.12% | -3.25% | 0.50288 | 0.50288 | 0.9337 | -0.4890 | 0.000000 | 8.560 | 1.12% | reject |
| `support_0.3_min_4` | 18.60% | -13.89% | 4.29% | -4.59% | 0.29374 | 0.50288 | 0.9339 | -0.4808 | 0.000000 | 8.560 | 6.87% | reject |
| `support_0.4_min_2` | 16.90% | -18.66% | 3.08% | -6.30% | 0.20339 | 0.50288 | 0.9332 | -0.4725 | 0.000001 | 7.474 | 0.39% | reject |
| `support_0.4_min_3` | 19.49% | -16.86% | 4.72% | -3.70% | 0.45725 | 0.50288 | 0.9327 | -0.4833 | 0.000000 | 7.474 | 6.31% | reject |
| `support_0.4_min_4` | 19.49% | -18.29% | 8.60% | -3.70% | 0.45725 | 0.50288 | 0.9327 | -0.4936 | 0.000000 | 7.474 | 15.66% | reject |
| `support_0.5_min_2` | 23.20% | -6.09% | 2.59% | 0.00% | n/a | n/a | 1.0000 | -0.4406 | 0.000005 | 6.030 | 1.56% | baseline |
| `support_0.5_min_3` | 25.83% | -5.97% | 3.61% | 2.64% | 0.49974 | 0.50288 | 0.9667 | -0.4834 | 0.000000 | 6.030 | 14.34% | reject |
| `support_0.5_min_4` | 16.10% | -12.00% | 3.30% | -7.10% | 0.15648 | 0.50288 | 0.9542 | -0.4858 | 0.000000 | 6.030 | 30.18% | reject |
| `support_0.6_min_2` | 17.31% | -7.82% | 4.53% | -5.89% | 0.31795 | 0.50288 | 0.9101 | -0.4674 | 0.000000 | 3.877 | 20.16% | reject |
| `support_0.6_min_3` | 14.65% | -5.66% | 9.46% | -8.55% | 0.13947 | 0.50288 | 0.9033 | -0.4980 | 0.000000 | 3.877 | 35.93% | reject |
| `support_0.6_min_4` | 16.48% | -17.36% | 11.15% | -6.72% | 0.21048 | 0.50288 | 0.9155 | -0.4752 | 0.000000 | 3.877 | 51.56% | reject |

## 3. 防御性 beta（R620 方法：日超额对 HS300 的 NW20 HAC OLS）

| point | train beta | train p | validation beta | validation p | recent beta | recent p | pooled beta | pooled p | defense status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `support_0.3_min_2` | -0.3028 | 0.000156 | -0.5377 | 0.000000 | -0.9337 | 0.000000 | -0.4892 | 0.000000 | `negative_significant` |
| `support_0.3_min_3` | -0.3028 | 0.000156 | -0.5361 | 0.000000 | -0.9337 | 0.000000 | -0.4890 | 0.000000 | `negative_significant` |
| `support_0.3_min_4` | -0.2932 | 0.000481 | -0.5323 | 0.000000 | -0.9266 | 0.000000 | -0.4808 | 0.000000 | `negative_significant` |
| `support_0.4_min_2` | -0.2883 | 0.000813 | -0.5508 | 0.000000 | -0.8951 | 0.000000 | -0.4725 | 0.000001 | `negative_significant` |
| `support_0.4_min_3` | -0.2998 | 0.000384 | -0.5251 | 0.000000 | -0.9231 | 0.000000 | -0.4833 | 0.000000 | `negative_significant` |
| `support_0.4_min_4` | -0.2998 | 0.000384 | -0.5220 | 0.000000 | -0.9656 | 0.000000 | -0.4936 | 0.000000 | `negative_significant` |
| `support_0.5_min_2` | -0.2502 | 0.003542 | -0.4997 | 0.000000 | -0.8905 | 0.000000 | -0.4406 | 0.000005 | `negative_significant` |
| `support_0.5_min_3` | -0.2907 | 0.000140 | -0.5319 | 0.000000 | -0.9448 | 0.000000 | -0.4834 | 0.000000 | `negative_significant` |
| `support_0.5_min_4` | -0.3210 | 0.000002 | -0.3769 | 0.000004 | -0.9574 | 0.000000 | -0.4858 | 0.000000 | `negative_significant` |
| `support_0.6_min_2` | -0.2779 | 0.000023 | -0.5704 | 0.000000 | -0.8923 | 0.000000 | -0.4674 | 0.000000 | `negative_significant` |
| `support_0.6_min_3` | -0.3113 | 0.000000 | -0.5575 | 0.000000 | -0.9384 | 0.000000 | -0.4980 | 0.000000 | `negative_significant` |
| `support_0.6_min_4` | -0.3048 | 0.000003 | -0.4042 | 0.000000 | -0.9391 | 0.000000 | -0.4752 | 0.000000 | `negative_significant` |

## 4. 2025 与 2025Q3 子时段披露

- 选择：`support_0.5_min_2, support_0.5_min_3, support_0.3_min_2, support_0.3_min_3`
- 口径：2025 = 2025-01-01..2025-12-31；2025Q3 = 2025-07-01..2025-09-30；独立重跑，不是连续切片。
- R620E 参考：2025Q3 连续切片算术超额 = `-15.13%`（仅参考，不可与本节直接相减）。

| variant | window | strategy | HS300 | excess total | excess annual | Δ excess vs base | beta | beta p | trades |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `support_0.5_min_2` | 2025 | 11.48% | 17.66% | -6.18% | -6.43% | n/a | -0.5594 | 0.000000 | 51 |
| `support_0.5_min_2` | 2025Q3 | 4.04% | 17.70% | -13.66% | -43.42% | n/a | -0.5176 | 0.000001 | 20 |
| `support_0.5_min_3` | 2025 | 9.71% | 17.66% | -7.95% | -8.27% | -1.77% | -0.5947 | 0.000000 | 51 |
| `support_0.5_min_3` | 2025Q3 | 3.82% | 17.70% | -13.88% | -43.98% | -0.22% | -0.5210 | 0.000001 | 20 |
| `support_0.3_min_2` | 2025 | 4.21% | 17.66% | -13.45% | -13.97% | -7.27% | -0.6024 | 0.000000 | 50 |
| `support_0.3_min_2` | 2025Q3 | 1.05% | 17.70% | -16.65% | -50.65% | -2.99% | -0.6406 | 0.000000 | 20 |
| `support_0.3_min_3` | 2025 | 3.61% | 17.66% | -14.05% | -14.59% | -7.87% | -0.6078 | 0.000000 | 50 |
| `support_0.3_min_3` | 2025Q3 | 1.14% | 17.70% | -16.56% | -50.44% | -2.90% | -0.6387 | 0.000000 | 20 |

## 5. 选择与 BH

- BH family：11 个非默认点（baseline 不进入 family）
- 选择规则：train delta > 0; train NW20 two-sided p <= 0.20; BH q over 11 non-default points <= 0.20; validation >= baseline validation - 0.005; pooled beta significantly negative at 5%.
- 候选：无

| point | train NW p | BH q | 候选 | 失败条件 |
|---|---:|---:|---|---|
| `support_0.3_min_2` | 0.50288 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.3_min_3` | 0.50288 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.3_min_4` | 0.29374 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.4_min_2` | 0.20339 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.4_min_3` | 0.45725 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.4_min_4` | 0.45725 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.5_min_3` | 0.49974 | 0.50288 | `False` | train_nw20_p_le_0_20, bh_q_le_0_20 |
| `support_0.5_min_4` | 0.15648 | 0.50288 | `False` | train_excess_delta_gt_0, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.6_min_2` | 0.31795 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |
| `support_0.6_min_3` | 0.13947 | 0.50288 | `False` | train_excess_delta_gt_0, bh_q_le_0_20 |
| `support_0.6_min_4` | 0.21048 | 0.50288 | `False` | train_excess_delta_gt_0, train_nw20_p_le_0_20, bh_q_le_0_20, validation_excess_ge_baseline_minus_0_005 |

## 6. 标准验证与已知限制

- GBM：`not_applicable` — 纯历史阈值诊断，不做合成行情压力结论。
- parameter MC：`not_applicable` — 本轮是预注册固定的 12 点稳健性诊断，不是参数搜索；没有用 validation/recent 选参。
- 本轮不调用 select_standard_parameter，也不声称参数 MC 已完成。

### 已知限制

- R621 是 diagnostic_simulation，不是 project_formal 证据，不是策略准入、交易建议或可生产策略。
- 12 点网格是预注册固定的阈值稳健性诊断，不是参数搜索；parameter_mc 明确为 not_applicable，gbm 不适用。
- 即使 primary 通过全部预注册门槛，它只是同一段历史样本上的 12 点网格最优，不是独立 OOS；不得据此升级 active、生成订单或声称可交易。
- train/validation/recent 是同一历史价格路径的三个窗口；validation 只作预注册护栏，recent 只作披露，均不是独立样本外验证。
- 2025 与 2025Q3 为独立重跑的单独窗口，起始持仓和预热状态与连续全窗口切片不同，不能与 R620E 的连续切片收益混用或直接相减。
- 防御性 beta 的主口径是把 train/validation/recent 三个独立窗口的日超额与 HS300 日收益拼接后做 NW20 HAC OLS；该拼接不是一条连续回测权益曲线，仅作 R620 方法的近似复核。
- 73 对来自 R577A 在同一历史因子与宏观样本上的确认结果，不是独立 OOS；BH q 只用于研究筛选，不构成 active 准入。
- HS300 成分与行业历史为重建代理，不是严格交易所 vintage PIT；存在幸存者偏差与重建偏差。
- 仅运行 2x 成本；没有 3x/5x 成本压力、容量、冲击成本或流动性结论。
- R578 的 null-as-zero 投票、全 factor-pair 分母、fallback 全开和 score/core_score 公式在本轮逐字段保留；本报告不评价 73 对本身的统计显著性。
- 2026-11-05 为冻结 PIT 终点；不进行前向采集、同步、定时任务、网络抓取或生产输出。

## 7. 证据

- R578 result SHA-256：`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- R578 prereg SHA-256：`4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`
- R578 runner SHA-256：`11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- R618 result SHA-256：`4b14e95e78a4493b9534e66ff0ce1a92f365dfbac341ea7d0f4f121c935e7596`
- R619 result SHA-256：`2c6ddb6ae86410bd51a33d4ca56be3a9099711205c4a459317ab0a5c3f416e99`
- R620E result SHA-256：`73a349836ae2ab423ae13584573b73746948fdecae68c4f267713c3647d58cf5`
- R620-T53B result SHA-256：`453061678084afeb2cd9cd2cff2581e64d20ccd2da157800bed5a899a43f68a0`
- 73 pair SHA-256：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`
