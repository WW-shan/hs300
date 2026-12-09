# R650A — EP 相对股息率的正交化检验（增量信息还是重复价值暴露）

> `diagnostic_simulation`；固定当前 HS300 成分池，非历史 PIT；survivorship bias acknowledged。纯历史截止 2026-11-05，不联网、不采集、不定时、不生成订单或 active version。

## 规范依据：docs/research-standard.md 第 1.1 节

- 首要目标是长期、成本后可复现地跑赢 HS300，并在可承受风险内争取较高收益；高收益候选可以伴随更高波动和回撤。
- 收益优先但要求风险补偿：主看成本后年化超额、超额 Sharpe/Sortino、Calmar、盈亏比、MDD、跟踪误差与 2x/3x 表现；5x 仅作压力披露。
- 月度/季度正负、最差月份、bootstrap 正收益概率和 `time_concentrated` 只作风险披露，不得单独否决因子或组合。
- 负 IC 可在新预注册中反向使用；本项目以 `direction=low` 表达反向 alpha，权重仍为非负暴露预算，不得写成杠杆或做空股票。
- 弱/reject/冗余不是删除理由：分别评估直接加入、反向、降权、对核心残差化、状态门控及行业内使用。EP_residual 即使收益低，只要风险改善或正交性成立，也保留为后续候选。

## 结论

- 机制分类：**`indistinguishable`**。EP_residual 的收益/风险增量与股息率复制证据相互矛盾或均不充分；本轮只能判为“无法区分”。
- Train 2x excess Sharpe 选中：`conditional_state_ep_control_b_k6_w1p5`；14 gate：**True**；研究结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。
- EP_control 与 R645 K6/w_max=1.5 九 run 逐位一致：**True**；mismatches=[]。
- EP_residual 处置：`retain_for_followup_candidate`，retained=`True`；不因收益低或月度/bootstrap 诊断自动淘汰。
- EP_residual − EP：validation 2x 年化超额差 `+0.00%`；最大核心相关 `+0.1852`（EP_control `+0.7096`）。
- 股息率重复加权 vs EP：validation/full 超额绝对差 `+0.00%` / `+1.66%`；validation 日收益相关 `+1.0000`。

## 冻结设计

- 机制全部冻结为 R645 `K=6, w_max=1.5, contraction_w=0, fallback_w=0`；只替换注入因子列。
- 3 变体 × 9 run = 27 run；四窗口：full/train/validation/recent；full 2x/3x/5x，train/validation/recent 2x/3x。
- A `EP_control`：`uf_ep_roe_pb` direction-adjusted rank percentile。
- B `EP_residual`：逐日 rank(EP) 对 rank(dividend_yield) 带截距 OLS，残差再逐日 rank percentile；固定两步顺序，方向 high，不做 train_sign 再定向。
- C `dividend_yield_reinforced`：直接用核心 `ext_alt_hs300_dividend_yield` 的 direction-adjusted rank percentile，显式重复加权对照。
- 池：R630 固定当前成分 283 只；执行：open_t+1、p10、h60、industry cap 3、stop -12%、equal sizing、无杠杆、max exposure 100%。
- 选择：train 2x excess Sharpe 降序 → train annual excess 降序 → 网格顺序；validation 确认，recent/full 只披露；BH 3 点仅披露。

## EP_control 逐位校验

| window | cost | stats equal | trade_count equal | metrics equal |
| --- | --- | --- | --- | --- |
| full | 2x | True | True | True |
| full | 3x | True | True | True |
| full | 5x | True | True | True |
| train | 2x | True | True | True |
| train | 3x | True | True | True |
| validation | 2x | True | True | True |
| validation | 3x | True | True | True |
| recent | 2x | True | True | True |
| recent | 3x | True | True | True |

- 相对指标逐位一致：`True`；不是近似，是 Python 对象/浮点逐位相等。
- 三变体 n_active<6 分数均等于 R630 conditional_equal：`True`；fallback 与纯 13 核心等权一致：`True`。
- 实时 EP/股息率 full rank 相关：`+0.7096`（R632B 报告 `+0.7096`，n_dates `1093`）。

## 三变体主表（成本后超额）

