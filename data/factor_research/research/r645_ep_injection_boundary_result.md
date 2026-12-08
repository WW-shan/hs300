# R645 — EP 注入机制边界：阈值 K、宽开幅度与收缩期严格退出

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`，`survivorship_bias=acknowledged`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> Train 选中：`conditional_state_ep_b_k6_w1p5`。结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。

## 结论摘要

- 固定池：283 只；`selected_symbols_sha256=ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`。
- **K=6/w_max=1/contraction_w=0 与 R644 B_K6 9/9 run 逐位一致**：`True`（mismatches=[]）。
- K=6 严格 0 在 n_active<6 的 score 与 R630 conditional_equal 一致：`True`（227039 行）。
- 收缩期 0.1 对照在宽开/fallback 区间与严格 0 一致：`True`；收缩区实际改变 164432 / 221381 行。
- R630 static13 control 9-run 与 R636 交叉核对：`True`。
- 选中变体 14 条 gate：通过 `14` / 失败 `0`；结论 `selected_variant_passed_all_14_checks_diagnostic_only`。
- validation 2x 超额 `+0.27%`；full 2x `+18.91%`；recent 2x `+7.49%`。
- w_max 幅度：同一 K 内 w_max 0.5/1/1.5 的 validation 出现正/非正翻转，说明宽开幅度会改变 validation 符号。
- 收缩期边界：严格 0 满足三项机制基线而收缩期 0.1 不满足；证据与“收缩期非零稀释防御”一致，但这是历史诊断，不构成普遍因果必然性。
- 三项机制基线同时成立的 K×w_max 单元格：`['K=5,w=0.5', 'K=5,w=1.0', 'K=5,w=1.5', 'K=6,w=0.5', 'K=6,w=1.0', 'K=6,w=1.5', 'K=7,w=1.0', 'K=7,w=1.5']`。
- 选中变体 BH-FDR：p=`0.0000296727`，q=`0.0000899293`，q<=0.20=`True`。

## 结构校验与冻结边界

| check | pass | rows/runs | mismatches |
| --- | --- | ---: | --- |
| K=6/w=1 vs R644 B_K6（9 run 逐位） | True | 9 | [] |
| K=6 严格 0 的 n_active<6 vs R630 conditional_equal | True | 227039 | 0 null |
| 收缩 0.1 vs 严格 0（宽开/fallback） | True | 301004 | 0.0 |
| R630 static vs R636 static13_control | True | 9 | [] |

- 73-pair hash：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`。
- EP custom file：`bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19`；definition fingerprint：`sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e`。
- 冻结 run 数：`90`；run matrix：`90`。

## Train-only 选参与 BH-FDR（10 点 family）

选择规则：train 2x excess Sharpe 降序；并列取 train annual excess HS300 高者；仍并列取冻结 grid order 小者。validation/recent/full/BH 均不参与选择。

| order | variant | K | w_max | contraction_w | train excess Sharpe | train annual excess | validation excess | full excess | recent excess | NW p | BH q | q<=0.20 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0 | conditional_state_ep_b_k5_w0p5 | 5 | 0.5 | 0.0 | +1.3534 | +22.80% | -1.16% | +16.41% | +8.27% | 0.0001464159 | 0.0001970415 | True |
| 1 | conditional_state_ep_b_k5_w1p0 | 5 | 1.0 | 0.0 | +1.6714 | +28.83% | +0.46% | +18.35% | +9.31% | 0.0001576332 | 0.0001970415 | True |
| 2 | conditional_state_ep_b_k5_w1p5 | 5 | 1.5 | 0.0 | +1.6993 | +31.01% | +0.46% | +17.83% | +7.49% | 0.0001159929 | 0.0001933215 | True |
| 3 | conditional_state_ep_b_k6_w0p5 | 6 | 0.5 | 0.0 | +1.5016 | +26.34% | -1.24% | +17.88% | +8.27% | 0.0000171389 | 0.0000856945 | True |
| 4 | conditional_state_ep_b_k6_w1p0 | 6 | 1.0 | 0.0 | +1.6406 | +28.93% | +0.27% | +16.38% | +9.31% | 0.0000529544 | 0.0001059088 | True |
| 5 | conditional_state_ep_b_k6_w1p5 | 6 | 1.5 | 0.0 | +1.8186 | +33.18% | +0.27% | +18.91% | +7.49% | 0.0000296727 | 0.0000899293 | True |
| 6 | conditional_state_ep_b_k7_w0p5 | 7 | 0.5 | 0.0 | +1.3046 | +21.67% | -1.24% | +13.09% | +8.27% | 0.0002423178 | 0.0002692420 | True |
| 7 | conditional_state_ep_b_k7_w1p0 | 7 | 1.0 | 0.0 | +1.7787 | +32.46% | +0.27% | +18.01% | +10.50% | 0.0000042532 | 0.0000425320 | True |
| 8 | conditional_state_ep_b_k7_w1p5 | 7 | 1.5 | 0.0 | +1.5710 | +27.46% | +0.27% | +16.86% | +8.67% | 0.0000359717 | 0.0000899293 | True |
| 9 | conditional_state_ep_b_k6_w1p0_contraction0p1 | 6 | 1.0 | 0.1 | +1.5806 | +27.95% | -2.32% | +17.01% | +8.26% | 0.0002949572 | 0.0002949572 | True |

