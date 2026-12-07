# R619 R578 因子 leave-one-factor-out 消融与子时段稳健性

> 研究类型：`diagnostic_simulation`；仅作因子归因/稳健性诊断，不是准入。
> Part A：14 个主变体 = baseline + 13 leave-one-factor；42 个 2x 运行。
> Part B：baseline + Part A |train delta| top-3，共 4 变体 × 5 子时段 = 20 个 2x 运行。
> 全窗口 PIT 截止 2026-11-05；子时段覆盖 2022-05-05..2026-11-05。

## 结论

- 结论：`diagnostic_only`
- baseline train / validation / recent 年化超额：+23.20% / -6.09% / +2.59%
- 关键 factor（去掉后 train 下降最多）：`idio_vol_60d_low`，delta -6.28%
- 材料性关键 factor（train delta ≤ -0.5%）：`idio_vol_60d_low`, `dividend_yield`, `fund_holding_ratio_low`, `lhb_inst_net_buy_ratio_20d`, `holder_top10_share_chg_qoq`, `idio_vol_20d_low`, `cs_spread_60d`, `idio_vol_40d_low`
- 冗余 factor（train/validation/recent |delta| < 0.5%）：`lhb_event_count_20d_low`
- 去掉后 train 改善（delta ≥ +0.5%）：`vol_of_vol_60d_low`
- Part B variants：`full_baseline`, `leave_one__ext_alt_hs300_idio_vol_60d_low`, `leave_one__ext_alt_hs300_dividend_yield`, `leave_one__ext_alt_hs300_fund_holding_ratio_low`
- BH 准入：未执行（`bh_admission_run=false`）。

## Baseline 一致性

- max |score diff|：0.000e+00
- max |core_score diff|：0.000e+00
- active_factor_count 全等：True
- R578 发布 coverage 全等：True
- R618 同快照 baseline 最大差：0.000e+00
- KLINE tree 与 R618 相同：True
- V3 timeseries tree 与 R618 相同：True
- 73-pair hash 与 R618 相同：True

## Part A：14 变体 2x 年化超额（按 train delta 升序）

| 变体 | 去掉 factor | pairs | 剩余 factors | train | Δtrain | validation | Δval | recent | Δrecent | NW20 p(train) | corr(train) | 分类 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| leave_one__idio_vol_60d_low | idio_vol_60d_low | 67 | 12 | +16.92% | -6.28% | -8.40% | -2.31% | +2.44% | -0.16% | 0.041 | 0.965 | material_key |
| leave_one__dividend_yield | dividend_yield | 68 | 12 | +17.79% | -5.41% | -6.09% | +0.00% | +4.44% | +1.84% | 0.109 | 0.962 | material_key |
| leave_one__fund_holding_ratio_low | fund_holding_ratio_low | 66 | 12 | +19.26% | -3.94% | -10.06% | -3.97% | +5.43% | +2.84% | 0.490 | 0.942 | material_key |
| leave_one__lhb_inst_net_buy_ratio_20d | lhb_inst_net_buy_ratio_20d | 69 | 12 | +19.97% | -3.23% | -9.24% | -3.15% | +7.16% | +4.57% | 0.420 | 0.967 | material_key |
| leave_one__holder_top10_share_chg_qoq | holder_top10_share_chg_qoq | 71 | 12 | +20.46% | -2.74% | -13.22% | -7.13% | -2.83% | -5.42% | 0.472 | 0.941 | material_key |
| leave_one__idio_vol_20d_low | idio_vol_20d_low | 66 | 12 | +21.51% | -1.68% | -8.65% | -2.56% | -0.17% | -2.76% | 0.555 | 0.978 | material_key |
| leave_one__cs_spread_60d | cs_spread_60d | 65 | 12 | +21.89% | -1.31% | -16.97% | -10.88% | -2.27% | -4.86% | 0.841 | 0.900 | material_key |
| leave_one__idio_vol_40d_low | idio_vol_40d_low | 66 | 12 | +22.40% | -0.79% | -8.65% | -2.56% | +3.49% | +0.90% | 0.823 | 0.968 | material_key |
| leave_one__vol_of_vol_20d_low | vol_of_vol_20d_low | 65 | 12 | +22.99% | -0.20% | -9.85% | -3.76% | +5.94% | +3.35% | 0.981 | 0.951 | secondary |
| leave_one__lhb_event_count_20d_low | lhb_event_count_20d_low | 70 | 12 | +23.08% | -0.12% | -6.09% | +0.00% | +2.59% | +0.00% | 0.960 | 0.963 | redundant_material |
| full_baseline | — | 73 | 13 | +23.20% | +0.00% | -6.09% | +0.00% | +2.59% | +0.00% | n/a | 1.000 | baseline |
| leave_one__short_ratio_low | short_ratio_low | 66 | 12 | +23.52% | +0.33% | -7.36% | -1.27% | +1.55% | -1.04% | 0.860 | 0.991 | secondary |
| leave_one__holder_top10_share_chg_yoy | holder_top10_share_chg_yoy | 69 | 12 | +23.64% | +0.45% | -7.34% | -1.24% | -2.01% | -4.60% | 0.933 | 0.948 | secondary |
| leave_one__vol_of_vol_60d_low | vol_of_vol_60d_low | 68 | 12 | +24.08% | +0.88% | -10.84% | -4.75% | +1.55% | -1.04% | 0.788 | 0.965 | removal_improves_train |

