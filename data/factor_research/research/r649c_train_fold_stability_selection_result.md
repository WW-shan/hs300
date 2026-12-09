# R649C — train 内三折 return-Pareto + max-min 稳定性选参

> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。
> 规范：引用 `docs/research-standard.md` §1.1（commit `ee3661a4`，2026-12-09）。月度/bootstrap/`time_concentrated` 只作风险诊断，不得单独否决因子。
> 纯历史数据 cutoff `2026-11-05`；无网络采集、同步、定时任务、订单或 active version。
> 选中：`conditional_state_ep_b_k7_w1p5`。结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。

## 结论摘要

- 10 变体、3 个 train 内部折、每变体 2x 一跑：30 个新折内 run；选中后 outer 9 run；总计 `39`。
- 收益守卫：三折平均年化超额 > 0 且位于三折收益 Pareto 前沿。前沿：`['conditional_state_ep_b_k7_w1p0', 'conditional_state_ep_b_k7_w1p5']`。
- 在收益前沿内按 max-min excess Sharpe 决胜，选中 `conditional_state_ep_b_k7_w1p5`；纯 max-min 诊断选择为 `conditional_state_ep_b_k7_w1p5`。
- 选中三折平均年化超额 `+30.95%`；三折总超额 `+94.84%`；最差折 `F2` = `+22.09%`。
- 选中 max-min excess Sharpe `+1.5117`；三折均值 `+1.8285`。
- 14 gate：通过 `14` / 失败 `0`；`selected_variant_passed_all_14_checks_diagnostic_only`。
- BH-FDR（三折 pooled、折边界不串协方差）：p=`0.0000653869`，q=`0.0003924873`，q<=0.20=`True`。
- validation 2x 年化超额 `+0.27%`；full 2x `+16.86%`；recent 2x `+8.67%`。
- validation 月度正超额 `6/10`，bootstrap P(mean>0)=`0.3875`，分类 `time_concentrated`；**仅诊断，不构成否决**。
- Outer 9 run 与 R645 同变体已发布数字逐位一致：`True`。

## 三折选参总表（30 run）

| variant | F1 excess annual | F2 excess annual | F3 excess annual | F1 excess Sharpe | F2 excess Sharpe | F3 excess Sharpe | worst MDD | mean excess annual | total excess | min Sharpe | return Pareto | selected |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| conditional_state_ep_b_k5_w0p5 | +24.48% | +27.27% | +22.63% | +1.7579 | +2.1874 | +0.9476 | -14.73% | +24.79% | +76.45% | +0.9476 | False | False |
| conditional_state_ep_b_k5_w1p0 | +23.47% | +26.48% | +28.20% | +1.7389 | +2.0933 | +1.1399 | -13.99% | +26.05% | +81.04% | +1.1399 | False | False |
| conditional_state_ep_b_k5_w1p5 | +26.83% | +24.29% | +29.32% | +1.8814 | +1.9220 | +1.1946 | -12.66% | +26.81% | +82.31% | +1.1946 | False | False |
| conditional_state_ep_b_k6_w0p5 | +24.48% | +26.87% | +22.63% | +1.7579 | +2.1604 | +0.9476 | -14.73% | +24.66% | +75.87% | +0.9476 | False | False |
| conditional_state_ep_b_k6_w1p0 | +24.94% | +25.59% | +25.08% | +1.8385 | +2.0223 | +1.0485 | -13.99% | +25.21% | +77.40% | +1.0485 | False | False |
| conditional_state_ep_b_k6_w1p5 | +28.06% | +23.56% | +26.18% | +1.9493 | +1.8802 | +1.0969 | -13.22% | +25.94% | +78.61% | +1.0969 | False | False |
| conditional_state_ep_b_k7_w0p5 | +23.34% | +26.59% | +29.00% | +1.7020 | +2.1415 | +1.2229 | -11.17% | +26.31% | +82.04% | +1.2229 | False | False |
| conditional_state_ep_b_k7_w1p0 | +28.90% | +27.38% | +33.48% | +2.0482 | +2.1279 | +1.3647 | -12.13% | +29.92% | +94.21% | +1.3647 | True | False |
| conditional_state_ep_b_k7_w1p5 | +33.28% | +22.09% | +37.49% | +2.1972 | +1.7766 | +1.5117 | -13.39% | +30.95% | +94.84% | +1.5117 | True | True |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | +24.94% | +25.59% | +25.42% | +1.8385 | +2.0209 | +1.0537 | -13.87% | +25.32% | +77.80% | +1.0537 | False | False |

