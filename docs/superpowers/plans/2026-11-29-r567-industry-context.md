# R567 PIT 行业广度 × 个股相对行业强弱实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、PIT 行业、enriched 行情和项目 P3 评价器，完成行业广度、个股相对行业强弱及其组合的双周期统计因子筛选，并发布不可变证据。

**Architecture:** 沿用 R547/R566 的项目研究链路。行情与 forward return 来自项目 enriched 面板，PIT 行业通过 R526 历史 backward as-of 映射，行业因子通过 `research_r530._factor_frame` 的 P3 评价器物化；stable7 使用 R547 的冻结成员与参数。所有正式结果先冻结预注册，再单次运行。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-29-r567-industry-context-design.md`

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
- Create: `backend/tests/test_r567_industry_context.py`
- Create: `data/factor_research/candidates/r567/*.json`
- Create: `data/factor_research/candidates/r567/*.json.sha256`

**Interfaces:**
- Produces candidate IDs `cf_r567_industry_breadth`, `cf_r567_stock_relative_strength`, `cf_r567_industry_context_additive`, `cf_r567_breadth_relative_interaction`.
- Produces controls `cf_r567_industry_momentum_control`, `cf_r567_industry_rps_control`.

- [x] **Step 1: 写测试覆盖候选集合、方向、缺失传播、PIT as-of、覆盖率、FDR、双周期、近期诊断、构造优势和项目评价器调用。**
- [x] **Step 2: 运行聚焦测试并确认因 runner 不存在而失败。**
- [x] **Step 3: 写入四个候选 JSON 和 sidecar。**
- [x] **Step 4: 实现候选加载器和纯因子构造，复跑聚焦测试。**

### Task 2: 项目链路和数据诊断

**Files:**
- Create: `scripts/research_r567_industry_context.py`

**Interfaces:**
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `map_pit_industry(frame, industry) -> pl.DataFrame`
- `add_industry_context_additive(frame, horizon) -> pl.DataFrame`
- `add_breadth_relative_interaction(frame, horizon) -> pl.DataFrame`
- `_evaluate_horizon(factor_id, base, panel, horizon) -> dict[str, Any]`

- [x] **Step 1: 复用 R547 PIT membership、enriched 行情和 stable7 loader。**
- [x] **Step 2: 通过 R530 P3 项目评价器物化行业广度、相对强弱和两个控制族。**
- [x] **Step 3: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性。**
- [x] **Step 4: 实现覆盖率、有效日期、横截面、IC、增量、FDR 和 60 日构造优势门槛。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r567_industry_context_preregistration.json` + sidecar
- Create: `data/factor_research/research/r567_industry_context_result.json` + sidecar
- Create: `data/factor_research/research/r567_industry_context_result.md` + sidecar

- [x] **Step 1: 运行 `--preflight`、`--coverage-only`、聚焦测试和 Ruff。**
- [x] **Step 2: 冻结预注册和 sidecar。**
- [x] **Step 3: 不修改 runner 地运行一次正式统计筛选。**
- [x] **Step 4: 验证 ResearchResultEnvelope、ResearchLedger、sidecar 和无执行输出。**

### Task 4: 审计与交付

**Files:**
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [x] **Step 1: 运行后端全量测试、前端构建、三份研究审计和 `git diff --check`。**
- [x] **Step 2: 检查 `git diff` 与 `git status`，确认无工作总结或无关文件。**
- [x] **Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。**


## 正式结果

- 结论：`rejected`；finalists 为空，data gaps 为空。
- 覆盖率：行业广度 60 日 96.30%、个股相对行业强弱 60 日 94.50%、加法/交互 94.50%；均通过 75% 门槛。
- 60 日主选：行业广度训练/验证 IC `-0.023990 / -0.089741`；个股相对行业强弱 `-0.023209 / -0.032502`；加法 `-0.031348 / -0.078769`；交互 `-0.013273 / -0.055941`。
- 四条正式候选均未通过训练 IC、验证 IC 方向和增量训练方向门槛；加法与交互也未通过预注册构造优势检查。
- 20 日确认同样未通过；近期部分 60 日 IC 转正仅作诊断，不改变选择。保留为负知识，不改阈值、不重跑同一构造。