- BH family size=`10`，baseline=`HS300 daily return`，NW lag=`20`。
- BH 显著点（q<=0.20）：`['conditional_state_ep_b_k5_w0p5', 'conditional_state_ep_b_k5_w1p0', 'conditional_state_ep_b_k5_w1p5', 'conditional_state_ep_b_k6_w0p5', 'conditional_state_ep_b_k6_w1p0', 'conditional_state_ep_b_k6_w1p5', 'conditional_state_ep_b_k7_w0p5', 'conditional_state_ep_b_k7_w1p0', 'conditional_state_ep_b_k7_w1p5', 'conditional_state_ep_b_k6_w1p0_contraction0p1']`；BH 不参与选参、不放宽 gate。

## 选中变体 14 gate

| # | gate | 判定 | 数值 | 差距 |
| ---: | --- | --- | --- | --- |
| 1 | downside_capture_max | PASS | -1.4403 | PASS by +2.4403 |
| 2 | excess_sharpe_min | PASS | +1.2201 | PASS by +0.8201 |
| 3 | formal_evidence_all_passed | PASS | true | PASS |
| 4 | full_beats_static_control | PASS | +18.91% vs +14.93% (spread +3.98%) | PASS by +0.0398 |
| 5 | full_excess_annual_min | PASS | +18.91% | PASS by +0.1091 |
| 6 | no_leverage_max_exposure | PASS | 0.9867 | PASS by +0.0133 |
| 7 | primary_core_excess | PASS | true | PASS |
| 8 | primary_symmetric_capture_diagnostic | PASS | true | PASS |
| 9 | recent_beats_static_control | PASS | +7.49% vs +7.21% (spread +0.28%) | PASS by +0.0028 |
| 10 | recent_excess_annual_positive | PASS | +7.49% | PASS by +0.0749 |
| 11 | stress_3x_excess_annual_min | PASS | +18.11% | PASS by +0.1211 |
| 12 | upside_capture_min_defensive | PASS | +1.5559 | PASS by +1.5559 |
| 13 | validation_beats_static_control | PASS | +0.27% vs -14.35% (spread +14.62%) | PASS by +0.1462 |
| 14 | validation_excess_noise_floor | PASS | +0.27% | PASS by +0.0227 |

- stress 3x full 年化超额：`+18.11%`；全部 full run 最大平均敞口：`0.9867`。
- mirror gate（static13_control 为 primary、selected 为 control）：pass=`False`，failed=`['full_beats_conditional_state_ep_b_k6_w1p5_control', 'recent_beats_conditional_state_ep_b_k6_w1p5_control', 'validation_beats_conditional_state_ep_b_k6_w1p5_control', 'validation_excess_noise_floor']`；仅披露，不改变 primary gate。

## K×w_max 热力表（非 gate 机制披露）

### Validation 2x excess HS300

| K \ w_max | 0.5 | 1.0 | 1.5 |
| ---: | ---: | ---: | ---: |
| 5 | -1.16% | +0.46% | +0.46% |
| 6 | -1.24% | +0.27% | +0.27% |
| 7 | -1.24% | +0.27% | +0.27% |

### Full 2x excess HS300

| K \ w_max | 0.5 | 1.0 | 1.5 |
| ---: | ---: | ---: | ---: |
| 5 | +16.41% | +18.35% | +17.83% |
| 6 | +17.88% | +16.38% | +18.91% |
| 7 | +13.09% | +18.01% | +16.86% |

### Recent 2x excess HS300

| K \ w_max | 0.5 | 1.0 | 1.5 |
| ---: | ---: | ---: | ---: |
| 5 | +8.27% | +9.31% | +7.49% |
| 6 | +8.27% | +9.31% | +7.49% |
| 7 | +8.27% | +10.50% | +8.67% |

### 三项机制基线（validation>=-2% 且 full/recent 同时超 static13）

| K | w_max | validation>=-2% | full>static | recent>static | 三项同时 |
| ---: | ---: | --- | --- | --- | --- |
| 5 | 0.5 | True | True | True | True |
| 5 | 1.0 | True | True | True | True |
| 5 | 1.5 | True | True | True | True |
| 6 | 0.5 | True | True | True | True |
| 6 | 1.0 | True | True | True | True |
| 6 | 1.5 | True | True | True | True |
| 7 | 0.5 | True | False | True | False |
| 7 | 1.0 | True | True | True | True |
| 7 | 1.5 | True | True | True | True |

- K 边界披露：机制边界由历史相对收益与捕获率描述；gate 仍只作用于 train 选中变体，其他变体仅作非 gate 披露。
- w_max 幅度披露：同一 K 内 w_max 0.5/1/1.5 的 validation 出现正/非正翻转，说明宽开幅度会改变 validation 符号。

## 收缩期严格 0 vs 收缩期 0.1

- 严格 0：`conditional_state_ep_b_k6_w1p0`；收缩 0.1：`conditional_state_ep_b_k6_w1p0_contraction0p1`。
- 2x 差（0.1 minus 0）：validation=`-2.59%`，full=`+0.63%`，recent=`-1.06%`。
- 严格 0 满足三项机制基线而收缩期 0.1 不满足；证据与“收缩期非零稀释防御”一致，但这是历史诊断，不构成普遍因果必然性。

