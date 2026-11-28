# R561 Dividend Yield × Cash Safety Design

## Question

Does dividend yield add an independent, incremental HS300 signal when evaluated
with project point-in-time financial data, and does requiring cash-backed
earnings and balance-sheet safety improve that signal through either an additive
composite, a multiplicative interaction, or a joint percentile threshold?

## Why this is not a repeat

R547 tested a cash-quality composite and a value-quality-safety composite; R548
rejected them at both 20 and 60 days because their incremental IC was not
significant. R561 therefore does not relabel those composites. It freezes new
legs around dividend yield and a cash-safety score, then separately evaluates:

1. dividend yield alone;
2. cash safety alone;
3. an additive dividend + cash-safety composite;
4. a multiplicative rank interaction that is null when either leg is missing;
5. a joint top-percentile gate that is null unless both legs pass.

The interaction is not allowed to be promoted merely because it is positive: it
must beat both single legs on validation IC, and the joint gate must beat the
additive composite.

## Data and PIT

- Universe: R526 project daily HS300 membership, 300 names per session.
- Industry: R526 project point-in-time industry history.
- Prices: project `data/kline_daily_enriched`.
- Fundamentals: project `data/financials/{metrics,income,balance_sheet,cash_flow}`.
- Dividend: project `data/ext_data/alt_hs300/timeseries`, backward as-of on the
  dividend event cache with no exact-match join and a 0-730 day publication lag.
- Financial factors use the project announcement-date gate and are available
  only strictly after the effective date.
- Missing values remain null; no zero fill and no forward fill beyond the
  project's PIT as-of rules.

The following factor IDs already have verified PIT evidence in
`data/factor_research/pit/latest.json`:

- `ext_alt_hs300_dividend_yield`
- `ext_alt_hs300_cash_flow_stability_4q_low`
- `debt_ratio_latest`
- `ocf_debt`
- `ocf_ni`
- `accrual`
- `cash_to_assets_latest`

## Frozen factor definitions

### Dividend leg

`ext_alt_hs300_dividend_yield`, direction high.

### Cash safety leg

Daily rank composite of:

- `ext_alt_hs300_cash_flow_stability_4q_low`: +0.30
- `debt_ratio_latest`: -0.25
- `ocf_debt`: +0.25
- `ocf_ni`: +0.20

The four absolute weights sum to one. The composite requires at least 75% of
the absolute weight to be present on a row.

### Additive leg

Equal-weight rank composite of dividend yield and cash safety.

### Multiplicative interaction

Daily percentile rank of dividend yield multiplied by daily percentile rank of
cash safety. Either missing leg yields null. It is not an average.

### Joint percentile gate

Equal to the additive score only when dividend yield is at or above its daily
0.70 percentile and cash safety is at or above its daily 0.70 percentile;
otherwise null. The 0.70 threshold is frozen before evaluation and matches the
existing dividend-quantile family convention.

## Windows and horizons

- Evaluation start: 2022-05-05.
- Training: 2022-05-05 through 2024-12-31.
- Validation: 2025-01-01 through 2025-10-13.
- Recent diagnostic: 2025-10-14 through 2026-11-05.
- Horizons: 20 and 60 trading days.
- Selection uses training and validation only. Recent values are report-only.

## Statistical gates

Each candidate/horizon is evaluated independently.

- Coverage of the eligible panel: at least 0.75.
- At least 500 valid cross-sectional dates.
- At least 30 valid symbols per cross-section for IC computation.
- Training directional rank IC at least 0.005.
- Validation directional rank IC strictly positive.
- Incremental 20% add-on IC to stable7 strictly positive in training.
- Newey-West one-sided p-value for that incremental IC at most 0.20.
- BH-FDR q-value across all candidate/horizon trials at most 0.20.
- Absolute mean correlation with stable7 at most 0.85.
- No candidate may select on recent data.

These are research-admission thresholds, not production trading gates. The 0.20
p/q level is intentionally less extreme than a 5% discovery threshold so that
early-stage factors can enter the next confirmation round; it does not by itself
authorize a portfolio.

### Interaction-specific gates

A multiplicative interaction must additionally beat both its dividend leg and
its cash-safety leg on training and validation IC. A joint threshold candidate
must additionally beat the additive composite on training and validation IC.
Failing a dominance gate is negative knowledge for that construction, not proof
that dividend yield or cash safety is useless.

## Robustness disclosures

- Industry + size neutralized rank IC is reported for every candidate/horizon.
- Coverage, median/minimum cross-section, and event density are reported.
- Correlation to stable7 is reported.
- 2x cost is the baseline assumption; 3x is stress; 5x is warning-only and
  cannot by itself reject a statistical factor screen.
- No leverage, orders, paper target, active version, or portfolio return claim
  is produced.

## Standard validation applicability

This is a pure statistical factor screen with frozen formulas and no portfolio
path or parameter search. Therefore the preregistered receipt must explicitly
state:

- GBM: `not_applicable`, required false, no portfolio path.
- Parameter MC: `not_applicable`, required false, formulas frozen.

## Publication

The preregistration, result JSON, Markdown report, candidate JSON files, and all
sidecars are immutable. The result is bound to the ResearchLedger. Historical
artifacts are never rewritten.