### 符号一致性与最差折

| variant | annual signs | Sharpe signs | worst Sharpe fold | worst annual fold | worst MDD fold | all annual >0 |
| --- | --- | --- | --- | --- | --- | --- |
| conditional_state_ep_b_k5_w0p5 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+0.9476 | F3=+22.63% | F3=-14.73% | True |
| conditional_state_ep_b_k5_w1p0 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.1399 | F1=+23.47% | F3=-13.99% | True |
| conditional_state_ep_b_k5_w1p5 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.1946 | F2=+24.29% | F3=-12.66% | True |
| conditional_state_ep_b_k6_w0p5 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+0.9476 | F3=+22.63% | F3=-14.73% | True |
| conditional_state_ep_b_k6_w1p0 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.0485 | F1=+24.94% | F2=-13.99% | True |
| conditional_state_ep_b_k6_w1p5 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.0969 | F2=+23.56% | F3=-13.22% | True |
| conditional_state_ep_b_k7_w0p5 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.2229 | F1=+23.34% | F2=-11.17% | True |
| conditional_state_ep_b_k7_w1p0 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.3647 | F2=+27.38% | F2=-12.13% | True |
| conditional_state_ep_b_k7_w1p5 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.5117 | F2=+22.09% | F2=-13.39% | True |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | `{'f1': 'positive', 'f2': 'positive', 'f3': 'positive'}` | F3=+1.0537 | F1=+24.94% | F3=-13.87% | True |

### Pareto 诊断

- 三折收益 Pareto：`['conditional_state_ep_b_k7_w1p0', 'conditional_state_ep_b_k7_w1p5']`。
- 平均收益 vs 最差折 MDD Pareto：`['conditional_state_ep_b_k7_w0p5', 'conditional_state_ep_b_k7_w1p0', 'conditional_state_ep_b_k7_w1p5']`。
- 收益前沿内完整排名：`[{'rank': 1, 'parameter': 'conditional_state_ep_b_k7_w1p5', 'min_excess_sharpe': 1.51170305, 'mean_excess_sharpe': 1.82851757, 'mean_excess_hs300_annual': 0.30952475, 'worst_fold_max_drawdown': -0.1339}, {'rank': 2, 'parameter': 'conditional_state_ep_b_k7_w1p0', 'min_excess_sharpe': 1.3646552, 'mean_excess_sharpe': 1.8469315833, 'mean_excess_hs300_annual': 0.2991892133, 'worst_fold_max_drawdown': -0.1213}]`。

## BH-FDR（train 内三折 pooled NW20）

