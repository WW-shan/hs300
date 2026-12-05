# R584 财务周转因子的组合层增量验证

> research_type=`diagnostic_simulation`（合同口径；conformance 旧标签 `diagnostic_custom_simulation`）
> 仅诊断模拟，不是 `project_formal`；`active_version=null`，无订单、无纸面目标、无生产启用。
> 主基准：r526 PIT HS300 等权；成本：2x 基线 / 3x stress；执行：open_t+1。

## 结论

- 总研究结论：`rejected`
- candidate_pass：无
- 各 variant 的 p/q 仅按 train 窗用于判定；validation/recent 仅报告，不改变方向或选择。
- 本报告不写策略批准或交易建议，只记录实测结果。

## 数据口径

- v4 数据集：`data/ext_data/alt_hs300_v4_2026_12_04`；value columns=111；tree sha256=`713ca23cc5f2b408b5c6a4acabdea7dfbcb9097ae4a44b84b6c022f65669f8d8`。
- r526 PIT membership：`data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet`；行业：`data/factor_research/research/r526_unified_pit_bundle_window/industry_history.parquet`。
- 6 个污染分区已声明；v4 无 2026-10-15 分区；5 个全市场 K 线快照按 r526 当日名单归一。
- 评估面板 rows=272893，dates=1093，max daily cross-section=300。
- 幸存者偏差：干净 K 线只覆盖 301 个 symbol，r526 窗口有效横截面 median=248/300；这是已知会高估组合结果的偏差。

## 方向与相关系数

| 因子 | train_sign | train IC | validation IC | recent IC | stable7 mean abs corr | 覆盖率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `inventory_turnover_ttm` | 1 | 0.0316 | -0.0122 | 0.0291 | 0.2718 | +80.13% |
| `receivable_turnover_ttm` | -1 | 0.0014 | 0.0191 | -0.0076 | 0.1091 | +88.46% |
| Variant C 合成财务腿 | n/a | n/a | n/a | n/a | 0.1149 | n/a |

## 窗口组合指标（2x 基线）

| 窗口 | 组合 | 年化超额(等权) | Sharpe | MaxDD | Turnover(年化) | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| train | stable7 | -2.68% | 0.6400 | -12.58% | 2.4324 | 61 |
| train | variant_a_inventory | -6.57% | 0.4700 | -8.88% | 1.5417 | 40 |
| train | variant_b_receivable | -2.08% | 0.6700 | -12.44% | 2.1286 | 53 |
| train | variant_c_combined | -3.10% | 0.6700 | -11.48% | 1.9158 | 48 |
| validation | stable7 | -28.94% | 0.0700 | -8.75% | 3.4533 | 26 |
| validation | variant_a_inventory | -24.35% | 0.8500 | -4.41% | 2.1641 | 16 |
| validation | variant_b_receivable | -24.80% | 0.5700 | -5.35% | 3.2694 | 24 |
| validation | variant_c_combined | -27.61% | 0.2200 | -6.96% | 2.8287 | 21 |
| recent | stable7 | +3.58% | 0.1600 | -9.64% | 2.9769 | 30 |
| recent | variant_a_inventory | +1.37% | -0.1700 | -7.17% | 2.4323 | 25 |
| recent | variant_b_receivable | +3.23% | 0.1200 | -4.84% | 2.2393 | 23 |
| recent | variant_c_combined | +3.73% | 0.2000 | -5.15% | 2.2569 | 23 |

## 相对 stable7 的增量（全部窗口，2x / 3x）

| Variant | 窗口 | 成本 | Δ年化超额(等权) | ΔSharpe | ΔMaxDD | ΔTurnover | 增量p | BH q |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| variant_a_inventory | train | 2x | -3.88% | -0.1700 | +3.70% | -0.8907 | 0.231194 | 0.693581 |
| variant_a_inventory | train | 3x | -3.78% | -0.1600 | +3.45% | -0.8905 | 0.243254 | 0.729763 |
| variant_a_inventory | validation | 2x | +4.59% | 0.7800 | +4.34% | -1.2892 | 0.400212 | 0.600318 |
| variant_a_inventory | validation | 3x | +4.82% | 0.7800 | +4.39% | -1.2854 | 0.375624 | 0.563436 |
| variant_a_inventory | recent | 2x | -2.21% | -0.3300 | +2.47% | -0.5445 | 0.562059 | 0.987825 |
| variant_a_inventory | recent | 3x | -2.15% | -0.3300 | +2.54% | -0.5538 | 0.569811 | 0.967342 |
| variant_b_receivable | train | 2x | +0.60% | 0.0300 | +0.14% | -0.3037 | 0.843749 | 0.843749 |
| variant_b_receivable | train | 3x | +0.61% | 0.0400 | +0.12% | -0.3049 | 0.842016 | 0.842016 |
| variant_b_receivable | validation | 2x | +4.14% | 0.5000 | +3.40% | -0.1840 | 0.325987 | 0.600318 |
| variant_b_receivable | validation | 3x | +4.27% | 0.5000 | +3.42% | -0.1886 | 0.307444 | 0.563436 |
| variant_b_receivable | recent | 2x | -0.35% | -0.0400 | +4.80% | -0.7376 | 0.939498 | 0.987825 |
| variant_b_receivable | recent | 3x | -0.22% | -0.0300 | +4.85% | -0.7322 | 0.957241 | 0.967342 |
| variant_c_combined | train | 2x | -0.42% | 0.0300 | +1.10% | -0.5165 | 0.836437 | 0.843749 |
| variant_c_combined | train | 3x | -0.40% | 0.0300 | +1.17% | -0.5163 | 0.840940 | 0.842016 |
| variant_c_combined | validation | 2x | +1.33% | 0.1500 | +1.79% | -0.6246 | 0.790513 | 0.790513 |
| variant_c_combined | validation | 3x | +1.44% | 0.1600 | +1.89% | -0.6281 | 0.770347 | 0.770347 |
| variant_c_combined | recent | 2x | +0.16% | 0.0400 | +4.49% | -0.7200 | 0.987825 | 0.987825 |
| variant_c_combined | recent | 3x | +0.28% | 0.0500 | +4.57% | -0.7193 | 0.967342 | 0.967342 |

