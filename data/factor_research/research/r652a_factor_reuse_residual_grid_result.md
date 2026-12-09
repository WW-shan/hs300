# R652A — 旧因子全量再利用：正向/反向 + 残差降权组合

> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。
> 规范：`docs/research-standard.md` §1.1（2026-12-09）。月度/bootstrap/time_concentrated 只作风险披露，不单独否决。
> 底座：R649C 选中 R578 K7/w1.5；n_active>=7 时 EP w=1.5，否则 0；fallback EP=0。
> 选中：`cash_quality_residual_w0p10`。14 gate：`selected_variant_failed_14_checks_but_retained_by_section_1_1_disposition_policy`。

## 1. 结论摘要

- 13 个变体 × 9 outer run = **117 outer runs**；12 个候选 × F1/F2/F3 2x = **36 fold runs**；合计 **153 runs**。
- base K7/w1.5 的 9 个 outer run 与 R649C 已发布选中变体逐位一致：**True**；mismatches=`[]`。
- base 分数数组与 R649C `score_binding` 逐窗口一致：**True**。
- 三折收益 Pareto 前沿：`['cash_quality_residual_w0p10', 'cash_quality_residual_w0p25', 'cash_quality_residual_w0p50', 'liquidity_structure_residual_w0p10', 'merton_dd_residual_w0p10', 'short_term_risk_reversal_residual_w0p10']`。
- 选中三折 min excess Sharpe=`+1.4297`；三折总超额=`+93.96%`；最差折=`F2` / `+25.94%`。
- 选中 outer：full 2x 年化超额=`+17.06%`；validation=`-4.98%`；recent=`+11.54%`。
- 14 gate 选中变体通过 `13` / 14；BH-FDR p=`0.0000604608`，q=`0.0002163353`，q<=0.20=`True`（只作统计支持）。
- 12 候选处置计数：`{'retain_high_return': 0, 'retain_balanced': 1, 'watch_stateful': 11, 'reverse_followup': 0, 'coverage_limited': 0}`。

## 2. Train 全窗 2x 预排序（不参与最终选择）

- 排序键：年化超额降序、excess Sharpe 降序、Calmar 降序、网格顺序；仅作诊断。
| rank | slot | variant | train excess | excess Sharpe | Calmar | MDD |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | E | `cash_quality_residual_w0p25` | +33.45% | +1.8489 | +3.2636 | -10.09% |
| 2 | G | `merton_dd_residual_w0p10` | +30.28% | +1.6694 | +2.6235 | -11.34% |
| 3 | A | `low_amount_20_residual_w0p10` | +29.86% | +1.6803 | +2.6320 | -11.14% |
| 4 | D | `cash_quality_residual_w0p10` | +29.77% | +1.7209 | +2.7353 | -10.69% |
| 5 | B | `low_amount_residual_w0p10` | +28.29% | +1.5703 | +1.9358 | -14.33% |
| 6 | I | `log_amount_low_residual_w0p10` | +28.29% | +1.5703 | +1.9358 | -14.33% |
| 7 | F | `cash_quality_residual_w0p50` | +28.25% | +1.6108 | +1.9708 | -14.06% |
| 8 | C | `liquidity_structure_residual_w0p10` | +27.60% | +1.5917 | +2.2542 | -12.00% |
| 9 | H | `short_term_risk_reversal_residual_w0p10` | +23.39% | +1.3937 | +1.9025 | -12.00% |
| 10 | K | `quality_value_defensive_low_raw_w0p25` | +22.66% | +1.3236 | +2.0840 | -10.60% |
| 11 | J | `log_amount_low_residual_w0p25` | +21.09% | +1.2956 | +1.5704 | -13.06% |
| 12 | L | `quality_value_defensive_low_residual_w0p25` | +20.81% | +1.2551 | +1.5586 | -12.98% |

## 3. 三折选参与 BH-FDR