| variant | n dates | NW t | one-sided p | BH q | q<=0.20 | per-fold p |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| conditional_state_ep_b_k5_w0p5 | 646 | +3.325612 | 0.0004411229 | 0.0006899559 | True | `{'f1': 0.0254379928, 'f2': 0.0106560538, 'f3': 0.0525976846}` |
| conditional_state_ep_b_k5_w1p0 | 646 | +3.133111 | 0.0008648195 | 0.0009786056 | True | `{'f1': 0.0644880922, 'f2': 0.020435578, 'f3': 0.0321203457}` |
| conditional_state_ep_b_k5_w1p5 | 646 | +3.395057 | 0.0003430716 | 0.0006899559 | True | `{'f1': 0.0324009444, 'f2': 0.0217222589, 'f3': 0.0200953426}` |
| conditional_state_ep_b_k6_w0p5 | 646 | +3.345095 | 0.0004112726 | 0.0006899559 | True | `{'f1': 0.0254379928, 'f2': 0.0099098988, 'f3': 0.0525976846}` |
| conditional_state_ep_b_k6_w1p0 | 646 | +3.127752 | 0.0008807450 | 0.0009786056 | True | `{'f1': 0.0475406564, 'f2': 0.0206283921, 'f3': 0.0416964818}` |
| conditional_state_ep_b_k6_w1p5 | 646 | +3.300264 | 0.0004829691 | 0.0006899559 | True | `{'f1': 0.0237228932, 'f2': 0.0225032219, 'f3': 0.0351261241}` |
| conditional_state_ep_b_k7_w0p5 | 646 | +3.677542 | 0.0001177462 | 0.0003924873 | True | `{'f1': 0.031856264, 'f2': 0.0106200375, 'f3': 0.0122204934}` |
| conditional_state_ep_b_k7_w1p0 | 646 | +3.687068 | 0.0001134263 | 0.0003924873 | True | `{'f1': 0.0215311523, 'f2': 0.0149491002, 'f3': 0.0122104848}` |
| conditional_state_ep_b_k7_w1p5 | 646 | +3.824997 | 0.0000653869 | 0.0003924873 | True | `{'f1': 0.0083036625, 'f2': 0.0297517404, 'f3': 0.00624469}` |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | 646 | +3.042008 | 0.0011750278 | 0.0011750278 | True | `{'f1': 0.0475406564, 'f2': 0.0210859446, 'f3': 0.054377778}` |

- 折间排除的伪跨折协方差 pair 数：`420`（每变体边界结构相同）。
- BH 是统计支持证据，不是 §1.1 下的单指标否决条件。

## 选中变体长期收益—风险画像

| window | cost | annual return | annual excess | cumulative excess | Sharpe | excess Sharpe | Sortino | excess Sortino | Calmar | MDD | avg profit/loss | gross PF | win rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +17.19% | +16.86% | +96.41% | +1.1400 | +1.1179 | +1.7500 | +1.6396 | +0.9685 | -17.75% | +1.8256 | +2.2562 | +58.10% |
| full | 3x | +16.43% | +16.09% | +90.87% | +1.1000 | +1.0770 | +1.6800 | +1.5633 | +0.9037 | -18.18% | +1.7572 | +2.1766 | +58.10% |
| full | 5x | +14.89% | +14.53% | +79.99% | +1.0000 | +0.9755 | +1.5300 | +1.4083 | +0.7849 | -18.97% | +1.6939 | +2.0270 | +57.14% |
| train | 2x | +26.92% | +27.46% | +86.63% | +1.5400 | +1.5710 | +2.5000 | +3.3635 | +2.7330 | -9.85% | +2.0051 | +3.4222 | +64.06% |
| train | 3x | +26.13% | +26.68% | +83.71% | +1.5000 | +1.5317 | +2.4300 | +3.2648 | +2.5693 | -10.17% | +1.9329 | +3.3143 | +64.06% |
| validation | 2x | +23.63% | +0.27% | +0.20% | +1.9200 | +0.0222 | +2.8200 | -0.5257 | +4.8323 | -4.89% | +2.3771 | +5.0242 | +68.29% |
| validation | 3x | +22.73% | -0.58% | -0.43% | +1.8600 | -0.0478 | +2.7200 | -0.6125 | +4.5279 | -5.02% | +2.2321 | +4.7113 | +68.29% |
| recent | 2x | -0.52% | +8.67% | +8.85% | +0.0100 | null | +0.0200 | +0.5767 | -0.0328 | -15.83% | +1.1366 | +0.9685 | +47.17% |
| recent | 3x | -1.25% | +7.93% | +8.10% | -0.0500 | null | -0.0700 | +0.5236 | -0.0775 | -16.13% | +1.0910 | +0.9259 | +47.17% |

