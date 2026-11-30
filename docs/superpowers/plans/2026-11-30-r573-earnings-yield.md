# R573 最新公告盈利收益率实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、项目 enriched 行情和项目财务 PIT 链路，完成 `ep_latest` 的双周期统计筛选并发布不可变证据。

**Architecture:** 沿用 R547/R569/R570/R571/R572 的研究合同。R526 提供每日 PIT 成分，R547 提供 enriched 行情、stable7 与冻结样本分区，财务因子通过 `load_fundamental_snapshot()` 和 `attach_fundamental_factors()` 物化；结果先冻结预注册，再单次正式运行。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-30-r573-earnings-yield-design.md`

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
- Create: `backend/tests/test_r573_ep_latest.py`
- Create: `data/factor_research/candidates/r573/cf_r573_ep_latest.json`
- Create: `data/factor_research/candidates/r573/cf_r573_ep_latest.json.sha256`

**Interfaces:**
- Produces candidate ID `cf_r573_ep_latest`.
- Produces factor `ep_latest`.

- [x] **Step 1: 写测试覆盖 EPS/原始收盘价、负 EPS、非正价格、PIT T+1、候选 sidecar 和项目财务管道注册。**
- [x] **Step 2: 运行聚焦测试并确认因实现缺失而失败。**
- [x] **Step 3: 写入候选 JSON 和 sidecar。**
- [x] **Step 4: 在项目财务管道和因子注册表实现 `ep_latest`。**

### Task 2: 项目链路 runner

**Files:**
- Create: `scripts/research_r573_ep_latest.py`

**Interfaces:**
- `ep_latest(metrics) -> pl.DataFrame`
- `attach_ep_latest(daily, frame) -> pl.DataFrame`
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `_evaluate_horizon(base, panel, horizon) -> dict[str, Any]`
- `scientific_design() -> dict[str, Any]`

- [x] **Step 1: 复用 R547 PIT membership、enriched 行情、stable7 loader 和项目财务快照。**
- [x] **Step 2: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性、行业/市值/行业+市值中性化和覆盖率。**
- [x] **Step 3: 实现覆盖、日期、横截面、IC、中性化、增量、FDR、相关性和双周期门槛。**
- [x] **Step 4: 运行聚焦测试和 Ruff。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r573_ep_latest_preregistration.json` + sidecar
- Create: `data/factor_research/research/r573_ep_latest_result.json` + sidecar
- Create: `data/factor_research/research/r573_ep_latest_result.md` + sidecar

- [x] **Step 1: 运行 `--preflight`、`--coverage-only`、聚焦测试和 Ruff。**
- [x] **Step 2: 冻结预注册和 sidecar。**
- [x] **Step 3: 不修改 runner 地运行一次正式统计筛选。**
- [x] **Step 4: 验证 ResearchResultEnvelope、ResearchLedger、sidecar 和无执行输出。**

### Task 4: 审计与交付

**Files:**
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [x] **Step 1: 运行 P7、taxonomy、三份研究审计、后端全量测试、前端构建和 `git diff --check`。**
- [x] **Step 2: 检查 `git diff` 与 `git status`，确认无工作总结、缓存或无关文件。**
- [x] **Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。**

## 正式结果

- 结论：`rejected`；finalists 为空，data gaps 为无。
- 覆盖率：全样本 `95.236%`，有效日期 `1334`，全部日期横截面≥30，中位横截面 `238`，最低横截面 `199`。
- 20 日：训练/验证/近期 IC `0.052996 / 0.016193 / 0.111241`；行业+市值中性化验证 IC `0.041222`；stable7 增量 IC `-0.006533`，p `0.29539376`，q `0.40176643`。
- 60 日：训练/验证/近期 IC `0.085767 / 0.063776 / 0.170662`；行业+市值中性化验证 IC `0.056418`；stable7 增量 IC `-0.007314`，p `0.40176643`，q `0.40176643`。
- 失败原因：原始 IC 和中性化 IC 为正，但对 stable7 的增量训练方向为负，增量 p/q 也未通过。E/P 与现有 stable7 存在重叠，不能作为独立增量腿。
- 结果按预注册保留为负知识；不因为原始 IC 为正而放宽增量门槛。

## 本地验证

- 后端：`6782 passed, 7 skipped, 1 xfailed`。
- 前端：`1014 passed`，`pnpm build` 成功。
- P7：`33/33 verified`；taxonomy：`141 records`。
- contract/conformance/hygiene/assets：通过，`contract_errors=0`。
- 聚焦 Ruff 与 `git diff --check`：通过。
