# R653A — 高收益风险预算：EP 宽开权重与集中度联合网格

> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。
> 规范：引用 `docs/research-standard.md` §1.1（commit `ee3661a4`，2026-12-09）。月度/bootstrap/`time_concentrated` 只作风险诊断，不得单独否决因子。
> 纯历史数据 cutoff `2026-11-05`；无网络采集、同步、定时任务、订单或 active version。
> 选中：`r653a_k7_w1p5_p10_cap3`。结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。

## 结论摘要

- 16 变体 × 3 个 train 内部折 × 2x = 48 个折内 run；选中后 outer 9 run；总计 `57`。
- 三折收益 Pareto 前沿：`['r653a_k6_w1p5_p15_cap5', 'r653a_k6_w2p0_p15_cap5', 'r653a_k7_w1p5_p10_cap3', 'r653a_k7_w1p5_p10_cap5', 'r653a_k7_w1p5_p15_cap3', 'r653a_k7_w1p5_p15_cap5', 'r653a_k7_w2p0_p10_cap5']`。
- 收益优先排序：三折总年化超额降序；并列依次 max-min excess Sharpe、三折 MDD 均值较高（更浅）、冻结网格顺序。
- 选中三折总年化超额 `+92.86%`，均值 `+30.95%`；三折累计超额 `+94.84%`。
- 选中 max-min excess Sharpe `+1.5117`；mean excess Sharpe `+1.8285`；mean MDD `-9.58%`；worst MDD `-13.39%`。
- 纯 max-min 诊断选择为 `r653a_k7_w1p5_p15_cap3`；不替代收益优先主规则。
- 14 gate：通过 `14` / 失败 `0`；`selected_variant_passed_all_14_checks_diagnostic_only`。
- BH-FDR（三折 pooled、折边界不串协方差）：p=`0.0000653869`，q=`0.0001162434`，q<=0.20=`True`（统计支持，不是选参目标）。
- outer 2x：validation 年化超额 `+0.27%`；full `+16.86%`；recent `+8.67%`。
- validation 月度正超额 `6/10`，bootstrap P(mean>0)=`0.3655`，分类 `time_concentrated`；**仅诊断，不构成否决**。

## 16 变体三折选参总表（48 run）

