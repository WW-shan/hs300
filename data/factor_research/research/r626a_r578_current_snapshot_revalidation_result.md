# R626A R578 当前价格快照 14 条 admission gate 重验

> research_type=`diagnostic_simulation`；纯历史 PIT 至 2026-11-05；不是新的 `project_formal` 准入证据；不产生 active version、订单、纸面目标或生产启用。

## 结论

- 结论：`rejected`
- 研究 gate 结论：`rejected_on_current_snapshot`
- 14 条 gate：11/14 通过，3 条失败
- R578 原始发布结论：`admitted_for_research`（原字节与状态不改；本报告不追溯修改 R578）

- 失败条目：`validation_excess_noise_floor`、`full_beats_static_control`、`recent_beats_static_control`

## 价格树与输入绑定

- KLINE 完整树：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`（2166 个分区，2018-01-02 → 2026-12-07）
- KLINE 窗口树（2019-01-01 → 2026-11-05）：`a6c3f293f5ac00b10c5dc8d92c19504fc4d545ba15bfd1d47b5d9843cd704ace`（1901 个分区，2019-01-02 → 2026-11-05）
- v3 extension timeseries 树：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`
- membership：`3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d`
- industry：`4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f`
- 73-pair confirmed hash：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`
- PIT 终点：`2026-11-05`；price basis：qfq enriched daily kline with raw_close preserved；universe：current HS300 constituent projection over historical dates (survivorship bias disclosed)

## R625 价格差异披露

R625 在旧派生矩阵 vs 当前快照上测得：close 有效单元 346023 个，完全相等 344854 个（99.66%），微差 1169 个，max |Δ|=0.09079170；qfq 日收益 max |Δ|=1.692e-07；R578 score canonical sha256=`563babda1e1120ac6f4fad7b194ea90ca6e45f7f2e2b91cc86418ae47161ce63`（逐值一致）。

因此 R626A 不是复现旧价格快照，而是在当前 KLINE 5416f 快照上按 R578 原三 variant、原 17-run 矩阵重跑并逐条重验同一组 14 条 admission gate。

## 运行矩阵

| Variant | 窗口 | 成本 | runs |
| --- | --- | --- | ---: |
| conditional_equal | full | 2x, 3x, 5x | 3 |
| conditional_equal | recent | 2x, 3x, 5x | 3 |
| conditional_equal | validation | 2x | 1 |
| static_equal | full | 2x, 3x, 5x | 3 |
| static_equal | recent | 2x, 3x, 5x | 3 |
| static_equal | validation | 2x | 1 |
| conditional_vol14 | full | 2x | 1 |
| conditional_vol14 | recent | 2x | 1 |
| conditional_vol14 | validation | 2x | 1 |

- 实际 run：`17`（R578.run_study 原 17-run 矩阵；不含 GBM）。
- formal evidence：`all saved / passed`。

## 三 variant 各窗口各成本结果

### conditional_equal

| 窗口 | 成本 | 年化收益 | 年化超额 HS300 | 超额 Sharpe | 下行 capture | 上行 capture | MDD | trades |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +11.99% | +11.59% | 0.8218 | -0.5176 | 1.3375 | -18.11% | 217 |
| full | 3x | +11.24% | +10.84% | 0.7712 | -0.4489 | 1.2944 | -18.51% | 217 |
| full | 5x | +9.71% | +9.28% | 0.6784 | -0.3099 | 1.2020 | -19.51% | 217 |
| recent | 2x | -6.55% | +2.59% | — | 0.2379 | -0.2365 | -18.50% | 52 |
| recent | 3x | -7.13% | +2.01% | — | 0.2887 | -0.2396 | -18.76% | 52 |
| recent | 5x | -8.44% | +0.69% | — | 0.4028 | -0.2474 | -19.45% | 52 |
| validation | 2x | +16.93% | -6.09% | -0.5109 | — | 0.6928 | -5.50% | 41 |

注：R578 原矩阵中 validation 仅 2x；conditional_vol14 仅 2x。未列出的窗口/成本组合不是本轮 run。

### static_equal

| 窗口 | 成本 | 年化收益 | 年化超额 HS300 | 超额 Sharpe | 下行 capture | 上行 capture | MDD | trades |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +13.90% | +13.53% | 0.9538 | -1.0702 | 1.1261 | -19.25% | 202 |
| full | 3x | +13.16% | +12.78% | 0.9128 | -1.0049 | 1.0793 | -19.73% | 202 |
| full | 5x | +11.70% | +11.30% | 0.8209 | -0.8722 | 0.9902 | -20.58% | 202 |
| recent | 2x | -3.25% | +5.90% | — | -0.0789 | -0.2365 | -17.03% | 52 |
| recent | 3x | -3.89% | +5.26% | — | -0.0224 | -0.2396 | -17.28% | 52 |
| recent | 5x | -5.34% | +3.80% | — | 0.1049 | -0.2474 | -17.85% | 52 |
| validation | 2x | +5.04% | -17.36% | -1.6529 | — | 0.2092 | -6.46% | 40 |

注：R578 原矩阵中 validation 仅 2x；conditional_vol14 仅 2x。未列出的窗口/成本组合不是本轮 run。

### conditional_vol14

| 窗口 | 成本 | 年化收益 | 年化超额 HS300 | 超额 Sharpe | 下行 capture | 上行 capture | MDD | trades |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +8.75% | +8.30% | 0.7116 | -0.3467 | 0.9901 | -16.27% | 217 |
| recent | 2x | -6.60% | +2.55% | — | 0.2427 | -0.2365 | -17.66% | 52 |
| validation | 2x | +13.94% | -8.93% | -0.8267 | — | 0.5723 | -5.77% | 41 |

注：R578 原矩阵中 validation 仅 2x；conditional_vol14 仅 2x。未列出的窗口/成本组合不是本轮 run。

## 14 条 gate 新旧对照

| Gate | 旧发布值 | 当前值 | 阈值 | 旧判定 | 新判定 | 差距 |
| --- | --- | --- | --- | --- | --- | --- |
| primary_core_excess | pass (5/5) | pass (5/5) | excess-v1 defensive (5 sub-gates) | true | true | — |
| primary_symmetric_capture_diagnostic | pass (5/5) | pass (5/5) | excess-v1 symmetric (5 sub-gates) | true | true | — |
| full_excess_annual_min | +12.23% | +11.59% | >= 0.08 | true | true | — |
| recent_excess_annual_positive | +10.76% | +2.59% | > 0.0 | true | true | — |
| excess_sharpe_min | 0.8530 | 0.8218 | >= 0.4 | true | true | — |
| downside_capture_max | -0.6185 | -0.5176 | < 1.0 | true | true | — |
| upside_capture_min_defensive | 1.2394 | 1.3375 | > 0.0 | true | true | — |
| validation_excess_noise_floor | -0.68% | -6.09% | >= -0.02 | true | false | 4.09% below threshold |
| validation_beats_static_control | -0.68% vs -16.32% (Δ +15.64%) | -6.09% vs -17.36% (Δ +11.26%) | > static_equal validation excess | true | true | — |
| full_beats_static_control | +12.23% vs +7.93% (Δ +4.30%) | +11.59% vs +13.53% (Δ -1.94%) | > static_equal full excess | true | false | primary minus control = -1.94% |
| recent_beats_static_control | +10.76% vs +7.56% (Δ +3.20%) | +2.59% vs +5.90% (Δ -3.31%) | > static_equal recent excess | true | false | primary minus control = -3.31% |
| stress_3x_excess_annual_min | +11.54% | +10.84% | >= 0.06 | true | true | — |
| formal_evidence_all_passed | 4/4 | 4/4 | all saved / lookahead passed / execution timing passed | true | true | — |
| no_leverage_max_exposure | 0.8289 | 0.9858 | avg_exposure <= 1.0 (all conditional_equal full runs) | true | true | — |

## 失败条目与差距

- `validation_excess_noise_floor`：4.09% below threshold（当前值 -0.06091683 vs 阈值 >= -0.02）。
- `full_beats_static_control`：primary minus control = -1.94%（当前值 0.11592103 vs 阈值 > static_equal full excess）。
- `recent_beats_static_control`：primary minus control = -3.31%（当前值 0.02594952 vs 阈值 > static_equal recent excess）。

## 结论与边界

- 由于本轮存在失败条目，结论按预注册为 `rejected`；这不是对 R578 原发布字节的修改，而是说明其绝对水平 admission 无法在当前快照复现。
- R578 原发布 `admitted_for_research`、preregistration/result/markdown 字节与历史状态保持不变；后续引用必须同时标注其 legacy pre-rematerialization 快照属性与 R626A 当前快照重验结果。
- 5x 成本为 warning-only，非硬拒绝；2x 为基线，3x 为压力门槛。
- 本报告不构成交易建议、策略准入、生产启用或前向 OOS 证据。

## 已知限制

- R626A 是 R626 attempt1 的失败修复延续：R626 在结果发布前因 Markdown 渲染 KeyError 失败，R626A 保留 R626 的 prereg/runner/attempt 字节，仅修复展示层并重跑同一数据/阈值/run 矩阵。
- R626A 是 diagnostic_simulation，不是新的 project_formal 证据，不是策略准入、交易建议或可生产策略。
- R626A 只在当前 KLINE 5416f 快照上重验 R578 的 14 条原始 admission gate；R578 原发布字节、结论与状态保持不变，不被追溯改写。
- R578 的旧价格快照不可恢复（data/** 不入 git）；本轮是当前快照重验，不是旧快照重建，也不声称复现旧发布的绝对水平。
- R625 已量化：旧/当前完整矩阵 close 有效单元中 99.66% 完全相同（344854/346023），1169 个微差，max |Δ|=0.09079；qfq 日收益 max |Δ|≈1.69e-7；R578 score 逐值一致（canonical sha256 563bab...）。
- R578 score 一致但收益不同，主要来自未绑定的矩阵列几何、session_ids/total_shares 与 backtest engine 代码变化；这不是因子或宏观状态定义变化。
- 当前 HS300 membership 与 industry history 是重建代理，不是严格 PIT 历史成分；历史宇宙为当前 300 只成分股回溯投影，存在幸存者偏差。
- 73 对来自 R577A 在同一历史样本上的确认，不是独立 OOS；R626A 不重新选择因子、pair 或阈值。
- Capture 为 R578 的 yearly bucket proxy（按年度 bucket 的策略均值/HS300 均值），不是日度跟踪误差或逐日 capture。
- R578 原实现把非 2x 的 variant comparison 字段复用为 2x comparison；R626A 为每个实际 run 单独计算 comparison，避免该展示层缺陷。
- 5x 成本仅为 warning-only，不参与硬拒绝；2x 为基线，3x 为压力门槛。
- R626A 不进行前向采集、同步、定时任务、网络抓取、订单生成、纸面目标或生产启用；PIT 终点为 2026-11-05。
- R578.run_study 实际执行 17 个真实 _run_window（不含 GBM 合成路径）；R626A 按同一矩阵执行 17 个 run，R578 原矩阵中 validation 仅 2x、conditional_vol14 仅 2x。

## 负知识

- validation_excess_noise_floor 未通过：当前值 -0.06091683 vs 阈值 >= -0.02；4.09% below threshold
- full_beats_static_control 未通过：当前值 0.11592103 vs 阈值 > static_equal full excess；primary minus control = -1.94%
- recent_beats_static_control 未通过：当前值 0.02594952 vs 阈值 > static_equal recent excess；primary minus control = -3.31%
- R578 原 preregistration 未绑定 KLINE/价格树，旧发布绝对水平不可跨快照复现；R626A 只提供当前 5416f 快照的重验结果。

## 复现

```bash
backend/.venv/bin/python scripts/research_r626a_r578_current_snapshot_revalidation.py --preflight
backend/.venv/bin/python scripts/research_r626a_r578_current_snapshot_revalidation.py
```