- 最终规则：三折收益 Pareto 前沿内 max-min excess Sharpe；平局三折总超额降序，再网格顺序。
| rank | slot | variant | min excess Sharpe | mean excess Sharpe | mean annual excess | total excess | worst MDD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | D | `cash_quality_residual_w0p10` | +1.4297 | +1.8255 | +30.02% | +93.96% | -12.99% |
| 2 | H | `short_term_risk_reversal_residual_w0p10` | +1.3897 | +1.7750 | +29.71% | +90.74% | -13.88% |
| 3 | G | `merton_dd_residual_w0p10` | +1.3120 | +1.7595 | +28.22% | +85.96% | -13.57% |
| 4 | C | `liquidity_structure_residual_w0p10` | +1.2696 | +1.8359 | +30.47% | +92.30% | -14.60% |
| 5 | E | `cash_quality_residual_w0p25` | +1.2484 | +1.7947 | +29.18% | +90.97% | -12.49% |
| 6 | F | `cash_quality_residual_w0p50` | +0.5019 | +1.5429 | +22.68% | +65.90% | -13.12% |

### 3.1 每候选三折数字

| slot | variant | F1 excess | F2 excess | F3 excess | F1 Sharpe | F2 Sharpe | F3 Sharpe | Pareto |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | `low_amount_20_residual_w0p10` | +36.86% | +21.75% | +31.84% | +2.3607 | +1.8553 | +1.3091 | False |
| B | `low_amount_residual_w0p10` | +34.59% | +21.53% | +30.34% | +2.2654 | +1.8317 | +1.2551 | False |
| C | `liquidity_structure_residual_w0p10` | +36.86% | +22.64% | +31.90% | +2.3607 | +1.8774 | +1.2696 | True |
| D | `cash_quality_residual_w0p10` | +29.32% | +25.94% | +34.79% | +2.0300 | +2.0169 | +1.4297 | True |
| E | `cash_quality_residual_w0p25` | +30.52% | +27.18% | +29.85% | +2.0494 | +2.0863 | +1.2484 | True |
| F | `cash_quality_residual_w0p50` | +31.63% | +25.82% | +10.58% | +2.1203 | +2.0066 | +0.5019 | True |
| G | `merton_dd_residual_w0p10` | +30.37% | +22.76% | +31.54% | +2.1014 | +1.8651 | +1.3120 | True |
| H | `short_term_risk_reversal_residual_w0p10` | +32.65% | +22.67% | +33.83% | +2.0818 | +1.8534 | +1.3897 | True |
| I | `log_amount_low_residual_w0p10` | +34.59% | +21.53% | +30.34% | +2.2654 | +1.8317 | +1.2551 | False |
| J | `log_amount_low_residual_w0p25` | +25.66% | +20.52% | +15.68% | +1.8254 | +1.7358 | +0.6620 | False |
| K | `quality_value_defensive_low_raw_w0p25` | +26.12% | +25.15% | +20.68% | +1.8559 | +2.0349 | +0.9185 | False |
| L | `quality_value_defensive_low_residual_w0p25` | +27.95% | +24.81% | +17.21% | +1.9762 | +2.0011 | +0.8352 | False |

### 3.2 BH-FDR（12 点、三折 pooled NW20，排除跨折协方差）

| slot | variant | p | q | q<=0.20 ||---|---|---:|---:|:---:|
| A | `low_amount_20_residual_w0p10` | 0.0000632858 | 0.0002163353 | True |
| B | `low_amount_residual_w0p10` | 0.0001261956 | 0.0002163353 | True |
| C | `liquidity_structure_residual_w0p10` | 0.0000939147 | 0.0002163353 | True |
| D | `cash_quality_residual_w0p10` | 0.0000604608 | 0.0002163353 | True |
| E | `cash_quality_residual_w0p25` | 0.0000271571 | 0.0002163353 | True |
| F | `cash_quality_residual_w0p50` | 0.0019699813 | 0.0021490705 | True |
| G | `merton_dd_residual_w0p10` | 0.0001697663 | 0.0002546495 | True |
| H | `short_term_risk_reversal_residual_w0p10` | 0.0001110561 | 0.0002163353 | True |
| I | `log_amount_low_residual_w0p10` | 0.0001261956 | 0.0002163353 | True |
| J | `log_amount_low_residual_w0p25` | 0.0027025070 | 0.0027025070 | True |
| K | `quality_value_defensive_low_raw_w0p25` | 0.0002502342 | 0.0003336456 | True |
| L | `quality_value_defensive_low_residual_w0p25` | 0.0007285032 | 0.0008742038 | True |