| variant | K | w_max | positions | cap | F1 excess | F2 excess | F3 excess | min excess Sharpe | mean excess Sharpe | mean MDD | worst MDD | sum excess annual | return Pareto | rank | disposition |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| r653a_k6_w1p5_p10_cap3 | 6 | 1.5 | 10 | 3 | +28.06% | +23.56% | +26.18% | +1.0969 | +1.6422 | -10.47% | -13.22% | +77.81% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k6_w1p5_p10_cap5 | 6 | 1.5 | 10 | 5 | +26.37% | +21.10% | +26.90% | +1.1142 | +1.5890 | -11.17% | -14.75% | +74.37% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k6_w1p5_p15_cap3 | 6 | 1.5 | 15 | 3 | +26.73% | +19.00% | +38.22% | +1.5272 | +1.7373 | -10.47% | -13.32% | +83.94% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k6_w1p5_p15_cap5 | 6 | 1.5 | 15 | 5 | +28.05% | +24.04% | +34.62% | +1.4276 | +1.8185 | -10.13% | -12.15% | +86.71% | True | 5 | retained_return_pareto_frontier_not_selected |
| r653a_k6_w2p0_p10_cap3 | 6 | 2.0 | 10 | 3 | +22.94% | +23.29% | +28.94% | +1.1764 | +1.5560 | -11.20% | -12.85% | +75.17% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k6_w2p0_p10_cap5 | 6 | 2.0 | 10 | 5 | +25.34% | +21.42% | +27.03% | +1.1226 | +1.5561 | -11.59% | -15.20% | +73.79% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k6_w2p0_p15_cap3 | 6 | 2.0 | 15 | 3 | +24.56% | +17.89% | +36.56% | +1.4653 | +1.6152 | -11.22% | -14.09% | +79.02% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k6_w2p0_p15_cap5 | 6 | 2.0 | 15 | 5 | +23.04% | +19.32% | +40.85% | +1.6275 | +1.6678 | -11.95% | -14.70% | +83.21% | True | 7 | retained_return_pareto_frontier_not_selected |
| r653a_k7_w1p5_p10_cap3 | 7 | 1.5 | 10 | 3 | +33.28% | +22.09% | +37.49% | +1.5117 | +1.8285 | -9.58% | -13.39% | +92.86% | True | 1 | selected_high_return_risk_budget |
| r653a_k7_w1p5_p10_cap5 | 7 | 1.5 | 10 | 5 | +28.16% | +22.88% | +37.45% | +1.5679 | +1.8044 | -9.69% | -12.94% | +88.49% | True | 4 | retained_return_pareto_frontier_not_selected |
| r653a_k7_w1p5_p15_cap3 | 7 | 1.5 | 15 | 3 | +27.31% | +18.51% | +43.24% | +1.7055 | +1.7998 | -10.80% | -13.70% | +89.06% | True | 3 | retained_return_pareto_frontier_not_selected |
| r653a_k7_w1p5_p15_cap5 | 7 | 1.5 | 15 | 5 | +28.63% | +24.67% | +31.88% | +1.3368 | +1.8256 | -9.45% | -11.26% | +85.19% | True | 6 | retained_return_pareto_frontier_not_selected |
| r653a_k7_w2p0_p10_cap3 | 7 | 2.0 | 10 | 3 | +25.28% | +22.09% | +37.99% | +1.5320 | +1.6747 | -10.35% | -13.39% | +85.36% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k7_w2p0_p10_cap5 | 7 | 2.0 | 10 | 5 | +27.08% | +22.76% | +39.84% | +1.5886 | +1.7677 | -10.27% | -13.94% | +89.68% | True | 2 | retained_return_pareto_frontier_not_selected |
| r653a_k7_w2p0_p15_cap3 | 7 | 2.0 | 15 | 3 | +25.33% | +18.35% | +40.84% | +1.6358 | +1.7100 | -11.12% | -14.13% | +84.51% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |
| r653a_k7_w2p0_p15_cap5 | 7 | 2.0 | 15 | 5 | +24.26% | +19.75% | +37.80% | +1.5582 | +1.6750 | -11.25% | -14.74% | +81.81% | False | - | retained_full_disclosure_dominated_on_three_fold_returns |

## 全部 16 变体处置与风险补偿

