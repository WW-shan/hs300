# R568 净利率 8 季稳定性实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、项目 enriched 行情和项目财务 PIT 链路，完成净利率 8 季稳定性因子的双周期统计筛选并发布不可变证据。

**Architecture:** 沿用 R547/R567 的项目研究链路。R526 提供每日 PIT 成分，R547 提供 enriched 行情、stable7 与冻结样本分区，财务因子通过 `load_fundamental_snapshot()` 和 `attach_fundamental_factors()` 物化；结果先冻结预注册，再单次正式运行。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-29-r568-net-margin-stability-design.md`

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
- Create: `backend/tests/test_r568_net_margin_stability.py`
- Create: `data/factor_research/candidates/r568/cf_r568_net_margin_stability_8q.json`
- Create: `data/factor_research/candidates/r568/cf_r568_net_margin_stability_8q.json.sha256`

**Interfaces:**
- Produces candidate ID `cf_r568_net_margin_stability_8q`.
- Produces factor `net_margin_stability_8q_low`.

- [x] **Step 1: 写测试覆盖季度差分、季度缺口、8 季完整窗口、总体标准差、PIT T+1、候选 sidecar 和项目财务管道注册。**
- [x] **Step 2: 运行聚焦测试并确认因 runner 不存在而失败。**
- [x] **Step 3: 写入候选 JSON 和 sidecar。**
- [x] **Step 4: 在项目财务管道和因子注册表实现 `net_margin_stability_8q_low`。**

### Task 2: 项目链路 runner

**Files:**
- Create: `scripts/research_r568_net_margin_stability.py`

**Interfaces:**
- `quarterly_flow(frame, column) -> pl.DataFrame`
- `net_margin_stability(metrics) -> pl.DataFrame`
- `attach_stability(daily, frame) -> pl.DataFrame`
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `_evaluate_horizon(base, panel, horizon) -> dict[str, Any]`
- `scientific_design() -> dict[str, Any]`

- [x] **Step 1: 复用 R547 PIT membership、enriched 行情、stable7 loader 和项目财务快照。**
- [x] **Step 2: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性、行业/市值中性化和覆盖率。**
- [x] **Step 3: 实现覆盖、日期、横截面、IC、增量、FDR、相关性和双周期门槛。**
- [x] **Step 4: 运行聚焦测试和 Ruff。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r568_net_margin_stability_preregistration.json` + sidecar
- Create: `data/factor_research/research/r568_net_margin_stability_result.json` + sidecar
- Create: `data/factor_research/research/r568_net_margin_stability_result.md` + sidecar

- [x] **Step 1: 运行 `--preflight`、`--coverage-only`、聚焦测试和 Ruff。**
- [x] **Step 2: 冻结预注册和 sidecar。**
- [x] **Step 3: 不修改 runner 地运行一次正式统计筛选。**
- [x] **Step 4: 验证 ResearchResultEnvelope、ResearchLedger、sidecar 和无执行输出。**

### Task 4: 审计与交付

**Files:**
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [ ] **Step 1: 运行后端全量测试、前端构建、三份研究审计和 `git diff --check`。**
- [ ] **Step 2: 检查 `git diff` 与 `git status`，确认无工作总结、缓存或无关文件。**
- [ ] **Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。**

## 正式结果

- 结论：`rejected`；finalists 为空，data gap 为 8 季完整窗口暖机导致的覆盖率不足。
- 覆盖率：全样本 `64.68%`，有效日期 `850`，每日最小横截面 `222`，首个有效日 `2023-05-04`；未达到预注册 `75%` 覆盖率门槛，因此拒绝。
- 20 日：训练/验证/近期 IC `0.010169 / 0.002507 / 0.045012`；stable7 增量 IC `+0.000453`，Newey-West p `0.95045715`，q `0.95045715`。
- 60 日：训练/验证/近期 IC `0.009121 / 0.004354 / 0.073843`；stable7 增量 IC `-0.002446`，Newey-West p `0.84113818`，q `0.95045715`。
- 行业+市值中性化后的 60 日训练/验证 IC 为 `0.034832 / 0.007447`；但纯行业中性化后的验证 IC 为 `-0.013345`，说明独立增量证据不足且存在明显风格暴露。
- 与 stable7 的平均绝对相关为 `0`；原始 IC 虽为正，但增量、覆盖率和中性化稳健性均不支持晋升。
- 结果按预注册保留为负知识；不修改窗口、分母、方向或门槛重跑同一构造。
