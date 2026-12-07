# R618 R578 宏观字段 leave-one-macro-out 消融

> 研究类型：`diagnostic_simulation`；仅作归因/稳健性诊断，不是准入。
> 20 个主变体 = baseline + 18 leave-one-macro + both_ah_removed。
> 窗口：train / validation / recent，PIT 截止 2026-11-05。
> 主成本：2x；3x 只对 baseline 与 |train delta| top-3 做压力披露。
> R578 原语义：null-as-zero；不引入 R599 null-aware voting。

## 结论

- 结论：`diagnostic_only`
- baseline train / validation / recent 年化超额：+23.20% / -6.09% / +2.59%
- 关键 macro（去掉后 train 下降最多）：`shibor_tightness_z`，delta -6.76%
- 冗余 macro（train delta >= -1e-10）：`margin_safety_z`, `pmi`, `m1_m2_scissors`, `cpi_yoy`
- AH 双字段同时去掉：`materially_fragile`；AH removal materially weakens R578
- BH 准入：未执行（`bh_admission_run=false`）。

## Baseline 一致性

- max |score diff|：0.000e+00
- max |core_score diff|：0.000e+00
- active_factor_count 全等：True
- R578 发布 coverage 全等：True

## 20 变体：2x 年化超额（按 train delta 升序）

| 变体 | 去掉 macro | pairs | train | Δtrain | validation | Δval | recent | Δrecent | NW20 p(train) | corr(train) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| leave_one__shibor_tightness_z | shibor_tightness_z | 67 | +16.44% | -6.76% | -16.34% | -10.25% | +2.24% | -0.35% | 0.203 | 0.950 |
| leave_one__market_trend_score | market_trend_score | 67 | +17.01% | -6.18% | -7.96% | -1.87% | +8.63% | +6.04% | 0.128 | 0.951 |
| leave_one__market_breadth_above_ma20 | market_breadth_above_ma20 | 68 | +17.06% | -6.14% | -9.62% | -3.53% | +6.07% | +3.47% | 0.057 | 0.957 |
| both_ah_removed | ah_premium_chg_1m, ah_premium_z | 56 | +17.60% | -5.59% | -17.93% | -11.83% | +2.32% | -0.27% | 0.265 | 0.933 |
| leave_one__qvix_z_252 | qvix_z_252 | 67 | +18.14% | -5.06% | -9.62% | -3.53% | +0.19% | -2.40% | 0.189 | 0.950 |
| leave_one__hs300_turnover_z | hs300_turnover_z | 70 | +20.10% | -3.10% | -6.09% | +0.00% | +1.06% | -1.53% | 0.329 | 0.960 |
| leave_one__hsi_mom_20d | hsi_mom_20d | 70 | +20.90% | -2.30% | -3.13% | +2.96% | +2.58% | -0.02% | 0.566 | 0.968 |
| leave_one__nh_nl_diff_z | nh_nl_diff_z | 71 | +21.00% | -2.20% | -6.09% | +0.00% | +2.59% | +0.00% | 0.506 | 0.967 |
| leave_one__m2_yoy | m2_yoy | 67 | +21.20% | -2.00% | -14.06% | -7.97% | -2.55% | -5.15% | 0.602 | 0.958 |
| leave_one__hsciei_mom_20d | hsciei_mom_20d | 66 | +21.30% | -1.89% | -18.47% | -12.38% | +4.03% | +1.43% | 0.590 | 0.965 |
| leave_one__shibor_3m | shibor_3m | 71 | +21.62% | -1.58% | -6.09% | +0.00% | +2.59% | +0.00% | 0.525 | 0.984 |
| leave_one__nh_nl_diff_20d | nh_nl_diff_20d | 71 | +22.08% | -1.11% | -5.82% | +0.27% | +0.65% | -1.94% | 0.717 | 0.965 |
| leave_one__ah_premium_chg_1m | ah_premium_chg_1m | 63 | +22.92% | -0.28% | -14.25% | -8.15% | +2.00% | -0.60% | 0.965 | 0.938 |
| leave_one__ah_premium_z | ah_premium_z | 66 | +22.99% | -0.20% | -9.45% | -3.36% | +4.76% | +2.17% | 0.969 | 0.945 |
| leave_one__hsi_rel_hs300_20d | hsi_rel_hs300_20d | 72 | +23.07% | -0.12% | -6.09% | +0.00% | +3.22% | +0.62% | 0.963 | 0.992 |
| full_baseline | — | 73 | +23.20% | +0.00% | -6.09% | +0.00% | +2.59% | +0.00% | n/a | 1.000 |
| leave_one__cpi_yoy | cpi_yoy | 72 | +23.89% | +0.69% | -6.09% | +0.00% | +7.16% | +4.57% | 0.866 | 0.959 |
| leave_one__m1_m2_scissors | m1_m2_scissors | 71 | +23.99% | +0.79% | -10.06% | -3.97% | +3.07% | +0.48% | 0.319 | 0.999 |
| leave_one__pmi | pmi | 71 | +25.08% | +1.89% | -9.24% | -3.15% | +5.04% | +2.45% | 0.558 | 0.968 |
| leave_one__margin_safety_z | margin_safety_z | 71 | +25.49% | +2.29% | -5.88% | +0.21% | +3.07% | +0.48% | 0.356 | 0.990 |