| variant | selected | Pareto | return-MDD Pareto | dominated by | high-return candidate | mean Calmar | mean P/L | mean profit factor | mean excess Sortino |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| r653a_k6_w1p5_p10_cap3 | False | False | False | ['r653a_k7_w1p5_p15_cap5'] | False | +2.6531 | +1.9656 | +2.5735 | +2.9702 |
| r653a_k6_w1p5_p10_cap5 | False | False | False | ['r653a_k6_w1p5_p15_cap5', 'r653a_k7_w1p5_p10_cap3', 'r653a_k7_w1p5_p10_cap5', 'r653a_k7_w1p5_p15_cap5', 'r653a_k7_w2p0_p10_cap5'] | False | +2.3923 | +1.9920 | +2.3605 | +2.7951 |
| r653a_k6_w1p5_p15_cap3 | False | False | False | ['r653a_k7_w2p0_p10_cap5'] | False | +2.8011 | +1.8959 | +2.8062 | +3.3862 |
| r653a_k6_w1p5_p15_cap5 | False | True | False | [] | True | +2.8654 | +1.9486 | +2.9288 | +3.5491 |
| r653a_k6_w2p0_p10_cap3 | False | False | False | ['r653a_k6_w1p5_p15_cap5', 'r653a_k7_w1p5_p15_cap5'] | False | +2.1652 | +1.8904 | +2.5072 | +2.9399 |
| r653a_k6_w2p0_p10_cap5 | False | False | False | ['r653a_k6_w1p5_p15_cap5', 'r653a_k7_w1p5_p10_cap3', 'r653a_k7_w1p5_p10_cap5', 'r653a_k7_w1p5_p15_cap5', 'r653a_k7_w2p0_p10_cap5'] | False | +2.2423 | +1.9906 | +2.3755 | +2.7833 |
| r653a_k6_w2p0_p15_cap3 | False | False | False | ['r653a_k6_w1p5_p15_cap3', 'r653a_k7_w1p5_p10_cap3', 'r653a_k7_w1p5_p10_cap5', 'r653a_k7_w1p5_p15_cap3', 'r653a_k7_w2p0_p10_cap3', 'r653a_k7_w2p0_p10_cap5', 'r653a_k7_w2p0_p15_cap3'] | False | +2.4609 | +1.9081 | +2.7186 | +3.2141 |
| r653a_k6_w2p0_p15_cap5 | False | True | False | [] | False | +2.4025 | +1.7856 | +2.6383 | +3.2743 |
| r653a_k7_w1p5_p10_cap3 | True | True | True | [] | True | +3.6385 | +2.0338 | +3.0582 | +3.4735 |
| r653a_k7_w1p5_p10_cap5 | False | True | False | [] | True | +3.3117 | +2.0837 | +2.6425 | +3.3139 |
| r653a_k7_w1p5_p15_cap3 | False | True | False | [] | True | +2.8864 | +1.9436 | +2.7708 | +3.6427 |
| r653a_k7_w1p5_p15_cap5 | False | True | True | [] | True | +3.0223 | +2.0002 | +2.8148 | +3.7170 |
| r653a_k7_w2p0_p10_cap3 | False | False | False | ['r653a_k7_w2p0_p10_cap5'] | True | +2.9728 | +1.9517 | +2.7869 | +3.1832 |
| r653a_k7_w2p0_p10_cap5 | False | True | False | [] | True | +3.1978 | +2.0361 | +2.6284 | +3.3656 |
| r653a_k7_w2p0_p15_cap3 | False | False | False | ['r653a_k7_w1p5_p15_cap3'] | True | +2.7225 | +1.9094 | +2.7174 | +3.4624 |
| r653a_k7_w2p0_p15_cap5 | False | False | False | ['r653a_k7_w2p0_p10_cap3', 'r653a_k7_w2p0_p10_cap5'] | False | +2.6871 | +1.9072 | +2.6749 | +3.4800 |

高收益候选规则：Diagnostic disclosure only: top half by three-fold total annual excess and at least one risk-compensation signal (Calmar>0, average P/L>=1, profit factor>=1, or excess Sortino>0). Never used for selection and never excludes other points.

## 双结构校验

- `R653A K6/w1.5/p10/cap3 vs R645`：pass=`True`，mode=`score_prepared_execution_equivalence_without_new_9run`，score_digest_all_equal=`True`，geometry_all_equal=`True`，execution_equal=`True`，prepared_signature_all_equal=`True`，actual_9run_compared=`False`。
- `R653A K7/w1.5/p10/cap3 vs R649C`：pass=`True`，mode=`actual_selected_9run_bit_for_bit`，score_digest_all_equal=`True`，geometry_all_equal=`True`，execution_equal=`True`，prepared_signature_all_equal=`True`，actual_9run_compared=`True`。
  - actual 9run pass=`True`；mismatches=`[]`。

## 14 gate（primary=选中，control=R630 static13）

