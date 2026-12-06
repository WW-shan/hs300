# R602 v5 宏观数据修复后 R578 组合重测

> research_type=`diagnostic_simulation`；诊断模拟，不是 project_formal。

## 结论

- 合同结论：`rejected`
- research gate：`rejected`
- admitted：0 / rejected：1（primary enhancement）
- v5 tree sha256：`0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952`

## Variant 主窗口

| variant | train excess | validation excess | recent excess | train delta | validation delta | recent delta | recent one-sided p | status |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `v3_baseline` | +0.176500 | -0.006794 | +0.107578 | — | — | — | — | baseline |
| `v5_null_as_zero` | +0.176500 | -0.006794 | +0.107578 | +0.000000 | +0.000000 | +0.000000 | — | control |
| `v5_null_aware` | +0.176500 | -0.006794 | +0.106603 | +0.000000 | +0.000000 | -0.000974 | 0.6617615881 | reject |

## 污染段 2026-10-19..2026-11-05

| cost | v3 baseline cumulative | v5 null-as-zero cumulative | v5 null-aware cumulative | null-aware delta vs v3 |
| --- | ---: | ---: | ---: | ---: |
| 2x | +0.044348 | +0.044348 | +0.043200 | -0.001076 |
| 3x | +0.043671 | +0.043671 | +0.042514 | -0.001086 |

## Extended 19 天增量（非 PIT，仅披露）

| cost | variant | extended recent annual | delta annual vs v3 | incremental 19d excess | delta incremental vs v3 |
| --- | --- | ---: | ---: | ---: | ---: |
| 2x | `v3_baseline` | +0.110450 | — | +0.001633 | — |
| 2x | `v5_null_as_zero` | +0.094615 | -0.015835 | -0.012995 | -0.014629 |
| 2x | `v5_null_aware` | +0.090275 | -0.020175 | -0.015051 | -0.016685 |
| 3x | `v3_baseline` | +0.102215 | — | -0.000340 | — |
| 3x | `v5_null_as_zero` | +0.087670 | -0.014545 | -0.014000 | -0.013660 |
| 3x | `v5_null_aware` | +0.083740 | -0.018475 | -0.015657 | -0.015317 |

## v5 macro recent 覆盖

| macro | v5 status | last valid | recent non-null | tail non-null | extension non-null |
| --- | --- | --- | ---: | ---: | ---: |
| `ah_premium_chg_1m` | stale | 2026-10-16 | 244/258 | 0/14 | 0/19 |
| `ah_premium_z` | stale | 2026-10-16 | 244/258 | 0/14 | 0/19 |
| `cpi_yoy` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `hs300_turnover_z` | repaired | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `hsciei_mom_20d` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `hsi_mom_20d` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `hsi_rel_hs300_20d` | repaired | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `m1_m2_scissors` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `m2_yoy` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `margin_safety_z` | repaired | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `market_breadth_above_ma20` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `market_trend_score` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `nh_nl_diff_20d` | repaired | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `nh_nl_diff_z` | repaired | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `pmi` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `qvix_z_252` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `shibor_3m` | unchanged | 2026-12-02 | 258/258 | 14/14 | 19/19 |
| `shibor_tightness_z` | repaired | 2026-12-02 | 258/258 | 14/14 | 19/19 |

## v3 vs v5 一致性

| window | macro dates | macro max abs diff | macro null mismatches | factor rows | factor max abs diff | factor null mismatches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 649 | 0.0 | 0 | 297891 | 0.0 | 0 |
| validation | 186 | 0.0 | 0 | 85374 | 0.0 | 0 |

## 边界

- R602 is a diagnostic simulation, not project_formal evidence; R578's admitted_for_research status is unchanged.
- v5 repairs six of eight stale macro fields; ah_premium_z and ah_premium_chg_1m remain stale because the AH spot endpoint returned ProxyError.
- v5 vs v3 values are expected to match in train and validation; any train/validation delta should reflect only factor/macro splice effects, which are checked before interpretation.
- The extended 2026-12-02 window uses non-PIT current_members.json and is disclosure only.
- Recent has only 14 pollution-window trading days and 19 extended sessions; a positive direction can remain statistically underpowered.
- R602 does not modify R578, R591, R592, R593, R599, or the global VERSIONED_FULL_EXT_DATASET constant.
- No 5x warning, GBM suite, parameter search, active version, order, paper target, or production enablement is produced.
- The v3 baseline is R578.build_score_panel and is asserted before variant scoring.
- v5 null-as-zero is a control; only v5 null-aware is gated.

## 负知识

- R602 is a diagnostic simulation, not project_formal evidence.
- R578 admitted_for_research status is not changed by R602.
- Variant statuses: v3_baseline=baseline, v5_null_as_zero=control, v5_null_aware=reject
- v5 repairs six of eight stale macro fields; AH premium remains stale.
- The extended 2026-12-02 window is non-PIT and is disclosure only.