- 成本退化：`{'annual_excess_3x_minus_2x': -0.007690390000000019, 'annual_excess_5x_minus_2x': -0.023307670000000003, 'annual_return_3x_minus_2x': -0.007599999999999996, 'annual_return_5x_minus_2x': -0.022999999999999993}`。
- 成本后表现优先于低 MDD 单指标；5x 仅压力披露，不硬否决。

## Outer 9 run 数字

| window | cost | run_id | total return | annual return | excess annual | Sharpe | excess Sharpe | MDD | trades | exposure |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | `72c29a5097` | +98.98% | +17.19% | +16.86% | +1.1400 | +1.1179 | -17.75% | 210 | +0.9840 |
| full | 3x | `b494ec6aae` | +93.44% | +16.43% | +16.09% | +1.1000 | +1.0770 | -18.18% | 210 | +0.9844 |
| full | 5x | `ad6a6d2dcc` | +82.56% | +14.89% | +14.53% | +1.0000 | +0.9755 | -18.97% | 210 | +0.9839 |
| train | 2x | `517c360dad` | +84.75% | +26.92% | +27.46% | +1.5400 | +1.5710 | -9.85% | 128 | +0.9801 |
| train | 3x | `26bf935d12` | +81.83% | +26.13% | +26.68% | +1.5000 | +1.5317 | -10.17% | 128 | +0.9800 |
| validation | 2x | `dafbc06ba9` | +16.95% | +23.63% | +0.27% | +1.9200 | +0.0222 | -4.89% | 41 | +0.9739 |
| validation | 3x | `84662a0c8a` | +16.32% | +22.73% | -0.58% | +1.8600 | -0.0478 | -5.02% | 41 | +0.9752 |
| recent | 2x | `c14153cd95` | -0.53% | -0.52% | +8.67% | +0.0100 | null | -15.83% | 53 | +0.9777 |
| recent | 3x | `aa632d3b7a` | -1.28% | -1.25% | +7.93% | -0.0500 | null | -16.13% | 53 | +0.9774 |

## 14 条 admission gate（primary=选中变体，control=R630 static_equal 冻结）

| # | gate | result | display | gap |
| ---: | --- | --- | --- | --- |
| 1 | downside_capture_max | PASS | -1.3918 | PASS by +2.3918 |
| 2 | excess_sharpe_min | PASS | +1.1179 | PASS by +0.7179 |
| 3 | formal_evidence_all_passed | PASS | true | PASS |
| 4 | full_beats_static_control | PASS | +16.86% vs +14.93% (spread +1.92%) | PASS by +0.0192 |
| 5 | full_excess_annual_min | PASS | +16.86% | PASS by +0.0886 |
| 6 | no_leverage_max_exposure | PASS | 0.9867 | PASS by +0.0133 |
| 7 | primary_core_excess | PASS | true | PASS |
| 8 | primary_symmetric_capture_diagnostic | PASS | true | PASS |
| 9 | recent_beats_static_control | PASS | +8.67% vs +7.21% (spread +1.46%) | PASS by +0.0146 |
| 10 | recent_excess_annual_positive | PASS | +8.67% | PASS by +0.0867 |
| 11 | stress_3x_excess_annual_min | PASS | +16.09% | PASS by +0.1009 |
| 12 | upside_capture_min_defensive | PASS | +1.2556 | PASS by +1.2556 |
| 13 | validation_beats_static_control | PASS | +0.27% vs -14.35% (spread +14.62%) | PASS by +0.1462 |
| 14 | validation_excess_noise_floor | PASS | +0.27% | PASS by +0.0227 |

- failed：`[]`
- stress 3x full excess `+16.09%`。
- static13 control 未重跑；R630 vs R636 9-run frozen crosscheck=`True`。
- outer selected vs R645 9-run mismatches=`[]`。

## validation 月度 / bootstrap / time_concentrated（仅诊断）