## 消融影响排序

按 |Δtrain excess_hs300_annual| 降序；关键 factor 取 train delta 最负者。

| rank | factor removed | |Δtrain| | Δtrain |
| ---: | --- | ---: | ---: |
| 1 | `idio_vol_60d_low` | 6.28% | -6.28% |
| 2 | `dividend_yield` | 5.41% | -5.41% |
| 3 | `fund_holding_ratio_low` | 3.94% | -3.94% |
| 4 | `lhb_inst_net_buy_ratio_20d` | 3.23% | -3.23% |
| 5 | `holder_top10_share_chg_qoq` | 2.74% | -2.74% |
| 6 | `idio_vol_20d_low` | 1.68% | -1.68% |
| 7 | `cs_spread_60d` | 1.31% | -1.31% |
| 8 | `vol_of_vol_60d_low` | 0.88% | +0.88% |
| 9 | `idio_vol_40d_low` | 0.79% | -0.79% |
| 10 | `holder_top10_share_chg_yoy` | 0.45% | +0.45% |
| 11 | `short_ratio_low` | 0.33% | +0.33% |
| 12 | `vol_of_vol_20d_low` | 0.20% | -0.20% |
| 13 | `lhb_event_count_20d_low` | 0.12% | -0.12% |

## Part B：子时段稳健性

| variant | 子时段 | start | end | excess annual | sharpe | MDD | Δ vs baseline |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| `full_baseline` | 2022H2 | 2022-05-05 | 2022-12-31 | +19.51% | 1.04 | -7.73% | +0.00% |
| `full_baseline` | 2023 | 2023-01-01 | 2023-12-31 | +31.09% | 1.46 | -9.26% | +0.00% |
| `full_baseline` | 2024 | 2024-01-01 | 2024-12-31 | +37.96% | 2.04 | -10.28% | +0.00% |
| `full_baseline` | 2025 | 2025-01-01 | 2025-12-31 | -6.43% | 1.11 | -5.93% | +0.00% |
| `full_baseline` | 2026YTD | 2026-01-01 | 2026-11-05 | +9.68% | -0.29 | -16.22% | +0.00% |
| `leave_one__idio_vol_60d_low` | 2022H2 | 2022-05-05 | 2022-12-31 | +12.79% | 0.59 | -9.15% | -6.72% |
| `leave_one__idio_vol_60d_low` | 2023 | 2023-01-01 | 2023-12-31 | +23.75% | 0.98 | -10.75% | -7.33% |
| `leave_one__idio_vol_60d_low` | 2024 | 2024-01-01 | 2024-12-31 | +32.32% | 1.88 | -12.25% | -5.64% |
| `leave_one__idio_vol_60d_low` | 2025 | 2025-01-01 | 2025-12-31 | -6.94% | 1.15 | -4.43% | -0.51% |
| `leave_one__idio_vol_60d_low` | 2026YTD | 2026-01-01 | 2026-11-05 | +6.40% | -0.55 | -17.09% | -3.27% |
| `leave_one__dividend_yield` | 2022H2 | 2022-05-05 | 2022-12-31 | +14.31% | 0.69 | -8.98% | -5.19% |
| `leave_one__dividend_yield` | 2023 | 2023-01-01 | 2023-12-31 | +22.63% | 0.88 | -14.26% | -8.46% |
| `leave_one__dividend_yield` | 2024 | 2024-01-01 | 2024-12-31 | +37.26% | 2.00 | -11.08% | -0.70% |
| `leave_one__dividend_yield` | 2025 | 2025-01-01 | 2025-12-31 | -6.43% | 1.11 | -5.93% | +0.00% |
| `leave_one__dividend_yield` | 2026YTD | 2026-01-01 | 2026-11-05 | +9.68% | -0.29 | -16.22% | +0.00% |
| `leave_one__fund_holding_ratio_low` | 2022H2 | 2022-05-05 | 2022-12-31 | +18.54% | 0.98 | -7.77% | -0.96% |
| `leave_one__fund_holding_ratio_low` | 2023 | 2023-01-01 | 2023-12-31 | +24.54% | 1.05 | -10.92% | -6.55% |
| `leave_one__fund_holding_ratio_low` | 2024 | 2024-01-01 | 2024-12-31 | +45.15% | 2.40 | -8.38% | +7.19% |
| `leave_one__fund_holding_ratio_low` | 2025 | 2025-01-01 | 2025-12-31 | -9.49% | 0.87 | -6.77% | -3.06% |
| `leave_one__fund_holding_ratio_low` | 2026YTD | 2026-01-01 | 2026-11-05 | +9.68% | -0.29 | -16.22% | +0.00% |

