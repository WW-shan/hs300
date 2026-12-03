# Relative-Return Gate Reform and Research Continuation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** Implement excess-return gate policy, re-evaluate existing watch candidates under new gates, and launch R575/R576 research runners.

**Architecture:** Two-gate system (absolute/excess) in gate_policy.py, amendment-based re-evaluation of R555B/R557C/R558, then two new research runners (R575 incremental screen, R576 macro conditional screen).

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, Polars, DuckDB, PyArrow, Tivelo backtest engine.

**Spec:** `docs/superpowers/specs/2026-12-03-relative-return-gate-and-research-continuation-design.md`

## Global Constraints

- All research runners must follow the research contract (RESEARCH_TYPE, RESEARCH_PREREGISTRATION, immutable JSON/MD/sidecar publication)
- Gate reform must be backward-compatible: existing results keep `target_type="absolute"` by default
- New research results explicitly declare `target_type="excess"` in preregistration
- No active versions, no orders, no leverage, no production enablement
- All outputs must pass: contract audit, conformance audit, asset audit, hygiene audit
- Every task ends with: `git diff --check` passes, targeted tests pass, working tree clean

---

### Task 1: Add excess-return gate policy mode

**Files:**
- Modify: `backend/app/factor_research/gate_policy.py`
- Test: `backend/tests/factor_research/test_gate_policy.py`

**Interfaces:**
- Consumes: existing gate_policy structure
- Produces: `target_type` field ("absolute" | "excess"), excess gate thresholds dict, excess return calculation functions

- [ ] **Step 1: Read existing gate_policy.py to understand current structure**

Run: `cat backend/app/factor_research/gate_policy.py`
Expected: Understand current gate evaluation logic

- [ ] **Step 2: Write failing test for excess gate mode**

Add to `backend/tests/factor_research/test_gate_policy.py`:
```python
def test_excess_gate_mode_passes():
    policy = GatePolicy(target_type="excess")
    result = policy.evaluate(
        excess_hs300_annual=0.085,
        excess_hs300_recent=0.05,
        excess_sharpe=0.45,
        downside_capture=0.85,
        upside_capture=1.15,
    )
    assert result.passed is True

def test_excess_gate_mode_fails_low_excess():
    policy = GatePolicy(target_type="excess")
    result = policy.evaluate(
        excess_hs300_annual=0.03,  # below 8% threshold
        excess_hs300_recent=0.05,
        excess_sharpe=0.45,
        downside_capture=0.85,
        upside_capture=1.15,
    )
    assert result.passed is False
    assert "excess_hs300_annual" in result.failed_reasons
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd backend && uv run --frozen pytest tests/factor_research/test_gate_policy.py::test_excess_gate_mode_passes -v`
Expected: FAIL (target_type not supported)

- [ ] **Step 4: Implement excess gate mode in gate_policy.py**

Add `target_type` field to GatePolicy, add excess gate evaluation function, add helper functions for excess return calculation.

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd backend && uv run --frozen pytest tests/factor_research/test_gate_policy.py -v`
Expected: PASS (including new excess mode tests)

- [ ] **Step 6: Run existing research audit tests to ensure backward compat**

Run: `cd backend && uv run --frozen pytest tests/factor_research/ tests/test_research_contract.py -q`
Expected: All pass

- [ ] **Step 7: Commit**

```bash
git add backend/app/factor_research/gate_policy.py backend/tests/factor_research/test_gate_policy.py
git commit -s -m "feat(research): add excess-return gate policy mode"
```

---

### Task 2: Re-evaluate R555B/R557C/R558 under excess gate

**Files:**
- Create: `scripts/research_relative_gate_reaudit.py`
- Test: `backend/tests/test_relative_gate_reaudit.py`

**Interfaces:**
- Consumes: R555B/R557C/R558 result JSONs from `data/factor_research/research/`
- Produces: amendment JSONs with excess gate verdicts

- [ ] **Step 1: Write failing test**

```python
def test_reaudit_r558_passes_excess_gate():
    # R558 has excess_hs300_annual ~13.7%, excess_sharpe ~0.41
    result = reaudit_r558()
    assert result.verdict == "watch_only"  # passes excess gate but stays watch (recent not independent)
    assert "excess_hs300_annual" not in result.failed_reasons
```

- [ ] **Step 2: Implement reaudit script**

Read R555B/R557C/R558 results, extract excess metrics, evaluate under new excess gate, publish amendment JSONs.

- [ ] **Step 3: Run reaudit and verify output**

Run: `cd backend && uv run --frozen python ../scripts/research_relative_gate_reaudit.py`
Expected: 3 amendment JSONs published

- [ ] **Step 4: Run research audits**

Run: contract, conformance, asset, hygiene audits
Expected: All pass

- [ ] **Step 5: Commit**

---

### Task 3: R575 — Untapped incremental factor screen

**Files:**
- Create: `scripts/research_r575_untapped_incremental_screen.py`
- Test: `backend/tests/test_r575_untapped_incremental_screen.py`

**Interfaces:**
- Consumes: `data/factor_research/research/r526_unified_pit_bundle_window/` data, `alt_hs300_v3_2026_12_02` extension data, neutralization helpers
- Produces: R575 result JSON/MD/sidecar, ResearchLedger entry, trial registry entry

- [ ] **Step 1: Write preregistration**

Define candidates (80 untested factors, prioritize 7 high-IC ones), freeze input hashes, declare gates.

- [ ] **Step 2: Implement runner**

Load factor frames, run incremental IC screen with train/validation split, compute FDR, publish results.

- [ ] **Step 3: Run and verify**

Expected: 80 candidates evaluated, some pass incremental gates.

- [ ] **Step 4: Run research audits**

- [ ] **Step 5: Commit**

---

### Task 4: R576 — Macro conditional IC screen

**Files:**
- Create: `scripts/research_r576_macro_conditional_ic.py`
- Test: `backend/tests/test_r576_macro_conditional_ic.py`

**Interfaces:**
- Consumes: R575 passing factors, 27 macro/timing factors, neutralization helpers
- Produces: R576 result JSON/MD/sidecar

- [ ] **Step 1: Write preregistration**

Define macro state groups, factor candidates, conditional IC test method.

- [ ] **Step 2: Implement runner**

For each macro factor, define 2-3 states, compute per-state IC for each candidate, permutation test.

- [ ] **Step 3: Run and verify**

Expected: conditional IC differences with p-values, some significant interactions.

- [ ] **Step 4: Run research audits**

- [ ] **Step 5: Commit**

---

### Task 5: Update research-standard.md with excess gate documentation

**Files:**
- Modify: `docs/research-standard.md`

- [ ] **Step 1: Add excess gate section**

Document the two-gate system, threshold values, and how to choose target_type.

- [ ] **Step 2: Run audits and commit**

---

### Task 6: Final integration verification

- [ ] **Step 1: Run full backend test suite**
- [ ] **Step 2: Run all research audits**
- [ ] **Step 3: Verify git status clean**
- [ ] **Step 4: Commit**