| 变体 | train 2x | validation 2x | recent 2x | full 2x | full 3x | full 5x | excess Sharpe | downside | upside |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EP_control | +33.18% | +0.27% | +7.49% | +18.91% | +18.11% | +16.47% | +1.2201 | -1.4403 | +1.5559 |
| EP_residual | +19.11% | +0.27% | +2.18% | +10.24% | +9.51% | +8.00% | +0.7302 | -0.3917 | +1.2129 |
| dividend_yield_reinforced | +27.47% | +0.27% | +8.47% | +17.25% | +16.46% | +14.86% | +1.1483 | -1.0093 | +1.6779 |

## 收益—风险画像（2x，validation/full）

| 变体 | window | annual return | excess annual | excess Sharpe | excess Sortino | Calmar | MDD | profit factor | win rate | avg win/loss | tracking error |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EP_control | validation | +23.63% | +0.27% | +0.0222 | -0.5257 | +4.8323 | -4.89% | +2.3800 | +68.29% | +2.3771 | +12.13% |
| EP_control | full | +19.22% | +18.91% | +1.2201 | +1.7840 | +0.9658 | -19.90% | +2.0100 | +57.62% | +2.0113 | +14.00% |
| EP_residual | validation | +23.63% | +0.27% | +0.0222 | -0.5257 | +4.8323 | -4.89% | +2.3800 | +68.29% | +2.3771 | +12.13% |
| EP_residual | full | +10.66% | +10.24% | +0.7302 | +0.9942 | +0.5569 | -19.14% | +1.5500 | +54.25% | +1.5479 | +13.43% |
| dividend_yield_reinforced | validation | +23.63% | +0.27% | +0.0222 | -0.5257 | +4.8323 | -4.89% | +2.3800 | +68.29% | +2.3771 | +12.13% |
| dividend_yield_reinforced | full | +17.58% | +17.25% | +1.1483 | +1.6873 | +1.0578 | -16.62% | +2.1200 | +54.25% | +2.1169 | +13.53% |

## Train 选择与 BH（3 点 family）

| 变体 | train excess Sharpe | train annual excess | validation annual excess | NW20 p | BH q | q<=0.20 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| EP_control | +1.8186 | +33.18% | +0.27% | 0.00002967 | 0.00004900 | True |
| EP_residual | +1.1762 | +19.11% | +0.27% | 0.00311887 | 0.00311887 | True |
| dividend_yield_reinforced | +1.5815 | +27.47% | +0.27% | 0.00003266 | 0.00004900 | True |

BH 使用 train 日收益减 HS300 的 NW20 单侧正超额；不参与选择或 gate。

## 选中变体 14 gate

| # | gate | pass | actual | threshold |
| ---: | --- | --- | --- | --- |
| 1 | downside_capture_max | True | -1.4403 | < 1.0 |
| 2 | excess_sharpe_min | True | +1.2201 | >= 0.4 |
| 3 | formal_evidence_all_passed | True | true | == True |
| 4 | full_beats_static_control | True | +18.91% vs +14.93% (spread +3.98%) | spread> 0.0 |
| 5 | full_excess_annual_min | True | +18.91% | >= 0.08 |
| 6 | no_leverage_max_exposure | True | 0.9862 | <= 1.0 |
| 7 | primary_core_excess | True | true | == True |
| 8 | primary_symmetric_capture_diagnostic | True | true | == True |
| 9 | recent_beats_static_control | True | +7.49% vs +7.21% (spread +0.28%) | spread> 0.0 |
| 10 | recent_excess_annual_positive | True | +7.49% | > 0.0 |
| 11 | stress_3x_excess_annual_min | True | +18.11% | >= 0.06 |
| 12 | upside_capture_min_defensive | True | +1.5559 | > 0.0 |
| 13 | validation_beats_static_control | True | +0.27% vs -14.35% (spread +14.62%) | spread> 0.0 |
| 14 | validation_excess_noise_floor | True | +0.27% | >= -0.02 |

- 失败 gate：`[]`；任何失败即 `rejected`，不放宽阈值。

## EP_residual vs EP：收益差与风险改善

- validation 2x 年化超额差（B−A）：`+0.00%`；full 2x 差：`-8.67%`。
- 最大核心相关（B−A）：`-0.5244`；B 的正交化是否成立：`True`。
- full 2x MDD 差：`+0.76%`（正值=回撤更浅）；validation tracking error 相对差：`+0.0000`；downside capture 差：`null`；excess Sortino 差：`+0.0000`；full Calmar 差：`-0.4089`。
- 风险改善：`True`；处置：`retain_for_followup_candidate`，retained=`True`。

## 股息率重复加权是否复制 EP 收益