## 4. 12 变体 outer 主表（2x；3x/5x 见 JSON）

> 年化绝对/超额为 R651 口径。列顺序：full/train/validation/recent 年化超额、full excess Sharpe、full MDD、validation MDD、tracking error、盈亏比、profit factor、胜率。
| slot | variant | full excess | train excess | validation excess | recent excess | excess Sharpe | full MDD | val MDD | TE | win/loss | PF | win rate | gate | disposition ||---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|---|
| E | `cash_quality_residual_w0p25` | +21.89% | +33.45% | -4.90% | +9.58% | +1.3508 | -13.21% | -6.89% | +14.12% | +1.622 | +2.606 | +64.59% | False | `watch_stateful` |
| F | `cash_quality_residual_w0p50` | +19.69% | +28.25% | -4.09% | +8.81% | +1.2096 | -14.06% | -5.78% | +14.29% | +1.697 | +2.378 | +60.87% | False | `watch_stateful` |
| D | `cash_quality_residual_w0p10` | +17.06% | +29.77% | -4.98% | +11.54% | +1.0820 | -17.32% | -5.51% | +13.88% | +1.846 | +2.104 | +56.48% | False | `retain_balanced` |
| G | `merton_dd_residual_w0p10` | +17.05% | +30.28% | -0.41% | +11.17% | +1.0755 | -22.03% | -4.20% | +14.02% | +1.856 | +2.130 | +56.94% | True | `watch_stateful` |
| A | `low_amount_20_residual_w0p10` | +16.50% | +29.86% | +0.63% | +1.69% | +1.0761 | -20.14% | -4.67% | +13.56% | +1.950 | +1.992 | +54.13% | False | `watch_stateful` |
| K | `quality_value_defensive_low_raw_w0p25` | +16.31% | +22.66% | -7.40% | +5.52% | +1.0546 | -12.10% | -7.02% | +13.69% | +2.029 | +2.188 | +53.59% | False | `watch_stateful` |
| C | `liquidity_structure_residual_w0p10` | +15.51% | +27.60% | +0.23% | +4.45% | +1.0007 | -19.30% | -5.05% | +13.72% | +1.881 | +1.948 | +54.13% | False | `watch_stateful` |
| B | `low_amount_residual_w0p10` | +14.18% | +28.29% | -2.19% | +3.28% | +0.9125 | -21.91% | -6.11% | +13.84% | +1.701 | +1.857 | +55.76% | False | `watch_stateful` |
| I | `log_amount_low_residual_w0p10` | +14.18% | +28.29% | -2.19% | +3.28% | +0.9125 | -21.91% | -6.11% | +13.84% | +1.701 | +1.857 | +55.76% | False | `watch_stateful` |
| L | `quality_value_defensive_low_residual_w0p25` | +12.84% | +20.81% | -7.31% | +5.57% | +0.8607 | -15.22% | -6.96% | +13.29% | +1.776 | +1.900 | +54.07% | False | `watch_stateful` |
| H | `short_term_risk_reversal_residual_w0p10` | +12.62% | +23.39% | -2.72% | +8.75% | +0.8517 | -17.40% | -5.01% | +13.18% | +1.531 | +1.847 | +57.21% | False | `watch_stateful` |
| J | `log_amount_low_residual_w0p25` | +9.65% | +21.09% | +2.24% | +6.11% | +0.6310 | -22.09% | -3.99% | +13.56% | +1.440 | +1.634 | +55.50% | False | `watch_stateful` |

### 4.1 成本梯度（full 2x/3x/5x）

