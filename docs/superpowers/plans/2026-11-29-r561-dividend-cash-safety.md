# R561 Dividend Yield × Cash Safety Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Freeze and run a project-PIT statistical screen for dividend yield, cash safety, their additive combination, multiplicative interaction, and joint percentile gate.

**Architecture:** Reuse the R547 price/membership/industry loaders and stable7 baseline, the R548 multi-horizon statistics and FDR assignment, and the R560B neutralization/publication patterns. Keep the candidate definitions in immutable JSON and bind their hashes in the preregistration.

**Tech Stack:** Python 3.11, Polars, NumPy, project enriched K-lines, project financial snapshot, project extension data, ResearchResultEnvelope, ResearchLedger.

**Spec:** `docs/superpowers/specs/2026-11-29-r561-dividend-cash-safety-design.md`

## Global Constraints

- `RESEARCH_TYPE = statistical_screen`; `RESEARCH_ID = R561`.
- Use R526 daily HS300 membership and industry history.
- Financial and dividend data must follow project PIT gating.
- Selection uses train + validation only; recent is diagnostic only.
- Missing interaction or joint-gate legs produce null.
- 2x is baseline, 3x is stress, 5x is warning-only.
- No leverage, orders, paper target, active version, or portfolio return claim.
- Publish immutable JSON/Markdown/candidate definitions with sidecars and ledger binding.

---

### Task 1: Candidate definitions and contract tests

**Files:**
- Create: `backend/tests/test_r561_dividend_cash_safety.py`
- Create: `data/factor_research/candidates/r561/*.json`
- Create: `data/factor_research/candidates/r561/*.json.sha256`

**Interfaces:**
- Produces: candidate IDs `cf_r561_dividend`, `cf_r561_cash_safety`, `cf_r561_dividend_cash_additive`, `cf_r561_dividend_cash_interaction`, `cf_r561_dividend_cash_gate`.

- [ ] **Step 1: Write failing tests for contract constants, five exact candidate IDs, sidecars, interaction null propagation, and joint-gate null propagation.**
- [ ] **Step 2: Run `cd backend && uv run --frozen pytest tests/test_r561_dividend_cash_safety.py -q`; confirm failure because the runner/definitions do not exist.**
- [ ] **Step 3: Add the five candidate JSON files and sidecars.**
- [ ] **Step 4: Implement the runner constants and candidate loader; rerun the focused test.**

### Task 2: PIT source materialization

**Files:**
- Test: `backend/tests/test_r561_dividend_cash_safety.py`
- Create: `scripts/research_r561_dividend_cash_safety.py`

**Interfaces:**
- Produces: `add_interaction_score(frame, dividend_column, cash_column, output_column)`.
- Produces: `add_joint_gate_score(frame, additive_column, dividend_column, cash_column, threshold, output_column)`.
- Produces: `_add_sources(panel, definitions)`.

- [ ] **Step 1: Write failing tests proving rank-product interaction, 0.70 joint threshold, and null when either leg is missing.**
- [ ] **Step 2: Run the focused test and confirm the expected failures.**
- [ ] **Step 3: Implement the source loader using the project financial snapshot, extension loader, R547 composite materialization, and R560B neutralization.**
- [ ] **Step 4: Run focused tests and confirm all pass.**

### Task 3: Multi-horizon statistics and gates

**Files:**
- Test: `backend/tests/test_r561_dividend_cash_safety.py`
- Modify: `scripts/research_r561_dividend_cash_safety.py`

**Interfaces:**
- Produces: `_evaluate_horizon(factor_id, base, panel, horizon) -> dict`.
- Produces: `candidate_gate(candidate) -> dict`.
- Produces: `_assign_fdr(candidates) -> None`.

- [ ] **Step 1: Write failing tests for the standard gate, recent exclusion, interaction dominance, and joint-gate dominance.**
- [ ] **Step 2: Run the tests and confirm the expected failures.**
- [ ] **Step 3: Implement 20/60-day rank IC, Newey-West incremental IC, BH-FDR, stable7 correlation, neutralized IC, and dominance gates.**
- [ ] **Step 4: Run the focused test and confirm all pass.**

### Task 4: Freeze, execute, and publish

**Files:**
- Create: `data/factor_research/research/r561_dividend_cash_safety_preregistration.json`
- Create: `data/factor_research/research/r561_dividend_cash_safety_result.json`
- Create: `data/factor_research/research/r561_dividend_cash_safety_result.md`

- [ ] **Step 1: Run `--preflight` and focused tests.**
- [ ] **Step 2: Freeze the preregistration and sidecar.**
- [ ] **Step 3: Run the study once without changing the runner.**
- [ ] **Step 4: Verify immutable outputs, sidecars, input hashes, ledger binding, and absence of execution outputs.**

### Task 5: Repository verification and delivery

**Files:**
- Modify: `scripts/audit_research_research_assets.py` only if a new dated ledger version is required.

- [ ] **Step 1: Run Ruff and the focused test.**
- [ ] **Step 2: Run backend full tests, conformance/hygiene/asset/contract audits, and `git diff --check`.**
- [ ] **Step 3: Inspect the final diff and `git status`.**
- [ ] **Step 4: Commit with `git commit -s`, push `origin/main`, and verify real CI/Docker results.**
