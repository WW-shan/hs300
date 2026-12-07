# R636 — 宏观门控 × 扩展评分（EP / log_amount）交互验证

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`。

## 结论摘要

- 固定池直接复用 R630：283 只；symbol hash `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`。
- R630 static13 control 9-run 逐位一致性：`True`。
- R578 conditional score 重建：null_mismatch=0，max_abs_diff=0.0。
- `conditional_ep`：14 条 gate 12 通过 / 2 失败；结论 `rejected`。
- `conditional_log_amount`：14 条 gate 12 通过 / 2 失败；结论 `rejected`。
- `conditional_ep_log_amount`：14 条 gate 11 通过 / 3 失败；结论 `rejected`。

## 条件注入语义（R578 真实结构）

- R578 的 `score` **不是** 对 `core_score` 做标量乘数，而是逐核心因子的二元选择门控：每个核心因子沿用 R577A 已确认 pair 的宏观状态多数投票。
- `support = sum(pair vote, 宏观状态为 null 时计 0) / 该因子的 confirmed pair 数`；`support >= 0.5` 的核心因子进入等权 composite。
- 活跃核心因子数 `< 2` 时 fallback：13 个核心因子全部权重 1；此时 R578 `score` 与 13 因子 `core_score` 一致。
- 新因子没有 pair，不能参与投票；本研究的显式冻结注入方式是：新因子以权重 1 常开进入底层等权 composite。
- 因此 `conditional_ep` / `conditional_log_amount` / `conditional_ep_log_amount` 在门控活跃期 = 活跃核心因子 rank 与新因子 rank 的等权均值；fallback 期 = 含新因子的 extended core_score。
- 本注入没有重训 pair、没有改变 support 阈值 0.5、没有改变 `MIN_ACTIVE_FACTORS=2`，也没有改变 null-as-zero 语义。
- fallback 频率（按评估窗口）：full=5658/309005 (1.83%); train=564/183498 (0.31%); validation=4528/52575 (8.61%); recent=566/72932 (0.78%)。

## 4 variant × 窗口 × 成本数字

| variant | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_hs300_recent | validation_excess_hs300_annual | excess_sharpe | downside_capture | upside_capture |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| static13_control | full | 2x | +85.34% | +15.29% | +1.0800 | -16.08% | +14.93% | null | null | +1.0547 | -1.2910 | +1.0898 |
| static13_control | full | 3x | +80.35% | +14.56% | +1.0400 | -16.53% | +14.20% | null | null | +1.0142 | -1.2294 | +1.0419 |
| static13_control | full | 5x | +70.55% | +13.10% | +0.9400 | -17.51% | +12.71% | null | null | +0.9124 | -1.1001 | +0.9509 |
| static13_control | train | 2x | +81.58% | +26.06% | +1.6100 | -13.37% | +26.62% | null | null | +1.6443 | -2.2535 | +2.2864 |
| static13_control | train | 3x | +78.38% | +25.20% | +1.5700 | -13.59% | +25.75% | null | null | +1.6044 | -2.1778 | +2.2118 |
| static13_control | validation | 2x | +6.00% | +8.22% | +0.7300 | -6.13% | -14.35% | null | null | -1.2744 | null | +0.3398 |
| static13_control | validation | 3x | +5.40% | +7.39% | +0.6700 | -6.15% | -15.13% | null | null | -1.3721 | null | +0.3059 |
| static13_control | recent | 2x | -2.02% | -1.98% | -0.1000 | -15.49% | +7.21% | null | null | null | -0.1168 | -0.1859 |
| static13_control | recent | 3x | -2.70% | -2.64% | -0.1500 | -15.76% | +6.54% | null | null | null | -0.0594 | -0.1889 |
| conditional_ep | full | 2x | +100.63% | +17.41% | +1.1200 | -14.85% | +17.08% | null | null | +1.0989 | -0.6894 | +1.8557 |
| conditional_ep | full | 3x | +95.03% | +16.65% | +1.0800 | -15.18% | +16.31% | null | null | +1.0579 | -0.6259 | +1.8050 |
| conditional_ep | full | 5x | +84.31% | +15.14% | +0.9900 | -15.86% | +14.78% | null | null | +0.9665 | -0.5004 | +1.7041 |
| conditional_ep | train | 2x | +58.87% | +19.69% | +1.1700 | -12.45% | +20.27% | null | null | +1.2046 | -1.1026 | +2.4351 |
| conditional_ep | train | 3x | +56.15% | +18.89% | +1.1300 | -12.67% | +19.48% | null | null | +1.1651 | -1.0285 | +2.3700 |
| conditional_ep | validation | 2x | +8.80% | +12.11% | +1.0500 | -7.08% | -10.67% | null | null | -0.9251 | null | +0.4984 |
| conditional_ep | validation | 3x | +8.23% | +11.32% | +0.9900 | -7.18% | -11.42% | null | null | -0.9989 | null | +0.4662 |
| conditional_ep | recent | 2x | -4.11% | -4.01% | -0.2800 | -16.49% | +5.16% | null | null | null | -0.0847 | -0.2833 |
| conditional_ep | recent | 3x | -4.85% | -4.74% | -0.3400 | -16.76% | +4.44% | null | null | null | -0.0199 | -0.2864 |
| conditional_log_amount | full | 2x | +97.89% | +17.04% | +1.1100 | -14.80% | +16.71% | null | null | +1.0883 | -0.7730 | +1.8337 |
| conditional_log_amount | full | 3x | +92.86% | +16.35% | +1.0700 | -15.12% | +16.01% | null | null | +1.0475 | -0.7058 | +1.7951 |
| conditional_log_amount | full | 5x | +82.61% | +14.89% | +0.9900 | -15.79% | +14.53% | null | null | +0.9662 | -0.5851 | +1.6970 |
| conditional_log_amount | train | 2x | +86.97% | +27.51% | +1.5600 | -12.19% | +28.05% | null | null | +1.5906 | -1.5112 | +3.4973 |
| conditional_log_amount | train | 3x | +83.71% | +26.64% | +1.5200 | -12.22% | +27.18% | null | null | +1.5511 | -1.4307 | +3.4279 |
| conditional_log_amount | validation | 2x | +10.05% | +13.85% | +1.0700 | -7.11% | -9.01% | null | null | -0.6963 | null | +0.5687 |
| conditional_log_amount | validation | 3x | +9.43% | +12.98% | +1.0100 | -7.21% | -9.84% | null | null | -0.7653 | null | +0.5336 |
| conditional_log_amount | recent | 2x | -6.89% | -6.73% | -0.5100 | -17.27% | +2.44% | null | null | null | +0.3172 | -0.1966 |
| conditional_log_amount | recent | 3x | -7.51% | -7.35% | -0.5600 | -17.57% | +1.83% | null | null | null | +0.3704 | -0.1997 |
| conditional_ep_log_amount | full | 2x | +68.16% | +12.73% | +0.8900 | -16.88% | +12.34% | null | null | +0.8629 | -0.6100 | +1.3045 |
| conditional_ep_log_amount | full | 3x | +63.39% | +11.99% | +0.8400 | -17.32% | +11.59% | null | null | +0.8118 | -0.5482 | +1.2553 |
| conditional_ep_log_amount | full | 5x | +54.64% | +10.57% | +0.7600 | -18.18% | +10.16% | null | null | +0.7302 | -0.4327 | +1.1592 |
| conditional_ep_log_amount | train | 2x | +56.60% | +19.02% | +1.2000 | -11.31% | +19.61% | null | null | +1.2372 | -1.0550 | +2.4057 |
| conditional_ep_log_amount | train | 3x | +53.93% | +18.23% | +1.1500 | -11.50% | +18.82% | null | null | +1.1873 | -0.9824 | +2.3416 |
| conditional_ep_log_amount | validation | 2x | +12.32% | +17.05% | +1.2900 | -6.47% | -5.98% | null | null | -0.4528 | null | +0.6974 |
| conditional_ep_log_amount | validation | 3x | +11.65% | +16.10% | +1.2300 | -6.49% | -6.88% | null | null | -0.5257 | null | +0.6594 |
| conditional_ep_log_amount | recent | 2x | -2.29% | -2.24% | -0.1200 | -13.10% | +6.94% | null | null | null | -0.2363 | -0.2716 |
| conditional_ep_log_amount | recent | 3x | -2.95% | -2.89% | -0.1700 | -13.41% | +6.30% | null | null | null | -0.1789 | -0.2747 |

## 三方对照（2x 基础成本）

| 项目 | full excess | validation excess | recent excess | validation 距 -2% 底线 |
| --- | ---: | ---: | ---: | ---: |
| R630 static13 | +14.93% | -14.35% | +7.21% | -12.35% |
| R630 conditional_equal | +14.87% | -5.07% | +6.91% | -3.07% |
| R635 static13+EP | +15.97% | -10.91% | +6.62% | -8.91% |
| R636 conditional_ep | +17.08% | -10.67% | +5.16% | -8.67% |
| R636 conditional_log_amount | +16.71% | -9.01% | +2.44% | -7.01% |
| R636 conditional_ep_log_amount | +12.34% | -5.98% | +6.94% | -3.98% |

### validation 相对差异

| variant | vs R630 static | vs R630 conditional | vs R635 EP |
| --- | ---: | ---: | ---: |
| conditional_ep | +3.68% | -5.60% | +0.24% |
| conditional_log_amount | +5.34% | -3.94% | +1.89% |
| conditional_ep_log_amount | +8.37% | -0.91% | +4.92% |

## 逐 variant 14 gate 判定

### conditional_ep

| check | value | threshold | operator | result |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -0.6894 | 1.0 | < | PASS |
| excess_sharpe_min | +1.0989 | 0.4 | >= | PASS |
| formal_evidence_all_passed | true | True | == | PASS |
| full_beats_static13_control | +17.08% vs +14.93% (spread +2.15%) | 0.0 | spread> | PASS |
| full_excess_annual_min | +17.08% | 0.08 | >= | PASS |
| no_leverage_max_exposure | 0.9858 | 1.0 | <= | PASS |
| primary_core_excess | true | True | == | PASS |
| primary_symmetric_capture_diagnostic | true | True | == | PASS |
| recent_beats_static13_control | +5.16% vs +7.21% (spread -2.05%) | 0.0 | spread> | FAIL |
| recent_excess_annual_positive | +5.16% | 0.0 | > | PASS |
| stress_3x_excess_annual_min | +16.31% | 0.06 | >= | PASS |
| upside_capture_min_defensive | +1.8557 | 0.0 | > | PASS |
| validation_beats_static13_control | -10.67% vs -14.35% (spread +3.68%) | 0.0 | spread> | PASS |
| validation_excess_noise_floor | -10.67% | -0.02 | >= | FAIL |

**mirror（static13_control 作 primary）失败项：** full_beats_extension_control, validation_beats_extension_control, validation_excess_noise_floor

### conditional_log_amount

| check | value | threshold | operator | result |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -0.7730 | 1.0 | < | PASS |
| excess_sharpe_min | +1.0883 | 0.4 | >= | PASS |
| formal_evidence_all_passed | true | True | == | PASS |
| full_beats_static13_control | +16.71% vs +14.93% (spread +1.77%) | 0.0 | spread> | PASS |
| full_excess_annual_min | +16.71% | 0.08 | >= | PASS |
| no_leverage_max_exposure | 0.9858 | 1.0 | <= | PASS |
| primary_core_excess | true | True | == | PASS |
| primary_symmetric_capture_diagnostic | true | True | == | PASS |
| recent_beats_static13_control | +2.44% vs +7.21% (spread -4.77%) | 0.0 | spread> | FAIL |
| recent_excess_annual_positive | +2.44% | 0.0 | > | PASS |
| stress_3x_excess_annual_min | +16.01% | 0.06 | >= | PASS |
| upside_capture_min_defensive | +1.8337 | 0.0 | > | PASS |
| validation_beats_static13_control | -9.01% vs -14.35% (spread +5.34%) | 0.0 | spread> | PASS |
| validation_excess_noise_floor | -9.01% | -0.02 | >= | FAIL |

**mirror（static13_control 作 primary）失败项：** full_beats_extension_control, validation_beats_extension_control, validation_excess_noise_floor

### conditional_ep_log_amount

| check | value | threshold | operator | result |
| --- | ---: | ---: | --- | --- |
| downside_capture_max | -0.6100 | 1.0 | < | PASS |
| excess_sharpe_min | +0.8629 | 0.4 | >= | PASS |
| formal_evidence_all_passed | true | True | == | PASS |
| full_beats_static13_control | +12.34% vs +14.93% (spread -2.59%) | 0.0 | spread> | FAIL |
| full_excess_annual_min | +12.34% | 0.08 | >= | PASS |
| no_leverage_max_exposure | 0.9858 | 1.0 | <= | PASS |
| primary_core_excess | true | True | == | PASS |
| primary_symmetric_capture_diagnostic | true | True | == | PASS |
| recent_beats_static13_control | +6.94% vs +7.21% (spread -0.26%) | 0.0 | spread> | FAIL |
| recent_excess_annual_positive | +6.94% | 0.0 | > | PASS |
| stress_3x_excess_annual_min | +11.59% | 0.06 | >= | PASS |
| upside_capture_min_defensive | +1.3045 | 0.0 | > | PASS |
| validation_beats_static13_control | -5.98% vs -14.35% (spread +8.37%) | 0.0 | spread> | PASS |
| validation_excess_noise_floor | -5.98% | -0.02 | >= | FAIL |

**mirror（static13_control 作 primary）失败项：** validation_beats_extension_control, validation_excess_noise_floor

## 控制一致性

- R630 static_equal 9 run 对比：pass=True，mismatches=[]。
- 13 因子 core_score 重算：null_mismatch=0，max_abs_diff=4.263256414560601e-14。
- R578 conditional score 重算：null_mismatch=0，max_abs_diff=0.0。

## 因子绑定

- EP：`uf_ep_roe_pb`，custom file sha256 `bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19`，definition fingerprint `sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e`，sign=+1。
- log_amount：definition fingerprint `sha256:563f66b709fa3c82c9560d49ccdc6d2ba3e12b214c0e66ef96f7d6220b69628a`，sign=-1（train_sign）。
- R634A 明确提示：log_amount validation 增量 IC 近零（+0.000161）且 scale_free=false，本组合变体不假定其有效。

## 哈希与证据

- runner SHA-256：`4f741ffea21764cf091219ccb633aff434516cbf3b0f39ba4f0f7ba9e04a76c2`。
- preregistration SHA-256：`9cb994a7458ae32c6e8b96ba9882040b8ef32004938d77f1be5a2450bb45905f`。
- prepared matrix full close：`fce34220b6aff42c35547d6d8c7e05c5eb0c1c053013635a7f15bc46dd45d7cf`。
- 36 个 run manifest 已写入 `metrics.run_manifests`。

## 已知限制

- R636 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值。
- R578 的真实 conditional 语义是逐核心因子的二元选择门控，不是对 core_score 的标量乘数：support = sum(pair votes with null state=0)/该因子 pair 数，support>=0.5 的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。
- 新因子没有 R577A/R578 confirmed pair，不参与门控投票，只能以权重 1 常开进入底层等权 composite；因此 conditional_ep / conditional_log_amount / conditional_ep_log_amount 的 active 期 = 活跃核心因子 rank 与新因子 rank 的等权均值，fallback 期 = 含新因子的 extended core_score。不得把本注入方式解释为对新因子本身做了宏观择时。
- EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., definition fingerprint=sha256:93f5f75c..., direction=high/sign=+1；不重新定向或调参。
- log_amount 来自 R634A：definition fingerprint=sha256:563f66b7..., orientation_sign=-1（train_sign，direction=low）；R634A 明确提示 validation 增量 IC 近零（+0.000161）且 scale_free=false，组合层不得假定其有效；R636 照跑并如实报告负知识。
- 所有 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- R630 static13 control 必须与 R630 已发布 static_equal 的 9 个 run 逐位一致；任何不一致即 fail-closed，不发布扩展结论。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。

## 负知识

- conditional_ep rejected: recent_beats_static13_control=+5.16% vs +7.21% (spread -2.05%) (FAIL by -0.0205); validation_excess_noise_floor=-10.67% (FAIL by -0.0867)
- conditional_log_amount rejected: recent_beats_static13_control=+2.44% vs +7.21% (spread -4.77%) (FAIL by -0.0477); validation_excess_noise_floor=-9.01% (FAIL by -0.0701)
- conditional_ep_log_amount rejected: full_beats_static13_control=+12.34% vs +14.93% (spread -2.59%) (FAIL by -0.0259); recent_beats_static13_control=+6.94% vs +7.21% (spread -0.26%) (FAIL by -0.0026); validation_excess_noise_floor=-5.98% (FAIL by -0.0398)
- mirror static13_control vs conditional_ep: full_beats_extension_control=+14.93% vs +17.08% (spread -2.15%) (FAIL by -0.0215); validation_beats_extension_control=-14.35% vs -10.67% (spread -3.68%) (FAIL by -0.0368); validation_excess_noise_floor=-14.35% (FAIL by -0.1235)
- mirror static13_control vs conditional_log_amount: full_beats_extension_control=+14.93% vs +16.71% (spread -1.77%) (FAIL by -0.0177); validation_beats_extension_control=-14.35% vs -9.01% (spread -5.34%) (FAIL by -0.0534); validation_excess_noise_floor=-14.35% (FAIL by -0.1235)
- mirror static13_control vs conditional_ep_log_amount: validation_beats_extension_control=-14.35% vs -5.98% (spread -8.37%) (FAIL by -0.0837); validation_excess_noise_floor=-14.35% (FAIL by -0.1235)
