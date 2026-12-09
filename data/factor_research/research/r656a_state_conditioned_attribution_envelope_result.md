# R656A 正式派生 envelope 状态化旧因子只读归因

> 研究类型：`derived_analysis_only`；只读取 R655G 已完成但未发布的 36 条 manifest；不新增回测。
> `active_version=null`，不生成订单或生产目标。

## 结论

- 训练选择：`base_ref`。
- 36 条 orphan manifests：{'liq_breadth_low': 12, 'liq_merton_combo': 12, 'merton_qvix_high': 12}。
- 三个状态变体全窗 2x 均弱于 R653A base；状态增量未成立，标记 `state_tested_not_promoted`。
- Merton 在近期窗口相对 base 有改善，但无 train 选择支持，不能追高或晋升。

## 全窗 2x 对比

| 变体 | 年化收益 | 基准年化收益 | 收益差 pp | MDD | 基准 MDD | MDD 恶化 pp | Sharpe | 基准 Sharpe |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| liq_breadth_low | 15.86% | 17.19% | -1.33 | -20.73% | -17.75% | +2.98 | 1.060 | 1.140 |
| merton_qvix_high | 15.08% | 17.19% | -2.11 | -19.07% | -17.75% | +1.32 | 1.020 | 1.140 |
| liq_merton_combo | 16.03% | 17.19% | -1.16 | -22.10% | -17.75% | +4.35 | 1.100 | 1.140 |

## 逐窗口 2x 收益差

| 变体 | train | validation | recent | full |
|---|---:|---:|---:|---:|
| liq_breadth_low | +0.87pp | +0.65pp | -4.58pp | -1.33pp |
| merton_qvix_high | -1.80pp | +0.00pp | +0.77pp | -2.11pp |
| liq_merton_combo | -0.06pp | +0.65pp | -2.39pp | -1.16pp |

## 成本压力

全窗 2x/3x/5x 年化收益见结果 JSON `metrics.variants`；R653A 2x/3x/5x 基准分别为 17.19% / 16.43% / 14.89%。

## 已知限制

- Fixed current HS300 constituent pool with historical_pit_claim=false; survivorship bias remains.
- No forward OOS data and no network collection.
- Manifest result_summary omits full Sortino, profit factor and transaction-level attribution; those are reported as unavailable rather than inferred.
- The 36 orphan manifests are linked by score field and frozen config; they are not rewritten.

## 负知识

- R655G orphan runs are not a published R655 result; they are retained only as R656A attribution evidence.
- All three state variants are worse than R653A base on full-window 2x annual return and MDD.
- The only positive state result is recent Merton relative to the recent base, but it has no train selection support and cannot promote the factor.
- State overlap/conditional activation remains diagnostic only; no hard gate is introduced.

- 生成时间：`2026-12-10T00:46:32+08:00`


## 正式派生约束

- 原始归因 JSON 保持不变；本 envelope 仅用于合同与来源哈希绑定。
- `new_backtests_executed=0`，不新增交易信号或生产目标。
