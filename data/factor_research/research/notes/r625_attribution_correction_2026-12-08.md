# R625 归因更正说明（主代理，2026-12-08）

## 为什么有这份说明

commit `e7e9a80c` 的 message 把 R578/R601 回测水平不可复现归因为
"复权因子重算导致 1169 个 close 微差，经持仓路径放大成 5-8pp"。
**这个归因过窄且不准确。** 已发布的 R625 result 字节本身包含更完整的
量化证据，是 commit message 没有如实概括。已发布产物不改，此处更正。

## 已发布 result 中的实际证据

`r625_backtest_reproducibility_audit_result.json` 的 metrics 含：

1. `price_difference.cell_diff`：`raw_close`/`volume`/`amount` **100% 完全一致**；
   qfq OHLC 99.66% 单元一致，mean abs diff ≈ 0.000248、max ≈ 0.0908；
   **qfq 日收益差最大仅 1.69e-7，无任何 >1e-6 的单元**。
   → 价格数值差异在日收益量级上可忽略，不足以解释 5-8pp。

2. `control_runs.prepared_matrix`：进入回测的 prepared matrix **列几何变化**
   - train：旧 451 symbols / 326,975 rows → 当前 **298 symbols / 216,050 rows**
   - validation：旧 451 / 119,515 → 当前 **299 / 79,235**
   - recent：451 / 152,889 → 451 / 152,889（不变）
   → train/validation 的可选股票池大幅收缩，这才是曲线差异的主因。

3. `runtime_code_comparison`：`backtest/engine.py` 代码哈希已变
   （R578 发布时 `fcfee2a1…`，当前 `3a8d4929…`），且**没有任何 prereg 绑定
   runtime code_sha256**。R601 train 是在引擎变更后跑的。

## 正确归因

可复现性缺口 = **价格树未绑定 + prepared matrix 列几何未绑定 + 回测引擎
代码未绑定**三者叠加。其中对 5-8pp 差异贡献最大的是矩阵列几何
（451→298/299）与引擎代码变化，而非 OHLC 数值改写。

## 对结论的影响

R625 的两项判定**不变**：
- R578/R601 的绝对水平不可跨快照复现 → 需重验（R626 正在执行）
- R618-R624A 同快照相对结论不受影响

R625 result 的 `recommendations` 第 8 条已正确要求绑定 runtime code_sha256
与 prepared matrix 指纹，与本质归因一致。

## 教训

commit message 必须如实概括已发布证据的全部主要发现，不能只挑一个
最直观的机制。本次是主代理概括失误，不是子代理分析失误。