| window | daily 2x return corr(EP, dividend) | mean abs daily diff | annualized TE of diff | n dates |
| --- | ---: | ---: | ---: | ---: |
| train | +0.9487 | +0.0023 | +5.25% | 648 |
| validation | +1.0000 | +0.0000 | +0.00% | 185 |
| recent | +0.9452 | +0.0016 | +4.00% | 257 |
| full | +0.9457 | +0.0022 | +4.93% | 1092 |

- 机制规则 trace：incremental=`False`；duplicate=`False`；最终 `indistinguishable`。

## Validation beta / alpha（NW20）

| 变体 | beta_excess | beta NW20 t | alpha_cum | alpha annualized | status |
| --- | ---: | ---: | ---: | ---: | --- |
| EP_control | -0.5382 | -9.7296 | +7.23% | +9.85% | ok |
| EP_residual | -0.5382 | -9.7296 | +7.23% | +9.85% | ok |
| dividend_yield_reinforced | -0.5382 | -9.7296 | +7.23% | +9.85% | ok |

## 注入因子与 13 核心最大相关

| 变体 | max abs mean daily corr | top core factor | 下一位 |
| --- | ---: | --- | --- |
| EP_control | +0.7096 | ext_alt_hs300_dividend_yield | ext_alt_hs300_idio_vol_60d_low (+0.4400) |
| EP_residual | +0.1852 | ext_alt_hs300_idio_vol_60d_low | ext_alt_hs300_cs_spread_60d (+0.1833) |
| dividend_yield_reinforced | +1.0000 | ext_alt_hs300_dividend_yield | ext_alt_hs300_idio_vol_60d_low (+0.4670) |

## full 成本阶梯（2x/3x/5x）

| 变体 | cost | annual return | excess annual | excess Sharpe | MDD | Calmar | profit factor | win rate | avg win/loss |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EP_control | 2x | +19.22% | +18.91% | +1.2201 | -19.90% | +0.9658 | +2.0100 | +57.62% | +2.0113 |
| EP_control | 3x | +18.43% | +18.11% | +1.1788 | -20.33% | +0.9065 | +2.0500 | +56.19% | +2.0519 |
| EP_control | 5x | +16.81% | +16.47% | +1.0875 | -21.24% | +0.7914 | +2.0100 | +54.76% | +2.0145 |
| EP_residual | 2x | +10.66% | +10.24% | +0.7302 | -19.14% | +0.5569 | +1.5500 | +54.25% | +1.5479 |
| EP_residual | 3x | +9.94% | +9.51% | +0.6892 | -19.49% | +0.5100 | +1.5200 | +53.77% | +1.5205 |
| EP_residual | 5x | +8.45% | +8.00% | +0.5868 | -20.44% | +0.4134 | +1.4700 | +52.83% | +1.4677 |
| dividend_yield_reinforced | 2x | +17.58% | +17.25% | +1.1483 | -16.62% | +1.0578 | +2.1200 | +54.25% | +2.1169 |
| dividend_yield_reinforced | 3x | +16.80% | +16.46% | +1.0974 | -17.12% | +0.9813 | +2.0800 | +53.77% | +2.0771 |
| dividend_yield_reinforced | 5x | +15.22% | +14.86% | +1.0056 | -18.07% | +0.8423 | +2.0000 | +52.83% | +2.0014 |

## 月度 / bootstrap / time_concentrated（仅诊断，不设门槛）

- 诊断字段：`['monthly_positive_month_share', 'worst_month_excess', 'bootstrap_prob_positive', 'time_concentrated_top_day_share', 'time_concentrated_top_month_share']`；门槛：`False`；依据：docs/research-standard.md 第 1.1 节：月度/季度正负、最差月份、bootstrap 正收益概率与 time_concentrated 只作风险披露，不得单独否决因子或组合。。

| 变体 | full 2x positive month share | worst month | bootstrap full 2x prob_positive | top 5% days share | top 10% days share | top 1 month share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EP_control | +61.82% | -8.52% | +0.9940 | +0.2934 | +0.4655 | +0.1439 |
| EP_residual | +58.18% | -7.72% | +0.9350 | +0.2998 | +0.4792 | +0.1724 |
| dividend_yield_reinforced | +65.45% | -7.55% | +0.9915 | +0.2983 | +0.4714 | +0.1516 |

## 后续负权重 / 反向研究候选（来自 R632B 冻结结果）