| check | value | threshold | pass | gap |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -1.3918 | 1.0 | True | PASS by +2.3918 |
| excess_sharpe_min | +1.1179 | 0.4 | True | PASS by +0.7179 |
| formal_evidence_all_passed | true | True | True | PASS |
| full_beats_static_control | +16.86% vs +14.93% (spread +1.92%) | 0.0 | True | PASS by +0.0192 |
| full_excess_annual_min | +16.86% | 0.08 | True | PASS by +0.0886 |
| no_leverage_max_exposure | 0.9853 | 1.0 | True | PASS by +0.0147 |
| primary_core_excess | true | True | True | PASS |
| primary_symmetric_capture_diagnostic | true | True | True | PASS |
| recent_beats_static_control | +8.67% vs +7.21% (spread +1.46%) | 0.0 | True | PASS by +0.0146 |
| recent_excess_annual_positive | +8.67% | 0.0 | True | PASS by +0.0867 |
| stress_3x_excess_annual_min | +16.09% | 0.06 | True | PASS by +0.1009 |
| upside_capture_min_defensive | +1.2556 | 0.0 | True | PASS by +1.2556 |
| validation_beats_static_control | +0.27% vs -14.35% (spread +14.62%) | 0.0 | True | PASS by +0.1462 |
| validation_excess_noise_floor | +0.27% | -0.02 | True | PASS by +0.0227 |

- max avg exposure over full runs：`0.9853`；stress 3x excess annual：`+16.09%`。

## 选中变体 outer 9-run 收益—风险画像

| window | cost | annual return | annual excess | cumulative excess | Sharpe | excess Sharpe | Sortino | excess Sortino | Calmar | MDD | P/L | profit factor | win rate | tracking error |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +17.19% | +16.86% | +96.41% | +1.1400 | +1.0891 | +1.7500 | +1.6396 | +0.9685 | -17.75% | +1.8256 | +2.2562 | +0.5810 | +0.1366 |
| full | 3x | +16.43% | +16.09% | +90.87% | +1.1000 | +1.0410 | +1.6800 | +1.5633 | +0.9037 | -18.18% | +1.7572 | +2.1766 | +0.5810 | +0.1367 |
| full | 5x | +14.89% | +14.53% | +79.99% | +1.0000 | +0.9426 | +1.5300 | +1.4083 | +0.7849 | -18.97% | +1.6939 | +2.0270 | +0.5714 | +0.1368 |
| train | 2x | +26.92% | +27.46% | +86.63% | +1.5400 | +2.1684 | +2.5000 | +3.3635 | +2.7330 | -9.85% | +2.0051 | +3.4222 | +0.6406 | +0.1124 |
| train | 3x | +26.13% | +26.68% | +83.71% | +1.5000 | +2.1122 | +2.4300 | +3.2648 | +2.5693 | -10.17% | +1.9329 | +3.3143 | +0.6406 | +0.1125 |
| validation | 2x | +23.63% | +0.27% | +0.20% | +1.9200 | -0.3535 | +2.8200 | -0.5257 | +4.8323 | -4.89% | +2.3771 | +5.0242 | +0.6829 | +0.1216 |
| validation | 3x | +22.73% | -0.58% | -0.43% | +1.8600 | -0.4137 | +2.7200 | -0.6125 | +4.5279 | -5.02% | +2.2321 | +4.7113 | +0.6829 | +0.1217 |
| recent | 2x | -0.52% | +8.67% | +8.85% | +0.0100 | +0.3866 | +0.0200 | +0.5767 | -0.0328 | -15.83% | +1.1366 | +0.9685 | +0.4717 | +0.2129 |
| recent | 3x | -1.25% | +7.93% | +8.10% | -0.0500 | +0.3518 | -0.0700 | +0.5236 | -0.0775 | -16.13% | +1.0910 | +0.9259 | +0.4717 | +0.2130 |

- 成本退化：3x-minus-2x annual excess `-0.77%`；5x-minus-2x `-2.33%`；3x-minus-2x annual return `-0.76%`。

## BH-FDR 16 点披露

