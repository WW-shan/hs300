# R639 — 行业中性化评分（修复行业配置 beta 拖累）

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`；research_gate_conclusion=`rejected_on_fixed_current_universe`。

## 结论摘要

- 固定池：当前 300 只 → 有 kline 行 297 只 → 覆盖 ≥95% 入选 283 只；剔除 17 只。
- 行业中性化：13 因子 `static13_industry_neutral` 与 14 因子 `static13_industry_neutral_ep` 分别作为 primary，`static13_control`（R630 static_equal 原样）为共同 control。
- control 逐位一致性：`True`（9 run）。
- `static13_industry_neutral`：14 条 gate 10 通过 / 4 失败；失败条目：`full_beats_static13_control`, `primary_symmetric_capture_diagnostic`, `validation_beats_static13_control`, `validation_excess_noise_floor`；全样本 2x 年化超额 +8.86%，validation 2x 年化超额 -14.83%。
- `static13_industry_neutral_ep`：14 条 gate 8 通过 / 6 失败；失败条目：`full_beats_static13_control`, `full_excess_annual_min`, `primary_core_excess`, `primary_symmetric_capture_diagnostic`, `validation_beats_static13_control`, `validation_excess_noise_floor`；全样本 2x 年化超额 +7.24%，validation 2x 年化超额 -15.45%。
- `static13_control`：全样本 2x 年化超额 +14.93%，validation 2x 年化超额 -14.35%。

## 固定池与冻结口径

- `current_members.json`：`data/hs300/current_members.json`，as_of `2026-12-07`，source `csindex`，fetch `2026-12-08T03:17:05+08:00`，count 300。
- coverage window `2022-01-05..2024-12-31`，725 sessions；阈值 ≥95%。
- 入选 283 只；selected_min_coverage=97.52%，median=100.00%，mean=99.90%，full-725=256。
- fixed-pool symbols `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`；coverage table `258b1db360b292031933b0cec9539cfc42b8ec2074f1936884619b16abbfe3af`；exclusion table `102b33b10e37df346280f8aacd8e15e4775fcf00b85ef599e92ce826f2b90210`。

## 行业中性化方法

- 方法：13 个核心因子分别逐日行业内 (rank_average-1)/(n_non_null_in_industry-1) percentile，方向调整后等权 mean_horizontal ×100；行业内有效标的数 <5 回退全池同口径 rank percentile；null 语义与 R630 static core_score 一致。
- 行业内 bucket 定义：行业内当日该因子非空有效标的数；阈值 <5 回退全池 rank；industry_count < 5 或 industry_l1 为空 → 使用全池 rank percentile；全池有效标的数 <30 时仍为 null。
- null 语义：mean_horizontal 跳过 null 因子 rank；所有因子均 null 的行分数为 null。
- industry_history：`data/factor_research/research/r526_unified_pit_bundle_window/industry_history.parquet`，sha256 `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f`，rows 11981，symbols 5575，industries 38。
- industry_l1 null symbol-days：1476（0.2826%）。
- EP 定义：`uf_ep_roe_pb`，direction=`high`，fingerprint=`bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19`，non-null ratio=99.9495%。
- 分数覆盖：13 因子非空 309005/309005，14 因子非空 309005/309005。

### 回退频率（full 2022-05-05..2026-11-05）

| factor | eligible symbol-days | fallback symbol-days | fallback rate | small bucket share |
| --- | ---: | ---: | ---: | ---: |
| ext_alt_hs300_cs_spread_60d | 309005 | 25739 | 8.33% | 0.3189790487 |
| ext_alt_hs300_dividend_yield | 292199 | 25220 | 8.63% | 0.3225960554 |
| ext_alt_hs300_fund_holding_ratio_low | 114674 | 30442 | 26.55% | 0.5580915382 |
| ext_alt_hs300_holder_top10_share_chg_qoq | 282361 | 26555 | 9.40% | 0.3513430177 |
| ext_alt_hs300_holder_top10_share_chg_yoy | 307637 | 26039 | 8.46% | 0.3215382516 |
| ext_alt_hs300_idio_vol_20d_low | 309005 | 25739 | 8.33% | 0.3189790487 |
| ext_alt_hs300_idio_vol_40d_low | 309005 | 25739 | 8.33% | 0.3189790487 |
| ext_alt_hs300_idio_vol_60d_low | 309005 | 25739 | 8.33% | 0.3189790487 |
| ext_alt_hs300_lhb_event_count_20d_low | 309005 | 25739 | 8.33% | 0.3189790487 |
| ext_alt_hs300_lhb_inst_net_buy_ratio_20d | 309005 | 25739 | 8.33% | 0.3189790487 |
| ext_alt_hs300_short_ratio_low | 112027 | 29333 | 26.18% | 0.5441170324 |
| ext_alt_hs300_vol_of_vol_20d_low | 309005 | 25739 | 8.33% | 0.3189790487 |
| ext_alt_hs300_vol_of_vol_60d_low | 308984 | 25739 | 8.33% | 0.3189790487 |
| uf_ep_roe_pb | 308849 | 25739 | 8.33% | 0.3189790487 |

## 全量结果（27 run）

| variant | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_sharpe | downside | upside | trades |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| static13_control | full | 2x | +85.34% | +15.29% | +1.0800 | -16.08% | +14.93% | +1.0547 | -1.2910 | +1.0898 | 196 |
| static13_control | full | 3x | +80.35% | +14.56% | +1.0400 | -16.53% | +14.20% | +1.0142 | -1.2294 | +1.0419 | 196 |
| static13_control | full | 5x | +70.55% | +13.10% | +0.9400 | -17.51% | +12.71% | +0.9124 | -1.1001 | +0.9509 | 196 |
| static13_control | train | 2x | +81.58% | +26.06% | +1.6100 | -13.37% | +26.62% | +1.6443 | -2.2535 | +2.2864 | 120 |
| static13_control | train | 3x | +78.38% | +25.20% | +1.5700 | -13.59% | +25.75% | +1.6044 | -2.1778 | +2.2118 | 120 |
| static13_control | validation | 2x | +6.00% | +8.22% | +0.7300 | -6.13% | -14.35% | -1.2744 | null | +0.3398 | 40 |
| static13_control | validation | 3x | +5.40% | +7.39% | +0.6700 | -6.15% | -15.13% | -1.3721 | null | +0.3059 | 40 |
| static13_control | recent | 2x | -2.02% | -1.98% | -0.1000 | -15.49% | +7.21% | null | -0.1168 | -0.1859 | 51 |
| static13_control | recent | 3x | -2.70% | -2.64% | -0.1500 | -15.76% | +6.54% | null | -0.0594 | -0.1889 | 51 |
| static13_industry_neutral | full | 2x | +47.05% | +9.30% | +0.6500 | -19.63% | +8.86% | +0.6194 | -0.5957 | +0.7870 | 202 |
| static13_industry_neutral | full | 3x | +43.29% | +8.65% | +0.6100 | -20.23% | +8.20% | +0.5784 | -0.5329 | +0.7511 | 202 |
| static13_industry_neutral | full | 5x | +35.31% | +7.22% | +0.5300 | -21.63% | +6.75% | +0.4958 | -0.4112 | +0.6579 | 202 |
| static13_industry_neutral | train | 2x | +25.02% | +9.06% | +0.6100 | -19.63% | +9.71% | +0.6535 | -0.9297 | +0.6632 | 121 |
| static13_industry_neutral | train | 3x | +23.01% | +8.37% | +0.5700 | -20.23% | +9.03% | +0.6148 | -0.8601 | +0.6135 | 121 |
| static13_industry_neutral | validation | 2x | +5.63% | +7.70% | +0.5700 | -12.01% | -14.83% | -1.0981 | null | +0.3186 | 40 |
| static13_industry_neutral | validation | 3x | +5.01% | +6.85% | +0.5200 | -12.00% | -15.64% | -1.1874 | null | +0.2839 | 40 |
| static13_industry_neutral | recent | 2x | +26.46% | +25.77% | +1.6400 | -9.10% | +35.03% | +2.2293 | -1.7586 | +0.3236 | 52 |
| static13_industry_neutral | recent | 3x | +25.42% | +24.76% | +1.5900 | -9.25% | +34.02% | +2.1844 | -1.6794 | +0.3186 | 52 |
| static13_industry_neutral_ep | full | 2x | +37.96% | +7.70% | +0.5500 | -20.99% | +7.24% | +0.5173 | -0.2999 | +0.8256 | 207 |
| static13_industry_neutral_ep | full | 3x | +34.26% | +7.03% | +0.5100 | -21.71% | +6.56% | +0.4758 | -0.2455 | +0.7788 | 207 |
| static13_industry_neutral_ep | full | 5x | +26.28% | +5.53% | +0.4200 | -23.24% | +5.03% | +0.3822 | -0.1089 | +0.6880 | 207 |
| static13_industry_neutral_ep | train | 2x | +29.57% | +10.58% | +0.6900 | -20.99% | +11.22% | +0.7317 | -0.9167 | +0.9299 | 126 |
| static13_industry_neutral_ep | train | 3x | +27.24% | +9.81% | +0.6500 | -21.71% | +10.45% | +0.6923 | -0.8497 | +0.8618 | 126 |
| static13_industry_neutral_ep | validation | 2x | +5.16% | +7.05% | +0.5300 | -12.53% | -15.45% | -1.1612 | null | +0.2921 | 40 |
| static13_industry_neutral_ep | validation | 3x | +4.61% | +6.29% | +0.4800 | -12.53% | -16.16% | -1.2334 | null | +0.2608 | 40 |
| static13_industry_neutral_ep | recent | 2x | +24.36% | +23.73% | +1.5500 | -6.87% | +32.98% | +2.1544 | -1.8017 | +0.2006 | 52 |
| static13_industry_neutral_ep | recent | 3x | +23.46% | +22.86% | +1.5000 | -7.09% | +32.11% | +2.1067 | -1.7323 | +0.1962 | 52 |

## 与 R630 static 对照

| variant | window | cost | excess_hs300_annual | R630 static | delta |
| --- | --- | --- | ---: | ---: | ---: |
| static13_control | full | 2x | +14.93% | +14.93% | +0.00% |
| static13_control | full | 3x | +14.20% | +14.20% | +0.00% |
| static13_control | full | 5x | +12.71% | +12.71% | +0.00% |
| static13_control | train | 2x | +26.62% | +26.62% | +0.00% |
| static13_control | train | 3x | +25.75% | +25.75% | +0.00% |
| static13_control | validation | 2x | -14.35% | -14.35% | +0.00% |
| static13_control | validation | 3x | -15.13% | -15.13% | +0.00% |
| static13_control | recent | 2x | +7.21% | +7.21% | +0.00% |
| static13_control | recent | 3x | +6.54% | +6.54% | +0.00% |
| static13_industry_neutral | full | 2x | +8.86% | +14.93% | -6.07% |
| static13_industry_neutral | full | 3x | +8.20% | +14.20% | -6.00% |
| static13_industry_neutral | full | 5x | +6.75% | +12.71% | -5.96% |
| static13_industry_neutral | train | 2x | +9.71% | +26.62% | -16.91% |
| static13_industry_neutral | train | 3x | +9.03% | +25.75% | -16.72% |
| static13_industry_neutral | validation | 2x | -14.83% | -14.35% | -0.48% |
| static13_industry_neutral | validation | 3x | -15.64% | -15.13% | -0.51% |
| static13_industry_neutral | recent | 2x | +35.03% | +7.21% | +27.82% |
| static13_industry_neutral | recent | 3x | +34.02% | +6.54% | +27.47% |
| static13_industry_neutral_ep | full | 2x | +7.24% | +14.93% | -7.69% |
| static13_industry_neutral_ep | full | 3x | +6.56% | +14.20% | -7.64% |
| static13_industry_neutral_ep | full | 5x | +5.03% | +12.71% | -7.68% |
| static13_industry_neutral_ep | train | 2x | +11.22% | +26.62% | -15.40% |
| static13_industry_neutral_ep | train | 3x | +10.45% | +25.75% | -15.30% |
| static13_industry_neutral_ep | validation | 2x | -15.45% | -14.35% | -1.10% |
| static13_industry_neutral_ep | validation | 3x | -16.16% | -15.13% | -1.03% |
| static13_industry_neutral_ep | recent | 2x | +32.98% | +7.21% | +25.77% |
| static13_industry_neutral_ep | recent | 3x | +32.11% | +6.54% | +25.56% |

### validation 改善幅度（2x，相对 R630 static）

- `static13_industry_neutral`：validation 年化超额 -14.83% vs control -14.35%，改善 -0.48%；validation total return 改善 -0.37%。
- `static13_industry_neutral_ep`：validation 年化超额 -15.45% vs control -14.35%，改善 -1.10%；validation total return 改善 -0.84%。

## Gate 判定（逐 variant 14 条）

### static13_industry_neutral

结论：`FAIL`；失败：`full_beats_static13_control`, `primary_symmetric_capture_diagnostic`, `validation_beats_static13_control`, `validation_excess_noise_floor`。

| check | value | threshold | pass | gap |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -0.5957 | 1.0 | True | PASS by +1.5957 |
| excess_sharpe_min | +0.6194 | 0.4 | True | PASS by +0.2194 |
| formal_evidence_all_passed | true | True | True | PASS |
| full_beats_static13_control | +8.86% vs +14.93% (spread -6.07%) | 0.0 | False | FAIL by -0.0607 |
| full_excess_annual_min | +8.86% | 0.08 | True | PASS by +0.0086 |
| no_leverage_max_exposure | 0.9853 | 1.0 | True | PASS by +0.0147 |
| primary_core_excess | true | True | True | PASS |
| primary_symmetric_capture_diagnostic | false | True | False | FAIL |
| recent_beats_static13_control | +35.03% vs +7.21% (spread +27.82%) | 0.0 | True | PASS by +0.2782 |
| recent_excess_annual_positive | +35.03% | 0.0 | True | PASS by +0.3503 |
| stress_3x_excess_annual_min | +8.20% | 0.06 | True | PASS by +0.0220 |
| upside_capture_min_defensive | +0.7870 | 0.0 | True | PASS by +0.7870 |
| validation_beats_static13_control | -14.83% vs -14.35% (spread -0.48%) | 0.0 | False | FAIL by -0.0048 |
| validation_excess_noise_floor | -14.83% | -0.02 | False | FAIL by -0.1283 |

### static13_industry_neutral_ep

结论：`FAIL`；失败：`full_beats_static13_control`, `full_excess_annual_min`, `primary_core_excess`, `primary_symmetric_capture_diagnostic`, `validation_beats_static13_control`, `validation_excess_noise_floor`。

| check | value | threshold | pass | gap |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -0.2999 | 1.0 | True | PASS by +1.2999 |
| excess_sharpe_min | +0.5173 | 0.4 | True | PASS by +0.1173 |
| formal_evidence_all_passed | true | True | True | PASS |
| full_beats_static13_control | +7.24% vs +14.93% (spread -7.69%) | 0.0 | False | FAIL by -0.0769 |
| full_excess_annual_min | +7.24% | 0.08 | False | FAIL by -0.0076 |
| no_leverage_max_exposure | 0.9853 | 1.0 | True | PASS by +0.0147 |
| primary_core_excess | false | True | False | FAIL |
| primary_symmetric_capture_diagnostic | false | True | False | FAIL |
| recent_beats_static13_control | +32.98% vs +7.21% (spread +25.77%) | 0.0 | True | PASS by +0.2577 |
| recent_excess_annual_positive | +32.98% | 0.0 | True | PASS by +0.3298 |
| stress_3x_excess_annual_min | +6.56% | 0.06 | True | PASS by +0.0056 |
| upside_capture_min_defensive | +0.8256 | 0.0 | True | PASS by +0.8256 |
| validation_beats_static13_control | -15.45% vs -14.35% (spread -1.10%) | 0.0 | False | FAIL by -0.0110 |
| validation_excess_noise_floor | -15.45% | -0.02 | False | FAIL by -0.1345 |

### Mirror（static13_control 作 primary，各中性化 variant 作 control；仅披露，不改 primary gate）

- `static13_industry_neutral`：12/14 通过；失败：`recent_beats_neutralized_control`, `validation_excess_noise_floor`；research_gate_conclusion=`static13_control_rejected_on_fixed_current_universe`。
- `static13_industry_neutral_ep`：12/14 通过；失败：`recent_beats_neutralized_control`, `validation_excess_noise_floor`；research_gate_conclusion=`static13_control_rejected_on_fixed_current_universe`。

## Control 逐位一致性

- pass=`True`；compared_run_count=9；mismatches=[]。

## 行业机制验证（validation，2x）

| variant | L1 weight distance | L1 delta vs control | 电子 Wp | 电子 Wb | 电子 diff | 有色 Wp | 有色 Wb | 有色 diff | 通信 Wp | 通信 Wb | 通信 diff |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| static13_control | 0.8323 | null | +0.00% | +10.14% | -10.14% | +0.00% | +5.00% | -5.00% | +6.35% | +3.00% | +3.35% |
| static13_industry_neutral | 0.7020 | -13.03% | +10.33% | +10.14% | +0.18% | +3.34% | +5.00% | -1.66% | +8.91% | +3.00% | +5.91% |
| static13_industry_neutral_ep | 0.7780 | -5.42% | +7.07% | +10.14% | -3.07% | +7.17% | +5.00% | +2.17% | +7.86% | +3.00% | +4.86% |

### 电子/有色/通信配置变化（相对 control）

| variant | 电子 weight change | 电子 diff change | 有色 weight change | 有色 diff change | 通信 weight change | 通信 diff change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| static13_industry_neutral | +10.33% | +10.33% | +3.34% | +3.34% | +2.56% | +2.56% |
| static13_industry_neutral_ep | +7.07% | +7.07% | +7.17% | +7.17% | +1.50% | +1.50% |

## Beta 机制验证（validation 日超额对 HS300，NW20 HAC）

| variant | observations | beta_excess | beta_strategy | beta t | beta p | alpha annualized | alpha p | beta change vs control |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| static13_control | 186 | -0.4506 | +0.5494 | -5.9761 | +0.0000 | -3.61% | +0.6198 | null |
| static13_industry_neutral | 186 | -0.2059 | +0.7941 | -2.0372 | +0.0416 | -9.08% | +0.3134 | +24.47% |
| static13_industry_neutral_ep | 186 | -0.1907 | +0.8093 | -2.0046 | +0.0450 | -9.99% | +0.3027 | +25.99% |

### 机制解读

- control validation L1=0.8323，与 R637A static_equal 参考 L1=0.8323 一致。
- `static13_industry_neutral`：L1 变化 -13.03%（负=更接近 HS300），beta_excess 变化 +24.47%（正=向 0 靠近），validation 年化超额变化 -0.48%。
- `static13_industry_neutral_ep`：L1 变化 -5.42%（负=更接近 HS300），beta_excess 变化 +25.99%（正=向 0 靠近），validation 年化超额变化 -1.10%。

## 负知识

- 无。

## 已知限制

- R639 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；任何 symbol/hash 变化即 fail-closed。
- 行业中性化使用 r526 industry_history.parquet 的 as-of 行业分类（sha256 4f9fd44e...），是重建 proxy，不是严格发布时点 vintage；行业分类修订会让行业中性结果变化。
- 行业内 rank 的 bucket 定义为行业内当日该因子非空有效标的数；<5 时回退全池 rank。该阈值在运行前写死，不做敏感性搜索；回退频率在结果中披露。
- 行业中性化只改变评分横截面，不改变 industry_cap=3 的持仓行业上限；两个机制正交。
- 13 核心因子方向、EP 定义与方向、等权聚合、窗口、成本轴与 14 条 gate 阈值全部冻结复用；R639 不调参、不搜索、不放宽任何阈值。
- Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。
- 所有 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。

## 证据哈希与运行清单

- runner：`scripts/research_r639_industry_neutral_score.py` sha256 `6fc65937f6d537801a62fc9be94cd2fab52cac006d9e2dcb2c129b70cbc399e9`。
- preregistration：`data/factor_research/research/r639_industry_neutral_score_preregistration.json` sha256 `b7b9380bf1eb475bf89235714412a097194a90bc837e62e8a7cce58cf010e27f`。
- result：`data/factor_research/research/r639_industry_neutral_score_result.json`（结果发布时生成 sidecar）。
- markdown：`data/factor_research/research/r639_industry_neutral_score_result.md`（结果发布时生成 sidecar）。
- run_count：27；run matrix：27 行。

### Run manifests

| variant | window | cost | run_id | manifest_sha256 |
| --- | --- | --- | --- | --- |
| static13_control | full | 2x | 2c0617aba0 | 417f56bddb12af842dbcfd85e5283f14cc93d8bcf6aae330858901274bcda4e2 |
| static13_control | full | 3x | d0acca6381 | a4dd13355918d879db058ba7edcde6dd64b6578fc2372182484a139d412a17c4 |
| static13_control | full | 5x | ff41445f97 | 5e63d30d9d9b4bce36f555448754237165bb0f005fd38f7da84fda59a1c93c85 |
| static13_control | train | 2x | a4161d0c9e | 567a7dbde9bc0db4d0daf74d0e22ab3f2756c2dc5130933d1535682d9c90db96 |
| static13_control | train | 3x | bc6cb859d8 | f04f4f5c9112ecdd74f9b10f6d8bcaed122d080445a756206bafb702e6a6c5ea |
| static13_control | validation | 2x | b642945caa | f1f1750951ce1786f4638a0b60cd8b380e6eb5943bb758e5e142030210fb1523 |
| static13_control | validation | 3x | 9aa82d0d7a | 4998822874ea87829edd80a6f7bcfe84faad15ada37d1cbcddbf449a2cb9009a |
| static13_control | recent | 2x | 209ad4a5e6 | 118734126429582296b853b220995c7f86b63bf2d3a650eda23a3ce538bbac29 |
| static13_control | recent | 3x | a7f7843ccd | 272eaf2aaee5c62e680f36edf9bf173f9c736d779214cc3d2762db6aafc122fe |
| static13_industry_neutral | full | 2x | 52793ed4fc | 87d86dc8d9628e2c57e8d2dcfa66b7c62a25c7a7d5e0a7465f21ce506d4b3bf5 |
| static13_industry_neutral | full | 3x | ac7e329930 | f4762402355228ee4933473041792d6d59477f850e10ec48b56b7c5ac25bd405 |
| static13_industry_neutral | full | 5x | b1b03f619e | b36916c84d6fad079c15728dd72b4076fc32ee5c23e1f7e70085513dd8d6bd22 |
| static13_industry_neutral | train | 2x | 1052674746 | 306e32311fef831aa426e38fc98f88bbfe4102017a0f3a8d215431fe92a59a79 |
| static13_industry_neutral | train | 3x | 48f5295166 | 1cc3f942455a2753f3bb3cb7853a70ddf474f4bedff21fb709533ea7ac6f215e |
| static13_industry_neutral | validation | 2x | 3c412138b5 | 3703d548db852c4bf34e28f2bd510a164aa0a895563dd259b0aef6398cb0c4b3 |
| static13_industry_neutral | validation | 3x | b519829690 | 16bb564c0507fd6f5a4975c847e435c1c2bd5691b988155aebee5646aafd3746 |
| static13_industry_neutral | recent | 2x | f65c814923 | 74d96804ffa3f125b1868eca54add4ade7468398658e022c8c7d9b8d09195e62 |
| static13_industry_neutral | recent | 3x | 62a060af7a | dd3dc7251a81768fe896e68e3b3eaa6ccb114ae530489e86a08907eb791640e3 |
| static13_industry_neutral_ep | full | 2x | a1161f09dc | bb943f926729a6e44837ed7b78b515b64985f5ac9be8262b5543c2b5f1bf1dda |
| static13_industry_neutral_ep | full | 3x | 62d33a67e3 | b44b6db4c9642ad8cb811c31a1f4bbc9a2f34ce9ab2ba5c4ae0e6cfa6a988c5e |
| static13_industry_neutral_ep | full | 5x | 46c719c6e3 | 538bd55be6c72f647c11234578b9ea28b1116d1dd7198a477e0da09de242aaec |
| static13_industry_neutral_ep | train | 2x | 7a9fb1c4c7 | 0b1a668e01b1f6759acb529bb7e95820498558ff70f9f1c2ebbcbe8f0eda1937 |
| static13_industry_neutral_ep | train | 3x | 2dca3d921f | c61fa27e911a64690abfc2b2ca1f6a483d87aee7b335e243438b8525d9ac849d |
| static13_industry_neutral_ep | validation | 2x | 20d182f2d4 | 9ced18fb0b61a41b68252a2d45c36355c64e7f46a1021a9e736663987026072d |
| static13_industry_neutral_ep | validation | 3x | 35434ca1d5 | bc15c12ec3f71c25c49c77e4b2e72b7fab2cc3ebe7e5735d5ba55c778696e86d |
| static13_industry_neutral_ep | recent | 2x | fa9289cd54 | dc8926b4040c699895ca5a4a326c432a273df3a03aee8d4407d6e1e9751f6af8 |
| static13_industry_neutral_ep | recent | 3x | 4805c55bf2 | 62ba93cf59fe1bc752d5eb4c8f0934494604589ec5c3f782a58b9cdd9251a890 |
