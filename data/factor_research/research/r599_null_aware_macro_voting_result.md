# R599 R578 null-aware macro voting 修正

> research_type=`diagnostic_simulation`；机制缺陷修复诊断，不是 project_formal。

## 结论

- 合同结论：`rejected`
- research gate：`rejected`
- admitted：0 / rejected：1（enhancement variants）

## Main variant gate

| variant | train excess annual | train delta vs baseline | train p | train q | corr | validation excess annual | recent excess annual | status |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `r578_baseline` | +0.176500 | 0.000000 | — | — | 1.0 | -0.006794 | +0.107578 | baseline |
| `r599_null_aware` | +0.176500 | +0.000000 | None | None | 1.0 | -0.006794 | +0.103680 | reject |

## 污染段 2026-10-19..2026-11-05

| cost | baseline cumulative excess | null-aware cumulative excess | baseline positive ratio | null-aware positive ratio |
| --- | ---: | ---: | ---: | ---: |
| 2x | +0.044348 | +0.039928 | 0.571429 | 0.571429 |
| 3x | +0.043671 | +0.039237 | 0.571429 | 0.571429 |

## Extended 19 天增量（非 PIT，仅披露）

| cost | baseline excess annual | null-aware excess annual | delta annual | baseline incremental excess | null-aware incremental excess | delta incremental |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2x | +0.110450 | +0.107031 | -0.003419 | +0.001633 | +0.003727 | +0.002093 |
| 3x | +0.102215 | +0.100117 | -0.002098 | -0.000340 | +0.002767 | +0.003108 |

## Factor null-vote 比例（recent PIT）

| factor | pairs | null vote ratio | dates any null | dates all null |
| --- | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_cs_spread_60d` | 8 | 0.0251938 | 13/258 | 0/258 |
| `ext_alt_hs300_dividend_yield` | 5 | 0.03023256 | 13/258 | 0/258 |
| `ext_alt_hs300_fund_holding_ratio_low` | 7 | 0.02159468 | 13/258 | 0/258 |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | 2 | 0.0 | 0/258 | 0/258 |
| `ext_alt_hs300_holder_top10_share_chg_yoy` | 4 | 0.01356589 | 14/258 | 0/258 |
| `ext_alt_hs300_idio_vol_20d_low` | 7 | 0.01439646 | 13/258 | 0/258 |
| `ext_alt_hs300_idio_vol_40d_low` | 7 | 0.01439646 | 13/258 | 0/258 |
| `ext_alt_hs300_idio_vol_60d_low` | 6 | 0.01679587 | 13/258 | 0/258 |
| `ext_alt_hs300_lhb_event_count_20d_low` | 3 | 0.0503876 | 13/258 | 13/258 |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 4 | 0.0 | 0/258 | 0/258 |
| `ext_alt_hs300_short_ratio_low` | 7 | 0.02879291 | 13/258 | 0/258 |
| `ext_alt_hs300_vol_of_vol_20d_low` | 8 | 0.0251938 | 13/258 | 0/258 |
| `ext_alt_hs300_vol_of_vol_60d_low` | 5 | 0.04031008 | 13/258 | 0/258 |

## 边界

- R599 is a diagnostic simulation, not project_formal evidence; R578's admitted_for_research status is unchanged.
- The seven stale macros are a data-pipeline problem; R599 only changes voting semantics and does not repair data.
- R578.support_fraction is already null-aware; build_score_panel's fill-null/fixed-denominator path is the internal inconsistency being tested.
- The pollution window had zero fallback dates in both semantics; the defect changes active-set composition (12/14 dates), not fallback frequency.
- hsi_rel_hs300_20d has extra nulls at 2026-10-15 and 2026-11-23..2026-12-02; only the first is inside the R578 panel window.
- The extended recent window uses the non-PIT current_members.json extension and is diagnostic disclosure only.
- R599 does not modify R578, R591, R592, R593, or R598 bytes.
- The R587C/R581 panel retains the documented PIT survivorship limitation.
- No 5x warning, GBM suite, parameter search, active version, order, paper target, or production enablement is produced.
- The baseline is R578.build_score_panel and is asserted before variant scoring.
- Null-aware voting removes null votes from numerator and denominator; zero valid votes yields active=0.
- The extended diagnostic uses non-PIT current membership and never enters the gate.

## 负知识

- R599 is a diagnostic simulation, not project_formal evidence.
- R578 admitted_for_research status is not changed by R599.
- Variant statuses: r578_baseline=baseline, r599_null_aware=reject
- The seven stale macros are a data-pipeline problem; R599 does not repair data.
- The pollution window fallback did not trigger; the defect changes active-set composition, not fallback frequency.
- hsi_rel_hs300_20d has extra nulls outside the R578 panel window; the extended nulls are disclosure only.
- The extended 2026-12-02 window is non-PIT and is disclosure only.
