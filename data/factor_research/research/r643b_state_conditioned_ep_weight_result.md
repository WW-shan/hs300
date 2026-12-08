# R643B — EP 因子按门控活跃状态条件化权重（n_active 条件化）

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`。

## 结论摘要

- 固定池直接复用 R630：283 只；symbol hash `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`。
- A_wmax0（w_t 恒 0）对照 R630 conditional_equal 9 run 逐位一致：`True`（mismatches=[]）。
- A_wmax1 在 n_active=13 的日子对照 R636 conditional_ep（w=1）score 逐位一致：`True`（3913 行）。
- R630 static13 control 9 run 与 R636 已验证 static13_control 交叉核对：`True`。
- train 2x excess Sharpe 选中的变体：`conditional_state_ep_a_wmax1`；validation excess = `-4.21%`，距 -2% 底线 `-2.21%`。
- 选中变体的 14 条 gate：通过 `12` / 失败 `2`；结论 `selected_variant_rejected`。
- 与 R630 conditional_equal 的 validation 差：`+0.86%`；与 R636 conditional_ep：`+6.46%`；与 R638 w=0.25：`+2.74%`。

## 结构校验（必须先过）

| check | pass | compared runs/rows | mismatches |
| --- | --- | ---: | --- |
| A_wmax0 vs R630 conditional_equal | True | 9 | [] |
| A_wmax1 n_active=13 vs R636 conditional_ep | True | 3913 | 0 null |
| R630 static vs R636 static13_control | True | 9 | [] |

## 变体 × 窗口 × 成本数字

| variant | scheme | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_hs300_recent | validation_excess_hs300_annual | excess_sharpe | downside_capture | upside_capture |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_state_ep_a_wmax0 | A w_max=0 | full | 2x | +84.90% | +15.22% | +1.0500 | -15.07% | +14.87% | null | null | +1.0257 | -0.8620 | +1.4484 |
| conditional_state_ep_a_wmax0 | A w_max=0 | full | 3x | +79.18% | +14.39% | +1.0000 | -15.66% | +14.03% | null | null | +0.9747 | -0.7890 | +1.3973 |
| conditional_state_ep_a_wmax0 | A w_max=0 | full | 5x | +68.82% | +12.83% | +0.9100 | -16.56% | +12.45% | null | null | +0.8827 | -0.6495 | +1.3017 |
| conditional_state_ep_a_wmax0 | A w_max=0 | train | 2x | +73.40% | +23.83% | +1.4300 | -10.32% | +24.39% | null | null | +1.4636 | -1.4089 | +2.8714 |
| conditional_state_ep_a_wmax0 | A w_max=0 | train | 3x | +70.41% | +22.99% | +1.3900 | -10.39% | +23.56% | null | null | +1.4244 | -1.3319 | +2.8038 |
| conditional_state_ep_a_wmax0 | A w_max=0 | validation | 2x | +13.00% | +18.01% | +1.5300 | -5.50% | -5.07% | null | null | -0.4309 | null | +0.7360 |
| conditional_state_ep_a_wmax0 | A w_max=0 | validation | 3x | +12.37% | +17.11% | +1.4700 | -5.61% | -5.92% | null | null | -0.5084 | null | +0.7001 |
| conditional_state_ep_a_wmax0 | A w_max=0 | recent | 2x | -2.33% | -2.28% | -0.1300 | -17.43% | +6.91% | null | null | null | -0.0884 | -0.1859 |
| conditional_state_ep_a_wmax0 | A w_max=0 | recent | 3x | -3.03% | -2.97% | -0.1900 | -17.74% | +6.22% | null | null | null | -0.0280 | -0.1889 |
| conditional_state_ep_a_wmax1 | A w_max=1 | full | 2x | +105.64% | +18.08% | +1.2100 | -13.16% | +17.76% | null | null | +1.1885 | -1.1474 | +1.6143 |
| conditional_state_ep_a_wmax1 | A w_max=1 | full | 3x | +99.95% | +17.32% | +1.1600 | -13.50% | +16.99% | null | null | +1.1378 | -1.0832 | +1.5651 |
| conditional_state_ep_a_wmax1 | A w_max=1 | full | 5x | +89.01% | +15.81% | +1.0700 | -14.13% | +15.46% | null | null | +1.0463 | -0.9512 | +1.4697 |
| conditional_state_ep_a_wmax1 | A w_max=1 | train | 2x | +88.09% | +27.80% | +1.6200 | -8.76% | +28.34% | null | null | +1.6517 | -1.8505 | +3.0959 |
| conditional_state_ep_a_wmax1 | A w_max=1 | train | 3x | +85.05% | +27.00% | +1.5800 | -8.90% | +27.54% | null | null | +1.6117 | -1.7777 | +3.0289 |
| conditional_state_ep_a_wmax1 | A w_max=1 | validation | 2x | +13.64% | +18.92% | +1.5100 | -4.67% | -4.21% | null | null | -0.3361 | null | +0.7723 |
| conditional_state_ep_a_wmax1 | A w_max=1 | validation | 3x | +13.01% | +18.02% | +1.4500 | -4.70% | -5.06% | null | null | -0.4071 | null | +0.7363 |
| conditional_state_ep_a_wmax1 | A w_max=1 | recent | 2x | -2.49% | -2.43% | -0.1500 | -16.61% | +6.75% | null | null | null | -0.0735 | -0.1859 |
| conditional_state_ep_a_wmax1 | A w_max=1 | recent | 3x | -3.26% | -3.19% | -0.2100 | -16.88% | +6.00% | null | null | null | -0.0072 | -0.1889 |
| conditional_state_ep_a_wmax2 | A w_max=2 | full | 2x | +105.42% | +18.05% | +1.1500 | -18.02% | +17.73% | null | null | +1.1296 | -1.0372 | +1.7435 |
| conditional_state_ep_a_wmax2 | A w_max=2 | full | 3x | +99.89% | +17.31% | +1.1100 | -18.41% | +16.98% | null | null | +1.0889 | -0.9727 | +1.6962 |
| conditional_state_ep_a_wmax2 | A w_max=2 | full | 5x | +88.52% | +15.74% | +1.0200 | -19.32% | +15.39% | null | null | +0.9973 | -0.8364 | +1.5965 |
| conditional_state_ep_a_wmax2 | A w_max=2 | train | 2x | +91.39% | +28.67% | +1.5800 | -10.29% | +29.21% | null | null | +1.6096 | -1.7166 | +3.4536 |
| conditional_state_ep_a_wmax2 | A w_max=2 | train | 3x | +88.23% | +27.84% | +1.5400 | -10.40% | +28.38% | null | null | +1.5699 | -1.6407 | +3.3852 |
| conditional_state_ep_a_wmax2 | A w_max=2 | validation | 2x | +10.58% | +14.60% | +1.1900 | -7.20% | -8.31% | null | null | -0.6772 | null | +0.5991 |
| conditional_state_ep_a_wmax2 | A w_max=2 | validation | 3x | +9.96% | +13.73% | +1.1300 | -7.30% | -9.13% | null | null | -0.7516 | null | +0.5641 |
| conditional_state_ep_a_wmax2 | A w_max=2 | recent | 2x | -3.10% | -3.03% | -0.2000 | -16.64% | +6.15% | null | null | null | -0.0165 | -0.1859 |
| conditional_state_ep_a_wmax2 | A w_max=2 | recent | 3x | -3.90% | -3.81% | -0.2700 | -16.92% | +5.37% | null | null | null | +0.0526 | -0.1889 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | full | 2x | +85.68% | +15.34% | +1.0400 | -16.39% | +14.98% | null | null | +1.0156 | -0.6416 | +1.6967 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | full | 3x | +80.17% | +14.54% | +0.9900 | -16.67% | +14.17% | null | null | +0.9650 | -0.5773 | +1.6400 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | full | 5x | +70.20% | +13.05% | +0.9000 | -17.44% | +12.66% | null | null | +0.8731 | -0.4455 | +1.5462 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | train | 2x | +75.51% | +24.41% | +1.4200 | -9.33% | +24.97% | null | null | +1.4525 | -1.1614 | +3.3227 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | train | 3x | +72.32% | +23.53% | +1.3700 | -9.39% | +24.09% | null | null | +1.4026 | -1.0883 | +3.2384 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | validation | 2x | +13.39% | +18.56% | +1.4400 | -6.35% | -4.55% | null | null | -0.3528 | null | +0.7581 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | validation | 3x | +12.73% | +17.63% | +1.3800 | -6.37% | -5.43% | null | null | -0.4254 | null | +0.7208 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | recent | 2x | -0.84% | -0.82% | -0.0100 | -14.32% | +8.36% | null | null | null | -0.2262 | -0.1859 |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | recent | 3x | -1.71% | -1.67% | -0.0800 | -14.78% | +7.51% | null | null | null | -0.1513 | -0.1889 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | full | 2x | +95.55% | +16.72% | +1.1100 | -19.77% | +16.38% | null | null | +1.0876 | -1.0611 | +1.5139 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | full | 3x | +89.94% | +15.94% | +1.0700 | -20.20% | +15.59% | null | null | +1.0467 | -0.9959 | +1.4622 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | full | 5x | +79.00% | +14.37% | +0.9700 | -21.12% | +14.00% | null | null | +0.9449 | -0.8505 | +1.3702 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | train | 2x | +90.33% | +28.39% | +1.6100 | -11.53% | +28.93% | null | null | +1.6406 | -1.9752 | +3.0527 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | train | 3x | +87.06% | +27.53% | +1.5700 | -11.72% | +28.07% | null | null | +1.6010 | -1.8979 | +2.9810 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | validation | 2x | +16.95% | +23.63% | +1.9200 | -4.89% | +0.27% | null | null | +0.0222 | null | +0.9595 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | validation | 3x | +16.32% | +22.73% | +1.8600 | -5.02% | -0.58% | null | null | -0.0478 | null | +0.9239 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | recent | 2x | +0.13% | +0.12% | +0.0700 | -14.32% | +9.31% | null | null | +5.4333 | -0.3158 | -0.1859 |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | recent | 3x | -0.73% | -0.72% | +0.0000 | -14.78% | +8.47% | null | null | null | -0.2415 | -0.1889 |

## train 选变体与 BH-FDR

选择规则（冻结）：train 2x `excess_sharpe` 降序，并列取 train 2x `excess_hs300_annual` 高者，最后按网格顺序。validation/recent/full 不参与选参。

| variant | scheme | train excess Sharpe | train annual excess | validation excess | full excess | recent excess | NW p | BH q | q<=0.20 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| conditional_state_ep_a_wmax1 | A w_max=1 | +1.6517 | +28.34% | -4.21% | +17.76% | +6.75% | +0.169177 | +0.247424 | False |
| conditional_state_ep_a_wmax2 | A w_max=2 | +1.6096 | +29.21% | -8.31% | +17.73% | +6.15% | +0.185568 | +0.247424 | False |
| conditional_state_ep_b_k4 | B K=4 w_max=1 | +1.4525 | +24.97% | -4.55% | +14.98% | +8.36% | +0.443622 | +0.443622 | False |
| conditional_state_ep_b_k6 | B K=6 w_max=1 | +1.6406 | +28.93% | +0.27% | +16.38% | +9.31% | +0.147553 | +0.247424 | False |

- BH-FDR family size：`4`；方法 `newey_west_lag20_one_sided_positive_then_benjamini_hochberg`；q<=0.20 的变体：`[]`。
- 选中变体：`conditional_state_ep_a_wmax1`。
- validation 确认：`-4.21%`；beats R630 conditional `True`；beats R636 conditional_ep `True`；beats R638 w=0.25 `True`；meets -2% `False`。

## 选中变体的 14 条 gate

| # | check | display | threshold | pass | gap |
| ---: | --- | --- | ---: | --- | --- |
| 1 | downside_capture_max | -1.1474 | 1.0 | True | PASS by +2.1474 |
| 2 | excess_sharpe_min | +1.1885 | 0.4 | True | PASS by +0.7885 |
| 3 | formal_evidence_all_passed | true | True | True | PASS |
| 4 | full_beats_static_control | +17.76% vs +14.93% (spread +2.83%) | 0.0 | True | PASS by +0.0283 |
| 5 | full_excess_annual_min | +17.76% | 0.08 | True | PASS by +0.0976 |
| 6 | no_leverage_max_exposure | 0.9854 | 1.0 | True | PASS by +0.0146 |
| 7 | primary_core_excess | true | True | True | PASS |
| 8 | primary_symmetric_capture_diagnostic | true | True | True | PASS |
| 9 | recent_beats_static_control | +6.75% vs +7.21% (spread -0.46%) | 0.0 | False | FAIL by -0.0046 |
| 10 | recent_excess_annual_positive | +6.75% | 0.0 | True | PASS by +0.0675 |
| 11 | stress_3x_excess_annual_min | +16.99% | 0.06 | True | PASS by +0.1099 |
| 12 | upside_capture_min_defensive | +1.6143 | 0.0 | True | PASS by +1.6143 |
| 13 | validation_beats_static_control | -4.21% vs -14.35% (spread +10.14%) | 0.0 | True | PASS by +0.1014 |
| 14 | validation_excess_noise_floor | -4.21% | -0.02 | False | FAIL by -0.0221 |

- failed：`['recent_beats_static_control', 'validation_excess_noise_floor']`

## mirror 披露（static13_control 为 primary，选中变体为 control，仅披露）

- mirror 14 条：通过 `11` / 失败 `3`；failed：`['full_beats_conditional_state_ep_a_wmax1_control', 'validation_beats_conditional_state_ep_a_wmax1_control', 'validation_excess_noise_floor']`。

## 四方对照（2x 基础成本）

| 项目 | full excess | validation excess | recent excess | validation 距 -2% 底线 | excess Sharpe | downside capture | upside capture |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R630 static13 | +14.93% | -14.35% | +7.21% | -12.35% | +1.0547 | -1.2910 | +1.0898 |
| R630 conditional_equal | +14.87% | -5.07% | +6.91% | -3.07% | +1.0257 | -0.8620 | +1.4484 |
| R636 conditional_ep | +17.08% | -10.67% | +5.16% | -8.67% | +1.0989 | -0.6894 | +1.8557 |
| R638 conditional_ep_w0_25 | +14.99% | -6.95% | +4.95% | -4.95% | +1.0062 | -0.9275 | +1.4688 |
| R643B selected conditional_state_ep_a_wmax1 | +17.76% | -4.21% | +6.75% | -2.21% | +1.1885 | -1.1474 | +1.6143 |

## n_active 与 EP 权重分布（额外披露）

### validation 期 n_active 分布

| n_active | rows |
| ---: | ---: |
| 1 | 4528 |
| 2 | 24303 |
| 3 | 5363 |
| 4 | 9613 |
| 5 | 3959 |
| 6 | 1130 |
| 7 | 2830 |
| 8 | 283 |
| 9 | 566 |

### EP 平均权重 w_t（按窗口）

| window | conditional_state_ep_a_wmax0 | conditional_state_ep_a_wmax1 | conditional_state_ep_a_wmax2 | conditional_state_ep_b_k4 | conditional_state_ep_b_k6 |
| --- | ---: | ---: | ---: | ---: | ---: |
| full | 0.0000 | 0.4341 | 0.8682 | 0.6570 | 0.4850 |
| train | 0.0000 | 0.5402 | 1.0804 | 0.8291 | 0.6889 |
| validation | 0.0000 | 0.2295 | 0.4591 | 0.3496 | 0.0915 |
| recent | 0.0000 | 0.3145 | 0.6290 | 0.4456 | 0.2557 |
- fallback 频率：full=5658/309005 (1.83%); train=564/183498 (0.31%); validation=4528/52575 (8.61%); recent=566/72932 (0.78%)。

## beta/alpha（NW20）validation 分解

- 模型：日超额 = alpha + beta_excess × HS300 日收益，Bartlett Newey-West HAC lag=20。
- 选中 `conditional_state_ep_a_wmax1`：beta_excess=`-0.4793`，alpha_cum=`+3.27%`，beta_cum=`-9.25%`。
- 基线 `conditional_state_ep_a_wmax0`：beta_excess=`-0.5425`，alpha_cum=`+3.86%`，beta_cum=`-10.47%`。
- 变化：beta_excess `+0.0633`，alpha_cum `-0.59%`，beta_cum `+1.22%`。

## 分数诊断

- R578 conditional score 重建：null_mismatch=0，max_abs=0.0。
- A_wmax0 分数重建：null_mismatch=0，max_abs=0.0。
- A_wmax1 n_active=13 vs R636 conditional_ep：null_mismatch=0，max_abs=0.0。

## 标准验证

- `standard_validation.parameter_mc.status`：`complete`；grid_size=`4`。
- 真调 `select_standard_parameter` 诊断的 selected：`{'parameter': 'conditional_state_ep_b_k6', 'params': {'variant': 'conditional_state_ep_b_k6', 'scheme': 'B', 'w_max': 1.0, 'K': 6}, 'train': {'label': 'r643b_conditional_state_ep_b_k6_train_2x', 'window': 'train', 'cost': '2x', 'start': '2022-05-05', 'end': '2024-12-31', 'stats': {'total_return': 0.9033, 'annual_return': 0.2839, 'max_drawdown': -0.1153, 'sharpe': 1.61, 'sortino': 2.67, 'win_rate': 0.632, 'profit_factor': 2.13, 'n_trades': 125.0, 'avg_exposure': 0.9777, 'worst': -0.1241}, 'trade_count': 125, 'metrics': {'excess_hs300_annual': 0.28930388, 'excess_equal_weight_annual': 0.15785279, 'excess_sharpe': 1.64064544, 'downside_capture': -1.97524219, 'upside_capture': 3.05273779, 'strategy_vol_proxy': 0.1763354, 'returns_observations': 648, 'comparison': {'strategy_return': 0.9033, 'hs300_return': -0.01877682, 'equal_weight_hs300_return': 0.44556012, 'excess_hs300': 0.92207682, 'excess_equal_weight': 0.45773988, 'rolling_252d': {'window': 252, 'strategy': {'n': 396, 'p05': 0.10941766, 'p50': 0.20738208, 'p95': 0.4416842, 'mean': 0.2304175, 'positive_ratio': 1.0}, 'excess_hs300': {'n': 396, 'p05': 0.23920515, 'p50': 0.29989923, 'p95': 0.38156999, 'mean': 0.30170182, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2022', 'strategy_return': 0.13016292, 'hs300_return': -0.0345558, 'excess_hs300': 0.16471872}, {'year': '2023', 'strategy_return': 0.16284105, 'hs300_return': -0.11378245, 'excess_hs300': 0.2766235}, {'year': '2024', 'strategy_return': 0.44824338, 'hs300_return': 0.14683324, 'excess_hs300': 0.30141014}], 'curve_sha256': 'f299710d970615a3ab05f2788c0af34888c1a8b54a0bce98a26a081986ab1f96', 'returns_observations': 648}}}, 'validation': {'label': 'r643b_conditional_state_ep_b_k6_validation_2x', 'window': 'validation', 'cost': '2x', 'start': '2025-01-01', 'end': '2025-10-13', 'stats': {'total_return': 0.1695, 'annual_return': 0.2363, 'max_drawdown': -0.0489, 'sharpe': 1.92, 'sortino': 2.82, 'win_rate': 0.6829, 'profit_factor': 2.38, 'n_trades': 41.0, 'avg_exposure': 0.9739, 'worst': -0.0823}, 'trade_count': 41, 'metrics': {'excess_hs300_annual': 0.00273556, 'excess_equal_weight_annual': -0.13978727, 'excess_sharpe': 0.02222716, 'downside_capture': None, 'upside_capture': 0.95950268, 'strategy_vol_proxy': 0.12307292, 'returns_observations': 185, 'comparison': {'strategy_return': 0.1695, 'hs300_return': 0.16749248, 'equal_weight_hs300_return': 0.2741509, 'excess_hs300': 0.00200752, 'excess_equal_weight': -0.1046509, 'rolling_252d': {'window': 252, 'count': 0}, 'yearly': [{'year': '2025', 'strategy_return': 0.16947834, 'hs300_return': 0.17663144, 'excess_hs300': -0.0071531}], 'curve_sha256': 'a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df', 'returns_observations': 185}}}, 'recent': {'2x': {'label': 'r643b_conditional_state_ep_b_k6_recent_2x', 'window': 'recent', 'cost': '2x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': 0.0013, 'annual_return': 0.0012, 'max_drawdown': -0.1432, 'sharpe': 0.07, 'sortino': 0.1, 'win_rate': 0.4615, 'profit_factor': 1.24, 'n_trades': 52.0, 'avg_exposure': 0.9802, 'worst': -0.1313}, 'trade_count': 52, 'metrics': {'excess_hs300_annual': 0.09314222, 'excess_equal_weight_annual': 0.01574565, 'excess_sharpe': 5.4332962, 'downside_capture': -0.31584521, 'upside_capture': -0.18585949, 'strategy_vol_proxy': 0.01714286, 'returns_observations': 257, 'comparison': {'strategy_return': 0.0013, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0950755, 'excess_equal_weight': 0.01606056, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.00210695, 'p50': 0.0054251, 'p95': 0.01062942, 'mean': 0.00476904, 'positive_ratio': 0.8}, 'excess_hs300': {'n': 5, 'p05': 0.10572401, 'p50': 0.1233089, 'p95': 0.13532601, 'mean': 0.12087575, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.03282863, 'hs300_return': 0.17663144, 'excess_hs300': -0.20946007}, {'year': '2026', 'strategy_return': 0.03523657, 'hs300_return': -0.11156278, 'excess_hs300': 0.14679935}], 'curve_sha256': 'b3ea726cfed47c426c6052313464399176025d3461c1e863b03fbeeb3540a362', 'returns_observations': 257}}}, '3x': {'label': 'r643b_conditional_state_ep_b_k6_recent_3x', 'window': 'recent', 'cost': '3x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': -0.0073, 'annual_return': -0.0072, 'max_drawdown': -0.1478, 'sharpe': 0.0, 'sortino': 0.0, 'win_rate': 0.4615, 'profit_factor': 1.19, 'n_trades': 52.0, 'avg_exposure': 0.9799, 'worst': -0.1325}, 'trade_count': 52, 'metrics': {'excess_hs300_annual': 0.08472378, 'excess_equal_weight_annual': 0.00731488, 'excess_sharpe': None, 'downside_capture': -0.24147713, 'upside_capture': -0.18893579, 'strategy_vol_proxy': None, 'returns_observations': 257, 'comparison': {'strategy_return': -0.0073, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0864755, 'excess_equal_weight': 0.00746056, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.00900282, 'p50': -0.00251764, 'p95': 0.0035689, 'mean': -0.0024413, 'positive_ratio': 0.4}, 'excess_hs300': {'n': 5, 'p05': 0.09830523, 'p50': 0.1163052, 'p95': 0.1284044, 'mean': 0.1136654, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.033372, 'hs300_return': 0.17663144, 'excess_hs300': -0.21000344}, {'year': '2026', 'strategy_return': 0.02693986, 'hs300_return': -0.11156278, 'excess_hs300': 0.13850264}], 'curve_sha256': 'f9530c8a74688e6e1572889f69ad6a821f8898d720bd48398ff66edc1708a5cd', 'returns_observations': 257}}}}, 'eligible': True}`（diagnostic only，不替代冻结的 train-excess-Sharpe 主选择）。
- bootstrap：moving_block_bootstrap，block_size=`20`，paths=`2000`。

## 已知限制

- R643B 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。
- R578 的真实 conditional 语义是逐核心因子的二元选择门控，不是对 core_score 的标量乘数：support = sum(pair votes with null state=0)/该因子 pair 数，support>=0.5 的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。
- EP 权重 w_t = f(n_active)：方案 A 线性缩放 w_t = w_max × n_active/13（w_max∈{1,2}）；方案 B 阈值开关 n_active>=K 时 w_t=w_max=1（K∈{4,6}）；所有方案 fallback 期（n_active<2）w_t=0，EP 完全退出，composite 退化为纯 13 核心（= R630 conditional_equal）。active 期 = (Σ_active core_rank + w_t × ep_rank)/(n_active + w_t)；EP rank 为 null 时分子与分母同时跳过。
- EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., definition fingerprint=sha256:93f5f75c..., direction=high/sign=+1；不重新定向或调参。
- A_wmax0（w_t 恒 0）结构对照必须与 R630 conditional_equal 的 9 个 run 逐位一致（stats/trade_count/metrics/relative_metrics）；A_wmax1 在 n_active=13 的日子必须与 R636 conditional_ep（w=1）的 score 逐位一致（分数级抽样核对）；任一不一致即 fail-closed，不发布权重结论。
- static13_control 直接采用 R630 static_equal 已发布 9 run（result sha256 76dcd7b4...），并与 R636 已验证的 static13_control 9 run 逐位交叉核对；本 runner 不重跑 static13 控制，以保持 45 run 冻结设计。
- 所有 45 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- 变体网格是预注册参数搜索：train 选参、validation 确认、recent/full 只披露；BH-FDR 是 train 超额显著性的多重比较诊断，不是选参过滤条件。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。

## 负知识与结论

- selected conditional_state_ep_a_wmax1 rejected: recent_beats_static_control=+6.75% vs +7.21% (spread -0.46%) (FAIL by -0.0046)
- selected conditional_state_ep_a_wmax1 rejected: validation_excess_noise_floor=-4.21% (FAIL by -0.0221)
- A_wmax0 control matched R630 conditional_equal 9/9: True
- A_wmax1 n_active=13 matched R636 conditional_ep score: True
- mirror static13_control full_beats_conditional_state_ep_a_wmax1_control: fail; FAIL
- mirror static13_control validation_beats_conditional_state_ep_a_wmax1_control: fail; FAIL
- mirror static13_control validation_excess_noise_floor: fail; FAIL

- 综合结论：`rejected`。这是固定当前成分池上的历史诊断；不构成 active、订单、纸面目标或生产准入。

生成时间：`2026-12-08T08:56:55+08:00`
