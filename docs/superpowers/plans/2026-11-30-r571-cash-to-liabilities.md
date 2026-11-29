# R571 现金/总负债安全边际实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用项目 PIT HS300、项目 enriched 行情和项目财务 PIT 链路，完成“现金/总负债”因子的双周期统计筛选，并发布不可变研究证据。

**Architecture:** 沿用 R547/R569/R570 的研究合同和项目数据链。R526 提供每日 PIT 成分，R547 提供 enriched 行情、stable7 与冻结样本分区，财务因子通过 `load_fundamental_snapshot()` 和 `attach_fundamental_factors()` 物化；结果先冻结预注册，再单次正式运行。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-30-r571-cash-to-liabilities-design.md`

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
- Create: `backend/tests/test_r571_cash_to_liabilities.py`
- Create: `data/factor_research/candidates/r571/cf_r571_cash_to_liabilities.json`
- Create: `data/factor_research/candidates/r571/cf_r571_cash_to_liabilities.json.sha256`

**Interfaces:**
- Produces candidate ID `cf_r571_cash_to_liabilities`.
- Produces factor `cash_to_liabilities_latest`.

- [x] **Step 1: 写测试覆盖正分母、非正分母、缺失现金/负债、PIT T+1、候选 sidecar 和项目财务管道注册。**
- [x] **Step 2: 运行聚焦测试并确认因实现缺失而失败。**
- [x] **Step 3: 写入候选 JSON 和 sidecar。**
- [x] **Step 4: 在项目财务管道和因子注册表实现 `cash_to_liabilities_latest`。**

### Task 2: 项目链路 runner

**Files:**
- Create: `scripts/research_r571_cash_to_liabilities.py`

**Interfaces:**
- `cash_to_liabilities(metrics) -> pl.DataFrame`
- `attach_cash_to_liabilities(daily, frame) -> pl.DataFrame`
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `_evaluate_horizon(base, panel, horizon) -> dict[str, Any]`
- `scientific_design() -> dict[str, Any]`

- [x] **Step 1: 复用 R547 PIT membership、enriched 行情、stable7 loader 和项目财务快照。**
- [x] **Step 2: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性、行业/市值/行业+市值中性化和覆盖率。**
- [x] **Step 3: 实现覆盖、日期、横截面、IC、中性化、增量、FDR、相关性和双周期门槛。**
- [x] **Step 4: 运行聚焦测试和 Ruff。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r571_cash_to_liabilities_preregistration.json` + sidecar
- Create: `data/factor_research/research/r571_cash_to_liabilities_result.json` + sidecar
- Create: `data/factor_research/research/r571_cash_to_liabilities_result.md` + sidecar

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
- 覆盖率：全样本 `95.394%`，有效日期 `1349`，其中 `1339` 个日期横截面≥30，占比 `99.259%`；每日中位横截面 `239`，最低单日横截面 `1` 仅作为历史暖机诊断。
- 20 日：训练/验证/近期 IC `-0.039254 / 0.003303 / -0.052423`；行业+市值中性化训练/验证 IC 为负；stable7 增量 IC `-0.005444`，Newey-West p `0.4974175`，q `0.4974175`。
- 60 日：训练/验证/近期 IC `-0.068230 / -0.026740 / -0.080920`；行业+市值中性化训练/验证 IC 均为负；stable7 增量 IC `-0.014292`，Newey-West p `0.21452699`，q `0.42905398`。
- 与 stable7 的平均绝对相关约 `0.342`，失败不是由和既有基线高度重复解释。
- 结果按预注册保留为负知识；不修改现金/负债定义、方向、窗口或门槛重跑同一构造。

## 本地验证

- 后端：`6766 passed, 7 skipped, 1 xfailed`。
- 前端：`1014 passed`，`pnpm build` 成功。
- P7：`31/31 verified`；taxonomy：`139 records`。
- contract/conformance/hygiene/assets：通过，`contract_errors=0`。
- 聚焦 Ruff 与 `git diff --check`：通过。