| month | strategy | HS300 | excess | positive |
| --- | ---: | ---: | ---: | --- |
| 2025-01 | +0.42% | -0.09% | +0.51% | True |
| 2025-02 | -2.54% | +1.91% | -4.45% | False |
| 2025-03 | +2.34% | -0.07% | +2.41% | True |
| 2025-04 | +0.45% | -3.00% | +3.46% | True |
| 2025-05 | +6.54% | +1.85% | +4.69% | True |
| 2025-06 | +3.42% | +2.50% | +0.93% | True |
| 2025-07 | +3.04% | +3.54% | -0.50% | False |
| 2025-08 | +5.85% | +10.33% | -4.48% | False |
| 2025-09 | -3.61% | +3.20% | -6.81% | False |
| 2025-10 | +0.33% | -1.01% | +1.33% | True |

- positive months：`6/10`；positive subperiods：`3/4`。
- top2 positive share：`0.6112653162`；bootstrap P(mean>0)：`0.3875`。
- diagnostic classification：`time_concentrated`；`classification_does_not_veto=true`。
- R647 reference（仅同曲线时）：`None`。

## 与 R643B/R645 单次 train Sharpe 选参对照

- `R649C selects a different variant from R645 single-window train Sharpe`。
- history：`[{'research_id': 'R643B', 'selection_rule': 'single_train_2x_excess_sharpe_desc', 'selected_variant': 'conditional_state_ep_a_wmax1', 'train_excess_sharpe': 1.65169861, 'validation_excess_hs300_annual': -0.04211294, 'outcome': 'validation -4.21% / rejected'}, {'research_id': 'R645', 'selection_rule': 'single_train_2x_excess_sharpe_desc', 'selected_variant': 'conditional_state_ep_b_k6_w1p5', 'train_excess_sharpe': 1.81856479, 'validation_excess_hs300_annual': 0.00273556, 'outcome': '14 gates passed; later audited time_concentrated (diagnostic only)'}]`。
- R649C：`{'research_id': 'R649C', 'selection_rule': 'train_internal_return_pareto_then_max_min_stability', 'selected_variant': 'conditional_state_ep_b_k7_w1p5', 'validation_excess_hs300_annual': 0.00273556, 'full_excess_hs300_annual': 0.16856096, 'recent_excess_hs300': 0.08668167}`。

## 新口径下仍值得研究的被拒/负信号因子

> 以下仅作下一轮预注册建议；本轮候选仍严格为 R645 的 10 变体，未新增 run。

| factor | tier | train IC | full IC | validation IC | q | yearly consistency | max core corr | direction | proposed variant |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| uf_low_amount_20 | weak | +0.058239 | +0.039141 | -0.018316 | +0.000066 | +0.8000 | +0.4152 | high | `conditional_state_ep_b_k7_w1p5__uf_low_amount_20_residual_w0p10_direction_high` |
| cf_liquidity_structure | weak | +0.053221 | +0.039284 | -0.014971 | +0.000246 | +0.8000 | +0.4743 | high | `conditional_state_ep_b_k7_w1p5__cf_liquidity_structure_residual_w0p10_direction_high` |
| uf_low_amount | weak | +0.053212 | +0.039519 | -0.005228 | +0.000066 | +0.8000 | +0.3875 | high | `conditional_state_ep_b_k7_w1p5__uf_low_amount_residual_w0p10_direction_high` |
| uf_cash_quality | weak | +0.027838 | +0.020050 | -0.017823 | +0.014281 | +0.8000 | +0.1980 | high | `conditional_state_ep_b_k7_w1p5__uf_cash_quality_residual_w0p10_direction_high` |
| cf_short_term_risk_reversal | weak | +0.026731 | +0.016764 | -0.004655 | +0.087693 | +0.8000 | +0.3078 | high | `conditional_state_ep_b_k7_w1p5__cf_short_term_risk_reversal_residual_w0p10_direction_high` |
| uf_merton_dd | weak | +0.026061 | +0.019745 | -0.022451 | +0.020788 | +0.8000 | +0.5579 | high | `conditional_state_ep_b_k7_w1p5__uf_merton_dd_residual_w0p10_direction_high` |
| cf_fundamental_safety_cash | weak | +0.009438 | +0.004761 | -0.011445 | +0.198296 | +0.8000 | +0.1028 | high | `conditional_state_ep_b_k7_w1p5__cf_fundamental_safety_cash_residual_w0p10_direction_high` |