| variant | p-value | q-value | q<=0.20 |
| --- | ---: | ---: | --- |
| r653a_k6_w1p5_p10_cap3 | 0.0004829691 | 0.0005519647 | True |
| r653a_k6_w1p5_p10_cap5 | 0.0009168614 | 0.0009168614 | True |
| r653a_k6_w1p5_p15_cap3 | 0.0000245411 | 0.0000785315 | True |
| r653a_k6_w1p5_p15_cap5 | 0.0000204668 | 0.0000785315 | True |
| r653a_k6_w2p0_p10_cap3 | 0.0004357464 | 0.0005363033 | True |
| r653a_k6_w2p0_p10_cap5 | 0.0008602450 | 0.0009168614 | True |
| r653a_k6_w2p0_p15_cap3 | 0.0000557991 | 0.0001115982 | True |
| r653a_k6_w2p0_p15_cap5 | 0.0000448327 | 0.0001115982 | True |
| r653a_k7_w1p5_p10_cap3 | 0.0000653869 | 0.0001162434 | True |
| r653a_k7_w1p5_p10_cap5 | 0.0001875292 | 0.0002500389 | True |
| r653a_k7_w1p5_p15_cap3 | 0.0000079901 | 0.0000785315 | True |
| r653a_k7_w1p5_p15_cap5 | 0.0000191811 | 0.0000785315 | True |
| r653a_k7_w2p0_p10_cap3 | 0.0001389886 | 0.0002021652 | True |
| r653a_k7_w2p0_p10_cap5 | 0.0000961477 | 0.0001538363 | True |
| r653a_k7_w2p0_p15_cap3 | 0.0000169986 | 0.0000785315 | True |
| r653a_k7_w2p0_p15_cap5 | 0.0000516132 | 0.0001115982 | True |

## validation 月度/子段/bootstrap（仅诊断）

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
- top2 positive share：`0.6112653162`；bootstrap P(mean>0)：`0.3655`。
- classification：`time_concentrated`；`classification_does_not_veto=true`。

## 与 R645/R649C/R650A/R651 的冻结对照

| research | variant | role | full 2x annual | full 2x excess | full excess Sharpe | full MDD | validation excess | recent excess |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R645 | conditional_state_ep_b_k6_w1p5 | anchor K6/w1.5/p10/cap3 | +19.22% | +18.91% | +1.2201 | -19.90% | +0.27% | +7.49% |
| R649C | conditional_state_ep_b_k7_w1p5 | anchor K7/w1.5/p10/cap3 and train three-fold stability winner | +17.19% | +16.86% | +1.1179 | -17.75% | +0.27% | +8.67% |
| R650A | conditional_state_ep_control_b_k6_w1p5 | EP vs dividend orthogonalization; dividend repetition diagnostic | +19.22% | +18.91% | +1.2201 | -19.90% | +0.27% | +7.49% |

- R651 factor library：set_id=`research_ep_gated_v1`，state=`watch`，active_version=`None`，member=`uf_ep_roe_pb`，weight=`1.5`，membership=`watch`。

## 标准验证与参数诊断

- GBM：`{'status': 'not_applicable', 'required': False, 'reason': 'R653A 是固定当前成分池纯历史 diagnostic_simulation 的联合执行网格选参研究，不产生新策略声明或 GBM 压力结论；GBM 不构成本轮证据。'}`。
- parameter MC：真调 `select_standard_parameter`；selected=`{'parameter': 'r653a_k7_w1p5_p10_cap3', 'params': {'variant': 'r653a_k7_w1p5_p10_cap3', 'scheme': 'B', 'K': 7, 'w_max': 1.5, 'contraction_w': 0.0, 'max_positions': 10, 'industry_cap': 3, 'top_rank': 20, 'max_hold_days': 60, 'stop_loss': -0.12, 'position_sizing': 'equal'}, 'train': {'stats': {'annual_return': 0.3005333333333333, 'max_drawdown': -0.1339}, 'metrics': {'excess_hs300_annual': 0.30952475, 'excess_sharpe': 1.51170305}, 'trade_count': 137}, 'validation': {'stats': {'annual_return': 0.3005333333333333, 'max_drawdown': -0.1339}, 'metrics': {'excess_hs300_annual': 0.30952475, 'excess_sharpe': 1.51170305}, 'trade_count': 137}, 'recent': None, 'eligible': True}`；
  `not_used_for_primary_selection=true`，主规则未被替代。