| variant | 正超额子时段 | 比例 | max positive share | 跨期分类 | 最差 delta 子时段 |
| --- | ---: | ---: | ---: | --- | --- |
| `full_baseline` | 4/5 | 80% | 0.421 | `stable` | — (n/a) |
| `leave_one__idio_vol_60d_low` | 4/5 | 80% | 0.462 | `stable` | 2023 (-7.33%) |
| `leave_one__dividend_yield` | 4/5 | 80% | 0.480 | `stable` | 2023 (-8.46%) |
| `leave_one__fund_holding_ratio_low` | 4/5 | 80% | 0.501 | `concentrated` | 2023 (-6.55%) |

## Gate

- all_14_part_a_variants_complete: 通过
- all_part_a_windows_complete: 通过
- all_42_part_a_runs_2x_complete: 通过
- all_part_b_variants_selected: 通过
- all_part_b_subperiods_complete: 通过
- all_20_part_b_runs_2x_complete: 通过
- total_62_runs_complete: 通过
- baseline_score_values_match_r578: 通过
- baseline_published_coverage_match: 通过
- baseline_matches_r618_same_snapshot: 通过
- all_formal_evidence_pass: 通过
- subperiod_partition_complete: 通过
- snapshot_comparability: 通过
- diagnostic_only: 通过

## 标准验证

- GBM：`not_applicable`（纯历史因子归因，无合成行情主张）
- parameter MC：`not_applicable`（R578 参数与 73-pair 集冻结，无搜索）

## 已知限制

- R619 is diagnostic attribution and robustness evidence, not project_formal evidence and not a strategy admission.
- The 73 pairs were confirmed by R577A on the same historical factor and macro sample; this ablation is not independent out-of-sample evidence and does not use BH admission.
- Removing a factor drops its score contribution and renormalizes the composite over the remaining 12 factors; the delta is not a clean causal effect and is confounded by factor correlations and overlapping macro pairs.
- Factor pair multiplicity differs across factors; leaving out a high-pair-count factor can mechanically perturb more daily gate votes than leaving out a low-pair-count factor.
- Part B uses annual slices of the same historical sample, not independent out-of-sample periods; 2022H2 is the 2022-05-05..2022-12-31 partial window and 2026YTD ends at the frozen PIT end.
- Only the 2x cost is run for all 62 simulations; no 3x or 5x cost stress is claimed.
- The baseline score/core_score/active_factor_count are required to match R578.build_score_panel on the current enriched snapshot exactly; absolute backtest levels need not equal R578's older published validation/recent run because enriched klines were rematerialized.
- HS300 membership and industry history are reconstruction proxies rather than strict exchange-vintage PIT data.
- Equal sizing, open_t+1 execution, no leverage and maximum exposure 100% are frozen from R578.
- No active version, orders, paper target, synchronization, collection, scheduler, network fetch, or production enablement is produced.

## 证据

- R578 result SHA-256：`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- R578 prereg SHA-256：`4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`
- R578 runner SHA-256：`11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- R618 result SHA-256：`4b14e95e78a4493b9534e66ff0ce1a92f365dfbac341ea7d0f4f121c935e7596`
- R618 prereg SHA-256：`95f0d3412ca4543e35cbff4371d70a835b8b1b6e065e5aaa1f2c43c45565c1b6`
- R618 runner SHA-256：`73e009a2bc6ce71191647a34ea7fb9f267321dcf5d4f0352eeb070da9e797c7a`
- 原始 73-pair hash：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`
- KLINE tree SHA-256：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`