- `uf_cash_quality` full 2x：`{'annual_return': 0.1748, 'total_return': 1.0114, 'excess_hs300_annual': 0.1715142, 'cumulative_excess_hs300': 0.9856654400000001, 'sharpe': 1.14, 'excess_sharpe_r630': 1.11857086, 'sortino': 1.79, 'calmar': 1.0783466995681679, 'max_drawdown': -0.1621, 'stats_profit_factor_avg_win_over_abs_avg_loss': 1.95, 'win_rate': 0.5769, 'downside_capture': -1.23107384, 'upside_capture': 1.46743567, 'trade_count': 208, 'unknowns': ['excess_sortino_daily_annualized_requires_curve', 'gross_profit_factor_requires_trade_amounts']}`；validation 2x：`{'annual_return': 0.199, 'total_return': 0.1434, 'excess_hs300_annual': -0.03267395, 'cumulative_excess_hs300': -0.02409248, 'sharpe': 1.67, 'excess_sharpe_r630': -0.27419847, 'sortino': 2.46, 'calmar': 4.077868852459017, 'max_drawdown': -0.0488, 'stats_profit_factor_avg_win_over_abs_avg_loss': 2.22, 'win_rate': 0.6341, 'downside_capture': None, 'upside_capture': 0.81172214, 'trade_count': 41, 'unknowns': ['excess_sortino_daily_annualized_requires_curve', 'gross_profit_factor_requires_trade_amounts']}`。R648B cash-quality validation -3.27%，但 full 2x 超额 +17.15%、excess Sharpe 1.12；新规范下不应因 validation 单窗淘汰，值得做EP+cash-quality 的残差化/降权与成本后长期画像。
- `log_amount`：`{'factor_id': 'log_amount', 'tier': 'orthogonal_incremental', 'direction_from_train_sign': 'low', 'prior_negative_incremental_ic': -0.014705, 'prior_incremental_q': 0.01960876, 'source_note': 'R634A：旧口径 incremental_ic 为负，按 train sign 定向后增量偏相关转正。', 'proposed_variants': ['conditional_state_ep_b_k7_w1p5__log_amount_direction_low_residual_w0p10', 'conditional_state_ep_b_k7_w1p5__log_amount_direction_low_residual_w0p25'], 'assessment': '负增量不是删除理由；先做 train-only 符号/残差稳定性预注册，再走组合增量。'}`。
- 建议但本轮未跑：`['conditional_state_ep_b_k7_w1p5__uf_low_amount_20_residual_w0p10_direction_high', 'conditional_state_ep_b_k7_w1p5__cf_liquidity_structure_residual_w0p10_direction_high', 'conditional_state_ep_b_k7_w1p5__uf_low_amount_residual_w0p10_direction_high', 'conditional_state_ep_b_k7_w1p5__uf_cash_quality_residual_w0p10_direction_high', 'conditional_state_ep_b_k7_w1p5__cf_short_term_risk_reversal_residual_w0p10_direction_high', 'conditional_state_ep_b_k7_w1p5__uf_merton_dd_residual_w0p10_direction_high', 'conditional_state_ep_b_k7_w1p5__cf_fundamental_safety_cash_residual_w0p10_direction_high', 'conditional_state_ep_b_k7_w1p5__cash_quality_residual_w0p25', 'conditional_state_ep_b_k7_w1p5__cash_quality_residual_w0p50', 'conditional_state_ep_b_k7_w1p5__log_amount_direction_low_residual_w0p10', 'conditional_state_ep_b_k7_w1p5__log_amount_direction_low_residual_w0p25']`。
- 下一轮冻结要求：下一轮必须重新预注册 train-only 方向、残差化/降权权重、相关上限与成本轴；不得用本轮 validation/recent 回选。

