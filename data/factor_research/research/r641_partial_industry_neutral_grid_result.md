# R641 — 部分行业中性化强度网格（alpha-beta 权衡曲线）

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`；research_gate_conclusion=`selected_lambda_rejected_on_fixed_current_universe`。

## 结论摘要

- 固定池：当前 300 只 → 有 kline 行 297 只 → 覆盖 ≥95% 入选 283 只；剔除 17 只。
- 结构校验：λ=0 对 R630 static_equal `True`（9 run）；λ=1 对 R639 static13_industry_neutral `True`（9 run）。
- score 结构校验：λ=0 vs R630 core_score sha256=`6ecb49d01c538f5b9551ba444d55879966c4916d3265ddc3d3d9cc8c3c9e9393`；λ=1 vs R639 行业中性 score sha256=`d4066ef045d2eb0fd329cb3480f18fc8505ad455acb411f7712acc003af5ed92`。
- train 选中 λ=`0.25`（lambda=0.25）：train 2x excess Sharpe `+1.6127`，train annual excess `+27.21%`。
- selected λ 14 gate：12 通过 / 2 失败；失败条目：`validation_beats_static13_control`, `validation_excess_noise_floor`。
- selected λ validation 2x 年化超额 `-17.80%` vs static13_control `-14.35%`，净超额改善 `-3.45%`；vs R639 行业中性 `-2.96%`。
- alpha-beta 权衡曲线：grid 中 validation 净超额改善的 λ：[0.5, 0.75]

## 冻结口径

- λ 网格：[0.25, 0.5, 0.75]；λ=0 为 R630 static_equal 结构对照，λ=1 为 R639 static13_industry_neutral 结构对照；3 λ × 9 run + 18 对照 = 45 run。
- 固定池 symbols `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`；coverage table `258b1db360b292031933b0cec9539cfc42b8ec2074f1936884619b16abbfe3af`；exclusion table `102b33b10e37df346280f8aacd8e15e4775fcf00b85ef599e92ce826f2b90210`。
- prepared matrix：full dates=1169，train=725，validation=265，recent=338。
- industry_history sha256 `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f`；行业 bucket <5 回退全池。

## 方法

- 每个因子逐日计算方向调整后的全池 rank percentile 与行业内 rank percentile；
- 混合：`(1-λ) × 全池 rank + λ × 行业内 rank`；行业内有效标的数 <5 或行业为空时回退全池 rank；
- 13 因子混合 rank 等权 `mean_horizontal ×100`；λ=0/1 必须分别复刻 R630/R639 的 score 与 9 run。
- score 覆盖（全区间）：λ=0: 309005/309005, λ=0.25: 309005/309005, λ=0.5: 309005/309005, λ=0.75: 309005/309005, λ=1: 309005/309005。

## 结构校验（端点逐位一致）

| 端点 | 参照 | compared runs | pass | mismatches | score sha256 |
| --- | --- | ---: | --- | --- | --- |
| λ=0 | R630 static_equal | 9 | True | [] | `6ecb49d01c538f5b9551ba444d55879966c4916d3265ddc3d3d9cc8c3c9e9393` |
| λ=1 | R639 static13_industry_neutral | 9 | True | [] | `d4066ef045d2eb0fd329cb3480f18fc8505ad455acb411f7712acc003af5ed92` |

## train 选 λ 与 BH-FDR

| parameter | train excess Sharpe | train annual excess | validation annual excess | full 2x annual excess | recent 2x annual excess | NW p | BH q | q<=0.20 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| lambda=0.25 | +1.6127 | +27.21% | -17.80% | +15.58% | +8.46% | +0.4187 | +0.8718 | False |
| lambda=0.5 | +1.3355 | +21.54% | -13.67% | +10.00% | +9.13% | +0.8713 | +0.8718 | False |
| lambda=0.75 | +1.1750 | +19.54% | -14.23% | +9.39% | +18.40% | +0.8718 | +0.8718 | False |
- 选择规则：train 2x `excess_sharpe` 降序；并列取 train `excess_hs300_annual` 高者；再并列取 grid order 升序。最终选择 `lambda=0.25`。
- BH-FDR family size=`3`，方法 `newey_west_lag20_one_sided_positive_then_benjamini_hochberg`，q<=0.20 的 λ：`[]`。BH-FDR 只作诊断，不作选参过滤。
- 真调 `select_standard_parameter` 的诊断选中值：`lambda=0.5`；该诊断不替代冻结的 train-excess-Sharpe 主选择。

## alpha-beta 权衡曲线（validation，2x，NW20）

| λ | validation excess | Δ vs static13_control | beta_excess | alpha_cum | beta share | L1 weight distance | 电子 Wp | 有色 Wp | 通信 Wp |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | -14.35% | +0.00% | -0.4506 | -2.66% | +73.50% | +0.8323 | +0.00% | +0.00% | +6.35% |
| 0.25 | -17.80% | -3.45% | -0.4581 | -5.09% | +59.60% | +0.8041 | +0.00% | +0.00% | +9.91% |
| 0.5 | -13.67% | +0.68% | -0.3769 | -3.34% | +64.87% | +0.6741 | +3.35% | +0.00% | +9.86% |
| 0.75 | -14.23% | +0.12% | -0.3001 | -4.91% | +50.05% | +0.5639 | +6.92% | +3.45% | +6.02% |
| 1 | -14.83% | -0.48% | -0.2059 | -6.70% | +33.49% | +0.7020 | +10.33% | +3.34% | +8.91% |

- 回答：grid 中 validation 净超额改善的 λ：[0.5, 0.75]。
- static13_control validation excess = -14.35%；R639 industry neutral validation excess = -14.83%。

## Gate 判定（selected λ=0.25，primary 14 条）

结论：`FAIL`；失败：validation_beats_static13_control, validation_excess_noise_floor。

| check | value | threshold | pass | gap |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -1.2765 | 1.0 | True | PASS by +2.2765 |
| excess_sharpe_min | +1.0663 | 0.4 | True | PASS by +0.6663 |
| formal_evidence_all_passed | true | True | True | PASS |
| full_beats_static13_control | +15.58% vs +14.93% (spread +0.65%) | 0.0 | True | PASS by +0.0065 |
| full_excess_annual_min | +15.58% | 0.08 | True | PASS by +0.0758 |
| no_leverage_max_exposure | 0.9859 | 1.0 | True | PASS by +0.0141 |
| primary_core_excess | true | True | True | PASS |
| primary_symmetric_capture_diagnostic | true | True | True | PASS |
| recent_beats_static13_control | +8.46% vs +7.21% (spread +1.25%) | 0.0 | True | PASS by +0.0125 |
| recent_excess_annual_positive | +8.46% | 0.0 | True | PASS by +0.0846 |
| stress_3x_excess_annual_min | +14.85% | 0.06 | True | PASS by +0.0885 |
| upside_capture_min_defensive | +1.1902 | 0.0 | True | PASS by +1.1902 |
| validation_beats_static13_control | -17.80% vs -14.35% (spread -3.45%) | 0.0 | False | FAIL by -0.0345 |
| validation_excess_noise_floor | -17.80% | -0.02 | False | FAIL by -0.1580 |

### Mirror（static13_control 作 primary，selected λ 作 control；仅披露）

- pass=`False`；失败：full_beats_neutralized_control, recent_beats_neutralized_control, validation_excess_noise_floor；research_gate_conclusion=`static13_control_rejected_on_fixed_current_universe`。

## 3 λ × 窗口 × 成本（27 run）

| λ | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_sharpe | trades |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.25 | full | 2x | +89.88% | +15.93% | +1.0900 | -17.70% | +15.58% | +1.0663 | 197 |
| 0.25 | full | 3x | +84.80% | +15.21% | +1.0500 | -18.06% | +14.85% | +1.0253 | 197 |
| 0.25 | full | 5x | +74.97% | +13.77% | +0.9600 | -18.71% | +13.39% | +0.9337 | 197 |
| 0.25 | train | 2x | +83.81% | +26.66% | +1.5800 | -11.54% | +27.21% | +1.6127 | 119 |
| 0.25 | train | 3x | +80.79% | +25.85% | +1.5400 | -11.54% | +26.40% | +1.5729 | 119 |
| 0.25 | validation | 2x | +3.35% | +4.57% | +0.4500 | -6.33% | -17.80% | -1.7523 | 40 |
| 0.25 | validation | 3x | +2.82% | +3.84% | +0.3900 | -6.34% | -18.48% | -1.8769 | 40 |
| 0.25 | recent | 2x | -0.74% | -0.72% | +0.0000 | -16.40% | +8.46% | null | 51 |
| 0.25 | recent | 3x | -1.47% | -1.43% | -0.0500 | -16.72% | +7.75% | null | 51 |
| 0.5 | full | 2x | +53.71% | +10.42% | +0.7600 | -18.71% | +10.00% | +0.7294 | 202 |
| 0.5 | full | 3x | +49.45% | +9.71% | +0.7200 | -19.09% | +9.28% | +0.6879 | 202 |
| 0.5 | full | 5x | +41.39% | +8.31% | +0.6300 | -20.69% | +7.86% | +0.5961 | 202 |
| 0.5 | train | 2x | +63.27% | +20.97% | +1.3000 | -10.58% | +21.54% | +1.3355 | 122 |
| 0.5 | train | 3x | +60.56% | +20.18% | +1.2600 | -10.60% | +20.76% | +1.2964 | 122 |
| 0.5 | validation | 2x | +6.52% | +8.94% | +0.7700 | -8.46% | -13.67% | -1.1774 | 40 |
| 0.5 | validation | 3x | +5.86% | +8.02% | +0.7000 | -8.47% | -14.53% | -1.2685 | 40 |
| 0.5 | recent | 2x | -0.06% | -0.06% | +0.0500 | -14.85% | +9.13% | null | 50 |
| 0.5 | recent | 3x | -0.75% | -0.73% | -0.0000 | -15.14% | +8.45% | null | 50 |
| 0.75 | full | 2x | +50.14% | +9.82% | +0.6900 | -15.02% | +9.39% | +0.6601 | 201 |
| 0.75 | full | 3x | +45.97% | +9.11% | +0.6500 | -15.22% | +8.67% | +0.6189 | 201 |
| 0.75 | full | 5x | +38.10% | +7.73% | +0.5700 | -15.55% | +7.27% | +0.5359 | 201 |
| 0.75 | train | 2x | +56.37% | +18.96% | +1.1400 | -13.71% | +19.54% | +1.1750 | 120 |
| 0.75 | train | 3x | +53.85% | +18.21% | +1.1000 | -14.28% | +18.80% | +1.1355 | 120 |
| 0.75 | validation | 2x | +6.09% | +8.34% | +0.6700 | -9.20% | -14.23% | -1.1434 | 40 |
| 0.75 | validation | 3x | +5.52% | +7.55% | +0.6200 | -9.21% | -14.98% | -1.2299 | 40 |
| 0.75 | recent | 2x | +9.42% | +9.19% | +0.7600 | -14.93% | +18.40% | +1.5217 | 51 |
| 0.75 | recent | 3x | +8.66% | +8.45% | +0.7100 | -15.10% | +17.66% | +1.4836 | 51 |

## 与 R630 static_equal / R639 行业中性对照（2x）

| λ | window | actual excess | R630 static excess | Δ vs R630 | R639 neutral excess | Δ vs R639 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 0 | full | +14.93% | +14.93% | +0.00% | +8.86% | +6.07% |
| 0 | train | +26.62% | +26.62% | +0.00% | +9.71% | +16.91% |
| 0 | validation | -14.35% | -14.35% | +0.00% | -14.83% | +0.48% |
| 0 | recent | +7.21% | +7.21% | +0.00% | +35.03% | -27.82% |
| 0.25 | full | +15.58% | +14.93% | +0.65% | +8.86% | +6.72% |
| 0.25 | train | +27.21% | +26.62% | +0.60% | +9.71% | +17.51% |
| 0.25 | validation | -17.80% | -14.35% | -3.45% | -14.83% | -2.96% |
| 0.25 | recent | +8.46% | +7.21% | +1.25% | +35.03% | -26.57% |
| 0.5 | full | +10.00% | +14.93% | -4.93% | +8.86% | +1.14% |
| 0.5 | train | +21.54% | +26.62% | -5.07% | +9.71% | +11.84% |
| 0.5 | validation | -13.67% | -14.35% | +0.68% | -14.83% | +1.16% |
| 0.5 | recent | +9.13% | +7.21% | +1.92% | +35.03% | -25.90% |
| 0.75 | full | +9.39% | +14.93% | -5.54% | +8.86% | +0.53% |
| 0.75 | train | +19.54% | +26.62% | -7.07% | +9.71% | +9.84% |
| 0.75 | validation | -14.23% | -14.35% | +0.12% | -14.83% | +0.60% |
| 0.75 | recent | +18.40% | +7.21% | +11.19% | +35.03% | -16.63% |
| 1 | full | +8.86% | +14.93% | -6.07% | +8.86% | +0.00% |
| 1 | train | +9.71% | +26.62% | -16.91% | +9.71% | +0.00% |
| 1 | validation | -14.83% | -14.35% | -0.48% | -14.83% | +0.00% |
| 1 | recent | +35.03% | +7.21% | +27.82% | +35.03% | +0.00% |

## 标准验证（parameter MC）

- `standard_validation.parameter_mc.status`=`complete`；grid_size=`3`。
- selection_policy=`train_select_validation_confirm`；recent_used_for_selection=`False`。
- bootstrap：method=`moving_block_bootstrap`，block_size=`20`，paths=`2000`。
- artifacts：parameter_paths, parameter_pareto, parameter_bootstrap。

## 回测 run manifest

| λ | window | cost | run_id | manifest_sha256 |
| ---: | --- | --- | --- | --- |
| 0 | full | 2x | ec1919649b | 4c3e3a4c1c625301409a08520333fca10dc4e40e7960e511099d210a18461fed |
| 0 | full | 3x | 474a1064ae | 7c487f8cb87713ce7bf42677059d4f8cde6ec626197863989cbddac589a3099e |
| 0 | full | 5x | 069f926792 | 514e1b484947839c1c2731b735933a632c9e1482abf70a772b427ecc4ad7eb85 |
| 0 | train | 2x | a1d3bcad8c | 11ceee212c3ebfd967a684de566b7ee8fb520561064abb7afd522ebf9be48ad1 |
| 0 | train | 3x | 18fda607ad | 25f708f92e8f47341c338bc4892baff83094f94aa060cc18fbe1504f39eb3529 |
| 0 | validation | 2x | a1c7a95afa | 4dc749a02b22a49451324398cbc0fab0d45193bdfffcad966fb369eb11d4e8e4 |
| 0 | validation | 3x | 889c953c09 | 4c16887b67b55d616fd6573f1b14c7bf18f77d2aa72c7dd840dfe4e03303bb5b |
| 0 | recent | 2x | fe744681ff | e92b353050d65a63874ac4ef28545ec8d78dd954017f3b0f061aeac1f988d74b |
| 0 | recent | 3x | ae928c4c38 | 08e6aebf744c4dbe43fd09789d3d02620e0af86d02f99368d0d9c1d005a3166e |
| 0.25 | full | 2x | bb22e26cee | 30d5ee8d6b5c975e3c1bdad1228ccae092f370257a3aead75bf94264a860732b |
| 0.25 | full | 3x | f33f0ad538 | 1d08d1204f2b3c8b5f6d8b33342572b55d619674dc3866c25f1b397742910a24 |
| 0.25 | full | 5x | 87ade64fa5 | efe3a45e9368673c5bf89651e881224e0d2b07536e047aa2f774bdb3a3ca81a8 |
| 0.25 | train | 2x | 2dbeb88d26 | b070ac754d08da33a87dfd88ec3c7e95f7c91dc842a8a59e8babf3fbc9957837 |
| 0.25 | train | 3x | f03b5a1cc1 | 08aafefad167378e94b548b7d6e10b298331ef83b0f3eeb2d72ecfc0654b9c77 |
| 0.25 | validation | 2x | a02f75721c | d03e05566fa48a0ea4525aa0e54a14909b0e5b6f39ec60c9649f2ed296d4fee7 |
| 0.25 | validation | 3x | fceede910d | 5ecc5621d81ea0616734312d2c4407615066a369a351ffb11ca8c2fb7192fd24 |
| 0.25 | recent | 2x | e960708ed8 | ab429a489b5e2134dd99c2e205b0ed1c637383393abe75cde27d4bde173ff792 |
| 0.25 | recent | 3x | be0cd4bbf8 | 4c418fb7ab5fb43b8c0e7aed553581a753ce2e1c7e4d54ad45d6803db8d84a33 |
| 0.5 | full | 2x | 094aa10456 | aeeae63fb38e70fb748d3d4709ca214341e1c5c3e3044029ce8e8748de92b416 |
| 0.5 | full | 3x | 12634ac3ec | a171e6f17e094fecef9b2a244c87654cde1c435f4de368fbefdae8b03a52c8c7 |
| 0.5 | full | 5x | 2fa7aa89ad | 75602a59f8bdccf1e74502215e851efe713c67df41e893c161753323ad256216 |
| 0.5 | train | 2x | 919e3e7d3a | 884c58a9dc4aa04a11b612199ea21c61f00c32f5c699d7e1dc9f1d6f255578b6 |
| 0.5 | train | 3x | 782eff4ec2 | caf7efe27329a2eae4e92360f089a0bfe1c63120176260fc9e9760e5fa921dbe |
| 0.5 | validation | 2x | a7238801a2 | 4f57e42c52faf284d4b72f2d97050cdeb49797e1277366e7e2ad3d66c1d9cfea |
| 0.5 | validation | 3x | 65da3ef6a0 | a052995ad552c1be963905c89fdb35ef3b5b36d2718647fc7925a4b2ff2178ea |
| 0.5 | recent | 2x | 27fb578ffe | a3e0816dfa030851394a82765be7fdbbdd616c0147e802001ea22b6613c7195f |
| 0.5 | recent | 3x | 079feb531b | 3b772a151a14d69e15643c8ebbe1071720243a5ad13bf03ad7c405c689292c1f |
| 0.75 | full | 2x | fc94679f1e | 5f921c6076e028dcc5a24fca61d592a72c8edce1cb8db840747bc034503d1f15 |
| 0.75 | full | 3x | f5b98b87b9 | fdde89d2162fe7a205185fb9df5cedf44760b8bc2764937751ad9fce85182a51 |
| 0.75 | full | 5x | 437003929b | 86efa969c20033c9c3619e123990ab1d6fca098a574bde32e0f86a4b07c0d132 |
| 0.75 | train | 2x | f0f588e9e8 | 698413ad78268c5b4dee2ae2faa592fea87bd92b0f7f57b40ff6154ff922583f |
| 0.75 | train | 3x | d09f1c8d67 | 54eaaeb347c42b7c01dc2992d56fe2ef51e5c142df4c6fb93bde89984e63b21f |
| 0.75 | validation | 2x | 2c6a6d30db | 9da717d8c8afb9317f9eee8dd17be988b5b8cd249c045f421443586d9602b5fa |
| 0.75 | validation | 3x | 7fbd9bde5c | 54ecdeff6f40b4137549ad9fbbbb1d60037a8cc4b9f43462bb53b4cabf96685c |
| 0.75 | recent | 2x | 88a91a7136 | eb6141e0f2cc89b6930c2b226d3b413637a4493893a187b24454c5073c9dbf42 |
| 0.75 | recent | 3x | 757c68c6f6 | ba09c4d0961636fd26178ae417af537d35bede68f9803df1cf1c921c55249e36 |
| 1 | full | 2x | 3023d0875b | 68e0a3b487d72351ba4339b231c917efc1f1830b0e85bdbfa5aea671f09aa157 |
| 1 | full | 3x | 869ebb0dc4 | 28475d193e63e312edc6f2ae0fc1ec5a2a8ed7eebd4364177b063cea4c17a1fe |
| 1 | full | 5x | 590a18b2bc | 2fedacd313bebeefd495640f5d14c9404beb01cd68705ef22225d94c53570014 |
| 1 | train | 2x | 5e978753d2 | 786c8f1994911b07b5c8439a2a68dc96b558bf73d4d383dc3e1822110bda70e1 |
| 1 | train | 3x | 76c518b7f2 | ea0019138879821c3e4a840769b55402d928fb579cd23e06a89e2aec158058c8 |
| 1 | validation | 2x | dba879aa88 | 2b4ca0620318fab07126ef78938c9ac8824d2cf05a7acb79d8d6c924d4f24ed8 |
| 1 | validation | 3x | f0b9db6c0a | 99152aca50524d0d55056bd2ed64e5d66e84b739d998d19d6095da7791f8cecd |
| 1 | recent | 2x | 04350b18fe | d4e5c28b482247dca6c51383abdd4e6de9698355bedff2fe8c57269c667330f9 |
| 1 | recent | 3x | 9e400452bf | 2be0cccf9fdaae71773a5a9478a779a92491f629334833b987361fa2fb7b5db9 |

## 已知限制

- R641 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol/coverage/exclusion 三个 hash 任一变化即 fail-closed。
- λ∈{0.25,0.5,0.75} 是预注册参数搜索：train 2x excess Sharpe 降序选参，并列取 train annual excess 高者，再并列取 grid order 升序；validation 只确认，recent/full 只披露。
- λ=0 必须与 R630 static_equal 9 run 逐位一致；λ=1 必须与 R639 static13_industry_neutral 9 run 逐位一致；两个端点的 score sha256 分别对齐 R630 core_score 与 R639 行业中性 score。任一不一致即 fail-closed。
- 部分行业中性化使用 r526 industry_history.parquet 的 as-of 行业分类（sha256 4f9fd44e...），是重建 proxy，不是严格发布时点 vintage；行业分类修订会让结果变化。
- 行业内 rank 的 bucket 定义为行业内当日该因子非空有效标的数；<5 时回退全池 rank。该阈值在运行前写死，不做敏感性搜索；回退频率在结果中披露。
- 13 核心因子方向、等权聚合、窗口、执行参数、成本轴与 14 条 gate 阈值全部冻结复用；R641 不调执行参数、不放宽任何 gate。
- BH-FDR 跨 3 个 grid λ 点，是 train 超额增量显著性的多重比较诊断，不是选参过滤条件；q<=0.20 只披露。
- select_standard_parameter 被真实调用作独立诊断；其选中值不替代冻结的 train-excess-Sharpe 主选择。
- Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。
- 所有 45 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。

## 负知识

- selected lambda=0.25 rejected: validation_beats_static13_control=-17.80% vs -14.35% (spread -3.45%) (FAIL by -0.0345)
- selected lambda=0.25 rejected: validation_excess_noise_floor=-17.80% (FAIL by -0.1580)
- lambda=0 matched R630 static_equal 9/9: True
- lambda=1 matched R639 static13_industry_neutral 9/9: True
- validation net excess improved lambdas: [0.5, 0.75]
- BH-FDR q<=0.20 lambdas: []
