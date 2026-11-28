# R560C Event-Aware Earnings Surprises Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把业绩预告和业绩快报拆成“事件发生”和“事件强度”两条独立证据链，检验 HS300 公告后 20/60 日漂移是否可进入因子库。

**Architecture:** 事件清洗保留真实公告和缺失强度；收益从公告后下一交易日开盘计起，相对同路径 HS300 等权基准；同股 60 交易日去重叠；事件样本做月度截面 IC，事件与同行业同市值邻近的无事件对照做发生效应。训练和验证用于选择，最近一年只披露；无组合路径，因此 GBM 和参数 MC 明确标记不适用。

**Tech Stack:** Python 3.11, Polars, NumPy, project `kline_daily_enriched`, R526 PIT membership/industry, project research contract and ResearchLedger.

**Spec:** `data/factor_research/research/r560c_event_aware_earnings_surprises_preregistration.json`

## Global Constraints

- 公告日收盘后视为已知，下一交易日开盘进入。
- 同股事件间隔至少 60 个交易日。
- 月度事件截面至少 10 个事件才计算 IC。
- 对照必须同行业、市值最邻近，并排除 ±60 交易日内有事件的股票。
- 2x 为基线，3x 为压力，5x 仅警告，不因 5x 单独否决。
- 无杠杆，最大暴露 100%。
- recent 只诊断，不参与候选选择。
- 不发布组合收益、订单或生产版本。

---

### Task 1: 事件清洗

**Files:**
- Test: `backend/tests/test_r560c_event_aware_earnings_surprises.py`
- Create: `scripts/research_r560c_event_aware_earnings_surprises.py`

- [ ] **Step 1: Write the failing test**

```python
def test_forecast_priority_and_occurrence_are_separate():
    module = _runner()
    raw = pl.DataFrame({
        "code6": ["000001", "000001", "000001"],
        "report_date": [date(2024, 3, 31)] * 3,
        "announce_date": [date(2024, 4, 20)] * 3,
        "indicator": ["归属于上市公司股东的净利润", "净利润", "扣除非经常性损益后的净利润"],
        "strength": [None, 0.20, 0.90],
    })
    events = module.normalize_forecast_events(raw, ["000001.SZ"])
    assert events.height == 1
    assert events["event_occurrence"][0] == 1
    assert events["strength"][0] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run --frozen pytest tests/test_r560c_event_aware_earnings_surprises.py -q`
Expected: FAIL because runner or function does not exist.

- [ ] **Step 3: Implement forecast/express normalization with occurrence retained independently from strength.**

- [ ] **Step 4: Run the focused tests and confirm they pass.**

### Task 2: Event returns, de-overlap and controls

**Files:**
- Test: `backend/tests/test_r560c_event_aware_earnings_surprises.py`
- Modify: `scripts/research_r560c_event_aware_earnings_surprises.py`

- [ ] **Step 1: Write failing tests for T+1 open entry, 60-session de-overlap, and contaminated-control exclusion.**
- [ ] **Step 2: Run the tests and confirm the expected failures.**
- [ ] **Step 3: Implement `compute_event_car`, `deoverlap_events`, and `match_control`.**
- [ ] **Step 4: Run the focused tests and confirm they pass.**

### Task 3: Event statistics and selection

**Files:**
- Test: `backend/tests/test_r560c_event_aware_earnings_surprises.py`
- Modify: `scripts/research_r560c_event_aware_earnings_surprises.py`

- [ ] **Step 1: Write failing tests for monthly minimum event count and recent-not-selected.**
- [ ] **Step 2: Run the tests and confirm the expected failures.**
- [ ] **Step 3: Implement monthly event IC, occurrence matched effect, FDR, neutralized robustness and candidate gates.**
- [ ] **Step 4: Run the focused tests and confirm they pass.**

### Task 4: Freeze, run, publish

**Files:**
- Create: `data/factor_research/research/r560c_event_aware_earnings_surprises_preregistration.json`
- Create: `data/factor_research/research/r560c_event_aware_earnings_surprises_result.json`
- Create: `data/factor_research/research/r560c_event_aware_earnings_surprises_result.md`
- Create: `data/factor_research/research/r560c_event_aware_earnings_surprises_event_rows.parquet`

- [ ] **Step 1: Run focused tests and preflight.**
- [ ] **Step 2: Freeze the preregistration with runner and input hashes.**
- [ ] **Step 3: Run the event study without changing the runner.**
- [ ] **Step 4: Validate immutable artifacts, sidecars, ResearchLedger and contract audits.**
- [ ] **Step 5: Commit with DCO and push.**

### Task 5: Repository verification

- [ ] `cd backend && uv run --frozen pytest tests/test_r560c_event_aware_earnings_surprises.py -q`
- [ ] `cd backend && uv run --frozen python ../scripts/audit_research_contract.py`
- [ ] `python3 scripts/audit_research_conformance.py`
- [ ] `python3 scripts/audit_research_research_assets.py`
- [ ] `git diff --check`
- [ ] Backend full tests, frontend build, CI.
