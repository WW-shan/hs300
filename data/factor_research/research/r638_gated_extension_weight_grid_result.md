# R638 — 常开新因子的门控权重网格（EP，w）

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`。

## 结论摘要

- 固定池直接复用 R630：283 只；symbol hash `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`。
- w=0 对照 R630 conditional_equal 9 run 逐位一致：`True`（mismatches=[]）。
- w=1.0 对照 R636 conditional_ep 9 run 逐位一致：`True`（mismatches=[]）。
- R630 static13 control 9 run 与 R636 已验证 static13_control 交叉核对：`True`。
- train 2x excess Sharpe 选中的 w：`0.25`；validation excess = `-6.95%`，距 -2% 底线 `-4.95%`。
- 选中 w 的 14 条 gate：通过 `12` / 失败 `2`；结论 `selected_weight_rejected`。
- 与 R630 conditional_equal 的 validation 差：`-1.88%`；与 R635 EP：`+3.96%`；与 R636 conditional_ep：`+3.72%`。

## 结构校验（两项必须先过）

| check | pass | compared runs | mismatches |
| --- | --- | ---: | --- |
| w=0 vs R630 conditional_equal | True | 9 | [] |
| w=1.0 vs R636 conditional_ep | True | 9 | [] |
| R630 static vs R636 static13_control | True | 9 | [] |

## w × 窗口 × 成本数字

| variant | w | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_hs300_recent | validation_excess_hs300_annual | excess_sharpe | downside_capture | upside_capture |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_ep_w0 | 0 | full | 2x | +84.90% | +15.22% | +1.0500 | -15.07% | +14.87% | null | null | +1.0257 | -0.8620 | +1.4484 |
| conditional_ep_w0 | 0 | full | 3x | +79.18% | +14.39% | +1.0000 | -15.66% | +14.03% | null | null | +0.9747 | -0.7890 | +1.3973 |
| conditional_ep_w0 | 0 | full | 5x | +68.82% | +12.83% | +0.9100 | -16.56% | +12.45% | null | null | +0.8827 | -0.6495 | +1.3017 |
| conditional_ep_w0 | 0 | train | 2x | +73.40% | +23.83% | +1.4300 | -10.32% | +24.39% | null | null | +1.4636 | -1.4089 | +2.8714 |
| conditional_ep_w0 | 0 | train | 3x | +70.41% | +22.99% | +1.3900 | -10.39% | +23.56% | null | null | +1.4244 | -1.3319 | +2.8038 |
| conditional_ep_w0 | 0 | validation | 2x | +13.00% | +18.01% | +1.5300 | -5.50% | -5.07% | null | null | -0.4309 | null | +0.7360 |
| conditional_ep_w0 | 0 | validation | 3x | +12.37% | +17.11% | +1.4700 | -5.61% | -5.92% | null | null | -0.5084 | null | +0.7001 |
| conditional_ep_w0 | 0 | recent | 2x | -2.33% | -2.28% | -0.1300 | -17.43% | +6.91% | null | null | null | -0.0884 | -0.1859 |
| conditional_ep_w0 | 0 | recent | 3x | -3.03% | -2.97% | -0.1900 | -17.74% | +6.22% | null | null | null | -0.0280 | -0.1889 |
| conditional_ep_w0_25 | 0.25 | full | 2x | +85.72% | +15.34% | +1.0300 | -16.32% | +14.99% | null | null | +1.0062 | -0.9275 | +1.4688 |
| conditional_ep_w0_25 | 0.25 | full | 3x | +80.29% | +14.56% | +0.9900 | -16.68% | +14.19% | null | null | +0.9649 | -0.8598 | +1.4170 |
| conditional_ep_w0_25 | 0.25 | full | 5x | +70.02% | +13.02% | +0.9000 | -17.58% | +12.63% | null | null | +0.8732 | -0.7233 | +1.3215 |
| conditional_ep_w0_25 | 0.25 | train | 2x | +85.25% | +27.05% | +1.5700 | -10.50% | +27.59% | null | null | +1.6016 | -1.6336 | +3.2266 |
| conditional_ep_w0_25 | 0.25 | train | 3x | +81.77% | +26.12% | +1.5300 | -10.73% | +26.67% | null | null | +1.5620 | -1.5507 | +3.1468 |
| conditional_ep_w0_25 | 0.25 | validation | 2x | +11.60% | +16.03% | +1.3700 | -7.03% | -6.95% | null | null | -0.5938 | null | +0.6568 |
| conditional_ep_w0_25 | 0.25 | validation | 3x | +10.97% | +15.15% | +1.3000 | -7.15% | -7.79% | null | null | -0.6684 | null | +0.6211 |
| conditional_ep_w0_25 | 0.25 | recent | 2x | -4.33% | -4.23% | -0.3000 | -17.62% | +4.95% | null | null | null | +0.0185 | -0.2339 |
| conditional_ep_w0_25 | 0.25 | recent | 3x | -4.96% | -4.85% | -0.3600 | -17.86% | +4.33% | null | null | null | +0.0726 | -0.2370 |
| conditional_ep_w0_5 | 0.5 | full | 2x | +64.21% | +12.11% | +0.8400 | -23.96% | +11.72% | null | null | +0.8128 | -0.8088 | +1.0842 |
| conditional_ep_w0_5 | 0.5 | full | 3x | +59.50% | +11.36% | +0.8000 | -24.37% | +10.96% | null | null | +0.7717 | -0.7408 | +1.0378 |
| conditional_ep_w0_5 | 0.5 | full | 5x | +50.75% | +9.93% | +0.7100 | -25.25% | +9.50% | null | null | +0.6792 | -0.6137 | +0.9470 |
| conditional_ep_w0_5 | 0.5 | train | 2x | +70.61% | +23.05% | +1.3600 | -10.51% | +23.62% | null | null | +1.3934 | -1.6841 | +2.3902 |
| conditional_ep_w0_5 | 0.5 | train | 3x | +67.53% | +22.18% | +1.3200 | -10.65% | +22.75% | null | null | +1.3541 | -1.6041 | +2.3189 |
| conditional_ep_w0_5 | 0.5 | validation | 2x | +9.98% | +13.75% | +1.1300 | -5.15% | -9.11% | null | null | -0.7484 | null | +0.5648 |
| conditional_ep_w0_5 | 0.5 | validation | 3x | +9.37% | +12.90% | +1.0700 | -5.25% | -9.92% | null | null | -0.8224 | null | +0.5305 |
| conditional_ep_w0_5 | 0.5 | recent | 2x | -2.68% | -2.62% | -0.1600 | -17.04% | +6.56% | null | null | null | -0.1356 | -0.2339 |
| conditional_ep_w0_5 | 0.5 | recent | 3x | -3.32% | -3.24% | -0.2200 | -17.32% | +5.94% | null | null | null | -0.0810 | -0.2370 |
| conditional_ep_w1_0 | 1 | full | 2x | +100.63% | +17.41% | +1.1200 | -14.85% | +17.08% | null | null | +1.0989 | -0.6894 | +1.8557 |
| conditional_ep_w1_0 | 1 | full | 3x | +95.03% | +16.65% | +1.0800 | -15.18% | +16.31% | null | null | +1.0579 | -0.6259 | +1.8050 |
| conditional_ep_w1_0 | 1 | full | 5x | +84.31% | +15.14% | +0.9900 | -15.86% | +14.78% | null | null | +0.9665 | -0.5004 | +1.7041 |
| conditional_ep_w1_0 | 1 | train | 2x | +58.87% | +19.69% | +1.1700 | -12.45% | +20.27% | null | null | +1.2046 | -1.1026 | +2.4351 |
| conditional_ep_w1_0 | 1 | train | 3x | +56.15% | +18.89% | +1.1300 | -12.67% | +19.48% | null | null | +1.1651 | -1.0285 | +2.3700 |
| conditional_ep_w1_0 | 1 | validation | 2x | +8.80% | +12.11% | +1.0500 | -7.08% | -10.67% | null | null | -0.9251 | null | +0.4984 |
| conditional_ep_w1_0 | 1 | validation | 3x | +8.23% | +11.32% | +0.9900 | -7.18% | -11.42% | null | null | -0.9989 | null | +0.4662 |
| conditional_ep_w1_0 | 1 | recent | 2x | -4.11% | -4.01% | -0.2800 | -16.49% | +5.16% | null | null | null | -0.0847 | -0.2833 |
| conditional_ep_w1_0 | 1 | recent | 3x | -4.85% | -4.74% | -0.3400 | -16.76% | +4.44% | null | null | null | -0.0199 | -0.2864 |
| conditional_ep_w2_0 | 2 | full | 2x | +68.45% | +12.78% | +0.8600 | -17.58% | +12.39% | null | null | +0.8336 | -0.7586 | +1.1572 |
| conditional_ep_w2_0 | 2 | full | 3x | +63.79% | +12.05% | +0.8200 | -18.05% | +11.65% | null | null | +0.7929 | -0.6965 | +1.1102 |
| conditional_ep_w2_0 | 2 | full | 5x | +54.91% | +10.62% | +0.7300 | -18.92% | +10.20% | null | null | +0.7012 | -0.5715 | +1.0190 |
| conditional_ep_w2_0 | 2 | train | 2x | +56.91% | +19.12% | +1.1300 | -12.98% | +19.70% | null | null | +1.1643 | -1.2888 | +2.1085 |
| conditional_ep_w2_0 | 2 | train | 3x | +54.34% | +18.36% | +1.0900 | -13.18% | +18.94% | null | null | +1.1246 | -1.2183 | +2.0464 |
| conditional_ep_w2_0 | 2 | validation | 2x | +14.24% | +19.77% | +1.4400 | -6.21% | -3.40% | null | null | -0.2478 | null | +0.8062 |
| conditional_ep_w2_0 | 2 | validation | 3x | +13.58% | +18.84% | +1.3800 | -6.22% | -4.29% | null | null | -0.3144 | null | +0.7691 |
| conditional_ep_w2_0 | 2 | recent | 2x | -6.28% | -6.13% | -0.4500 | -17.26% | +3.04% | null | null | null | +0.2437 | -0.2070 |
| conditional_ep_w2_0 | 2 | recent | 3x | -6.93% | -6.78% | -0.5000 | -17.57% | +2.40% | null | null | null | +0.3000 | -0.2101 |

## train 选 w 与 BH-FDR

选择规则（冻结）：train 2x `excess_sharpe` 降序，并列取 train 2x `excess_hs300_annual` 高者，最后按网格顺序。validation/recent/full 不参与选参。

| w | train excess Sharpe | train annual excess | validation excess | full excess | recent excess | NW p | BH q | q<=0.20 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0.25 | +1.6016 | +27.59% | -6.95% | +14.99% | +4.95% | +0.186388 | +0.745553 | False |
| 0.5 | +1.3934 | +23.62% | -9.11% | +11.72% | +6.56% | +0.564215 | +0.800339 | False |
| 1 | +1.2046 | +20.27% | -10.67% | +17.08% | +5.16% | +0.800339 | +0.800339 | False |
| 2 | +1.1643 | +19.70% | -3.40% | +12.39% | +3.04% | +0.771213 | +0.800339 | False |

- BH-FDR family size：`4`；方法 `newey_west_lag20_one_sided_positive_then_benjamini_hochberg`；q<=0.20 的 w：`[]`。
- 选中 w：`0.25`（`conditional_ep_w0_25`）。
- validation 确认：`-6.95%`；beats R630 conditional `False`；beats R635 EP `True`；beats R636 conditional_ep `True`；meets -2% `False`。

## 选中 w 的 14 条 gate

| # | check | display | threshold | pass | gap |
| ---: | --- | --- | ---: | --- | --- |
| 1 | downside_capture_max | -0.9275 | 1.0 | True | PASS by +1.9275 |
| 2 | excess_sharpe_min | +1.0062 | 0.4 | True | PASS by +0.6062 |
| 3 | formal_evidence_all_passed | true | True | True | PASS |
| 4 | full_beats_static_control | +14.99% vs +14.93% (spread +0.06%) | 0.0 | True | PASS by +0.0006 |
| 5 | full_excess_annual_min | +14.99% | 0.08 | True | PASS by +0.0699 |
| 6 | no_leverage_max_exposure | 0.9868 | 1.0 | True | PASS by +0.0132 |
| 7 | primary_core_excess | true | True | True | PASS |
| 8 | primary_symmetric_capture_diagnostic | true | True | True | PASS |
| 9 | recent_beats_static_control | +4.95% vs +7.21% (spread -2.26%) | 0.0 | False | FAIL by -0.0226 |
| 10 | recent_excess_annual_positive | +4.95% | 0.0 | True | PASS by +0.0495 |
| 11 | stress_3x_excess_annual_min | +14.19% | 0.06 | True | PASS by +0.0819 |
| 12 | upside_capture_min_defensive | +1.4688 | 0.0 | True | PASS by +1.4688 |
| 13 | validation_beats_static_control | -6.95% vs -14.35% (spread +7.40%) | 0.0 | True | PASS by +0.0740 |
| 14 | validation_excess_noise_floor | -6.95% | -0.02 | False | FAIL by -0.0495 |

- failed：`['recent_beats_static_control', 'validation_excess_noise_floor']`

## 四方对照（2x 基础成本）

| 项目 | full excess | validation excess | recent excess | validation 距 -2% 底线 | excess Sharpe | downside capture | upside capture |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R630 static13 | +14.93% | -14.35% | +7.21% | -12.35% | +1.0547 | -1.2910 | +1.0898 |
| R630 conditional_equal | +14.87% | -5.07% | +6.91% | -3.07% | +1.0257 | -0.8620 | +1.4484 |
| R635 static13+EP | +15.97% | -10.91% | +6.62% | -8.91% | +1.0771 | -1.3494 | +1.2335 |
| R636 conditional_ep | +17.08% | -10.67% | +5.16% | -8.67% | +1.0989 | -0.6894 | +1.8557 |
| R638 selected conditional_ep_w0_25 | +14.99% | -6.95% | +4.95% | -4.95% | +1.0062 | -0.9275 | +1.4688 |

## 分数诊断

- R578 conditional score 重建：null_mismatch=0，max_abs=0.0。
- w=0 分数重建：null_mismatch=0，max_abs=0.0。
- fallback 频率：full=5658/309005 (1.83%); train=564/183498 (0.31%); validation=4528/52575 (8.61%); recent=566/72932 (0.78%)。

## 标准验证

- `standard_validation.parameter_mc.status`：`complete`；grid_size=`4`。
- 真调 `select_standard_parameter` 诊断的 selected：`{'parameter': 'w=2', 'params': {'w': 2.0}, 'train': {'label': 'r638_conditional_ep_w2_0_train_2x', 'window': 'train', 'cost': '2x', 'start': '2022-05-05', 'end': '2024-12-31', 'stats': {'total_return': 0.5691, 'annual_return': 0.1912, 'max_drawdown': -0.1298, 'sharpe': 1.13, 'sortino': 1.78, 'win_rate': 0.6612, 'profit_factor': 1.37, 'n_trades': 121.0, 'avg_exposure': 0.9802, 'worst': -0.1241}, 'trade_count': 121, 'metrics': {'excess_hs300_annual': 0.19700351, 'excess_equal_weight_annual': 0.04634114, 'excess_sharpe': 1.16429902, 'downside_capture': -1.28879476, 'upside_capture': 2.10845364, 'strategy_vol_proxy': 0.16920354, 'returns_observations': 648, 'comparison': {'strategy_return': 0.5691, 'hs300_return': -0.01877682, 'equal_weight_hs300_return': 0.44556012, 'excess_hs300': 0.58787682, 'excess_equal_weight': 0.12353988, 'rolling_252d': {'window': 252, 'strategy': {'n': 396, 'p05': 0.01697098, 'p50': 0.19620727, 'p95': 0.26947031, 'mean': 0.16995276, 'positive_ratio': 0.964646}, 'excess_hs300': {'n': 396, 'p05': 0.12393463, 'p50': 0.24855584, 'p95': 0.36905495, 'mean': 0.24123708, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2022', 'strategy_return': 0.04900033, 'hs300_return': -0.0345558, 'excess_hs300': 0.08355613}, {'year': '2023', 'strategy_return': 0.14217723, 'hs300_return': -0.11378245, 'excess_hs300': 0.25595968}, {'year': '2024', 'strategy_return': 0.30959108, 'hs300_return': 0.14683324, 'excess_hs300': 0.16275784}], 'curve_sha256': '334f07fa545d20933994c6e9cf5c3ab83c9ee53aaf33bd3e403012d36996670f', 'returns_observations': 648}}}, 'validation': {'label': 'r638_conditional_ep_w2_0_validation_2x', 'window': 'validation', 'cost': '2x', 'start': '2025-01-01', 'end': '2025-10-13', 'stats': {'total_return': 0.1424, 'annual_return': 0.1977, 'max_drawdown': -0.0621, 'sharpe': 1.44, 'sortino': 1.95, 'win_rate': 0.55, 'profit_factor': 2.28, 'n_trades': 40.0, 'avg_exposure': 0.9797, 'worst': -0.1432}, 'trade_count': 40, 'metrics': {'excess_hs300_annual': -0.03402388, 'excess_equal_weight_annual': -0.17505757, 'excess_sharpe': -0.24782191, 'downside_capture': None, 'upside_capture': 0.80622515, 'strategy_vol_proxy': 0.13729167, 'returns_observations': 185, 'comparison': {'strategy_return': 0.1424, 'hs300_return': 0.16749248, 'equal_weight_hs300_return': 0.2741509, 'excess_hs300': -0.02509248, 'excess_equal_weight': -0.1317509, 'rolling_252d': {'window': 252, 'count': 0}, 'yearly': [{'year': '2025', 'strategy_return': 0.14240471, 'hs300_return': 0.17663144, 'excess_hs300': -0.03422673}], 'curve_sha256': '25ce7f906a7fd66a3a9b618424c4fd6a1844e99ab834fd722175188117323be6', 'returns_observations': 185}}}, 'recent': {'2x': {'label': 'r638_conditional_ep_w2_0_recent_2x', 'window': 'recent', 'cost': '2x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': -0.0628, 'annual_return': -0.0613, 'max_drawdown': -0.1726, 'sharpe': -0.45, 'sortino': -0.62, 'win_rate': 0.4, 'profit_factor': 1.03, 'n_trades': 50.0, 'avg_exposure': 0.9797, 'worst': -0.1313}, 'trade_count': 50, 'metrics': {'excess_hs300_annual': 0.03036381, 'excess_equal_weight_annual': -0.0471272, 'excess_sharpe': None, 'downside_capture': 0.24372421, 'upside_capture': -0.20700341, 'strategy_vol_proxy': None, 'returns_observations': 257, 'comparison': {'strategy_return': -0.0628, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0309755, 'excess_equal_weight': -0.04803944, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.07563952, 'p50': -0.06172278, 'p95': -0.05779708, 'mean': -0.06559658, 'positive_ratio': 0.0}, 'excess_hs300': {'n': 5, 'p05': 0.03993797, 'p50': 0.05392963, 'p95': 0.0590032, 'mean': 0.05051013, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.03656331, 'hs300_return': 0.17663144, 'excess_hs300': -0.21319475}, {'year': '2026', 'strategy_return': -0.02719055, 'hs300_return': -0.11156278, 'excess_hs300': 0.08437223}], 'curve_sha256': '185387b0f14b51291f02c9d41222a8e0a188a2db3ddbecaee8530027516691b5', 'returns_observations': 257}}}, '3x': {'label': 'r638_conditional_ep_w2_0_recent_3x', 'window': 'recent', 'cost': '3x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': -0.0693, 'annual_return': -0.0678, 'max_drawdown': -0.1757, 'sharpe': -0.5, 'sortino': -0.69, 'win_rate': 0.4, 'profit_factor': 0.99, 'n_trades': 50.0, 'avg_exposure': 0.9802, 'worst': -0.1325}, 'trade_count': 50, 'metrics': {'excess_hs300_annual': 0.02399366, 'excess_equal_weight_annual': -0.05350727, 'excess_sharpe': None, 'downside_capture': 0.29999728, 'upside_capture': -0.21012261, 'strategy_vol_proxy': None, 'returns_observations': 257, 'comparison': {'strategy_return': -0.0693, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0244755, 'excess_equal_weight': -0.05453944, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.08087994, 'p50': -0.06767461, 'p95': -0.06311761, 'mean': -0.07101217, 'positive_ratio': 0.0}, 'excess_hs300': {'n': 5, 'p05': 0.03449297, 'p50': 0.04860017, 'p95': 0.05376526, 'mean': 0.04509454, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.03711426, 'hs300_return': 0.17663144, 'excess_hs300': -0.2137457}, {'year': '2026', 'strategy_return': -0.03346853, 'hs300_return': -0.11156278, 'excess_hs300': 0.07809425}], 'curve_sha256': 'ad7e54522337e4901fe5603d9eb0c672933965e91c15de18e1dea05927b7f93b', 'returns_observations': 257}}}}, 'eligible': True}`（diagnostic only，不替代冻结的 train-excess-Sharpe 主选择）。
- bootstrap：moving_block_bootstrap，block_size=`20`，paths=`2000`。

## 已知限制

- R638 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。
- R578 的真实 conditional 语义是逐核心因子的二元选择门控，不是对 core_score 的标量乘数：support = sum(pair votes with null state=0)/该因子 pair 数，support>=0.5 的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。
- 新因子 EP 没有 R577A/R578 confirmed pair，不参与门控投票；本研究的显式冻结注入方式是 EP 以固定权重 w 常开进入底层 composite。active 期 = (Σ_active core_rank + w × ep_rank)/(n_active + w)，fallback 期 = (Σ_13 core_rank + w × ep_rank)/(13 + w)；EP rank 为 null 时分子与分母同时跳过。
- EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., definition fingerprint=sha256:93f5f75c..., direction=high/sign=+1；不重新定向或调参。
- w=0 结构对照必须与 R630 conditional_equal 的 9 个 run 逐位一致（stats/trade_count/metrics/relative_metrics）；w=1.0 必须与 R636 conditional_ep 的 9 个 run 逐位一致；任一不一致即 fail-closed，不发布权重结论。
- static13_control 直接采用 R630 static_equal 已发布 9 run（result sha256 76dcd7b4...），并与 R636 已验证的 static13_control 9 run 逐位交叉核对；本 runner 不重跑 static13 控制，以保持 45 run 冻结设计。
- 所有 45 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- w 网格是预注册参数搜索：train 选参、validation 确认、recent/full 只披露；BH-FDR 是 train 超额显著性的多重比较诊断，不是选参过滤条件。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。

## 负知识与结论

- selected w=0.25 rejected: recent_beats_static_control=+4.95% vs +7.21% (spread -2.26%) (FAIL by -0.0226)
- selected w=0.25 rejected: validation_excess_noise_floor=-6.95% (FAIL by -0.0495)
- w=0 control matched R630 conditional_equal 9/9: True
- w=1.0 matched R636 conditional_ep 9/9: True

- 综合结论：`rejected`。这是固定当前成分池上的历史诊断；不构成 active、订单、纸面目标或生产准入。

生成时间：`2026-12-08T07:19:09+08:00`