## R645 十变体长期对照（冻结数字，不用于本轮回选）

| variant | selected | full annual | full excess | full excess Sharpe | full Sortino | full Calmar | full MDD | validation excess | recent excess |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_state_ep_b_k5_w0p5 | False | +16.75% | +16.41% | +1.0973 | +1.7100 | +1.2566 | -13.33% | -1.16% | +8.27% |
| conditional_state_ep_b_k5_w1p0 | False | +18.67% | +18.35% | +1.2185 | +1.9200 | +1.1060 | -16.88% | +0.46% | +9.31% |
| conditional_state_ep_b_k5_w1p5 | False | +18.15% | +17.83% | +1.1491 | +1.8100 | +1.0033 | -18.09% | +0.46% | +7.49% |
| conditional_state_ep_b_k6_w0p5 | False | +18.20% | +17.88% | +1.1688 | +1.8500 | +0.9978 | -18.24% | -1.24% | +8.27% |
| conditional_state_ep_b_k6_w1p0 | False | +16.72% | +16.38% | +1.0876 | +1.7300 | +0.8457 | -19.77% | +0.27% | +9.31% |
| conditional_state_ep_b_k6_w1p5 | False | +19.22% | +18.91% | +1.2201 | +1.9400 | +0.9658 | -19.90% | +0.27% | +7.49% |
| conditional_state_ep_b_k7_w0p5 | False | +13.47% | +13.09% | +0.9137 | +1.4200 | +0.8051 | -16.73% | -1.24% | +8.27% |
| conditional_state_ep_b_k7_w1p0 | False | +18.33% | +18.01% | +1.1790 | +1.8800 | +0.9038 | -20.28% | +0.27% | +10.50% |
| conditional_state_ep_b_k7_w1p5 | True | +17.19% | +16.86% | +1.1179 | +1.7500 | +0.9685 | -17.75% | +0.27% | +8.67% |
| conditional_state_ep_b_k6_w1p0_contraction0p1 | False | +17.34% | +17.01% | +1.1182 | +1.7700 | +0.9313 | -18.62% | -2.32% | +8.26% |

## 标准验证与哈希

- GBM：`{'status': 'not_applicable', 'required': False, 'reason': 'R649C 是固定当前成分池纯历史 diagnostic_simulation 的 train 内选参稳定性研究，不产生新策略声明或 GBM 压力结论。'}`。
- parameter MC：真调 `select_standard_parameter`；selected=`{'parameter': 'conditional_state_ep_b_k7_w1p5', 'params': {'variant': 'conditional_state_ep_b_k7_w1p5', 'scheme': 'B', 'K': 7, 'w_max': 1.5, 'contraction_w': 0.0}, 'train': {'stats': {'annual_return': 0.3005333333333333, 'max_drawdown': -0.1339}, 'metrics': {'excess_hs300_annual': 0.30952475, 'excess_sharpe': 1.51170305}, 'trade_count': 137}, 'validation': {'stats': {'annual_return': 0.3005333333333333, 'max_drawdown': -0.1339}, 'metrics': {'excess_hs300_annual': 0.30952475, 'excess_sharpe': 1.51170305}, 'trade_count': 137}, 'recent': None, 'eligible': True}`；主规则未被替代。
- bootstrap：block=`20`，paths=`2000`；参数图 `[{'kind': 'parameter_paths', 'path': 'r649c_train_fold_stability_selection_parameter_parameter_paths.png', 'sha256': 'b0db7b4add134cfefbccfeddb1a28f3ef30689feeecc3e1ac32a45906e6246ba'}, {'kind': 'parameter_pareto', 'path': 'r649c_train_fold_stability_selection_parameter_parameter_pareto.png', 'sha256': '2b3f222702776476111891c2bf3afce5c4a8dc7b5d5a6de8a04553855da84ac2'}, {'kind': 'parameter_bootstrap', 'path': 'r649c_train_fold_stability_selection_parameter_parameter_bootstrap.png', 'sha256': 'cac2dfbc11260104f7a9acdf219a4eac50dbd425eabc3703d542fb33e5b691ba'}]`。
- 研究规范 hash：`983bdf04c3da49345f5ad6c38ee7dbcb48443742d269ffc5b85c02a016f3408d`；commit `ee3661a4`。
- 预注册 hash：`None`；runner hash：`None`。
- 结果 hash：`None`；Markdown hash：`None`；ledger id：`None`。