| slot | variant | 2x excess | 3x excess | 5x excess | 2x return | 3x return | 5x return | 3x-2x excess | 5x-2x excess |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| E | `cash_quality_residual_w0p25` | +21.89% | +21.06% | +19.46% | +22.17% | +21.35% | +19.76% | -0.83% | -2.43% |
| F | `cash_quality_residual_w0p50` | +19.69% | +18.84% | +17.28% | +20.00% | +19.15% | +17.61% | -0.85% | -2.41% |
| D | `cash_quality_residual_w0p10` | +17.06% | +16.25% | +14.61% | +17.40% | +16.59% | +14.97% | -0.81% | -2.45% |
| G | `merton_dd_residual_w0p10` | +17.05% | +16.23% | +14.63% | +17.39% | +16.57% | +14.99% | -0.83% | -2.43% |
| A | `low_amount_20_residual_w0p10` | +16.50% | +15.65% | +14.08% | +16.84% | +16.00% | +14.44% | -0.85% | -2.42% |
| K | `quality_value_defensive_low_raw_w0p25` | +16.31% | +15.49% | +13.97% | +16.65% | +15.84% | +14.34% | -0.82% | -2.34% |
| C | `liquidity_structure_residual_w0p10` | +15.51% | +14.70% | +13.13% | +15.86% | +15.06% | +13.51% | -0.81% | -2.38% |
| B | `low_amount_residual_w0p10` | +14.18% | +13.36% | +11.81% | +14.55% | +13.73% | +12.21% | -0.82% | -2.36% |
| I | `log_amount_low_residual_w0p10` | +14.18% | +13.36% | +11.81% | +14.55% | +13.73% | +12.21% | -0.82% | -2.36% |
| L | `quality_value_defensive_low_residual_w0p25` | +12.84% | +12.09% | +10.61% | +13.22% | +12.48% | +11.02% | -0.75% | -2.23% |
| H | `short_term_risk_reversal_residual_w0p10` | +12.62% | +11.84% | +10.29% | +13.00% | +12.24% | +10.71% | -0.78% | -2.33% |
| J | `log_amount_low_residual_w0p25` | +9.65% | +8.93% | +7.45% | +10.08% | +9.37% | +7.91% | -0.72% | -2.20% |

## 5. R651 风格风险收益排序

| rank | slot | variant | full excess | excess Sharpe | Sortino | Calmar | MDD | TE | win/loss | PF | win rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | E | `cash_quality_residual_w0p25` | +21.89% | +1.3508 | +2.1771 | +1.6786 | -13.21% | +14.12% | +1.622 | +2.606 | +64.59% |
| 2 | F | `cash_quality_residual_w0p50` | +19.69% | +1.2096 | +1.9498 | +1.4227 | -14.06% | +14.29% | +1.697 | +2.378 | +60.87% |
| 3 | D | `cash_quality_residual_w0p10` | +17.06% | +1.0820 | +1.7861 | +1.0045 | -17.32% | +13.88% | +1.846 | +2.104 | +56.48% |
| 4 | G | `merton_dd_residual_w0p10` | +17.05% | +1.0755 | +1.7784 | +0.7890 | -22.03% | +14.02% | +1.856 | +2.130 | +56.94% |
| 5 | base | `base_k7_w1p5` | +16.86% | +1.0891 | +1.7475 | +0.9686 | -17.75% | +13.66% | +1.826 | +2.256 | +58.10% |
| 6 | A | `low_amount_20_residual_w0p10` | +16.50% | +1.0761 | +1.7421 | +0.8360 | -20.14% | +13.56% | +1.950 | +1.992 | +54.13% |
| 7 | K | `quality_value_defensive_low_raw_w0p25` | +16.31% | +1.0546 | +1.7508 | +1.3766 | -12.10% | +13.69% | +2.029 | +2.188 | +53.59% |
| 8 | C | `liquidity_structure_residual_w0p10` | +15.51% | +1.0007 | +1.6374 | +0.8214 | -19.30% | +13.72% | +1.881 | +1.948 | +54.13% |
| 9 | B | `low_amount_residual_w0p10` | +14.18% | +0.9125 | +1.4777 | +0.6638 | -21.91% | +13.84% | +1.701 | +1.857 | +55.76% |
| 10 | I | `log_amount_low_residual_w0p10` | +14.18% | +0.9125 | +1.4777 | +0.6638 | -21.91% | +13.84% | +1.701 | +1.857 | +55.76% |
| 11 | L | `quality_value_defensive_low_residual_w0p25` | +12.84% | +0.8607 | +1.3921 | +0.8685 | -15.22% | +13.29% | +1.776 | +1.900 | +54.07% |
| 12 | H | `short_term_risk_reversal_residual_w0p10` | +12.62% | +0.8517 | +1.3736 | +0.7472 | -17.40% | +13.18% | +1.531 | +1.847 | +57.21% |
| 13 | J | `log_amount_low_residual_w0p25` | +9.65% | +0.6310 | +1.0774 | +0.4561 | -22.09% | +13.56% | +1.440 | +1.634 | +55.50% |

