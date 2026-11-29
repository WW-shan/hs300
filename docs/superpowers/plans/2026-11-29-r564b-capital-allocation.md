# R564B 资本回报 × 供给纪律 × 股东增持修订实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改变 R564 统计设计的前提下，修复 holder-alignment 控制项依赖并完成一次正式统计筛选。

**Architecture:** 复用 `scripts/research_r564_capital_allocation.py` 的完整链路；R564B runner 只改变控制项装配和预注册/结果命名，候选公式与门槛保持冻结。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-29-r564b-capital-allocation-amendment.md`

## Global Constraints

- R564 attempt 1 预注册和 runner 保持不可变。
- 只使用项目 PIT HS300、enriched 行情和项目扩展缓存。
- 2x 基线、3x 压力、5x 仅警告；无杠杆，最大暴露 100%。
- 近期只披露，不参与选择。
- 控制项不能成为 finalist。
- 任何失败保留为负知识，不换阈值重跑同一构造。

---

### Task 1: 记录 attempt 1 失败并修复依赖

**Files:**
- Create: `data/factor_research/research/r564_attempt1_missing_dependency_failure.json` + sidecar
- Create: `scripts/research_r564b_capital_allocation.py`
- Create: `backend/tests/test_r564b_capital_allocation.py`

- [x] **Step 1: 记录失败阶段、根因、impact 和原始 runner/preregistration 哈希。**
- [x] **Step 2: 断言 holder-alignment 控制项同时包含 holder ratio 和 holder count。**
- [x] **Step 3: 实现 R564B runner，保留 R564 候选公式和门槛。**
- [x] **Step 4: 运行聚焦测试和 Ruff。**

### Task 2: 冻结 R564B 预注册

**Files:**
- Create: `data/factor_research/research/r564b_capital_allocation_preregistration.json` + sidecar

- [x] **Step 1: 运行 `--preflight`。**
- [x] **Step 2: 冻结预注册和 sidecar。**
- [x] **Step 3: 确认失败的 R564 预注册和 runner 哈希被绑定。**

### Task 3: 正式运行与发布

**Files:**
- Create: `data/factor_research/research/r564b_capital_allocation_result.json` + sidecar
- Create: `data/factor_research/research/r564b_capital_allocation_result.md` + sidecar

- [x] **Step 1: 不修改 runner 地运行一次正式统计筛选。**
- [x] **Step 2: 验证 ResearchResultEnvelope、ResearchLedger 和 sidecar。**
- [x] **Step 3: 检查无订单、无纸面目标、无 active version。**

### Task 4: 审计与交付

**Files:**
- Modify: `scripts/audit_research_research_assets.py`（仅当需要新台账版本）
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [x] **Step 1: 运行后端全量测试、前端构建、三份研究审计和 `git diff --check`。**
- [x] **Step 2: 检查 `git diff` 与 `git status`，确认无工作总结或无关文件。**
- [x] **Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。**


## 正式结果

- 结论：`rejected`；finalists 为空。
- 覆盖率：`cf_r564_capital_return` 89.50%、`cf_r564_supply_discipline` 80.40%、`cf_r564_shareholder_alignment` 100.00%；加法/交互组合 72.32%，低于预注册 75% 门槛。
- 60 日主选：资本回报训练/验证 IC `-0.017743 / 0.018728`；供给纪律 `0.047387 / -0.060442`；股东增持 `0.016695 / 0.009978`；加法 `0.025583 / -0.026527`；交互 `0.047510 / -0.009462`。
- 所有正式候选的增量训练方向和验证 IC 均未同时通过；保留为负知识，不改阈值、不重跑同一构造。
