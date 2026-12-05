# R586 R585 六因子候选的组合层增量验证

> research_type=`diagnostic_simulation`（conformance `diagnostic_custom_simulation`）；仅诊断模拟，active_version=null。

## 结论

- 总研究结论：`rejected`
- primary variant：`variant_a_equal6`；primary candidate_pass：`False`
- candidate_pass variants：无

## 数据与协议

- v4：`data/ext_data/alt_hs300_v4_2026_12_04`；tree sha256=`0e845dbb59d8618d557f59979977ca181da38921cb36a13edb7c08bcce02feb4`；value columns=111。
- stable7 80% + R585 六因子 20%；等权主变体，vol3/nonvol3 仅分解诊断。
- 方向为 train rank-IC sign，不使用 R585 宏观 high/low state direction 作为股票打分方向。
- train 2022-05-05..2024-12-31；validation 2025-01-01..2025-10-13；recent 2025-10-14..2026-11-05。
- open_t+1，10 仓位，60 天，-12% stop，行业 cap3；2x/3x；NW20，BH 3 variants。

## 方向与相关系数

| 因子 | train_sign | train IC | validation IC | recent IC | stable7 mean abs corr | 覆盖率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_cs_spread_60d` | -1 | 0.0639 | 0.0113 | 0.0477 | 0.6316 | +99.99% |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | 1 | 0.0053 | -0.0075 | 0.0327 | 0.1152 | +91.07% |
| `ext_alt_hs300_idio_vol_20d_low` | 1 | 0.0656 | 0.0112 | 0.0569 | 0.7036 | +99.99% |
| `ext_alt_hs300_idio_vol_40d_low` | 1 | 0.0728 | 0.0103 | 0.0587 | 0.7774 | +99.99% |
| `ext_alt_hs300_idio_vol_60d_low` | 1 | 0.0688 | 0.0031 | 0.0584 | 0.7921 | +99.99% |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 1 | 0.0044 | -0.0093 | -0.0068 | 0.0822 | +99.99% |

| Variant | train p | train q | Δ年化超额 | corr | status |
| --- | ---: | ---: | ---: | ---: | --- |
| variant_a_equal6 | 0.706816 | 0.706816 | +1.56% | 0.7608 | reject |
| variant_b_vol3 | 0.191339 | 0.574016 | -3.02% | 0.7865 | reject |
| variant_c_nonvol3 | 0.494302 | 0.706816 | +3.32% | 0.4895 | reject |

## 窗口组合指标（2x）

| 窗口 | 组合 | 年化超额(等权) | Sharpe | MaxDD | Turnover | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| train | stable7 | -2.68% | 0.6400 | -12.58% | 2.4324 | 61 |
| train | variant_a_equal6 | -1.13% | 0.7200 | -10.47% | 2.2089 | 56 |
| train | variant_b_vol3 | -5.70% | 0.4700 | -10.87% | 2.1134 | 54 |
| train | variant_c_nonvol3 | +0.64% | 0.8400 | -10.47% | 2.0929 | 52 |
| validation | stable7 | -28.94% | 0.0700 | -8.75% | 3.4533 | 26 |
| validation | variant_a_equal6 | -26.53% | 0.3200 | -8.22% | 3.4574 | 26 |
| validation | variant_b_vol3 | -26.65% | 0.3100 | -8.03% | 3.7247 | 28 |
| validation | variant_c_nonvol3 | -26.00% | 0.3800 | -6.72% | 3.4718 | 26 |
| recent | stable7 | +3.58% | 0.1600 | -9.64% | 2.9769 | 30 |
| recent | variant_a_equal6 | +1.16% | -0.2200 | -8.11% | 2.5140 | 26 |
| recent | variant_b_vol3 | -1.50% | -0.5600 | -10.32% | 2.9503 | 31 |
| recent | variant_c_nonvol3 | -0.46% | -0.4100 | -10.29% | 3.2007 | 33 |

## 相对 stable7 的增量（全部窗口）

| Variant | 窗口 | 成本 | Δ年化超额(等权) | ΔSharpe | ΔMaxDD | ΔTurnover | 增量p | BH q |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| variant_a_equal6 | train | 2x | +1.56% | 0.0800 | +2.11% | -0.2235 | 0.706816 | 0.706816 |
| variant_a_equal6 | train | 3x | +1.55% | 0.0800 | +1.93% | -0.2239 | 0.706620 | 0.706620 |
| variant_a_equal6 | validation | 2x | +2.41% | 0.2500 | +0.53% | 0.0040 | 0.523172 | 0.523172 |
| variant_a_equal6 | validation | 3x | +2.46% | 0.2500 | +0.56% | 0.0005 | 0.514759 | 0.515073 |
| variant_a_equal6 | recent | 2x | -2.42% | -0.3800 | +1.53% | -0.4629 | 0.526393 | 0.526393 |
| variant_a_equal6 | recent | 3x | -2.32% | -0.3700 | +1.55% | -0.4571 | 0.542215 | 0.542215 |
| variant_b_vol3 | train | 2x | -3.02% | -0.1700 | +1.71% | -0.3190 | 0.191339 | 0.574016 |
| variant_b_vol3 | train | 3x | -2.99% | -0.1700 | +1.39% | -0.3203 | 0.195347 | 0.586040 |
| variant_b_vol3 | validation | 2x | +2.29% | 0.2400 | +0.72% | 0.2714 | 0.284359 | 0.523172 |
| variant_b_vol3 | validation | 3x | +2.28% | 0.2400 | +0.72% | 0.2742 | 0.283692 | 0.515073 |
| variant_b_vol3 | recent | 2x | -5.08% | -0.7200 | -0.68% | -0.0266 | 0.194378 | 0.291568 |
| variant_b_vol3 | recent | 3x | -4.98% | -0.7100 | -0.61% | -0.0277 | 0.198981 | 0.298471 |
| variant_c_nonvol3 | train | 2x | +3.32% | 0.2000 | +2.11% | -0.3395 | 0.494302 | 0.706816 |
| variant_c_nonvol3 | train | 3x | +3.32% | 0.2000 | +2.10% | -0.3405 | 0.492158 | 0.706620 |
| variant_c_nonvol3 | validation | 2x | +2.94% | 0.3100 | +2.03% | 0.0185 | 0.513195 | 0.523172 |
| variant_c_nonvol3 | validation | 3x | +2.93% | 0.3100 | +2.07% | 0.0118 | 0.515073 | 0.515073 |
| variant_c_nonvol3 | recent | 2x | -4.03% | -0.5700 | -0.65% | 0.2238 | 0.154223 | 0.291568 |
| variant_c_nonvol3 | recent | 3x | -4.04% | -0.5800 | -0.65% | 0.2218 | 0.152873 | 0.298471 |

## 负知识与边界

- Variant A/B/C evaluated as diagnostic sleeves only; no active version or execution output is approved.
- R585's six candidates are candidate-pair evidence only; this R586 does not expand R577A's 73 pairs or modify R578.
- Candidate pass/reject statuses: variant_a_equal6=reject, variant_b_vol3=reject, variant_c_nonvol3=reject
- Validation and recent windows are reporting-only and do not change orientation or selection.
- No 5x warning, GBM suite, parameter search, or continuous full-period hold-back run is claimed.

## 已知局限

- This is a diagnostic portfolio simulation; it is not project_formal evidence and does not establish tradability, capacity, or production readiness.
- The v4 extension dataset is internal research input; active_version remains null.
- The r526 PIT membership is reconstructed rather than a provider publication snapshot. Clean K-line coverage contains only 301 symbols, with median effective cross-section about 248/300 in the R578/R586 window.
- R585 selected the six candidates on train+validation and used a block-permutation IC gate; this R586 is not an independent out-of-sample confirmation.
- The six candidate scores are oriented by train-window rank-IC sign only. R585 high/low macro-state direction is not a stock-score direction.
- Missing candidate components are renormalised using available finite weights; no future values are imputed. Realized effective sleeve weight is reported.
- Primary selection uses train 2x Newey-West lag 20 p/q and positive annual-excess delta, with non-null stable7 correlation <= 0.85. Validation/recent and 3x are diagnostic only.
- No 5x warning, GBM suite, parameter search, order, paper target, or active version is produced.
- R584's two financial turnover factors are not used in this study.

## 产物

- `r586_r585_six_factor_sleeve_preregistration.json` + `.sha256`
- `r586_r585_six_factor_sleeve_result.json` + `.sha256`
- `r586_r585_six_factor_sleeve_result.md` + `.sha256`
- `r586_r585_six_factor_sleeve_curves.csv` + `.sha256`
