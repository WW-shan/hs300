# R560E Event Drift Confirmation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 检验业绩公告后的 `T+1` 量价、市场与行业确认是否能让事件预期差具备可交易性，并把事件、确认、交互三条腿分开留痕。

**Amendment:** R560D 在正式运行中因空前向收益表的 `symbol` schema 为 null 而在发布前失败，未产生研究结论。R560E 原样保留该失败记录和原预注册，仅修复显式空表 schema，并把横截面审计限定为具有完整 60 个交易日窗口的确认日；不缩短收益窗口、不按收益结果挑样本。

**Architecture:** 复用 R560C 已冻结的 859 条去重叠事件身份，但丢弃其收益列，重新以项目 enriched 日 K 构造 `T+2` 开盘收益。`D` 收盘后才算已知；确认值只使用公告后首个交易日 `T+1` 的收盘数据，严格精确对齐，不回填；市场情绪、行业强度和量价确认均按 `T+1` as-of 对齐。事件强度先用预注册有界变换 `sign(x)*abs(x)/(1+abs(x))`，再分别评估事件、确认和两者交互，并与全 HS300 的 `T+1` 确认横截面比较；每个确认日至少 30 只有效股票，否则 fail closed。基准使用项目官方 `000300.SH` 指数开盘到开盘收益。训练/验证负责选择，最近一年只披露。

**Tech Stack:** Python 3.11, Polars, NumPy, project `kline_daily_enriched`, R526 PIT membership/industry, project scoring pipeline, ResearchResultEnvelope, publish_research_artifacts, ResearchLedger.

**Spec:** `data/factor_research/research/r560e_event_drift_confirmation_preregistration.json`

## Global Constraints

- `RESEARCH_TYPE = "statistical_screen"`，`RESEARCH_ID = "R560E"`。
- 公告日 `D` 收盘后才已知；`T+1` 是公告后的首个交易日；确认只使用 `<= T+1` 收盘数据。
- 正式入场固定为 `T+2` 开盘，禁止回到 `T+1` 开盘。
- R560C 事件行只复用身份和事件强度，不得复用 `car20/car60`。
- 有界事件强度固定为 `sign(x) * abs(x) / (1 + abs(x))`。
- 任一腿为空时交互必须为空。
- 正向确认候选：异常换手、强收盘位置、市场情绪、行业相对强度。
- 负向风险过滤：低换手/安静成交。
- 事件腿、确认腿、交互腿必须独立成列并分别统计。
- 交互必须同时跑赢事件腿和确认腿；确认腿必须在全 HS300 横截面上复核。
- 仅审计具有完整 60 个交易日 open-to-open 窗口的确认日；窗口不足的日期在候选统计前剔除，并写入覆盖审计。
- 月度至少 5 个事件；train 和 validation 均要求正 IC、同号；BH-FDR `q <= 0.20`。
- 2x 为基线，3x 为压力，5x 仅警告；无杠杆，最大暴露 100%。
- recent 只诊断，不参与选择。
- 行业/市值中性化只作为稳健性检验，不替代主检验。
- 不发布组合收益、订单、paper target 或 active version。

---

### Task 1: 时序与确认合同

**Files:**
- Test: `backend/tests/test_r560e_event_drift_confirmation.py`
- Create: `scripts/research_r560e_event_drift_confirmation.py`

**Interfaces:**
- Produces: `next_trading_session(dates, announce_date) -> date | None`
- Produces: `confirmation_snapshot(prices, symbol, announce_date) -> dict`
- Produces: `compute_forward_car(...) -> dict`

- [ ] **Step 1: Write the failing test**

```python
def test_d_maps_to_next_session_and_t_plus_two_entry():
    module = _runner()
    dates = [
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2024, 1, 4),
        date(2024, 1, 5),
        date(2024, 1, 8),
    ]
    assert module.next_trading_session(dates, date(2024, 1, 2)) == date(2024, 1, 3)
    result = module.compute_forward_car(
        symbol="000001.SZ",
        announce_date=date(2024, 1, 2),
        horizon=2,
        series={"000001.SZ": (dates, [90.0, 100.0, 110.0, 120.0, 130.0])},
        benchmark={
            dates[0]: 0.01,
            dates[1]: 0.02,
            dates[2]: 0.03,
            dates[3]: 0.04,
            dates[4]: 0.05,
        },
        trading_dates=dates,
    )
    assert result["confirmation_date"] == date(2024, 1, 3)
    assert result["entry_date"] == date(2024, 1, 4)
    assert result["exit_date"] == date(2024, 1, 8)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run --frozen pytest tests/test_r560e_event_drift_confirmation.py -q`
