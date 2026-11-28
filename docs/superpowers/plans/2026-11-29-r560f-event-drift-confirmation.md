# R560F Event Drift Confirmation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在严格项目研究契约下完成 R560E 已冻结的事件漂移确认检验，并增加行业、市值及联合中性化稳健性诊断。

**Amendment:** R560E 的统计计算已执行，但发布器在写结果前拒绝 `execution.confirmation` 和 `execution.entry`，同时要求 `execution.matching`。未观察到候选结果用于选参，规则和参数未因结果修改。R560F 原样保留 R560E 的假设、样本、时序、候选、门槛和统计实现，只把时序语义序列化为契约允许的 `matching`，并把确认/入场时点放入 `parameters`。R560E 失败记录和冻结预注册均作为 R560F 的哈希绑定输入，不伪装成成功结果。

**Architecture:** 复用 R560C 已冻结的 859 条去重叠事件身份，但丢弃其收益列，重新以项目 enriched 日 K 构造 `T+2` 开盘收益。`D` 收盘后才算已知；确认值只使用公告后首个交易日 `T+1` 的收盘数据，严格精确对齐，不回填；市场情绪、行业强度和量价确认均按 `T+1` as-of 对齐。事件强度使用预注册有界变换 `sign(x)*abs(x)/(1+abs(x))`，分别评估事件、确认和两者交互，并与全 HS300 的 `T+1` 确认横截面比较；每个确认日至少 30 只有效股票，否则 fail closed。基准使用项目官方 `000300.SH` 指数开盘到开盘收益。训练/验证负责选择，最近一年只披露。行业 `industry_l1`、市值 `log_float_mv` 及二者联合中性化仅用于稳健性诊断，不替代主检验。

**Tech Stack:** Python 3.11, Polars, NumPy, project `kline_daily_enriched`, R526 PIT membership/industry, project scoring pipeline, ResearchPreregistration, ResearchResultEnvelope, publish_research_artifacts, ResearchLedger.

**Spec:** `data/factor_research/research/r560f_event_drift_confirmation_preregistration.json`

## Global Constraints

- `RESEARCH_TYPE = "statistical_screen"`，`RESEARCH_ID = "R560F"`。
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
- 行业、市值及联合中性化只作为稳健性诊断，不替代主检验。
- 不发布组合收益、订单、paper target 或 active version。

---

### Task 1: 修复冻结发布契约

**Files:**
- Test: `backend/tests/test_r560f_event_drift_confirmation.py`
- Create: `scripts/research_r560f_event_drift_confirmation.py`

**Interfaces:**
- Produces: `scientific_design() -> dict`
- Produces: `freeze_preregistration(root: Path) -> Path`
- Produces: `verify_binding(root: Path) -> None`

- [ ] **Step 1: Add a regression test that validates the generated preregistration with the real `ResearchPreregistration` model.**
- [ ] **Step 2: Serialize `execution` as `matching`, `cost_multiplier`, `leverage`, `max_exposure_pct`; keep confirmation and entry timing under `parameters`.**
- [ ] **Step 3: Validate before writing the preregistration so contract failures cannot create a frozen artifact.**
- [ ] **Step 4: Run the focused contract test and verify it passes.**

### Task 2: Preserve the R560E scientific design

**Files:**
- Test: `backend/tests/test_r560f_event_drift_confirmation.py`
- Modify: `scripts/research_r560f_event_drift_confirmation.py`

**Interfaces:**
- Produces: `next_trading_session(dates, announce_date) -> date | None`
- Produces: `compute_forward_car(...) -> dict`
- Produces: `confirmation_columns(frame: pl.DataFrame) -> pl.DataFrame`
- Produces: `attach_asof_context(events, regime, ext) -> pl.DataFrame`

- [ ] **Step 1: Verify the bounded event strength, missing-leg interactions, T+1 mutation invariance, and as-of alignment tests.**
- [ ] **Step 2: Keep `T+1` close confirmation and `T+2` open entry exactly as frozen.**
- [ ] **Step 3: Materialize scoring columns through the project scoring pipeline and align market/industry context by the confirmation date.**
- [ ] **Step 4: Run the focused tests and verify they pass.**

### Task 3: Add neutralized robustness diagnostics

**Files:**
- Test: `backend/tests/test_r560f_event_drift_confirmation.py`
- Modify: `scripts/research_r560f_event_drift_confirmation.py`

**Interfaces:**
- Produces: `neutralized_diagnostics(...) -> dict`

- [ ] **Step 1: Add tests for industry-only, size-only and joint neutralization output presence and finite values.**
- [ ] **Step 2: Residualize each signal on `industry_l1`, `log_float_mv`, or both within each confirmation-date cross-section.**
- [ ] **Step 3: Report neutralized IC as robustness only; keep the primary selection and gates unchanged.**
- [ ] **Step 4: Run the focused tests and verify they pass.**

### Task 4: Freeze, execute and publish

**Files:**
- Create: `data/factor_research/research/r560f_event_drift_confirmation_preregistration.json`
- Create: `data/factor_research/research/r560f_event_drift_confirmation_result.json`
- Create: `data/factor_research/research/r560f_event_drift_confirmation_result.md`
- Create: `data/factor_research/research/r560f_event_drift_confirmation_event_rows.parquet`

- [ ] **Step 1: Run `--preflight`, focused tests and `git diff --check`.**
- [ ] **Step 2: Verify the R560E failure record and preregistration are hash-bound inputs.**
- [ ] **Step 3: Freeze the preregistration and sidecar without later edits.**
- [ ] **Step 4: Run the study once and publish immutable JSON/Markdown/Parquet through the project research contract and ledger.**
- [ ] **Step 5: Verify runner/input hashes, sidecars, ledger binding and the absence of execution outputs.**

### Task 5: Repository verification and delivery

**Files:**
- Modify: `scripts/audit_research_research_assets.py` only if a new dated ledger version is required.

- [ ] **Step 1: Run contract, conformance, asset-ledger and hygiene audits.**
- [ ] **Step 2: Run `git diff --check`, focused tests and the backend full suite.**
- [ ] **Step 3: Inspect the final diff and `git status`; do not touch R560C frozen files.**
- [ ] **Step 4: Commit target files with `git commit -s` and push `main`.**
- [ ] **Step 5: Watch GitHub CI and Docker; report the actual result and remaining limitations.**