- 口径：从 R632B 冻结结果提取 train 正/validation 负、orientation_sign=-1、以及与核心高相关的因子；仅生成后续研究队列，不运行负权重回测。
- 语义：后续必须以 direction=low 表达反向 alpha；权重仍为非负暴露预算，不得写成杠杆或做空股票。

| factor | category | train IC | validation IC | recent IC | full IC | max core corr | why / next |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| uf_factor_agreement | train_positive_validation_negative_low_corr | +0.0166 | -0.0243 | +0.0485 | +0.0170 | +0.2468 | train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。 `reverse_direction_low_or_state_gate` |
| uf_solvency_buffer | train_positive_validation_negative_low_corr | +0.0148 | -0.0191 | +0.0175 | +0.0096 | +0.2861 | train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。 `reverse_direction_low_or_state_gate` |
| cf_fundamental_safety_cash | train_positive_validation_negative_low_corr | +0.0094 | -0.0114 | +0.0047 | +0.0048 | +0.1028 | train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。 `reverse_direction_low_or_state_gate` |
| uf_intraday_risk_share | train_positive_validation_negative_low_corr | +0.0100 | -0.0068 | +0.0218 | +0.0099 | +0.1873 | train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。 `reverse_direction_low_or_state_gate` |
| cf_industry_lowrisk_quality | train_positive_validation_negative_low_corr | +0.0084 | -0.0097 | +0.0038 | +0.0042 | +0.1341 | train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。 `reverse_direction_low_or_state_gate` |
| cf_liquidity_structure | train_positive_validation_negative_low_corr | +0.0532 | -0.0150 | +0.0434 | +0.0393 | +0.4743 | train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。 `reverse_direction_low_or_state_gate` |
| uf_low_amount_20 | train_positive_validation_negative_low_corr | +0.0582 | -0.0183 | +0.0324 | +0.0391 | +0.4152 | train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。 `reverse_direction_low_or_state_gate` |
| uf_low_turnover | train_positive_validation_negative_high_corr | +0.0526 | -0.0387 | +0.0545 | +0.0374 | +0.6279 | train 为正但 validation 翻转，且与核心高相关；先残差化/降权，再测试反向或状态门控。 `residualize_against_top_core_then_reverse_or_downweight` |
| cf_volume_price_structure | raw_negative_orientation | +0.0177 | +0.0081 | +0.0232 | +0.0174 | +0.1105 | R632B 已按 train 方向翻转；原始 IC 为负，后续可用 direction=low 显式表达反向 alpha。 `reverse_direction_low_or_state_gate` |
| cf_industry_cash_quality | raw_negative_orientation | +0.0140 | +0.0098 | +0.0085 | +0.0120 | +0.2481 | R632B 已按 train 方向翻转；原始 IC 为负，后续可用 direction=low 显式表达反向 alpha。 `reverse_direction_low_or_state_gate` |
| cf_medium_term_trend | raw_negative_orientation | +0.0224 | +0.0047 | -0.0078 | +0.0124 | +0.1840 | R632B 已按 train 方向翻转；原始 IC 为负，后续可用 direction=low 显式表达反向 alpha。 `reverse_direction_low_or_state_gate` |
| cf_price_position | raw_negative_orientation | +0.0047 | +0.0157 | -0.0147 | +0.0021 | +0.1807 | R632B 已按 train 方向翻转；原始 IC 为负，后续可用 direction=low 显式表达反向 alpha。 `reverse_direction_low_or_state_gate` |

- 全部 train 正 / validation 负候选数：`16`；原始负向因子数（R632B orientation_sign=-1）：`8`。完整清单见 result JSON。
- 高相关簇提示：uf_low_vol_60 / uf_low_vol / cf_tail_risk_low 与核心 ext_alt_hs300_idio_vol_60d_low/20d_low 的相关约 0.82-0.94；任何反向或增量检验前必须先对核心低波暴露残差化/降权，不能把重复暴露当独立 alpha。

## Hash / 绑定 / 台账 / 审计