| window | cost | strict 0 total return | 0.1 total return | strict 0 annual excess | 0.1 annual excess | delta |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +95.55% | +100.09% | +16.38% | +17.01% | +0.63% |
| full | 3x | +89.94% | +94.27% | +15.59% | +16.20% | +0.61% |
| full | 5x | +79.00% | +83.48% | +14.00% | +14.66% | +0.66% |
| train | 2x | +90.33% | +86.60% | +28.93% | +27.95% | -0.98% |
| train | 3x | +87.06% | +83.31% | +28.07% | +27.08% | -0.99% |
| validation | 2x | +16.95% | +15.04% | +0.27% | -2.32% | -2.59% |
| validation | 3x | +16.32% | +14.39% | -0.58% | -3.20% | -2.62% |
| recent | 2x | +0.13% | -0.95% | +9.31% | +8.26% | -1.06% |
| recent | 3x | -0.73% | -1.60% | +8.47% | +7.62% | -0.85% |

## 10 变体 × 窗口 × 成本表（90 run）

| variant | window | cost | total return | annual return | Sharpe | max drawdown | excess HS300 annual | excess HS300 recent | validation excess | excess Sharpe | downside capture | upside capture |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_state_ep_b_k5_w0p5 | full | 2x | +95.76% | +16.75% | +1.1200 | -13.33% | +16.41% | null | null | +1.0973 | -1.2172 | +1.3094 |
| conditional_state_ep_b_k5_w0p5 | full | 3x | +90.23% | +15.98% | +1.0800 | -13.57% | +15.63% | null | null | +1.0566 | -1.1508 | +1.2612 |
| conditional_state_ep_b_k5_w0p5 | full | 5x | +79.67% | +14.46% | +0.9900 | -14.10% | +14.10% | null | null | +0.9652 | -1.0148 | +1.1699 |
| conditional_state_ep_b_k5_w0p5 | train | 2x | +67.71% | +22.24% | +1.3200 | -11.04% | +22.80% | null | null | +1.3534 | -1.5215 | +2.4138 |
| conditional_state_ep_b_k5_w0p5 | train | 3x | +64.90% | +21.43% | +1.2800 | -11.25% | +22.01% | null | null | +1.3145 | -1.4459 | +2.3511 |
| conditional_state_ep_b_k5_w0p5 | validation | 2x | +15.90% | +22.13% | +1.7600 | -5.74% | -1.16% | null | null | -0.0919 | null | +0.9001 |
| conditional_state_ep_b_k5_w0p5 | validation | 3x | +15.23% | +21.17% | +1.7000 | -5.85% | -2.06% | null | null | -0.1657 | null | +0.8621 |
| conditional_state_ep_b_k5_w0p5 | recent | 2x | -0.94% | -0.92% | -0.0200 | -15.46% | +8.27% | null | null | null | -0.2173 | -0.1859 |
| conditional_state_ep_b_k5_w0p5 | recent | 3x | -1.62% | -1.58% | -0.0800 | -15.73% | +7.60% | null | null | null | -0.1593 | -0.1889 |
| conditional_state_ep_b_k5_w1p0 | full | 2x | +110.07% | +18.67% | +1.2400 | -16.88% | +18.35% | null | null | +1.2185 | -1.1694 | +1.6716 |
| conditional_state_ep_b_k5_w1p0 | full | 3x | +104.04% | +17.87% | +1.2000 | -17.38% | +17.54% | null | null | +1.1781 | -1.1013 | +1.6207 |
| conditional_state_ep_b_k5_w1p0 | full | 5x | +92.44% | +16.29% | +1.1100 | -18.27% | +15.95% | null | null | +1.0866 | -0.9571 | +1.5273 |
| conditional_state_ep_b_k5_w1p0 | train | 2x | +89.95% | +28.29% | +1.6400 | -9.11% | +28.83% | null | null | +1.6714 | -1.8448 | +3.2010 |
| conditional_state_ep_b_k5_w1p0 | train | 3x | +86.67% | +27.43% | +1.6000 | -9.19% | +27.97% | null | null | +1.6315 | -1.7663 | +3.1294 |
| conditional_state_ep_b_k5_w1p0 | validation | 2x | +17.09% | +23.83% | +1.8800 | -5.35% | +0.46% | null | null | +0.0366 | null | +0.9676 |
| conditional_state_ep_b_k5_w1p0 | validation | 3x | +16.40% | +22.84% | +1.8100 | -5.46% | -0.48% | null | null | -0.0377 | null | +0.9285 |
| conditional_state_ep_b_k5_w1p0 | recent | 2x | +0.13% | +0.12% | +0.0700 | -14.32% | +9.31% | null | null | +5.4333 | -0.3158 | -0.1859 |
| conditional_state_ep_b_k5_w1p0 | recent | 3x | -0.73% | -0.72% | +0.0000 | -14.78% | +8.47% | null | null | null | -0.2415 | -0.1889 |
| conditional_state_ep_b_k5_w1p5 | full | 2x | +106.14% | +18.15% | +1.1700 | -18.09% | +17.83% | null | null | +1.1491 | -1.3244 | +1.5028 |
| conditional_state_ep_b_k5_w1p5 | full | 3x | +100.42% | +17.39% | +1.1300 | -18.51% | +17.05% | null | null | +1.1081 | -1.2585 | +1.4539 |
| conditional_state_ep_b_k5_w1p5 | full | 5x | +88.76% | +15.77% | +1.0400 | -19.39% | +15.42% | null | null | +1.0172 | -1.1066 | +1.3632 |
| conditional_state_ep_b_k5_w1p5 | train | 2x | +98.42% | +30.48% | +1.6700 | -10.24% | +31.01% | null | null | +1.6993 | -2.1660 | +3.2221 |
| conditional_state_ep_b_k5_w1p5 | train | 3x | +95.07% | +29.62% | +1.6300 | -10.44% | +30.16% | null | null | +1.6596 | -2.0884 | +3.1510 |
| conditional_state_ep_b_k5_w1p5 | validation | 2x | +17.09% | +23.83% | +1.8800 | -5.35% | +0.46% | null | null | +0.0366 | null | +0.9676 |
| conditional_state_ep_b_k5_w1p5 | validation | 3x | +16.40% | +22.84% | +1.8100 | -5.46% | -0.48% | null | null | -0.0377 | null | +0.9285 |
| conditional_state_ep_b_k5_w1p5 | recent | 2x | -1.73% | -1.69% | -0.0800 | -15.83% | +7.49% | null | null | null | -0.1441 | -0.1859 |
| conditional_state_ep_b_k5_w1p5 | recent | 3x | -2.45% | -2.39% | -0.1500 | -16.13% | +6.79% | null | null | null | -0.0825 | -0.1889 |
| conditional_state_ep_b_k6_w0p5 | full | 2x | +106.51% | +18.20% | +1.1900 | -18.24% | +17.88% | null | null | +1.1688 | -0.9786 | +1.7718 |
| conditional_state_ep_b_k6_w0p5 | full | 3x | +100.34% | +17.37% | +1.1400 | -18.72% | +17.04% | null | null | +1.1185 | -0.9096 | +1.7172 |
| conditional_state_ep_b_k6_w0p5 | full | 5x | +88.82% | +15.78% | +1.0500 | -19.66% | +15.43% | null | null | +1.0269 | -0.7727 | +1.6153 |
| conditional_state_ep_b_k6_w0p5 | train | 2x | +80.57% | +25.79% | +1.4700 | -10.65% | +26.34% | null | null | +1.5016 | -1.4386 | +3.2331 |
| conditional_state_ep_b_k6_w0p5 | train | 3x | +77.31% | +24.90% | +1.4300 | -10.65% | +25.46% | null | null | +1.4622 | -1.3609 | +3.1558 |
| conditional_state_ep_b_k6_w0p5 | validation | 2x | +15.84% | +22.04% | +1.8200 | -5.13% | -1.24% | null | null | -0.1021 | null | +0.8967 |
| conditional_state_ep_b_k6_w0p5 | validation | 3x | +15.20% | +21.14% | +1.7500 | -5.25% | -2.10% | null | null | -0.1742 | null | +0.8608 |
| conditional_state_ep_b_k6_w0p5 | recent | 2x | -0.94% | -0.92% | -0.0200 | -15.46% | +8.27% | null | null | null | -0.2173 | -0.1859 |
| conditional_state_ep_b_k6_w0p5 | recent | 3x | -1.62% | -1.58% | -0.0800 | -15.73% | +7.60% | null | null | null | -0.1593 | -0.1889 |
| conditional_state_ep_b_k6_w1p0 | full | 2x | +95.55% | +16.72% | +1.1100 | -19.77% | +16.38% | null | null | +1.0876 | -1.0611 | +1.5139 |
| conditional_state_ep_b_k6_w1p0 | full | 3x | +89.94% | +15.94% | +1.0700 | -20.20% | +15.59% | null | null | +1.0467 | -0.9959 | +1.4622 |
| conditional_state_ep_b_k6_w1p0 | full | 5x | +79.00% | +14.37% | +0.9700 | -21.12% | +14.00% | null | null | +0.9449 | -0.8505 | +1.3702 |
| conditional_state_ep_b_k6_w1p0 | train | 2x | +90.33% | +28.39% | +1.6100 | -11.53% | +28.93% | null | null | +1.6406 | -1.9752 | +3.0527 |
| conditional_state_ep_b_k6_w1p0 | train | 3x | +87.06% | +27.53% | +1.5700 | -11.72% | +28.07% | null | null | +1.6010 | -1.8979 | +2.9810 |
| conditional_state_ep_b_k6_w1p0 | validation | 2x | +16.95% | +23.63% | +1.9200 | -4.89% | +0.27% | null | null | +0.0222 | null | +0.9595 |
| conditional_state_ep_b_k6_w1p0 | validation | 3x | +16.32% | +22.73% | +1.8600 | -5.02% | -0.58% | null | null | -0.0478 | null | +0.9239 |
| conditional_state_ep_b_k6_w1p0 | recent | 2x | +0.13% | +0.12% | +0.0700 | -14.32% | +9.31% | null | null | +5.4333 | -0.3158 | -0.1859 |
| conditional_state_ep_b_k6_w1p0 | recent | 3x | -0.73% | -0.72% | +0.0000 | -14.78% | +8.47% | null | null | null | -0.2415 | -0.1889 |
| conditional_state_ep_b_k6_w1p5 | full | 2x | +114.40% | +19.22% | +1.2400 | -19.90% | +18.91% | null | null | +1.2201 | -1.4403 | +1.5559 |
| conditional_state_ep_b_k6_w1p5 | full | 3x | +108.24% | +18.43% | +1.2000 | -20.33% | +18.11% | null | null | +1.1788 | -1.3687 | +1.5077 |
| conditional_state_ep_b_k6_w1p5 | full | 5x | +96.18% | +16.81% | +1.1100 | -21.24% | +16.47% | null | null | +1.0875 | -1.2239 | +1.4084 |
| conditional_state_ep_b_k6_w1p5 | train | 2x | +107.05% | +32.66% | +1.7900 | -9.94% | +33.18% | null | null | +1.8186 | -2.4604 | +3.2803 |
| conditional_state_ep_b_k6_w1p5 | train | 3x | +103.51% | +31.77% | +1.7500 | -10.02% | +32.30% | null | null | +1.7791 | -2.3760 | +3.2127 |
| conditional_state_ep_b_k6_w1p5 | validation | 2x | +16.95% | +23.63% | +1.9200 | -4.89% | +0.27% | null | null | +0.0222 | null | +0.9595 |
| conditional_state_ep_b_k6_w1p5 | validation | 3x | +16.32% | +22.73% | +1.8600 | -5.02% | -0.58% | null | null | -0.0478 | null | +0.9239 |
| conditional_state_ep_b_k6_w1p5 | recent | 2x | -1.73% | -1.69% | -0.0800 | -15.83% | +7.49% | null | null | null | -0.1441 | -0.1859 |
| conditional_state_ep_b_k6_w1p5 | recent | 3x | -2.45% | -2.39% | -0.1500 | -16.13% | +6.79% | null | null | null | -0.0825 | -0.1889 |
| conditional_state_ep_b_k7_w0p5 | full | 2x | +73.01% | +13.47% | +0.9400 | -16.73% | +13.09% | null | null | +0.9137 | -1.0380 | +1.0401 |
| conditional_state_ep_b_k7_w0p5 | full | 3x | +67.93% | +12.69% | +0.8900 | -17.23% | +12.31% | null | null | +0.8631 | -0.9643 | +0.9958 |
| conditional_state_ep_b_k7_w0p5 | full | 5x | +58.24% | +11.16% | +0.8000 | -18.03% | +10.75% | null | null | +0.7708 | -0.8231 | +0.9053 |
| conditional_state_ep_b_k7_w0p5 | train | 2x | +63.73% | +21.10% | +1.2700 | -12.22% | +21.67% | null | null | +1.3046 | -1.4010 | +2.3416 |
| conditional_state_ep_b_k7_w0p5 | train | 3x | +60.77% | +20.25% | +1.2200 | -12.32% | +20.82% | null | null | +1.2546 | -1.3201 | +2.2750 |
| conditional_state_ep_b_k7_w0p5 | validation | 2x | +15.84% | +22.04% | +1.8200 | -5.13% | -1.24% | null | null | -0.1021 | null | +0.8967 |
| conditional_state_ep_b_k7_w0p5 | validation | 3x | +15.20% | +21.14% | +1.7500 | -5.25% | -2.10% | null | null | -0.1742 | null | +0.8608 |
| conditional_state_ep_b_k7_w0p5 | recent | 2x | -0.94% | -0.92% | -0.0200 | -15.46% | +8.27% | null | null | null | -0.2173 | -0.1859 |
| conditional_state_ep_b_k7_w0p5 | recent | 3x | -1.62% | -1.58% | -0.0800 | -15.73% | +7.60% | null | null | null | -0.1593 | -0.1889 |
| conditional_state_ep_b_k7_w1p0 | full | 2x | +107.52% | +18.33% | +1.2000 | -20.28% | +18.01% | null | null | +1.1790 | -1.2563 | +1.6179 |
| conditional_state_ep_b_k7_w1p0 | full | 3x | +101.30% | +17.50% | +1.1500 | -20.72% | +17.17% | null | null | +1.1285 | -1.1867 | +1.5631 |
| conditional_state_ep_b_k7_w1p0 | full | 5x | +89.92% | +15.94% | +1.0600 | -21.60% | +15.59% | null | null | +1.0367 | -1.0446 | +1.4686 |
| conditional_state_ep_b_k7_w1p0 | train | 2x | +104.17% | +31.94% | +1.7500 | -8.63% | +32.46% | null | null | +1.7787 | -2.1889 | +3.4820 |
| conditional_state_ep_b_k7_w1p0 | train | 3x | +100.42% | +30.99% | +1.7000 | -8.63% | +31.52% | null | null | +1.7292 | -2.1050 | +3.4019 |
| conditional_state_ep_b_k7_w1p0 | validation | 2x | +16.95% | +23.63% | +1.9200 | -4.89% | +0.27% | null | null | +0.0222 | null | +0.9595 |
| conditional_state_ep_b_k7_w1p0 | validation | 3x | +16.32% | +22.73% | +1.8600 | -5.02% | -0.58% | null | null | -0.0478 | null | +0.9239 |
| conditional_state_ep_b_k7_w1p0 | recent | 2x | +1.34% | +1.30% | +0.1700 | -14.32% | +10.50% | null | null | +1.3729 | -0.4280 | -0.1859 |
| conditional_state_ep_b_k7_w1p0 | recent | 3x | +0.45% | +0.44% | +0.1000 | -14.78% | +9.63% | null | null | +2.1881 | -0.3515 | -0.1889 |
| conditional_state_ep_b_k7_w1p5 | full | 2x | +98.98% | +17.19% | +1.1400 | -17.75% | +16.86% | null | null | +1.1179 | -1.3918 | +1.2556 |
| conditional_state_ep_b_k7_w1p5 | full | 3x | +93.44% | +16.43% | +1.1000 | -18.18% | +16.09% | null | null | +1.0770 | -1.3235 | +1.2112 |
| conditional_state_ep_b_k7_w1p5 | full | 5x | +82.56% | +14.89% | +1.0000 | -18.97% | +14.53% | null | null | +0.9755 | -1.1805 | +1.1222 |
| conditional_state_ep_b_k7_w1p5 | train | 2x | +84.75% | +26.92% | +1.5400 | -9.85% | +27.46% | null | null | +1.5710 | -2.1417 | +2.5631 |
| conditional_state_ep_b_k7_w1p5 | train | 3x | +81.83% | +26.13% | +1.5000 | -10.17% | +26.68% | null | null | +1.5317 | -2.0648 | +2.5067 |
| conditional_state_ep_b_k7_w1p5 | validation | 2x | +16.95% | +23.63% | +1.9200 | -4.89% | +0.27% | null | null | +0.0222 | null | +0.9595 |
| conditional_state_ep_b_k7_w1p5 | validation | 3x | +16.32% | +22.73% | +1.8600 | -5.02% | -0.58% | null | null | -0.0478 | null | +0.9239 |
| conditional_state_ep_b_k7_w1p5 | recent | 2x | -0.53% | -0.52% | +0.0100 | -15.83% | +8.67% | null | null | null | -0.2549 | -0.1859 |
| conditional_state_ep_b_k7_w1p5 | recent | 3x | -1.28% | -1.25% | -0.0500 | -16.13% | +7.93% | null | null | null | -0.1912 | -0.1889 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | full | 2x | +100.09% | +17.34% | +1.1400 | -18.62% | +17.01% | null | null | +1.1182 | -1.0923 | +1.5624 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | full | 3x | +94.27% | +16.54% | +1.1000 | -19.07% | +16.20% | null | null | +1.0776 | -1.0239 | +1.5109 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | full | 5x | +83.48% | +15.02% | +1.0100 | -19.93% | +14.66% | null | null | +0.9858 | -0.8854 | +1.4199 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | train | 2x | +86.60% | +27.41% | +1.5500 | -10.55% | +27.95% | null | null | +1.5806 | -1.8228 | +3.0512 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | train | 3x | +83.31% | +26.53% | +1.5100 | -10.72% | +27.08% | null | null | +1.5412 | -1.7465 | +2.9748 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | validation | 2x | +15.04% | +20.90% | +1.7400 | -6.32% | -2.32% | null | null | -0.1932 | null | +0.8513 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | validation | 3x | +14.39% | +19.99% | +1.6800 | -6.45% | -3.20% | null | null | -0.2689 | null | +0.8150 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | recent | 2x | -0.95% | -0.93% | -0.0200 | -14.37% | +8.26% | null | null | null | -0.2163 | -0.1859 |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | recent | 3x | -1.60% | -1.56% | -0.0700 | -14.66% | +7.62% | null | null | null | -0.1611 | -0.1889 |