Expected: FAIL because the runner/functions do not exist.

- [ ] **Step 3: Implement session lookup and forward CAR with explicit confirmation and entry dates.**

- [ ] **Step 4: Run the focused test and confirm it passes.**

### Task 2: PIT confirmation signals

**Files:**
- Test: `backend/tests/test_r560e_event_drift_confirmation.py`
- Modify: `scripts/research_r560e_event_drift_confirmation.py`

**Interfaces:**
- Produces: `bounded_event_strength(strength: float | None) -> float | None`
- Produces: `confirmation_columns(frame: pl.DataFrame) -> pl.DataFrame`
- Produces: `attach_asof_context(events, regime, ext) -> pl.DataFrame`

- [ ] **Step 1: Write failing tests for bounded strength, missing-leg interactions, T+1 mutation invariance, and as-of alignment.**

- [ ] **Step 2: Run tests and confirm they fail for missing behavior.**

- [ ] **Step 3: Materialize `turnover_z_60d`, `close_position`, `vol_ratio_10d`, `turnover_ratio_5d`, `vol_price_corr_20d`, `vol_trend_5_60` through `app.strategy.scoring.materialize_scoring_columns`; align `market_score`, `market_emotion_score`, `industry_rps_20d`, and `stock_rel_industry_20d` exactly on `T+1`; fail closed on missing industry values.**

- [ ] **Step 4: Run the focused tests and confirm they pass.**

### Task 3: Three-leg statistics and gates

**Files:**
- Test: `backend/tests/test_r560e_event_drift_confirmation.py`
- Modify: `scripts/research_r560e_event_drift_confirmation.py`

**Interfaces:**
- Produces: `monthly_ic(...) -> pl.DataFrame`
- Produces: `period_stats(...) -> dict`
- Produces: `candidate_gate(...) -> dict`
- Produces: `cross_section_confirmation(...) -> dict`
- Produces: `market_time_series_ic(...) -> dict`

- [ ] **Step 1: Write failing tests for minimum event count, train/validation sign agreement, recent exclusion, interaction dominance, and full-HS300 confirmation.**

- [ ] **Step 2: Run tests and confirm they fail for missing behavior.**

- [ ] **Step 3: Implement independent event/confirmation/interaction stats, five frozen interaction formulas, BH-FDR, interaction dominance, neutralized robustness, and full-HS300 confirmation. Market signals use confirmation-date time-series IC rather than stock-level cross-sectional IC. Every confirmation date with fewer than 30 valid stocks fails closed.**

- [ ] **Step 4: Run the focused tests and confirm they pass.**

### Task 4: Freeze, execute and publish

**Files:**
- Create: `data/factor_research/research/r560e_event_drift_confirmation_preregistration.json`
- Create: `data/factor_research/research/r560e_event_drift_confirmation_result.json`
- Create: `data/factor_research/research/r560e_event_drift_confirmation_result.md`
- Create: `data/factor_research/research/r560e_event_drift_confirmation_event_rows.parquet`

- [ ] **Step 1: Run `--preflight` and the focused tests.**
- [ ] **Step 1a: Verify the R560D failure record and preregistration are hash-bound inputs.**
- [ ] **Step 2: Freeze the preregistration and sidecar without later edits.**
- [ ] **Step 3: Run the study once and publish immutable JSON/Markdown/Parquet through the project research contract and ledger.**
- [ ] **Step 4: Verify runner/input hashes, sidecars, ledger binding and the absence of execution outputs.**

### Task 5: Repository verification and delivery

**Files:**
- Modify: `scripts/audit_research_research_assets.py` only if a new dated ledger version is required.

- [ ] **Step 1: Run contract, conformance, asset-ledger and hygiene audits.**
- [ ] **Step 2: Run `git diff --check`, focused tests and the backend full suite.**
- [ ] **Step 3: Inspect the final diff and `git status`; do not touch R560C frozen files.**
- [ ] **Step 4: Commit target files with `git commit -s` and push `main`.**
- [ ] **Step 5: Watch GitHub CI and Docker; report the actual result and remaining limitations.**
