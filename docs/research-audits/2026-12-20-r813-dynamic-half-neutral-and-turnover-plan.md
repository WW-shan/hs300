# R813 Dynamic Half-Neutral and Asset-Turnover Plan

## Phase A scope

This plan preregisters a four-variant follow-up to R812A/R809/R811A. Phase A adds the runner and contract tests only. It does not freeze preregistration, execute backtests, write research artifacts, or change anything under `data/`.

## Question and hypotheses

Does combining a daily global member percentile with a point-in-time industry percentile retain useful cross-sector signal while reducing within-sector concentration, and does a small asset-turnover rank contribution add value without lookahead?

- The global PIT-cap candidate uses daily 0–100 active-member ranks of v9 `static13_cq` and preserves the full cross-sector spread.
- The half-neutral candidate uses `0.5 * global_member_percentile + 0.5 * within_pit_industry_percentile`. Null PIT industries and industries with fewer than three finite scores use the global percentile.
- The asset-turnover candidate derives strict-past TTM turnover from four consecutive single-quarter revenue values divided by mean current and lag-four total assets. Banks and non-bank financials receive no turnover adjustment. Its finite daily average-rank percentile is blended into `static13_cq` at a fixed weight of 0.05 before the same half-neutral transform.
- The R812A control remains raw v9 `static13_cq`, `top_rank=20`, 10 positions, and its original static `industry_by_symbol` cap of 3.

## Shared data and construction

- Use the exact R802 historical membership union: 422 symbols and 327,900 full-window member-days over 2022-05-05 through 2026-11-05.
- Pin extended factor input to `alt_hs300_v9_sh_pit_2026_11_05` through `_input_context` and `_load_fixed_reference_grid`.
- Join `r381_pit_industry` backward by symbol with `effective_date <= date`; never use future labels.
- Keep the R802 `r802_member_removed` exit path. Disable capitalization bounds because historical share-capital values are NaN.
- Bind all R812A inputs, the two financial parquet hashes, all seven K-line tree hashes, and the R802 runtime/code bindings in the frozen preregistration.

## Fixed run matrix

| Variant | Role | Signal | Selection |
| --- | --- | --- | --- |
| `dyn_v9_r714_global_p10_c3` | control | raw `static13_cq` | top rank 20, 10 positions, static industry cap 3 |
| `dyn_v9_r714_global_pit_p15_c2` | candidate | global member percentile | top rank 30, 15 positions, PIT industry cap 2 |
| `dyn_v9_r714_half_neutral_pit_p15_c2` | candidate | 50/50 global/PIT-industry percentile | top rank 30, 15 positions, PIT industry cap 2 |
| `dyn_v9_r714_at_half_neutral_pit_p15_c2` | candidate | turnover-adjusted base then 50/50 neutralization | top rank 30, 15 positions, PIT industry cap 2 |

The standard grid has 48 runs: four variants across the seven 2x windows, four 3x windows, and one 5x full window. Four additional full-window 2x runs use the statutory A-share stamp-tax schedule, for 52 formal runs total.

## Validation and evidence

- Use the project formal backtest chain and retain each saved manifest digest and formal evidence status.
- Compare each candidate's full-window daily excess versus official `H00300` with the registered one-sided Newey-West 20-lag p-value. Register all three candidates under `r813_dynamic_half_neutral_and_turnover`, bind each published result digest, and close the family.
- Run 100 deterministic GBM paths for the primary half-neutral candidate over 126 days and 60 representative assets, across four scenarios, betas 0.0/0.7, and costs 2x/3x/5x. Include both GBM PNGs and persist the standard-validation receipt in result metrics.
- Keep the result inconclusive until the frozen design is run and evidence is published. Do not activate a version, generate orders or paper targets, or claim production readiness.

## Required checks

The focused test module covers half-neutral mathematics and fallback, R787-style strict-past turnover and financial-sector exclusion, the exact 52-run matrix, preregistration schema validation, and validated preregistration round-trip equality. Phase A verification also includes Ruff and the runner's `--design-check`; neither preregistration freeze nor formal execution is permitted in this phase.
