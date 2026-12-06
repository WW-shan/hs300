# R598 R578 + ocf_debt 2D gating

> research_type=`diagnostic_simulation`；诊断组合模拟，不是 project_formal。

## 结论

- 合同结论：`rejected`
- research gate：`rejected`
- admitted：0 / rejected：2
- ocf_debt factors：7；pair sha256：`e6f7a0ef95a073df14a972da26cd75b95929eac76605c1bd875e8306b365fd70`

## Variant gate

| variant | train excess annual | train p | train q | baseline corr | validation excess annual | recent excess annual | status |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `r578_baseline` | +0.176500 | 1.0 | None | 1.0 | -0.006794 | +0.107578 | baseline |
| `r598_ocf_debt_conditioned` | +0.196270 | 0.5444894718 | 1.0 | 0.93959251 | -0.103654 | +0.003004 | reject |
| `r598_ocf_debt_only_fallback` | +0.163924 | 0.8396587706 | 1.0 | 0.89911695 | -0.104977 | +0.125211 | reject |

## 边界

- R598 is a diagnostic simulation, not project_formal evidence; R578's admitted_for_research status is unchanged.
- R598 uses R595 OOS-validated ocf_debt pair directions, but the portfolio gate uses train+validation+recent rather than the R595 OOS-only window.
- ocf_debt is a symbol-row cross-sectional state, not a date-level macro state.
- Strict R526 PIT membership is used; no current_members.json extension.
- The R587C/R581 panel retains the documented PIT survivorship limitation.
- R597 conditional sleeve failure and R598 2D gating are different mechanisms; R598 does not inherit R597's variant status.
- No 5x warning, GBM suite, parameter search, active version, order, paper target, or production enablement is produced.
- The baseline is R578.build_score_panel; R598's frame reconstruction is asserted to match it before variants are scored.
- The conditional support denominator increases by one only for the seven R595 ocf_debt factors.
- The only_fallback variant is a mechanistic control, not a replacement for R578.

## 负知识

- R598 is a diagnostic portfolio simulation, not project_formal evidence.
- R578 admitted_for_research status is not changed by R598.
- Variant statuses: r578_baseline=baseline, r598_ocf_debt_conditioned=reject, r598_ocf_debt_only_fallback=reject
- Validation and recent windows are prescribed robustness gates; they are not used to fit or tune the ocf_debt vote or any portfolio weight.
- The ocf_debt vote uses R595 OOS direction; R598's portfolio windows include train and validation, so this is not an independent OOS test.
