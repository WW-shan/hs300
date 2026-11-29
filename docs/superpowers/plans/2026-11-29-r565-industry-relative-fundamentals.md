# R565 行业内相对价值 × 成长 × 质量实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、PIT 行业、enriched 行情和本地财务快照，完成行业内价值、成长、质量的统计因子筛选，并发布不可变证据。

**Architecture:** 沿用 R547/R564B 的项目研究链路。行业排序使用 `date × industry_l1` 分组 rank-percentile，每个行业内至少 5 只有效股票；财务字段由 `attach_fundamental_factors` 按法定披露日接入。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-29-r565-industry-relative-fundamentals-design.md`

## Global Constraints

- 只使用项目 PIT HS300、项目 enriched 行情和本地财务快照。
- 2x 基线、3x 压力、5x 仅警告；无杠杆，最大暴露 100%。
- 近期只披露，不参与选择。
- 控制项不能成为 finalist。
- 失败结果保留为负知识，不换阈值重跑同一构造。
- 所有结果 JSON/Markdown 必须有同名 `.sha256` sidecar。

---

### Task 1: 冻结候选和失败测试

**Files:**
- Create: `backend/tests/test_r565_industry_relative_fundamentals.py`
- Create: `data/factor_research/candidates/r565/*.json`
- Create: `data/factor_research/candidates/r565/*.json.sha256`

**Interfaces:**
- Produces candidate IDs `cf_r565_industry_value`, `cf_r565_industry_growth`, `cf_r565_industry_quality`, `cf_r565_industry_fundamental_additive`, `cf_r565_industry_value_quality_interaction`.
- Produces controls `cf_r565_pb_control`, `cf_r565_ocf_debt_control`, `cf_r565_debt_control`, `cf_r565_revenue_growth_control`, `cf_r565_net_income_growth_control`, `cf_r565_gross_margin_control`, `cf_r565_roe_control`, `cf_r565_ocf_ni_control`.

- [x] **Step 1: 写测试覆盖候选集合、方向、行业内排名、缺失传播、覆盖率、FDR、双周期和 60 日构造优势。**
- [x] **Step 2: 运行聚焦测试并确认因 runner 不存在而失败。**
- [x] **Step 3: 写入五个候选 JSON 和 sidecar。**
- [x] **Step 4: 实现候选加载器和纯因子构造，复跑聚焦测试。**

### Task 2: 项目链路和数据诊断

**Files:**
- Create: `scripts/research_r565_industry_relative_fundamentals.py`

**Interfaces:**
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `add_industry_value(frame) -> pl.DataFrame`
- `add_industry_growth(frame) -> pl.DataFrame`
- `add_industry_quality(frame) -> pl.DataFrame`
- `add_industry_fundamental_additive(frame) -> pl.DataFrame`
- `add_industry_value_quality_interaction(frame) -> pl.DataFrame`

- [x] **Step 1: 复用 R547 PIT membership、财务快照和 stable7 loader。**
- [x] **Step 2: 披露财务字段非空覆盖率。**
- [x] **Step 3: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性。**
- [x] **Step 4: 实现覆盖率、有效日期、横截面、IC、增量、FDR 和 60 日构造优势门槛。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r565_industry_relative_fundamentals_preregistration.json` + sidecar
- Create: `data/factor_research/research/r565_industry_relative_fundamentals_result.json` + sidecar
- Create: `data/factor_research/research/r565_industry_relative_fundamentals_result.md` + sidecar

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


## 正式结果

- 结论：`rejected`；finalists 为空。
- 覆盖率：行业价值 72.24%、行业成长 66.15%、行业质量 68.10%、加法 52.93%、交互 68.10%，均低于预注册 75% 门槛。
- 60 日主选：行业价值训练/验证 IC `0.095051 / -0.024983`；行业成长 `-0.066533 / 0.078688`；行业质量 `-0.010844 / 0.032129`；加法 `0.009795 / 0.046150`；交互 `0.045243 / -0.002966`。
- 财务字段非空覆盖虽然较高，但行业分组最小 5 只股票的要求使正式候选覆盖下降；这是明确的数据结构负知识，不调门槛重跑同一构造。