- bootstrap：block=`20`，paths=`2000`；参数图 `[{'kind': 'parameter_paths', 'path': 'r653a_high_return_risk_budget_parameter_parameter_paths.png', 'sha256': 'c568631e23344ec971161e3a82ab235ec311fcd98e836dd9677f4455cbf08963'}, {'kind': 'parameter_pareto', 'path': 'r653a_high_return_risk_budget_parameter_parameter_pareto.png', 'sha256': '410d3d92b717d0747c736483365e7151c919911310c54c920e79ae42073144c3'}, {'kind': 'parameter_bootstrap', 'path': 'r653a_high_return_risk_budget_parameter_parameter_bootstrap.png', 'sha256': 'd7f746268bd8d1456dce5055705c9eb4a24b6db95fb2b7f2e06ce1588e3d60a7'}]`。
- 研究规范 hash：`983bdf04c3da49345f5ad6c38ee7dbcb48443742d269ffc5b85c02a016f3408d`；commit `ee3661a4`。
- 预注册 hash：`None`；runner hash：`None`。
- 结果 hash：`None`；Markdown hash：`None`；ledger id：`None`。

## run manifests

- 总 run count：`57`；以下只列前 12 条，完整 57 条见 result JSON `metrics.run_manifests`。

| phase | variant | window | cost | run_id | manifest |
| --- | --- | --- | --- | --- | --- |
| train_internal | r653a_k6_w1p5_p10_cap3 | f1 | 2x | d01e273aa7 | backtest_runs/d01e273aa7.json |
| train_internal | r653a_k6_w1p5_p10_cap3 | f2 | 2x | 78db9307e8 | backtest_runs/78db9307e8.json |
| train_internal | r653a_k6_w1p5_p10_cap3 | f3 | 2x | e54a34ee0f | backtest_runs/e54a34ee0f.json |
| train_internal | r653a_k6_w1p5_p10_cap5 | f1 | 2x | e69588734f | backtest_runs/e69588734f.json |
| train_internal | r653a_k6_w1p5_p10_cap5 | f2 | 2x | 2a7f055c89 | backtest_runs/2a7f055c89.json |
| train_internal | r653a_k6_w1p5_p10_cap5 | f3 | 2x | 941c63bb2d | backtest_runs/941c63bb2d.json |
| train_internal | r653a_k6_w1p5_p15_cap3 | f1 | 2x | e6a1aba8b4 | backtest_runs/e6a1aba8b4.json |
| train_internal | r653a_k6_w1p5_p15_cap3 | f2 | 2x | 7b4cdf6e17 | backtest_runs/7b4cdf6e17.json |
| train_internal | r653a_k6_w1p5_p15_cap3 | f3 | 2x | 132f06ccc0 | backtest_runs/132f06ccc0.json |
| train_internal | r653a_k6_w1p5_p15_cap5 | f1 | 2x | daae9a0c06 | backtest_runs/daae9a0c06.json |
| train_internal | r653a_k6_w1p5_p15_cap5 | f2 | 2x | 2a9b54ad05 | backtest_runs/2a9b54ad05.json |
| train_internal | r653a_k6_w1p5_p15_cap5 | f3 | 2x | 4ff3dafd24 | backtest_runs/4ff3dafd24.json |

## 已知限制