### 5.1 incremental.portfolio_gate 默认容差诊断

- 容差：return 1pp、Sharpe 0.05、MDD 2pp；相对底座与 R630 static13 各一份，均只诊断、不否决。
| slot | variant | vs base pass | vs static pass | full Δreturn | recent Δreturn |
| --- | --- | --- | --- | --- | --- |
| E | `cash_quality_residual_w0p25` | True | True | +4.98% | +0.93% |
| F | `cash_quality_residual_w0p50` | True | True | +2.81% | +0.15% |
| D | `cash_quality_residual_w0p10` | True | True | +0.21% | +2.94% |
| G | `merton_dd_residual_w0p10` | False | False | +0.20% | +2.56% |
| A | `low_amount_20_residual_w0p10` | False | False | -0.35% | -7.12% |
| K | `quality_value_defensive_low_raw_w0p25` | False | False | -0.54% | -3.22% |
| C | `liquidity_structure_residual_w0p10` | False | False | -1.33% | -4.31% |
| B | `low_amount_residual_w0p10` | False | False | -2.64% | -5.50% |
| I | `log_amount_low_residual_w0p10` | False | False | -2.64% | -5.50% |
| L | `quality_value_defensive_low_residual_w0p25` | False | False | -3.97% | -3.16% |
| H | `short_term_risk_reversal_residual_w0p10` | False | False | -4.19% | +0.08% |
| J | `log_amount_low_residual_w0p25` | False | False | -7.11% | -2.61% |

## 6. 14 gate 历史对照

- 选中 `cash_quality_residual_w0p10` 通过 `13` / 14；全部 13 个变体通过 `2` 个。
| gate | value | threshold | pass | gap |
| --- | --- | --- | --- | --- |
| downside_capture_max | -1.2787 | +1.000000 | True | PASS by +2.2787 |
| excess_sharpe_min | +1.1474 | +0.400000 | True | PASS by +0.7474 |
| formal_evidence_all_passed | true | true | True | PASS |
| full_beats_static_control | +17.06% vs +14.93% (spread +2.13%) | +0.000000 | True | PASS by +0.0213 |
| full_excess_annual_min | +17.06% | +0.080000 | True | PASS by +0.0906 |
| no_leverage_max_exposure | 0.9857 | +1.000000 | True | PASS by +0.0143 |
| primary_core_excess | true | true | True | PASS |
| primary_symmetric_capture_diagnostic | true | true | True | PASS |
| recent_beats_static_control | +11.55% vs +7.21% (spread +4.34%) | +0.000000 | True | PASS by +0.0434 |
| recent_excess_annual_positive | +11.55% | +0.000000 | True | PASS by +0.1155 |
| stress_3x_excess_annual_min | +16.25% | +0.060000 | True | PASS by +0.1025 |
| upside_capture_min_defensive | +1.4063 | +0.000000 | True | PASS by +1.4063 |
| validation_beats_static_control | -4.98% vs -14.35% (spread +9.37%) | +0.000000 | True | PASS by +0.0937 |
| validation_excess_noise_floor | -4.98% | -0.020000 | False | FAIL by -0.0298 |