## 消融影响排序

按 |Δtrain excess_hs300_annual| 降序；关键 macro 取 train delta 最负者。

| rank | macro removed | |Δtrain| | Δtrain |
| ---: | --- | ---: | ---: |
| 1 | `shibor_tightness_z` | 6.76% | -6.76% |
| 2 | `market_trend_score` | 6.18% | -6.18% |
| 3 | `market_breadth_above_ma20` | 6.14% | -6.14% |
| 4 | `qvix_z_252` | 5.06% | -5.06% |
| 5 | `hs300_turnover_z` | 3.10% | -3.10% |
| 6 | `hsi_mom_20d` | 2.30% | -2.30% |
| 7 | `margin_safety_z` | 2.29% | +2.29% |
| 8 | `nh_nl_diff_z` | 2.20% | -2.20% |
| 9 | `m2_yoy` | 2.00% | -2.00% |
| 10 | `hsciei_mom_20d` | 1.89% | -1.89% |
| 11 | `pmi` | 1.89% | +1.89% |
| 12 | `shibor_3m` | 1.58% | -1.58% |
| 13 | `nh_nl_diff_20d` | 1.11% | -1.11% |
| 14 | `m1_m2_scissors` | 0.79% | +0.79% |
| 15 | `cpi_yoy` | 0.69% | +0.69% |
| 16 | `ah_premium_chg_1m` | 0.28% | -0.28% |
| 17 | `ah_premium_z` | 0.20% | -0.20% |
| 18 | `hsi_rel_hs300_20d` | 0.12% | -0.12% |

## AH 专项

| 变体 | Δtrain | Δvalidation | Δrecent | 分类 |
| --- | ---: | ---: | ---: | --- |
| `leave_one__ah_premium_chg_1m` | -0.28% | -8.15% | -0.60% | `materially_fragile` |
| `leave_one__ah_premium_z` | -0.20% | -3.36% | +2.17% | `materially_fragile` |
| `both_ah_removed` | -5.59% | -11.83% | -0.27% | `materially_fragile` |

- 判定容差：三窗口均不低于 -0.5% 为 redundant；任一窗口不高于 -2.0% 为 materially_fragile，其余 mixed_non_material。
- AH 字段停更披露：['ah_premium_chg_1m', 'ah_premium_z'] 在 2026-10-16 后为 null；当前结果同时反映真实冗余与 null-as-zero 行为。

## 3x 压力披露

| 变体 | train | validation | recent |
| --- | ---: | ---: | ---: |
| `full_baseline` | +22.44% | -6.91% | +2.01% |
| `leave_one__shibor_tightness_z` | +15.61% | -17.19% | +1.58% |
| `leave_one__market_trend_score` | +16.27% | -8.76% | +7.98% |
| `leave_one__market_breadth_above_ma20` | +16.28% | -10.38% | +5.43% |

## Gate

- all_20_variants_2x_complete: 通过
- baseline_score_values_match_r578: 通过
- all_variants_have_complete_windows: 通过
- ah_special_variants_complete: 通过
- stress_3x_complete: 通过
- all_formal_evidence_pass: 通过
- baseline_published_coverage_match: 通过

## 标准验证

- GBM：`not_applicable`（纯历史归因，无合成行情主张）
- parameter MC：`not_applicable`（R578 参数与 73-pair 集冻结，无搜索）

## 已知限制

- R618 is diagnostic attribution, not project_formal evidence and not a new strategy admission.
- The 73 pairs were confirmed by R577A on the same historical factor and macro sample; this ablation is not independent out-of-sample evidence and does not use BH admission.
- The ablation preserves R578 null-as-zero voting: null macro states contribute zero votes with the full pair denominator. R599's null-aware voting correction is intentionally not applied.
- AH-premium fields are documented as null after 2026-10-16; recent-window results therefore describe both macro redundancy and the null-as-zero response to the missing tail.
- Confidence in an individual macro is limited by its pair multiplicity and factor overlap; leave-one-macro removal is not a clean causal intervention.
- Only the 2x cost is run for all 20 variants; 3x is a limited stress disclosure for baseline plus the top three leave-one variants.
- HS300 membership and industry history are reconstruction proxies rather than strict exchange-vintage PIT data.
- Equal sizing, open_t+1 execution, no leverage, and maximum exposure 100% are frozen from R578.
- No active version, orders, paper target, synchronization, collection, scheduler, or production enablement is produced.

## 证据

- R578 result SHA-256：`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- R578 prereg SHA-256：`4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`
- R578 runner SHA-256：`11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- 原始 73-pair hash：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`