- R653A 是 diagnostic_simulation：固定当前 300 成分按 R630 规则筛出的 283 只；historical_pit_claim=false、survivorship_bias=acknowledged，不能声称历史 PIT alpha，不能升级 active、订单、纸面目标或生产启用。
- 候选家族冻结为 16 个联合网格变体：K∈{6,7} × w_max∈{1.5,2.0} × max_positions∈{10,15} × industry_cap∈{3,5}；其余执行参数固定为 entry70/exit40/top_rank=max(20,max_positions)/hold60/stop-0.12/equal/open_t+1/无杠杆/max_exposure1.0。
- 门控语义固定为 R578 73-pair support/null 语义；收缩期 EP=0，fallback EP=0，n_active>=K 时 EP=w_max。配对表、support、null 和 EP 指纹不改。
- F1/F2/F3 是同一 train 历史样本的三个非重叠子时段，不是独立 OOS；三折收益Pareto 只用于 train 内选参，不等于前向稳健性。
- 选择只使用三折 2x：先求三折年化超额 Pareto 前沿，再按三折总年化超额降序；并列依次按 max-min excess Sharpe 降序、三折 MDD 均值较高（更浅）和冻结网格顺序。validation/recent/full 不参与选参。
- validation 月度正负、滚动/子段、bootstrap P>0 与 time_concentrated 均只作诊断，不得单独否决长期年化超额、Sortino/Calmar、盈亏比或成本后表现较强的候选。
- BH-FDR 是 train 内三折 pooled 日超额的单侧 NW20 检验；折间边界不进入协方差，只逐折计算日超额后合并均值/方差贡献。BH q<=0.20 是本轮统计披露，不是选参目标。
- 所有 57 个新 run 均走 StrategyBacktestService.run_with_evidence；require_formal_evidence 必须满足 persistence=saved、lookahead=passed、execution_timing=passed。研究类型仍为 diagnostic_simulation。
- 14 gate 原样复制 R578/R630；primary=选中变体，control=R630 static_equal 冻结结果。不因 validation 月度诊断或 time_concentrated 放宽/替换任何 gate。
- 双结构锚点：K6/w1.5/p10/cap3 必须与 R645 K6/w1.5 已发布 9 run 等价；K7/w1.5/p10/cap3 必须与 R649C K7/w1.5 已发布 9 run 等价。选中锚点时做实际 outer 9 逐位比较；未选中锚点时以冻结 score digest、prepared matrix指纹和完全相同的执行参数作 fail-closed 等价校验，并明确该限制。
- R653A 不重跑 R630 static13 control；control 使用 R630 已发布 9 run。R645/R649C/R650A/R651 只读冻结结果与哈希，不反向改写。
- 纯历史数据 cutoff=2026-11-05；无网络采集、同步、定时任务、订单或 active version。

## 负知识与结论

- selected r653a_k7_w1p5_p10_cap3: all 14 primary checks passed (diagnostic only)
- validation diagnostic: 6/10 positive months, bootstrap P(mean>0)=0.3655, classification=time_concentrated (not a veto).
- R653A selection is return-first inside the three-fold return Pareto frontier: frontier=['r653a_k6_w1p5_p15_cap5', 'r653a_k6_w2p0_p15_cap5', 'r653a_k7_w1p5_p10_cap3', 'r653a_k7_w1p5_p10_cap5', 'r653a_k7_w1p5_p15_cap3', 'r653a_k7_w1p5_p15_cap5', 'r653a_k7_w2p0_p10_cap5']; high_return_candidates=['r653a_k7_w1p5_p10_cap3', 'r653a_k7_w2p0_p10_cap5', 'r653a_k7_w1p5_p15_cap3', 'r653a_k7_w1p5_p10_cap5', 'r653a_k6_w1p5_p15_cap5', 'r653a_k7_w2p0_p10_cap3', 'r653a_k7_w1p5_p15_cap5', 'r653a_k7_w2p0_p15_cap3'].
- K6/K7 structural check modes: K6=score_prepared_execution_equivalence_without_new_9run actual9=False; K7=actual_selected_9run_bit_for_bit actual9=True.
- full 2x/3x/5x selected excess annual: 0.168561/0.160871/0.145253; 3x-minus-2x=-0.007690390000000019.

- 综合结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。
- 这是固定当前成分池上的历史诊断，不是 project_formal、active、订单、纸面目标或前向 OOS。

生成时间：`2026-12-09T20:07:45+08:00`