## 每变体 validation beta_excess / alpha_cum（NW20）与 EP 开启占比

| variant | K | w_max | contraction | beta_excess | alpha_cum | NW20 t(beta) | validation EP active share | full EP active share | recent EP active share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_state_ep_b_k5_w0p5 | 5 | 0.5 | 0.0 | -0.5271 | +6.14% | -10.0055 | +16.68% | +56.01% | +28.67% |
| conditional_state_ep_b_k5_w1p0 | 5 | 1.0 | 0.0 | -0.5213 | +7.06% | -9.9715 | +16.68% | +56.01% | +28.67% |
| conditional_state_ep_b_k5_w1p5 | 5 | 1.5 | 0.0 | -0.5213 | +7.06% | -9.9715 | +16.68% | +56.01% | +28.67% |
| conditional_state_ep_b_k6_w0p5 | 6 | 0.5 | 0.0 | -0.5422 | +6.35% | -9.9133 | +9.15% | +48.50% | +25.57% |
| conditional_state_ep_b_k6_w1p0 | 6 | 1.0 | 0.0 | -0.5382 | +7.23% | -9.7296 | +9.15% | +48.50% | +25.57% |
| conditional_state_ep_b_k6_w1p5 | 6 | 1.5 | 0.0 | -0.5382 | +7.23% | -9.7296 | +9.15% | +48.50% | +25.57% |
| conditional_state_ep_b_k7_w0p5 | 7 | 0.5 | 0.0 | -0.5422 | +6.35% | -9.9133 | +7.00% | +39.07% | +17.04% |
| conditional_state_ep_b_k7_w1p0 | 7 | 1.0 | 0.0 | -0.5382 | +7.23% | -9.7296 | +7.00% | +39.07% | +17.04% |
| conditional_state_ep_b_k7_w1p5 | 7 | 1.5 | 0.0 | -0.5382 | +7.23% | -9.7296 | +7.00% | +39.07% | +17.04% |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | 6 | 1.0 | 0.1 | -0.5512 | +5.82% | -10.5794 | +91.39% | +98.17% | +99.22% |