## 判定（train 窗，2x 基线）

| Variant | p | q | Δ年化超额 | corr | candidate_pass |
| --- | ---: | ---: | ---: | ---: | --- |
| variant_a_inventory | 0.231194 | 0.693581 | -3.88% | 0.2718 | reject |
| variant_b_receivable | 0.843749 | 0.843749 | +0.60% | 0.1091 | reject |
| variant_c_combined | 0.836437 | 0.843749 | -0.42% | 0.1149 | reject |

## 3x stress 诊断

| Variant | train Δ年化超额(3x) | 3x Δ>0 | 说明 |
| --- | ---: | --- | --- |
| variant_a_inventory | -3.78% | False | stress 不参与 candidate_pass |
| variant_b_receivable | +0.61% | True | stress 不参与 candidate_pass |
| variant_c_combined | -0.40% | False | stress 不参与 candidate_pass |

## Stitched full-series 诊断 p/q（非连续全期回测）

| Variant | 2x p | 2x q | 3x p | 3x q |
| --- | ---: | ---: | ---: | ---: |
| variant_a_inventory | 0.405481 | 0.984881 | 0.433443 | 0.980031 |
| variant_b_receivable | 0.672267 | 0.984881 | 0.653354 | 0.980031 |
| variant_c_combined | 0.984881 | 0.984881 | 0.991557 | 0.991557 |

## 负知识与边界

- Variant A/B/C evaluated as diagnostic sleeves only; no active version or execution output is approved.
- R583A already rejected both financial factors at the IC layer; R584 tests only a portfolio-level supplement.
- Candidate pass/reject statuses: variant_a_inventory=reject, variant_b_receivable=reject, variant_c_combined=reject
- Validation and recent windows are reported but not used to orient or gate the candidates.
- No 5x warning run, GBM suite, parameter search, or continuous full-period hold-back run is claimed.

## 已知局限

- This is a diagnostic portfolio simulation; it is not a project_formal backtest and does not establish tradability, capacity, or production readiness.
- The v4 extension dataset is an internal research input, not an active extension configuration; active_version remains null.
- The r526 PIT membership is reconstructed rather than a provider publication snapshot. Clean K-line coverage contains only 301 symbols and the effective cross-section is median 248/300 in the R578/R584 window, so survivorship-related overstatement remains.
- The five full-market K-line snapshot dates are universe-normalised to r526 PIT membership; the non-trading 2026-10-15 partition is dropped. The v4 dataset has no 2026-10-15 partition.
- Candidate orientation is fixed from the training window only; validation and recent observations are out-of-sample reporting and do not change the train sign.
- The primary candidate gate uses train-window daily variant-minus-baseline returns with Newey-West lag 20 and BH-FDR across the three variants; validation/recent p-values are diagnostic and are not used for selection.
- Variant score construction renormalises available weights: a missing financial field falls back to the available stable7/candidate components rather than imputing a future value.
- The benchmark used for the primary annual excess is the PIT-membership HS300 equal-weight return; the HS300 index excess is also reported as a secondary benchmark.
- Each train/validation/recent window is run as a separate portfolio restart; the stitched full p-values are descriptive and are not a continuous full-period hold-back test.
- Only 2x baseline and 3x stress costs are run. No 5x warning run, GBM suite, parameter search, order, paper target, or active version is produced.
- The two financial factors were already rejected at the R583A IC layer (inventory validation IC negative; receivable train IC and incremental gate failed). R584 asks only whether a 20% portfolio sleeve changes portfolio metrics.

## 产物

- `r584_financial_turnover_portfolio_preregistration.json` + `.sha256`
- `r584_financial_turnover_portfolio_result.json` + `.sha256`
- `r584_financial_turnover_portfolio_result.md` + `.sha256`
- `r584_financial_turnover_portfolio_curves.csv` + `.sha256`
