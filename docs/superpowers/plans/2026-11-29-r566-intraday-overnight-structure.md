# R566 隔夜/日内收益分解 × 量价确认实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、PIT 行业、enriched 行情和项目评价器，完成隔夜收益、日内收益、OBV 趋势与量价相关性的双周期统计因子筛选，并发布不可变证据。

**Architecture:** 沿用 R547/R565 的项目研究链路。行情与 forward return 来自项目 enriched 面板，虚拟交易结构字段通过 `research_r530._factor_frame` 的项目评价器物化；stable7 使用 R547 的冻结成员与参数。所有正式结果先冻结预注册，再单次运行。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-29-r566-intraday-overnight-structure-design.md`

## Global Constraints

- 只使用项目 PIT HS300、项目 PIT 行业、项目 enriched 行情和项目评价器。
- 2x 为基线、3x 为压力、5x 仅警告；无杠杆，最大暴露 100%。
- 近期只披露，不参与选择。
- 控制项不能成为 finalist。
- 失败结果保留为负知识，不换阈值重跑同一构造。
- 所有结果 JSON/Markdown 必须有同名 `.sha256` sidecar。
- 冻结前只做覆盖率诊断，不计算候选 IC 或收益。

---

### Task 1: 冻结候选和失败测试

**Files:**
- Create: `backend/tests/test_r566_intraday_overnight_structure.py`
- Create: `data/factor_research/candidates/r566/*.json`
- Create: `data/factor_research/candidates/r566/*.json.sha256`

**Interfaces:**
- Produces candidate IDs `cf_r566_overnight_persistence`, `cf_r566_intraday_reversal`, `cf_r566_volume_price_confirmation`, `cf_r566_return_structure_additive`, `cf_r566_overnight_confirmation_interaction`.
- Produces controls `cf_r566_overnight_control`, `cf_r566_intraday_control`, `cf_r566_obv_control`, `cf_r566_volume_price_corr_control`, `cf_r566_up_day_control`, `cf_r566_max_return_control`, `cf_r566_return_skew_control`.

- [x] **Step 1: 写测试覆盖候选集合、方向、缺失传播、覆盖率、FDR、双周期、构造优势和项目评价器调用。**
- [x] **Step 2: 运行聚焦测试并确认因 runner 不存在而失败。**
- [x] **Step 3: 写入五个候选 JSON 和 sidecar。**
- [x] **Step 4: 实现候选加载器和纯因子构造，复跑聚焦测试。**

### Task 2: 项目链路和数据诊断

**Files:**
- Create: `scripts/research_r566_intraday_overnight_structure.py`

**Interfaces:**
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `add_return_structure_additive(frame) -> pl.DataFrame`
- `add_overnight_confirmation_interaction(frame) -> pl.DataFrame`
- `_evaluate_horizon(factor_id, base, panel, horizon) -> dict[str, Any]`

- [x] **Step 1: 复用 R547 PIT membership、enriched 行情和 stable7 loader。**
- [x] **Step 2: 通过 R530 项目评价器物化交易结构字段并披露覆盖。**
- [x] **Step 3: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性。**
- [x] **Step 4: 实现覆盖率、有效日期、横截面、IC、增量、FDR 和构造优势门槛。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r566_intraday_overnight_structure_preregistration.json` + sidecar
- Create: `data/factor_research/research/r566_intraday_overnight_structure_result.json` + sidecar
- Create: `data/factor_research/research/r566_intraday_overnight_structure_result.md` + sidecar

- [x] **Step 1: 运行 `--preflight`、聚焦测试和 Ruff。**
- [x] **Step 2: 冻结预注册和 sidecar。**
- [x] **Step 3: 不修改 runner 地运行一次正式统计筛选。**
- [x] **Step 4: 验证 ResearchResultEnvelope、ResearchLedger、sidecar 和无执行输出。**

### Task 4: 审计与交付

**Files:**
- Modify: `scripts/audit_research_research_assets.py`（仅当需要新台账版本）
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [x] **Step 1: 运行后端全量测试、前端构建、三份研究审计和 `git diff --check`。**
- [x] **Step 2: 检查 `git diff` 与 `git status`，确认无工作总结或无关文件。**
- [x] **Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。**