### 阈值 K 的门控开启占比（EP rank 有效日）

| K | full | train | validation | recent |
| ---: | ---: | ---: | ---: | ---: |
| 5 | +55.96% | +78.07% | +16.68% | +28.67% |
| 6 | +48.46% | +68.82% | +9.15% | +25.57% |
| 7 | +39.04% | +56.97% | +7.00% | +17.04% |

- fallback 频率：full=5658/309005 (1.83%); train=564/183498 (0.31%); validation=4528/52575 (8.61%); recent=566/72932 (0.78%)。

## 已发布历史对照（validation / full / recent）

| row | full excess | validation excess | recent excess | gap to -2% | excess Sharpe | downside | upside |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R630 static13 | +14.93% | -14.35% | +7.21% | -12.35% | +1.0547 | -1.2910 | +1.0898 |
| R630 conditional_equal | +14.87% | -5.07% | +6.91% | -3.07% | +1.0257 | -0.8620 | +1.4484 |
| R643B A_wmax1 | +17.76% | -4.21% | +6.75% | -2.21% | +1.1885 | -1.1474 | +1.6143 |
| R644 B_K6 | +16.38% | +0.27% | +9.31% | +2.27% | +1.0876 | -1.0611 | +1.5139 |
| R645 selected conditional_state_ep_b_k6_w1p5 | +18.91% | +0.27% | +7.49% | +2.27% | +1.2201 | -1.4403 | +1.5559 |

