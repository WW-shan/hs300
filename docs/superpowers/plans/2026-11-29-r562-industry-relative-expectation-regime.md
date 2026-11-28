# R562 Industry-Relative Expectation × Regime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Freeze and run a project-PIT statistical screen for industry-relative analyst expectation, its cash-safety interaction, and a T-1 regime-adaptive combination.

**Architecture:** Reuse R547's project price/membership/industry/stable7 loaders, R560B's cash-safety and incremental statistics, and the project regime alignment convention. Keep all candidate formulas in sidecar-bound JSON and bind them to the immutable preregistration.

**Tech Stack:** Python 3.11, Polars, NumPy, project enriched K-lines, project financial snapshot, project extension data, ResearchResultEnvelope, ResearchLedger.

**Spec:** `docs/superpowers/specs/2026-11-29-r562-industry-relative-expectation-regime-design.md`

## Global Constraints

- `RESEARCH_TYPE = statistical_screen`; `RESEARCH_ID = R562`.
- Use R526 daily HS300 membership and PIT industry history.
- Use project data only; no external fetch or alternate data source.
- Financial fields use announcement T+1 gating; regime uses T-1 state only.
- Selection uses train + validation only; recent is diagnostic only.
- Pre-freeze exploratory IC exposure is disclosed; this is not a virgin holdout.
- Missing expectation/cash/regime legs remain null.
- 2x is baseline, 3x is stress, 5x is warning-only.
- No leverage, orders, paper target, active version, or portfolio return claim.
- Publish immutable JSON/Markdown/candidate definitions with sidecars and ledger binding.

---

### Task 1: Candidate definitions and contract tests

**Files:**
- Create: `backend/tests/test_r562_industry_relative_expectation_regime.py`
- Create: `data/factor_research/candidates/r562/*.json`
- Create: `data/factor_research/candidates/r562/*.json.sha256`

**Interfaces:**
- Produces candidate IDs `cf_r562_industry_relative_expectation`, `cf_r562_expectation_cash_interaction`, `cf_r562_regime_adaptive_expectation_cash`.

- [ ] **Step 1: Write failing tests for exact constants, three sidecar-bound candidate IDs, frozen weights, and the T-1 state mapping.**
- [ ] **Step 2: Run `cd backend && uv run --frozen pytest tests/test_r562_industry_relative_expectation_regime.py -q`; confirm failure because the runner/definitions do not exist.**
- [ ] **Step 3: Add the three candidate JSON files and sidecars.**
- [ ] **Step 4: Implement runner constants and candidate loader; rerun the focused test.**

### Task 2: Industry ranking and fallback

**Files:**
- Test: `backend/tests/test_r562_industry_relative_expectation_regime.py`
- Create: `scripts/research_r562_industry_relative_expectation_regime.py`

**Interfaces:**
- Produces `add_industry_relative_expectation(frame, *, minimum_industry_size=3) -> pl.DataFrame`.
- Produces coverage keys `industry_rank_ratio`, `market_fallback_ratio`, `valid_industry_groups`.

- [ ] **Step 1: Write failing tests proving within-industry ranks, a three-symbol threshold, and explicit all-market fallback for smaller groups.**
- [ ] **Step 2: Run the focused test and confirm the expected failures.**
- [ ] **Step 3: Implement the pure ranking helper using `date × industry_l1` and null propagation.**
- [ ] **Step 4: Run the focused test and confirm it passes.**

### Task 3: Cash interaction and T-1 regime adaptation

**Files:**
- Test: `backend/tests/test_r562_industry_relative_expectation_regime.py`
- Modify: `scripts/research_r562_industry_relative_expectation_regime.py`

**Interfaces:**
- Produces `add_expectation_cash_interaction(frame) -> pl.DataFrame`.
- Produces `add_regime_adaptive_expectation_cash(frame, regime) -> pl.DataFrame`.
- Produces `regime_weights(state) -> dict[str, float]`.

- [ ] **Step 1: Write failing tests for rank-product null propagation, strong/range/weak weights, and T-1 date alignment with no same-day leakage.**
- [ ] **Step 2: Run the focused test and confirm the expected failures.**
- [ ] **Step 3: Implement the helpers with the project regime alignment primitive and fail closed on missing required states.**
- [ ] **Step 4: Run the focused test and confirm it passes.**

### Task 4: Statistics, dominance, and gates

**Files:**
- Test: `backend/tests/test_r562_industry_relative_expectation_regime.py`
- Modify: `scripts/research_r562_industry_relative_expectation_regime.py`

**Interfaces:**
- Produces `_evaluate_horizon(factor_id, base, panel, horizon) -> dict`.
- Produces `candidate_gate(candidate) -> dict`.
- Produces `construction_dominance_checks(candidates) -> dict`.

- [ ] **Step 1: Write failing tests for recent exclusion, 60-day primary selection, industry-relative dominance, interaction dominance, and regime dominance.**
- [ ] **Step 2: Run the tests and confirm the expected failures.**
- [ ] **Step 3: Implement 20/60-day rank IC, Newey-West incremental IC, BH-FDR, stable7 correlation, neutralized IC, and the frozen dominance gates.**
- [ ] **Step 4: Run the focused test and confirm it passes.**

### Task 5: Freeze, execute, and publish

**Files:**
- Create: `data/factor_research/research/r562_industry_relative_expectation_regime_preregistration.json`
- Create: `data/factor_research/research/r562_industry_relative_expectation_regime_result.json`
- Create: `data/factor_research/research/r562_industry_relative_expectation_regime_result.md`

- [ ] **Step 1: Run `--preflight`, Ruff, and focused tests.**
- [ ] **Step 2: Freeze the preregistration and sidecar.**
- [ ] **Step 3: Run the study once without changing the runner.**
- [ ] **Step 4: Verify immutable outputs, sidecars, input hashes, ledger binding, and absence of execution outputs.**

### Task 6: Repository verification and delivery

**Files:**
- Modify: `scripts/audit_research_research_assets.py` only if a new dated ledger version is required.

- [ ] **Step 1: Run backend full tests, frontend build, conformance/hygiene/asset/contract audits, and `git diff --check`.**
- [ ] **Step 2: Inspect the final diff and `git status`.**
- [ ] **Step 3: Commit with `git commit -s`, push `origin/main`, and verify real CI/Docker results.**
