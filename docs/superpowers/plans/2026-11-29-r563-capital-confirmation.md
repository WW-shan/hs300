# R563 资金确认 × 持仓拥挤实施计划

> **Spec:** `docs/superpowers/specs/2026-11-29-r563-capital-confirmation-design.md`

**Goal:** 使用项目 PIT HS300、enriched 行情和 `ext_data/alt_hs300` 缓存，完成资金确认、回购和基金拥挤度的双周期统计因子筛选，并发布不可变证据。

**Constraints:** 不引入外部数据；不使用当前静态成分；近期仅诊断；无杠杆；2x 基线、3x 压力、5x 仅警告；失败候选不晋升。

---

### Task 1: 冻结候选和失败测试

**Files:**
- Create: `backend/tests/test_r563_capital_confirmation.py`
- Create: `data/factor_research/candidates/r563/*.json`
- Create: `data/factor_research/candidates/r563/*.json.sha256`

**Interfaces:**
- Produces candidate IDs `cf_r563_lhb_institutional_net_buy`, `cf_r563_repurchase_event`, `cf_r563_capital_confirmation_additive`, `cf_r563_capital_confirmation_interaction`.
- Produces controls `cf_r563_low_fund_crowding_control`, `cf_r563_lhb_event_count_control`.

- [x] Step 1: 写测试覆盖候选集合、方向、事件非零率、覆盖计算、加法/交互空值传播、FDR、双周期、近期排除、数据缺口和污染披露。
- [x] Step 2: 运行聚焦测试并确认因 runner 不存在而失败。
- [x] Step 3: 写入四个候选 JSON 和 sidecar。
- [x] Step 4: 实现候选加载器和纯因子构造，复跑聚焦测试。

### Task 2: 项目链路和数据诊断

**Files:**
- Create: `scripts/research_r563_capital_confirmation.py`

**Interfaces:**
- `load_event_diagnostics(frame) -> dict`
- `add_capital_confirmation_additive(frame) -> pl.DataFrame`
- `add_capital_confirmation_interaction(frame) -> pl.DataFrame`
- `_evaluate_horizon(factor_id, base, panel, horizon) -> dict`

- [x] Step 1: 复用 R547 PIT membership、enriched 行情、stable7 和扩展数据 loader。
- [x] Step 2: 分别披露字段非空覆盖率与真实非零事件率。
- [x] Step 3: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性和行业/市值中性化披露。
- [x] Step 4: 实现覆盖率、有效日期、横截面、IC、增量、FDR 和构造优势门槛。

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r563_capital_confirmation_preregistration.json`
- Create: `data/factor_research/research/r563_capital_confirmation_result.json`
- Create: `data/factor_research/research/r563_capital_confirmation_result.md`

- [x] Step 1: 运行 `--preflight`、聚焦测试和 Ruff。
- [x] Step 2: 冻结预注册和 sidecar。
- [x] Step 3: 不修改 runner 地运行一次正式统计筛选。
- [x] Step 4: 验证输入哈希、ResearchResultEnvelope、ResearchLedger、sidecar 和无执行输出。

### Task 4: 审计与交付

**Files:**
- Modify: `scripts/audit_research_research_assets.py`（仅当需要新台账版本）
- Modify: 生成的 conformance/contract/hygiene/资产台账及 sidecar

- [x] Step 1: 运行后端全量测试、前端构建、三份研究审计和 `git diff --check`。
- [x] Step 2: 检查 `git diff` 与 `git status`，确认无工作总结或无关文件。
- [x] Step 3: 使用 `git commit -s` 提交，推送 `origin/main`，并核验真实 CI 与 Docker 结果。

---

## 正式结果

- 结论：`rejected`；finalists 为空；data gaps 为空。
- 60 日主选：加法与交互训练 IC 分别 `0.124230`、`0.138404`，验证 IC 分别 `-0.006091`、`-0.017625`；增量 Newey-West p 分别 `0.494776`、`0.333020`，BH-FDR q 分别 `0.929745`、`0.925815`。
- 低基金拥挤控制训练 IC `0.142538`、验证 IC `-0.027397`，属于样本内强、验证期失效。
- 20 日确认同样失败。保留失败结果和负知识，不调整门槛、不改写已冻结 runner 或重跑同一构造。