## 标准验证

- GBM：status=`not_applicable`，required=`False`；理由：R645 是纯历史固定当前成分池 diagnostic_simulation 机制边界研究，不产生新策略声明或 GBM 压力结论。
- parameter MC：status=`complete`，grid_size=`10`，selection_policy=`train_select_validation_confirm`。
- 真调 `select_standard_parameter` 的 diagnostic selected：`{'parameter': 'conditional_state_ep_b_k5_w1p0', 'params': {'variant': 'conditional_state_ep_b_k5_w1p0', 'scheme': 'B', 'K': 5, 'w_max': 1.0, 'contraction_w': 0.0}, 'train': {'label': 'r645_conditional_state_ep_b_k5_w1p0_train_2x', 'window': 'train', 'cost': '2x', 'start': '2022-05-05', 'end': '2024-12-31', 'stats': {'total_return': 0.8995, 'annual_return': 0.2829, 'max_drawdown': -0.0911, 'sharpe': 1.64, 'sortino': 2.67, 'win_rate': 0.627, 'profit_factor': 2.26, 'n_trades': 126.0, 'avg_exposure': 0.978, 'worst': -0.1319}, 'trade_count': 126, 'metrics': {'excess_hs300_annual': 0.288312, 'excess_equal_weight_annual': 0.15667809, 'excess_sharpe': 1.67137393, 'downside_capture': -1.84475697, 'upside_capture': 3.20097595, 'strategy_vol_proxy': 0.1725, 'returns_observations': 648, 'comparison': {'strategy_return': 0.8995, 'hs300_return': -0.01877682, 'equal_weight_hs300_return': 0.44556012, 'excess_hs300': 0.91827682, 'excess_equal_weight': 0.45393988, 'rolling_252d': {'window': 252, 'strategy': {'n': 396, 'p05': 0.0996122, 'p50': 0.19434706, 'p95': 0.44859313, 'mean': 0.21992305, 'positive_ratio': 1.0}, 'excess_hs300': {'n': 396, 'p05': 0.21961549, 'p50': 0.29547547, 'p95': 0.35361715, 'mean': 0.29120738, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2022', 'strategy_return': 0.12297702, 'hs300_return': -0.0345558, 'excess_hs300': 0.15753282}, {'year': '2023', 'strategy_return': 0.150671, 'hs300_return': -0.11378245, 'excess_hs300': 0.26445345}, {'year': '2024', 'strategy_return': 0.47000967, 'hs300_return': 0.14683324, 'excess_hs300': 0.32317643}], 'curve_sha256': '58079375d4d1884cde0e997f1ef5e99e3dd4e73be2021b0b6b661ed947dff916', 'returns_observations': 648}}}, 'validation': {'label': 'r645_conditional_state_ep_b_k5_w1p0_validation_2x', 'window': 'validation', 'cost': '2x', 'start': '2025-01-01', 'end': '2025-10-13', 'stats': {'total_return': 0.1709, 'annual_return': 0.2383, 'max_drawdown': -0.0535, 'sharpe': 1.88, 'sortino': 2.72, 'win_rate': 0.6585, 'profit_factor': 2.66, 'n_trades': 41.0, 'avg_exposure': 0.9726, 'worst': -0.0823}, 'trade_count': 41, 'metrics': {'excess_hs300_annual': 0.00464446, 'excess_equal_weight_annual': -0.13795456, 'excess_sharpe': 0.03664112, 'downside_capture': None, 'upside_capture': 0.96755442, 'strategy_vol_proxy': 0.12675532, 'returns_observations': 185, 'comparison': {'strategy_return': 0.1709, 'hs300_return': 0.16749248, 'equal_weight_hs300_return': 0.2741509, 'excess_hs300': 0.00340752, 'excess_equal_weight': -0.1032509, 'rolling_252d': {'window': 252, 'count': 0}, 'yearly': [{'year': '2025', 'strategy_return': 0.17090053, 'hs300_return': 0.17663144, 'excess_hs300': -0.00573091}], 'curve_sha256': '6710caf8f2cde78ea24e64dba05a41dfd8a0ed2e32cf094bd07395367b40aa5c', 'returns_observations': 185}}}, 'recent': {'2x': {'label': 'r645_conditional_state_ep_b_k5_w1p0_recent_2x', 'window': 'recent', 'cost': '2x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': 0.0013, 'annual_return': 0.0012, 'max_drawdown': -0.1432, 'sharpe': 0.07, 'sortino': 0.1, 'win_rate': 0.4615, 'profit_factor': 1.24, 'n_trades': 52.0, 'avg_exposure': 0.9802, 'worst': -0.1313}, 'trade_count': 52, 'metrics': {'excess_hs300_annual': 0.09314222, 'excess_equal_weight_annual': 0.01574565, 'excess_sharpe': 5.4332962, 'downside_capture': -0.31584521, 'upside_capture': -0.18585949, 'strategy_vol_proxy': 0.01714286, 'returns_observations': 257, 'comparison': {'strategy_return': 0.0013, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0950755, 'excess_equal_weight': 0.01606056, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.00210695, 'p50': 0.0054251, 'p95': 0.01062942, 'mean': 0.00476904, 'positive_ratio': 0.8}, 'excess_hs300': {'n': 5, 'p05': 0.10572401, 'p50': 0.1233089, 'p95': 0.13532601, 'mean': 0.12087575, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.03282863, 'hs300_return': 0.17663144, 'excess_hs300': -0.20946007}, {'year': '2026', 'strategy_return': 0.03523657, 'hs300_return': -0.11156278, 'excess_hs300': 0.14679935}], 'curve_sha256': 'b3ea726cfed47c426c6052313464399176025d3461c1e863b03fbeeb3540a362', 'returns_observations': 257}}}, '3x': {'label': 'r645_conditional_state_ep_b_k5_w1p0_recent_3x', 'window': 'recent', 'cost': '3x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': -0.0073, 'annual_return': -0.0072, 'max_drawdown': -0.1478, 'sharpe': 0.0, 'sortino': 0.0, 'win_rate': 0.4615, 'profit_factor': 1.19, 'n_trades': 52.0, 'avg_exposure': 0.9799, 'worst': -0.1325}, 'trade_count': 52, 'metrics': {'excess_hs300_annual': 0.08472378, 'excess_equal_weight_annual': 0.00731488, 'excess_sharpe': None, 'downside_capture': -0.24147713, 'upside_capture': -0.18893579, 'strategy_vol_proxy': None, 'returns_observations': 257, 'comparison': {'strategy_return': -0.0073, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0864755, 'excess_equal_weight': 0.00746056, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.00900282, 'p50': -0.00251764, 'p95': 0.0035689, 'mean': -0.0024413, 'positive_ratio': 0.4}, 'excess_hs300': {'n': 5, 'p05': 0.09830523, 'p50': 0.1163052, 'p95': 0.1284044, 'mean': 0.1136654, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.033372, 'hs300_return': 0.17663144, 'excess_hs300': -0.21000344}, {'year': '2026', 'strategy_return': 0.02693986, 'hs300_return': -0.11156278, 'excess_hs300': 0.13850264}], 'curve_sha256': 'f9530c8a74688e6e1572889f69ad6a821f8898d720bd48398ff66edc1708a5cd', 'returns_observations': 257}}}}, 'eligible': True}`。
- bootstrap：moving block，block_size=`20`，paths=`2000`。
- 参数图 artifacts：`[{'kind': 'parameter_paths', 'path': 'r645_ep_injection_boundary_parameter_parameter_paths.png', 'sha256': '56af72ceb9e04e4d7dd09d407942be76013f50f0fcbfaaa35c6380f54e0cc194'}, {'kind': 'parameter_pareto', 'path': 'r645_ep_injection_boundary_parameter_parameter_pareto.png', 'sha256': '1a40718cdace04f715ea932333dd9313b2350e4dba19472ab42c835c2ce7b9ff'}, {'kind': 'parameter_bootstrap', 'path': 'r645_ep_injection_boundary_parameter_parameter_bootstrap.png', 'sha256': 'd7cd1be8aec00aed97933e228fe211ec12eb4c9b36c00ad176634f081fe8810c'}]`。

