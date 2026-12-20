# R814 v9 strict-past R775 and asset-turnover plan

## Research question

On the frozen R630 283-symbol pool, does replacing the v9 `static13_cq` control
with strict-past R775, or adding a fixed high-direction asset-turnover rank,
change the cost-adjusted portfolio return and risk profile?

## Frozen design

- Research identity: `R814`, `project_formal`, trial family
  `r814_v9_strict_past_r775_and_turnover`.
- All three variants use only
  `alt_hs300_v9_sh_pit_2026_11_05` for extended stock factors and macro inputs.
- Score coverage is 2022-01-05 through 2026-11-05; the formal evaluation starts
  2022-05-05 to retain the strict-past macro warmup.
- Universe is the frozen R630 result's sorted 283 symbols. This fixed current
  membership has survivor bias and is not historical constituent membership.
- `static13_cq_v9_pit` reconstructs the R811A control from the 13 v9 core
  factors and R632B financial `uf_ep_roe_pb` / `uf_cash_quality` terms.
- `strict_past_r775_v9_pit` is R775's equal blend materialized by R802 from the
  v9 input axis and R803 trailing 252-finite-observation macro gate. The v9
  macro history before 2022-01-05 remains available to warm up that gate. Its
  `static13_cq` output must match the R811A control within `1e-9` before the
  strict-past candidate is admitted.
- `static13_cq_v9_pit_plus_asset_turnover_w0p05` blends the v9 control with a
  daily high-direction cross-sectional `asset_turnover_ttm` percentile at the
  fixed weight `0.05`. A null rank preserves the control score.
- No factor, direction, weight, window, or portfolio parameter search is
  permitted. The three variants run over the R811A 12-cell window/cost grid
  for 36 formal evidence-backed runs.

## Evidence and reporting

Before a future freeze/run, bind the v9 dataset configuration and partition
tree, the financial income and balance-sheet parts, published R809 and R811A
preregistration/result artifacts, R630 membership artifacts, H00300 snapshot,
all K-line window trees, runtime code, and all 21 prepared score digests.
Formal results must retain saved project manifests with passed lookahead and
execution-timing evidence.

Report full `000300.SH` price-index-excess and official `H00300` total-return
profiles. Report both pairwise deltas, `strict_past_r775_v9_pit` minus
`static13_cq_v9_pit`, and the turnover blend minus the same control. Candidate
registration records the published result SHA-256 and a Newey-West 20-lag
one-sided p-value against H00300, then closes the trial family.

Standard validation uses the R811A synthetic GBM shape: 100 deterministic
paths, four scenarios, beta values 0.0 and 0.5, 126 evaluation days, 30
assets, and 2x/3x/5x costs. Attach distribution and constraint PNGs and include
the standard-validation receipt in result metrics.

## Phase A boundary

This file records the preregistered design only. Phase A may run design and
schema checks, but does not freeze the preregistration, run formal backtests,
publish results, or write anything under `data/`.

## Known limitations

- The fixed current R630 pool does not eliminate survivorship bias.
- Strict-past threshold construction does not prove source quality beyond the
  exact bound v9 snapshot.
- Asset-turnover performance is a portfolio-level increment, not an isolated
  causal effect.
- Historical folds, validation, recent, and full windows are not independent
  forward out-of-sample observations.