## 7. 全部 12 变体处置

| slot | variant | factor | direction | mode | w | status | gate | pg base | pg static | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | `low_amount_20_residual_w0p10` | `uf_low_amount_20` | high | residual | 0.1 | `watch_stateful` | False | False | False | 当前成本后收益与风险增量不足，但不满足删除条件；保留为状态化/后续复核候选。 train=+0.2986, full=+0.1650, validation=+0.0063, recent=+0.0169。 |
| B | `low_amount_residual_w0p10` | `uf_low_amount` | high | residual | 0.1 | `watch_stateful` | False | False | False | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2829, validation=-0.0219。 |
| C | `liquidity_structure_residual_w0p10` | `cf_liquidity_structure` | high | residual | 0.1 | `watch_stateful` | False | False | False | 当前成本后收益与风险增量不足，但不满足删除条件；保留为状态化/后续复核候选。 train=+0.2760, full=+0.1551, validation=+0.0023, recent=+0.0445。 |
| D | `cash_quality_residual_w0p10` | `uf_cash_quality` | high | residual | 0.1 | `retain_balanced` | False | True | True | train 三折 Pareto + max-min excess Sharpe 选中；full 2x 年化超额 +0.1706，excess Sharpe 相对底座 -0.0071。 |
| E | `cash_quality_residual_w0p25` | `uf_cash_quality` | high | residual | 0.25 | `watch_stateful` | False | True | True | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.3345, validation=-0.0490。 |
| F | `cash_quality_residual_w0p50` | `uf_cash_quality` | high | residual | 0.5 | `watch_stateful` | False | True | True | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2825, validation=-0.0409。 |
| G | `merton_dd_residual_w0p10` | `uf_merton_dd` | high | residual | 0.1 | `watch_stateful` | True | False | False | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.3028, validation=-0.0041。 |
| H | `short_term_risk_reversal_residual_w0p10` | `cf_short_term_risk_reversal` | high | residual | 0.1 | `watch_stateful` | False | False | False | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2339, validation=-0.0272。 |
| I | `log_amount_low_residual_w0p10` | `log_amount` | low | residual | 0.1 | `watch_stateful` | False | False | False | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2829, validation=-0.0219。 |
| J | `log_amount_low_residual_w0p25` | `log_amount` | low | residual | 0.25 | `watch_stateful` | False | False | False | 当前成本后收益与风险增量不足，但不满足删除条件；保留为状态化/后续复核候选。 train=+0.2109, full=+0.0965, validation=+0.0224, recent=+0.0611。 |
| K | `quality_value_defensive_low_raw_w0p25` | `uf_quality_value_defensive` | low | raw | 0.25 | `watch_stateful` | False | False | False | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2266, validation=-0.0740。 |
| L | `quality_value_defensive_low_residual_w0p25` | `uf_quality_value_defensive` | low | residual | 0.25 | `watch_stateful` | False | False | False | train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2081, validation=-0.0731。 |

## 8. 负向 quality_value_defensive 结果

R632B 原声明 high，但 raw train IC=`-0.013844`、full IC=`-0.008049`；本轮按冻结 amendment 以 `direction=low` 表达反向 alpha，权重 0.25 均为非负暴露预算。
| slot | variant | mode | train excess | full excess | validation excess | recent excess | excess Sharpe | status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| K | `quality_value_defensive_low_raw_w0p25` | raw | +22.66% | +16.31% | -7.40% | +5.52% | +1.0546 | `watch_stateful` |
| L | `quality_value_defensive_low_residual_w0p25` | residual | +20.81% | +12.84% | -7.31% | +5.57% | +0.8607 | `watch_stateful` |

## 9. 结构与来源绑定

