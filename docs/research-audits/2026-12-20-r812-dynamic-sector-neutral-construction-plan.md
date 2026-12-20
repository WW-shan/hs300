# R812 Dynamic PIT Sector-Neutral Construction Plan

## Status and scope

R812 Phase A defines code, tests, and this audit plan only. It does not freeze the preregistration, execute backtests, register trials, publish results, or write under `data/`. The formal runner is `scripts/research_r812_dynamic_sector_neutral_construction.py`; the declared preregistration path is `data/factor_research/research/r812_dynamic_sector_neutral_construction_preregistration.json`.

Research type is `project_formal`, data source is the project, and the trial family is `r812_dynamic_sector_neutral_construction`. The question is whether PIT within-industry ranking plus a broader sector-balanced portfolio construction improves participation versus the official HS300 total-return benchmark without introducing a factor. All three arms use R802's exact historical dynamic-member daily axis and the v9 PIT float-share-repaired input dataset `alt_hs300_v9_sh_pit_2026_11_05`.

## Hypothesis and variants

The R802 full-window results put R714 `static13_cq` and strict-past R775 ahead of H00300 over the full history, but behind H00300 over January 2025 through November 2026 with beta near 0.4. The preregistered hypothesis is that ranking each member against same-day peers in its PIT industry, then allowing a broader number of holdings while limiting industry concentration, can better retain high-beta growth-sector leaders.

| Variant | Role | Input score | Ranking and construction |
|---|---|---|---|
| `dyn_r714_global_p10_c3` | Control | `static13_cq` | Global cross-sectional rank; `top_rank=20`, 10 maximum positions, 3 maximum positions per original industry |
| `dyn_r714_sector_neutral_p20_c2` | Candidate 1 | `static13_cq` | PIT-industry percentile rank; `top_rank=40`, 20 maximum positions, 2 maximum positions per PIT industry |
| `dyn_strict_r775_sector_neutral_p20_c2` | Candidate 2 | `static13_cq_r769_r768_equal_blend` (`strict_past_r775`) | Same PIT-industry percentile and portfolio construction as Candidate 1 |

For each date and score, finite member scores are percentile-ranked with average ranks and a 0–100 scale inside the PIT industry when at least three finite scores exist. A null industry or smaller finite-score group uses that date's cross-sectional percentile instead. This is a ranking transform only; no factor is added. The two candidates' maximum of two positions per PIT industry permits up to ten industries with a full 20-position book but does not guarantee ten holdings when valid signals are unavailable.

PIT labels come from `data/research/r381_pit_industry/industry_history.parquet`, joined on symbol with `effective_date <= date` using a backward as-of join. The R802 membership source is `data/research/r381_membership/daily_snapshots.parquet`; the historical union must contain exactly 422 symbols, 300 members on every study date, and exactly 327,900 full-window member-days. R381 membership remains a reconstruction proxy, not independently verified publication-time membership.

## Fixed execution grid

Windows are fixed before returns are inspected:

| Window | Start | End |
|---|---|---|
| `f1` | 2022-05-05 | 2022-12-30 |
| `f2` | 2022-09-05 | 2023-12-29 |
| `f3` | 2023-09-04 | 2024-12-31 |
| `train` | 2022-05-05 | 2024-12-31 |
| `validation` | 2024-09-03 | 2025-10-13 |
| `recent` | 2025-06-16 | 2026-11-05 |
| `full` | 2022-05-05 | 2026-11-05 |

Each variant runs at `2x` on all seven windows, `3x` on `train`, `validation`, `recent`, and `full`, and `5x` on `full`: 12 standard cells per variant, 36 standard runs total. Three additional runs apply the `ashare_statutory` stamp-tax schedule to each variant's full-window `2x` run. These are explicitly an execution realism comparison, not another cost-grid cell. Total: 39 formal runs.

R802's `r802_member_removed` exit intent is applied to every arm and continues through the shared engine's next executable open and pending-exit handling. The historical `total_shares` and `float_shares` fields are NaN in the R802 matrix, so capitalization minimum and maximum bounds are set to `None`; schema preflight must demonstrate positive entries in all three arms and no nonmember entries. PIT candidate caps are applied on the daily PIT sector axis; the shared pipeline receives a no-op map rather than a current-industry map.

## Measures

Every formal row reports performance against both `000300.SH` price returns and the official H00300 total-return series from the R798 snapshot. The measure set is annualized return, total and annualized excess return, Sharpe, information ratio (`excess_sharpe`), Sortino, Calmar, maximum drawdown, realized beta against H00300, tracking error, upside capture, and downside capture. The official series is sourced from `data/research/r798_hs300_total_return/h00300_total_return.parquet`.

The dynamic out-of-sample interval is 2025-01-01 through 2026-11-05, reported as one combined interval and in two non-overlapping segments: 2025-01-01 through 2025-10-13 (`validation`) and 2025-10-14 through 2026-11-05 (`recent`). For each segment the report includes total and annualized excess versus both benchmarks. Full-window flat-tax `2x` rows additionally carry the difference in net and annualized net return versus the matching `ashare_statutory` run.

All formal runs must use `service.run_with_evidence(...)` and `require_formal_evidence(...)`; each run's manifest path and SHA-256 are checked before results are accepted. The runner requires `HEAD == origin/main` and a frozen preregistration and sidecar before formal execution.

## Standard validation and governance

The declared standard-validation suite uses 100 deterministic GBM paths, 126 evaluation days on 60 high-coverage constituent symbols, four scenarios (`neutral`, `bull`, `bear`, `high_volatility`), betas `0.0` and `0.7`, and cost multipliers `[2, 3, 5]`. It retains deterministic replay checks, the standard constraint receipt, and two PNG attachments. This synthetic suite checks mechanics and stress response; it does not establish market alpha.

The preregistration binds seven window-specific enriched-kline tree hashes, source hashes, prepared matrices and score arrays, and runtime-code files. After results and validation pass, the two candidates are registered in `TrialRegistry(ROOT / "data")`, result artifacts are published through `publish_research_artifacts`, candidate outcomes are recorded, and the trial family is closed. No candidate is automatically activated and no production, paper-trading, or order behavior is enabled.

## Known limits

- The H00300 snapshot is an official-index total-return series, but does not reconstruct historical constituent weights or index methodology.
- The historical membership and PIT industry series are project reconstruction inputs; survivorship-free construction does not make their original publication timestamps independently verified.
- Sector caps and within-industry percentiles test portfolio structure. They do not identify causal sources of benchmark participation or justify live use.
- Results are sensitive to finite score coverage, missing member-day prices, and the fixed engine's executable-open, costs, and pending-exit semantics; those coverage facts remain in the formal evidence.
- The GBM validation tests declared scenarios only and cannot substitute for historical or forward-market evidence.
