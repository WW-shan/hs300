# R569 现金缓冲同比改善实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、项目 enriched 行情和项目财务 PIT 链路，完成现金缓冲同比改善因子的双周期统计筛选并发布不可变证据。

**Architecture:** 沿用 R547/R568 的项目研究链路。R526 提供每日 PIT 成分，R547 提供 enriched 行情、stable7 与冻结样本分区，财务因子通过 `load_fundamental_snapshot()` 和 `attach_fundamental_factors()` 物化；结果先冻结预注册，再单次正式运行。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-30-r569-cash-buffer-improvement-design.md`

## Global Constraints

- 只使用项目 PIT HS300、项目 enriched 行情和项目财务 PIT 链路。
- 2x 为基线、3x 为压力、5x 仅警告；无杠杆，最大暴露 100%。
- 近期只披露，不参与选择。
- 失败结果保留为负知识，不换阈值重跑同一构造。
- 所有结果 JSON/Markdown 必须有同名 `.sha256` sidecar。
- 冻结前只做覆盖率诊断，不计算候选 IC 或收益。
- 统计筛选不要求 GBM 或参数 Monte Carlo；进入组合策略后才要求。

---

### Task 1: 冻结因子和失败测试

**Files:**
- Create: `backend/tests/test_r569_cash_buffer_improvement.py`
- Create: `data/factor_research/candidates/r569/cf_r569_cash_buffer_improvement_yoy.json`
- Create: `data/factor_research/candidates/r569/cf_r569_cash_buffer_improvement_yoy.json.sha256`

**Interfaces:**
- Produces candidate ID `cf_r569_cash_buffer_improvement_yoy`.
- Produces factor `cash_buffer_improvement_yoy`.

- [x] **Step 1: 写测试覆盖四季度连续窗口、季度缺口、缺失现金资产比、PIT T+1、候选 sidecar 和项目财务管道注册。**
- [x] **Step 2: 运行聚焦测试并确认缺失实现时失败。**
- [x] **Step 3: 写入候选 JSON 和 sidecar。**
- [x] **Step 4: 在项目财务管道和因子注册表实现 `cash_buffer_improvement_yoy`。**

### Task 2: 项目链路 runner

**Files:**
- Create: `scripts/research_r569_cash_buffer_improvement.py`

**Interfaces:**
- `cash_buffer_improvement(metrics) -> pl.DataFrame`
- `attach_cash_buffer_improvement(daily, frame) -> pl.DataFrame`
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `_evaluate_horizon(base, panel, horizon) -> dict[str, Any]`
- `scientific_design() -> dict[str, Any]`

- [x] **Step 1: 复用 R547 PIT membership、enriched 行情、stable7 loader 和项目财务快照。**
- [x] **Step 2: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性、行业/市值/行业+市值中性化和覆盖率。**
- [x] **Step 3: 实现覆盖、日期、横截面、IC、中性化、增量、FDR、相关性和双周期门槛。**
- [x] **Step 4: 运行聚焦测试和 Ruff。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r569_cash_buffer_improvement_preregistration.json` + sidecar
- Create: `data/factor_research/research/r569_cash_buffer_improvement_result.json` + sidecar
- Create: `data/factor_research/research/r569_cash_buffer_improvement_result.md` + sidecar

- [x] **Step 1: 运行 `--preflight`、`--coverage-only`、聚焦测试和 Ruff。**
- [x] **Step 2: 冻结预注册和 sidecar。**
- [x] **Step 3: 不修改 runner 地运行一次正式统计筛选。**
- [x] **Step 4: 验证 ResearchResultEnvelope、ResearchLedger、sidecar 和无执行输出。**

### Task 4: 审计与交付

**Files:**
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [x] **Step 1: 运行 P7、taxonomy、三份研究审计、后端全量测试、前端构建和 `git diff --check`。**
- [x] **Step 2: 检查 `git diff` 与 `git status`，确认无工作总结、缓存或无关文件。**
- [ ] **Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。**

## 正式结果

- 结论：`rejected`；finalists 为空，data gap 为无。
- 覆盖率：全样本 `75.729%`，有效日期 `1106`，每日中位横截面 `248`，但最小横截面 `1`；横截面门槛未通过。
- 20 日：训练/验证/近期 IC `-0.016847 / 0.034895 / 0.053745`；行业+市值中性化训练/验证 IC `0.003323 / 0.003337`；stable7 增量 IC `-0.014985`，Newey-West p `0.0004866`，q `0.0004866`。
- 60 日：训练/验证/近期 IC `-0.048660 / 0.054620 / 0.078840`；行业+市值中性化训练/验证 IC `-0.004907 / -0.008922`；stable7 增量 IC `-0.030488`，Newey-West p `0.00043724`，q `0.0004866`。
- 与 stable7 的平均绝对相关为 `0.072213`（60 日），说明失败不是与既有基线高度重复。
- 失败原因：训练期方向为负、最小横截面不足、60 日中性化后仍为负、增量显著为负；近期正 IC 仅作诊断，不能改变选择。
- 结果按预注册保留为负知识；不修改窗口、方向、缺失处理或门槛重跑同一构造。
