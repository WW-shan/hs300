# R570 净负债权益比同比改善实施计划

**Goal:** 使用项目 PIT HS300、enriched 行情和财务 PIT 链路，检验四季度净负债权益比改善因子的 20/60 日统计增量，并发布不可变证据。

**Architecture:** 复用 R569 的研究合同与 R547/R530 的项目数据链，只新增资本结构因子的公式、注册、候选定义、runner 和证据。统计筛选不生成组合路径，因此 GBM 与参数 Monte Carlo 标记为 `not_applicable`。

**Tech Stack:** Python 3.12, Polars, pytest, project factor research modules.

**Spec:** `docs/superpowers/specs/2026-11-30-r570-net-debt-to-equity-improvement-design.md`

## Global Constraints

- 只使用项目 PIT HS300、项目 enriched 行情和项目财务 PIT 链路。
- 2x 为基线、3x 为压力、5x 仅警告；无杠杆，最大暴露 100%。
- 近期只披露，不参与选择。
- 失败结果保留为负知识，不换阈值重跑同一构造。
- 所有结果 JSON/Markdown 必须有同名 `.sha256` sidecar。
- 冻结前只做覆盖率诊断，不计算候选 IC 或收益。

---

### Task 1: 因子公式与注册

**Files:**
- Modify: `backend/app/backtest/fundamentals.py`
- Modify: `backend/app/factors/registry.py`
- Modify: `backend/app/factor_research/financial_pit.py`
- Create: `backend/tests/test_r570_net_debt_to_equity_improvement.py`

**Interfaces:**
- Produces factor `net_debt_to_equity_improvement_yoy`.
- Produces candidate ID `cf_r570_net_debt_to_equity_improvement_yoy`.

- [x] **Step 1: 写测试覆盖四季度连续、季度缺口、净资产非正、缺失权益、PIT T+1、候选 sidecar 和项目财务管道注册。**
- [x] **Step 2: 运行聚焦测试并确认缺失实现时失败。**
- [x] **Step 3: 实现净负债权益比同比改善并注册为股票专用财务 PIT 因子。**
- [x] **Step 4: 验证旧资产负债表缺少 `total_equity` 时既有财务管道不失效。**

### Task 2: 项目链路 runner

**Files:**
- Create: `scripts/research_r570_net_debt_to_equity_improvement.py`

**Interfaces:**
- `net_debt_to_equity_improvement(metrics) -> pl.DataFrame`
- `attach_net_debt_to_equity_improvement(daily, frame) -> pl.DataFrame`
- `load_candidate_definitions(root) -> dict[str, dict[str, Any]]`
- `_evaluate_horizon(base, panel, horizon) -> dict[str, Any]`
- `scientific_design() -> dict[str, Any]`

- [x] **Step 1: 复用 R547 PIT membership、enriched 行情、stable7 loader 和项目财务快照。**
- [x] **Step 2: 实现 20/60 日 rank IC、Newey-West 增量、stable7 相关性、行业/市值/行业+市值中性化和覆盖率。**
- [x] **Step 3: 实现覆盖、日期、横截面、IC、中性化、增量、FDR、相关性和双周期门槛。**
- [x] **Step 4: 运行聚焦测试和 Ruff。**

### Task 3: 预注册和不可变发布

**Files:**
- Create: `data/factor_research/research/r570_net_debt_to_equity_improvement_preregistration.json` + sidecar
- Create: `data/factor_research/research/r570_net_debt_to_equity_improvement_result.json` + sidecar
- Create: `data/factor_research/research/r570_net_debt_to_equity_improvement_result.md` + sidecar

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