## 已知限制

- R645 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值。
- R578 的真实 conditional 语义是逐核心因子的二元选择门控；support>=0.5 的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。
- 所有 10 变体均属 B 阈值开关族：n_active>=K 时 EP 权重 w_max，否则 contraction_w；fallback 期恒为 0。9 个主网格变体 contraction_w=0；唯一对照为 K=6/w_max=1/contraction_w=0.1。
- K∈{5,6,7} × w_max∈{0.5,1.0,1.5} 与 contraction_w=0.1 对照共同进入 train-only 选参和 10 点 BH-FDR family；不得在 validation/recent/full 后改网格或排除不利点。
- EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., direction=high/sign=+1；R578 73-pair hash=913e4a6b...；均不重新定向或调参。
- 结构校验：K=6/w_max=1/contraction_w=0 的 9 run 必须与 R644 已发布 B_K6 逐位一致；该变体在 n_active<6 的 score 必须与 R630 conditional_equal 逐位一致（分数级核对）；收缩期 0.1 对照在 n_active>=6 与 fallback 区间必须与严格 0 分数逐位一致。任一不一致即 fail-closed。
- static13_control 直接采用 R630 static_equal 已发布 9 run，并与 R636 已验证 static13_control 9 run 逐位交叉核对；本 runner 不重跑 static13 控制。
- 所有 90 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- BH-FDR 在本轮 10 点 family 内以 HS300 日收益为单侧正超额零假设；仅用于统计披露，不参与 train 选参、不放宽 14 gate。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。晋升需要前向 OOS。

## 负知识与结论

- selected conditional_state_ep_b_k6_w1p5: all 14 primary checks passed (diagnostic only)
- K=6/w_max=1/contraction_w=0 9 runs matched R644 published B_K6 bit-for-bit: True
- K=6/w_max=1/contraction_w=0 n_active<6 matched R630 conditional score: True
- contraction 0.1 matched strict zero outside contraction regime: True
- 同一 K 内 w_max 0.5/1/1.5 的 validation 出现正/非正翻转，说明宽开幅度会改变 validation 符号。
- 严格 0 满足三项机制基线而收缩期 0.1 不满足；证据与“收缩期非零稀释防御”一致，但这是历史诊断，不构成普遍因果必然性。
- selected BH-FDR q=0.0000899293; q<=0.20=True

- 综合结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。
- 这是固定当前成分池上的历史诊断；survivorship_bias=acknowledged、historical_pit_claim=false，不构成 active、订单、纸面目标或生产准入。晋升需要前向 OOS。

生成时间：`2026-12-08T11:01:08+08:00`