- preregistration_sha256：`e2ea90e492db44fefd6dfd708d882c9d47116223f28442fefdf11f14eb3677f8`
- runner_sha256：`2c80cd38d3c1898517cf4baad0f9fc436d4ce40503183012ed9048a9c278f4ba`
- EP definition fingerprint：`sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e`
- dividend definition fingerprint：`sha256:5d59b3a9ef5380c4065e182162ee538bf738c085e31cae3ae4894b5ca634c283`
- catalog snapshot：`e60d0533fbab643a7f75af55439012c12d91337b753098416f35e8913cfdc3f1`
- residual algorithm code sha256：`436fb10d2fa318400e44effa0f097465da94cbcd5479a121f7760dc189e26a24`
- source result hashes：`{'r630': {'preregistration_sha256': '2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da', 'result_sha256': '76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b', 'markdown_sha256': 'c23883b8e1bfd025bfa7e68dd08909fe79038805fd4a6ce123a6054c1481ed47', 'runner_sha256': 'f16e03ab531dd9cd2ca072ee1acadd2ef1cc68f362e7cf1d863c1bc449defd1e'}, 'r632b': {'preregistration_sha256': '8f6af4a797990e69bdfbb9fecd9a2292f0777b5b57fc7795a9a3e4a9caa94444', 'result_sha256': '2c1ac95c4b1ae6fa097a7b869763d676b7f3aabcf14c0f7bf8fe2df5f3d4e66a', 'markdown_sha256': 'de0cb267003d88134cbe27f70fa94d34c438ab9fae43baf3c0ec49690e6ac99e', 'runner_sha256': '002a34f1c9a33b3e3c84317dd9a8c0800e1a492c9277ee338bf96f62a9e80c67'}, 'r634a': {'preregistration_sha256': '8ec93dac5464db3ba101341c04b53499dce75ebb7901331ed58bc51c12caaa19', 'result_sha256': 'c24c2d2e989fed1bd63ebc6ad55085f5bf216eaa6a7bfbf5eb93aa82b90d9056', 'markdown_sha256': '098e1ba67c0e4e1af6611671d5afa51bb0a1cd3b09093e3ecf30afa0851c59ef', 'runner_sha256': 'bff132bbe145e9e6c4817f98b91a296b10d7edb3963d02744374d79724f764cf'}, 'r636': {'preregistration_sha256': '9cb994a7458ae32c6e8b96ba9882040b8ef32004938d77f1be5a2450bb45905f', 'result_sha256': 'e265bde8ab1899d8f006724436ca2e64c64af958c4cb149ab9e2419136cf5797', 'markdown_sha256': '9812b5d44c71f7984d1267af6ce87c6128e0801ee505421c0d6710673b0360ca', 'runner_sha256': '4f741ffea21764cf091219ccb633aff434516cbf3b0f39ba4f0f7ba9e04a76c2'}, 'r643b': {'preregistration_sha256': '29afe349c57992b258ea428390f62b3d02c4e0ea4d99a13b614df1b0a80260b7', 'result_sha256': 'c25ff2e37375c49d48d80b9869e095ae4b4c15a8457a3e34e899d42674a6038a', 'markdown_sha256': 'ad39181b00c21b95117a7a1badcaa8e444fb4f93bf2131a9b6038af23d1ee9ce', 'runner_sha256': 'ac57c8f8c7ebb7572ee26e67b81f83eeb936910424a694c510f7cad1974c13c1'}, 'r644': {'preregistration_sha256': 'db9f6a6f01da2207fe035e6b5b6ab5e753870ffca31e85ff32293e3e27b39e2c', 'result_sha256': '0752d8959d280c708020305772a32b9a81026c9a3366016e7de880e09907beca', 'markdown_sha256': '54fd51acd0372e06e9ad57330ff69646292df68028dcdb5f5b6c5dce43a02894', 'runner_sha256': 'ff28aca7b31522c01c7fcffd2f7264ce9655d6253aaaab49e31948595364ab1e'}, 'r645': {'preregistration_sha256': '9145f85797fe073c113165388b9700af0165585cd091012be5e7a013bbbb16fc', 'result_sha256': 'baea373f9109cd0eccc44eb096387bd86d1040f913dacb4948551464053bfb5e', 'markdown_sha256': 'e5df2ea5e202ff52609abed2a40610938c8f671f47211205f074078446197798', 'runner_sha256': '8b18d2137de9259e187152057610b0656c307c46ea3c06c3c578a04cc8b22d81'}, 'r648b': {'preregistration_sha256': '33012fd62b47d99edda7e600be861f2faa866a0533fed8516ebbe6929c8a700d', 'result_sha256': '17bd1b367adda2fec4fd5f33150ded79a0fd06c8893f545e74cc9be376c12a84', 'markdown_sha256': 'acaf256e1a9a90fdd7a99ab04fac35eb9b496100f795a9f876a74a83eea494a5', 'runner_sha256': 'eb906265dd4532ed629654709bda02c17a6fbb15f59987a46368812728262b16'}}`
- result.json / result.md 的 SHA-256 sidecar、ResearchLedger record id、conformance/contract 审计 exit 与测试 exit 记录在同目录交付摘要（发布后生成，避免在不可变 Markdown 中写入未发生的状态）。

