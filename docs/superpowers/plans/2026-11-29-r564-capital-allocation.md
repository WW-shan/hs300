# R564 资本回报 × 供给纪律 × 股东增持实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、enriched 行情和 `ext_data/alt_hs300` 缓存，完成资本回报、供给纪律和股东增持的双周期统计因子筛选，并发布不可变证据。

**Architecture:** 沿用 R547/R563 的项目研究链路：R526 PIT 成分与行业、项目 enriched 收盘价、R547 stable7 基线、R563 的 rank-percentile/Newey-West/FDR/双周期确认模式。候选公式在 runner 内冻结，结果通过 `publish_research_artifacts` 写入 ResearchLedger。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-29-r564-capital-allocation-design.md`

## Global Constraints

- 只使用项目数据，不使用固定当前 HS300 名单或临时外部行情。
- 2x 成本基线，3x 压力，5x 仅警告；无杠杆，最大暴露 100%。
- 近期窗口只披露，不参与选择。
- 控制项不能成为 finalist。
- 失败结果保留为负知识，不换阈值重跑同一构造。
- 所有结果 JSON/Markdown 必须有同名 `.sha256` sidecar。

---

### Task 1: 冻结候选和失败测试

**Files:**
- Create: `backend/tests/test_r564_capital_allocation.py`
- Create: `data/factor_research/candidates/r564/*.json`
- Create: `data/factor_research/candidates/r564/*.json.sha256`

**Interfaces:**
- Produces candidate IDs `cf_r564_capital_return`, `cf_r564_supply_discipline`, `cf_r564_shareholder_alignment`, `cf_r564_capital_allocation_additive`, `cf_r564_capital_allocation_interaction`.
- Produces controls `cf_r564_dividend_growth_control`, `cf_r564_repurchase_control`, `cf_r564_dividend_initiation_control`, `cf_r564_equity_supply_control`, `cf_r564_net_financing_control`, `cf_r564_holder_alignment_control`, `cf_r564_block_trade_control`.

- [ ] **Step 1: 写测试覆盖候选集合、方向、覆盖、加法/交互空值传播、FDR、双周期、近期排除和污染披露。**
- [ ] **Step 2: 运行聚焦测试并确认因 runner 不存在而失败。**
- [ ] **Step 3: 写入五个候选 JSON 和 sidecar。**
- [ ] **Step 4: 实现候选加载器和纯因子构造，复跑聚焦测试。**

### Task 2: 项目链路和数据诊断

**Files:**
- Create: `scripts/research_r564_capital_allocation.py`

**Interfaces:**
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `add_capital_return(frame) -> pl.DataFrame`
- `add_supply_discipline(frame) -> pl.DataFrame`
- `add_shareholder_alignment(frame) -> pl.DataFrame`
- `add_capital_allocation_additive(frame) -> pl.DataFrame`
- `add_capital_allocation_interaction(frame) -> pl.DataFrame`
- `_evaluate_horizon(factor_id, base, panel, horizon) -> dict[str, Any]`

- [ ] **Step 1: 复用 R547 PIT membership、enriched 行情、stable7 和扩展数据 loader。**
- [ ] **Step 2: 分别披露字段非空覆盖率与真实非零事件率。**
- [ ] **Step 3: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性和行业/市值中性化披露。**
- [ ] **Step 4: 实现覆盖率、有效日期、横截面、IC、增量、FDR 和 60 日构造优势门槛。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r564_capital_allocation_preregistration.json`
- Create: `data/factor_research/research/r564_capital_allocation_result.json`
- Create: `data/factor_research/research/r564_capital_allocation_result.md`

- [ ] **Step 1: 运行 `--preflight`、聚焦测试和 Ruff。**
- [ ] **Step 2: 冻结预注册和 sidecar。**
- [ ] **Step 3: 不修改 runner 地运行一次正式统计筛选。**
- [ ] **Step 4: 验证输入哈希、ResearchResultEnvelope、ResearchLedger、sidecar 和无执行输出。**

### Task 4: 审计与交付

**Files:**
- Modify: `scripts/audit_research_research_assets.py`（仅当需要新台账版本）
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [ ] **Step 1: 运行后端全量测试、前端构建、三份研究审计和 `git diff --check`。**
- [ ] **Step 2: 检查 `git diff` 与 `git status`，确认无工作总结或无关文件。**
- [ ] **Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。**


## 失败记录

- R564 attempt 1 在 `run_study:_add_sources` 因 holder-count 依赖未物化而停止；没有候选 IC、结果、订单或 active version。
- 失败记录：`data/factor_research/research/r564_attempt1_missing_dependency_failure.json`。
- 修订轮：`docs/superpowers/plans/2026-11-29-r564b-capital-allocation.md`。