## 已知限制

- R649C 是 diagnostic_simulation：固定当前 300 成分按 R630 规则筛出的 283 只；historical_pit_claim=false、survivorship_bias=acknowledged，不能声称历史 PIT alpha，不能升级 active、订单、纸面目标或生产启用。
- 候选家族原样冻结为 R645 的 10 变体；本轮不增加反向因子、负权重、残差化或相关性降权变体，这些只作为下一轮预注册建议。
- F1/F2/F3 是同一 train 历史样本的三个非重叠子时段，不是独立 OOS；max-min 只能降低单窗集中，不等于前向稳健性。
- 选择只使用三折 2x 收益与风险统计：先剔除三折平均年化超额非正者，并在三折收益 Pareto 前沿内按 max-min excess Sharpe 决胜；三折收益 Pareto、收益-MDD Pareto 和总超额均完整披露。validation/recent/full 与 R645 旧选择结果均不参与本轮主选择。
- validation 月度正负、滚动/子段、bootstrap P>0 与 time_concentrated 均只作诊断，不得单独否决长期年化超额、Sortino/Calmar、盈亏比或成本后表现较强的候选。
- BH-FDR 是 train 内三折 pooled 日超额的单侧 NW20 检验；折间边界不进入协方差，只逐折计算日超额后合并均值/方差贡献。BH q<=0.20 是本轮明确统计条件，不是validation 时间稳健性检验。
- 所有 39 个新 run 均走 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；仍为 diagnostic_simulation。
- 14 gate 原样复制 R578/R630；primary=选中变体，control=R630 static_equal 冻结结果。不因 validation 月度诊断或 time_concentrated 放宽/替换任何 gate。
- 外层 selected 9 run 应与 R645 同变体同窗口逐位一致；由于 R645 已覆盖全部 10 变体，任一选中变体都必须通过 9/9 构图/数字校验，否则 fail-closed。
- 纯历史数据 cutoff=2026-11-05；无网络采集、同步、定时任务、订单或 active version。

## 负知识与结论

- selected conditional_state_ep_b_k7_w1p5: all 14 primary checks passed (diagnostic only)
- validation diagnostic: 6/10 positive months, bootstrap P(mean>0)=0.3875, classification=time_concentrated (not a veto).
- R649C selection avoids a lowest-risk-only choice: return guard and three-fold return Pareto membership are prerequisites; frontier=['conditional_state_ep_b_k7_w1p0', 'conditional_state_ep_b_k7_w1p5'].
- follow-up candidate not run in R649C: conditional_state_ep_b_k7_w1p5__uf_low_amount_20_residual_w0p10_direction_high
- follow-up candidate not run in R649C: conditional_state_ep_b_k7_w1p5__cf_liquidity_structure_residual_w0p10_direction_high
- follow-up candidate not run in R649C: conditional_state_ep_b_k7_w1p5__uf_low_amount_residual_w0p10_direction_high
- follow-up candidate not run in R649C: conditional_state_ep_b_k7_w1p5__uf_cash_quality_residual_w0p10_direction_high
- follow-up candidate not run in R649C: conditional_state_ep_b_k7_w1p5__cf_short_term_risk_reversal_residual_w0p10_direction_high
- follow-up candidate not run in R649C: conditional_state_ep_b_k7_w1p5__uf_merton_dd_residual_w0p10_direction_high

- 综合结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。
- 这是固定当前成分池上的历史诊断，不是 project_formal、active、订单、纸面目标或前向 OOS。

生成时间：`2026-12-09T18:39:48+08:00`