## 已知限制

- R650A 是 diagnostic_simulation：fixed_current_constituents、historical_pit_claim=false；当前成分回溯存在幸存者/选池前视偏差，不可声称历史 PIT alpha 或升级 active。
- 283 只固定池与 R630 完全一致；四窗口、entry70/exit40/rank20/p10/cap3/h60/stop-0.12/equal/open_t+1/无杠杆及成本梯度均冻结。
- 机制只替换注入因子列：K=6、w_max=1.5、收缩期 w=0、fallback w=0；R645 的 K×w_max 网格和 contraction0.1 不进入 train 选择或 BH family。
- EP_residual 是逐日截面对 direction-adjusted rank(EP) 关于 direction-adjusted rank(dividend_yield) 的带截距 OLS 残差，再逐日 rank percentile；该顺序、方向和 MIN_CROSS_SECTION=30 固定，不允许按 train_sign 重新定向。
- 股息率已经是 13 核心因子之一；dividend_yield_reinforced 是显式重复加权对照，不是新独立因子。
- EP_control 变体 9 run 必须与 R645 已发布 K6/w_max=1.5 的 stats、trade_count、metrics、relative metrics 完全一致；n_active<6 分数与 R630 conditional_equal 相同，否则 fail-closed。
- static13_control 直接复用 R630 static_equal 9 run，并与 R636 交叉校验；不重跑控制。
- 27 run 全部经 R578._run_window -> StrategyBacktestService.run_with_evidence；formal evidence 只作执行证据，不把 diagnostic_simulation 升格为 project_formal。
- train 2x excess Sharpe 唯一主选择器；validation 只确认，recent/full 只披露。14 gate 阈值逐字沿用 R578/R630，任一失败即 rejected。
- 月度、最差月份、bootstrap 正收益概率与 time_concentrated 仅作风险披露，不单独否决；主看长期成本后年化超额、超额 Sharpe/Sortino、Calmar、盈亏比、MDD 与跟踪误差。
- EP_residual 即使收益低，只要风险改善或正交性成立，即保留为后续候选，不自动淘汰；弱/reject/冗余因子应在后续预注册中评估反向、降权、残差化、状态化或行业内使用。
- 负 IC 因子的反向使用必须在新预注册中以 direction=low（非负暴露预算）表达；不得写成杠杆、做空股票或绕过证据链。
- R632B/R634A 的负 IC 候选清单仅用于生成后续研究队列，不构成本轮收益或可交易性证据；高相关低波簇必须先对核心低波暴露残差化/降权。
- BH-FDR 跨 3 点，使用 train 日收益相对 HS300 的 NW20 单侧正超额；仅披露、不选参、不放宽门禁。
- 数据截止 2026-11-05；不采集、不同步、不联网、不定时。行业历史为 R526 proxy，结论对行业分类修订敏感。
- full 3x >=6% 是压力门禁，5x 只披露。没有前向 OOS、订单、纸面目标或生产启用。

## 负知识与结论

- selected conditional_state_ep_control_b_k6_w1p5: all 14 primary checks passed (diagnostic only)
- EP_control K6/w1.5 matched R645 9 runs bit-for-bit: True
- all three variants n_active<6 matched R630 conditional score: True
- residual algorithm checks passed: True
- mechanism classification: indistinguishable (B-A validation delta=+0.00%, B max core corr=+0.1852, B/C replication corr=+1.0000)
- EP_residual disposition: retain_for_followup_candidate (retained=True)
- selected BH-FDR q=0.0000489962; q<=0.20=True
- negative-IC follow-up candidates listed from R632B: priority=12, train+/validation-=16, raw_negative_orientation=8

- 综合结论：`diagnostic_only` / `selected_variant_passed_all_14_checks_diagnostic_only`。
- 这是固定当前成分池上的历史诊断；survivorship_bias=acknowledged、historical_pit_claim=false，不构成 active、订单、纸面目标或生产准入。晋升需要前向 OOS。

生成时间：`2026-12-09T18:55:18+08:00`