- base 9 outer vs R649C：`True`；base score digest vs R649C：`True`。
- base K7 contraction vs R630 conditional：`True`；fallback pure core：`True`。
- prepared matrix windows：`['full', 'train', 'validation', 'recent', 'f1', 'f2', 'f3']`；runtime code sha256：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`。
- R630/R632B/R634A/R649C/R650A/R651 结果哈希：`见 JSON source_artifact_binding`。

## 10. 已知限制与负知识

- R652A 是 diagnostic_simulation：fixed_current_constituents、historical_pit_claim=false；当前成分回溯存在选池前视/幸存者偏差。
- 283 只固定池与 R630 完全一致；窗口、entry70/exit40/rank20/p10/cap3/h60/stop-0.12/equal/open_t+1/无杠杆及成本梯度均冻结。
- 底座严格复用 R649C 选中的 K7/w1.5：n_active>=7 时 EP 权重 1.5，否则 0；fallback EP=0。base 的 9 outer runs 与分数数组必须逐位匹配 R649C。
- 12 个候选只加入一个因子；候选权重为非负暴露预算，不是负权重、杠杆或做空。quality_value_defensive 的 direction=low 是本轮显式反向 amendment。
- 残差化是逐日横截面 rank(candidate) 对 core_score 的带截距 OLS 残差后再次 rank；不使用未来收益、不做 pooled OLS、不按 validation 重定向。
- 117 个 outer run = 13 variants x 9；另加 36 个 train-fold 2x run（12 candidates x 3 folds），合计 153 个真实 run。任务中的 117 指 outer 评价矩阵。
- 14 gate 阈值逐字沿用 R578/R630，只作历史对照；未通过不自动删除因子。月度/bootstrap/time_concentrated 只披露。
- R651 风格风险收益排序与 incremental.portfolio_gate 默认容差（return 1pp、Sharpe 0.05、MDD 2pp）只作诊断。
- 所有 12 候选必须获得 retain_high_return/retain_balanced/watch_stateful/reverse_followup/coverage_limited 之一。
- 数据截止 2026-11-05；不采集、不同步、不联网、不定时。行业历史为 R526 proxy。
- 没有前向 OOS；结论不构成 active、订单、纸面目标或生产准入。

- selected cash_quality_residual_w0p10 gate fail: validation_excess_noise_floor=-4.98% (FAIL by -0.0298)
- all 12 candidates retained with dispositions: {'retain_high_return': 0, 'retain_balanced': 1, 'watch_stateful': 11, 'reverse_followup': 0, 'coverage_limited': 0}
- A low_amount_20_residual_w0p10 -> watch_stateful: 当前成本后收益与风险增量不足，但不满足删除条件；保留为状态化/后续复核候选。 train=+0.2986, full=+0.1650, validation=+0.0063, recent=+0.0169。
- B low_amount_residual_w0p10 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2829, validation=-0.0219。
- C liquidity_structure_residual_w0p10 -> watch_stateful: 当前成本后收益与风险增量不足，但不满足删除条件；保留为状态化/后续复核候选。 train=+0.2760, full=+0.1551, validation=+0.0023, recent=+0.0445。
- E cash_quality_residual_w0p25 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.3345, validation=-0.0490。
- F cash_quality_residual_w0p50 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2825, validation=-0.0409。
- G merton_dd_residual_w0p10 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.3028, validation=-0.0041。
- H short_term_risk_reversal_residual_w0p10 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2339, validation=-0.0272。
- I log_amount_low_residual_w0p10 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2829, validation=-0.0219。
- J log_amount_low_residual_w0p25 -> watch_stateful: 当前成本后收益与风险增量不足，但不满足删除条件；保留为状态化/后续复核候选。 train=+0.2109, full=+0.0965, validation=+0.0224, recent=+0.0611。
- K quality_value_defensive_low_raw_w0p25 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2266, validation=-0.0740。
- L quality_value_defensive_low_residual_w0p25 -> watch_stateful: train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决； train=+0.2081, validation=-0.0731。

- 生成时间：`2026-12-09T20:05:53+08:00`。
- 本文件、result JSON 与 preregistration 均进入 ResearchLedger；`active_version=null`，不生成订单或纸面目标。
