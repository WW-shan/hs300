# R811 v9 PIT Float-Core and Fund QoQ Plan

## Research question

On the frozen R630 283-stock pool, what changes when the R714/R807 `static13_cq` control reads its 13 core raw factors from the repaired v9 extension dataset instead of the v8 reference? Separately, does a single, fixed 0.05 weight on the high-direction rank of the repaired `fund_holding_ratio_chg_qoq_low` add incremental performance to the v9 control?

The study compares three frozen score definitions:

1. `static13_cq_v8_ref`: the R807/R714 control score using `alt_hs300_v8_cutoff_2026_11_05`.
2. `static13_cq_v9_pit`: the identical 13 core inputs and CQ 0.25 residual formula, reading raw inputs from `alt_hs300_v9_sh_pit_2026_11_05`.
3. `static13_cq_v9_pit_plus_fund_qoq_w0p05`: the v9 control plus a 0.05 high-direction cross-sectional rank for `fund_holding_ratio_chg_qoq_low`; a null rank preserves the v9 control score exactly.

The preregistration fixes the R630 283-symbol pool and the interval `2022-05-05..2026-11-05` (with score warmup from `2022-01-05`). It binds both extension dataset configs and full timeseries trees, R630 and R807 parent artifacts (preserving R807's published v3 control digests as upstream reference), every prepared-window score digest and kline tree hash, and the runtime code binding. All 21 window-by-variant score digests are frozen before execution is allowed.

## Preflight boundary

Preflight reads only the named factor inputs and the R632B financial score inputs needed to reconstruct the static control. It records per-factor changed-row counts, null-mask transitions, `.SH`/`.SZ` breakdowns, and mean daily Spearman rank correlation between the v8 and v9 control scores. It computes no forward returns, IC, benchmark comparisons, or selection results. `--schema-preflight` validates the formal schema using an in-memory fixture and writes no artifacts.

The cash-quality residual stays at 0.25. The QoQ factor is added only in the third predeclared score, with no parameter sweep. Its weighted composite adds `0.05 * rank` and `0.05` to the numerator and denominator only when the rank is present.

## Formal design

The 12 cells per score variant are:

- `2x`: `f1`, `f2`, `f3`, `train`, `validation`, `recent`, `full`.
- `3x`: `train`, `validation`, `recent`, `full`.
- `5x`: `full`.

Each cell runs through the project `StrategyBacktestService.run_with_evidence` path and requires a saved, hash-verified `backtest_runs/<run_id>.json` manifest with passing lookahead and execution timing. The comparison reports the complete return/risk profile against `000300.SH` under the explicit `price_index_excess` label and against the official `H00300` total-return index. Pair deltas separately report v9 minus v8 for the pure data repair and v9-plus-QoQ minus v9 for the fixed factor increment.

Standard validation uses 100 deterministic synthetic GBM paths, four scenarios, two betas, same-path equal-weight benchmark comparisons, and 2x/3x/5x costs. It attaches the distribution and cost-constraint PNGs and must pass `check_standard_validation_constraints(..., research_type="project_formal")`.

The two v9 candidates are registered under `r811_v9_pit_float_core_and_fund_qoq`; after publication their full-2x H00300 excess tests are recorded and the family is closed. No version is selected, activated, or promoted by this study.

## Run gates and limits

`--run` requires the frozen preregistration and sidecar, exact payload equivalence apart from `created_at`, matching preregistration blobs in both `HEAD` and `origin/main`, and absent result/attempt artifacts. The test suite injects the Git-push verifier; the actual execution must still pass the real ref checks.

The current-member universe has survivor bias, and the validation/recent windows are historical confirmation/disclosure rather than independent OOS. These runs isolate the declared local data-version changes; they do not establish source-wide PIT quality, causal factor effects, or production readiness.

Formal execution is intentionally not performed during Phase A. Do not run `--freeze-preregistration` or `--run` while implementing or reviewing this plan.
