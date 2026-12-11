# R668 营收增长固定小权重 K7 增量诊断 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不采集、不刷新、不定时、固定历史数据的前提下，用 24 条真实项目回测判断营收增长 low 的两个 5% 备择能否为 K7 带来成本后风险补偿。

**Architecture:** 新建 R668 独立薄 runner，复用 R664 已验证的 typed backtest/evidence/聚合能力，只替换冻结候选、权重、方向和运行预算。预注册先冻结科学合同；任何字节或科学设计改变都 fail-closed。因子集 v8 只是 research-only watch 分支，不移动 head，不启用版本。

**Tech Stack:** Python 3.12、Polars、NumPy、pytest、Tivelo、StrategyBacktestService.run_with_evidence、ResearchLedger。

**Spec:** docs/superpowers/specs/2026-12-11-r668-revenue-growth-increment.md

## Global Constraints

- 只读截至 2026-11-05 的本地历史数据；禁止联网、采集、同步、定时、订单、纸面目标和生产启用。
- 当前成分缓存是可变运行时状态，不得作为 R668 的即时选样来源。使用 R661A/R657A 固定 283 symbol 身份、树哈希与 prepared score 哈希。
- 测试和 dry/design 不得触发 `app.hs300.current.load_current_members()` 的默认后台刷新；测试应通过夹具 fail-closed。
- 仅 `revenue_growth_raw_w0p05`、`revenue_growth_residual_w0p05`，各 0.05；不扩权重、方向、期限、状态或 blend 网格。
- 方向 rank 使用 R652A/R635 `(rank_average-1)/(n-1)`，low=1-high，n<30/null/NaN 为 null；源零值保留，残差逐日对 `core_score/100` 带截距 OLS 后再 rank。
- 基线固定 R659A p10/c3 + R657A K7 cash-quality 0.25；候选 null 时跳过分子和分母；top_rank=20、hold=60、stop=-0.12、equal、open_t+1、max_exposure=1.0、无杠杆。
- 新增 24 条真实 saved/lookahead/execution-timing 回测；12 条 base replay 不计新证据。先 sample replay，后正式网格。
- 选择仅使用 F1/F2/F3 2x candidate-minus-base：平均折内年化超额增量>0、复合增量收益>0、min incremental Sharpe>0；缺失不为零。先逐点资格，再在合格点按 mean incremental excess/min incremental Sharpe/worst-fold MDD 构造风险收益 Pareto；依次 max(mean excess)、max(min Sharpe)、max(compounded return)、max(mean Sharpe)、固定 variant 顺序。canonical protocol 同时进入 parameters/gates/result 并绑定相同 SHA。
- 无 train winner 时 validation 是 `not_run_as_confirmation`，仅诊断披露；不得把运行的 validation 数字写成确认。有 winner 后 validation 只确认、recent 只披露。
- 报告绝对/年化超额、累计超额、Sharpe、excess Sharpe、Sortino、Calmar、MDD、tracking error、平均盈亏比、profit factor、胜率、上下行捕获、2x/3x/5x 成本。月度、单窗回撤、bootstrap、集中度不得单独否决。
- 历史结果不可原地改写；失败保留不可变 attempt/runner/prereg，恢复另编号。每阶段 DCO 提交并推送前必须由主代理验证。

---

### Task 1: 冻结输入与测试副作用修复

**Files:**
- Modify: `backend/tests/test_research_r667_financial_increment_screen.py`, `backend/tests/test_research_r667a_financial_increment_recovery.py`, `backend/tests/test_research_r667b_financial_increment_recovery.py`, `backend/tests/test_research_r667c_financial_increment_recovery.py`
- Create: `docs/research-audits/2026-12-11-r667-test-byte-and-runtime-drift-amendment.md` and sidecar
- Do not modify frozen R667/R667A/R667B/R667C runner, preregistration, result or Markdown bytes.

**Interfaces:**
- Test-only compensation may bind frozen `current_members=b4133d56...` and R667B test SHA `3579006d...` against known current hashes, never blanket-ignore input changes.
- Historical numeric input hashes, execution, sample, gates, falsification remain exact comparisons.

- [ ] 添加输入哈希改变必须失败的测试，以及测试字节 drift/当前缓存 drift 的明确披露。
- [ ] 在测试加载 R661A/R657A/R668 注册器前 monkeypatch 默认 HS300 后台刷新为 fail-closed；不请求网络、不改生产默认缓存。
- [ ] 单独、逆序和整组运行 R667/R668 测试；核对 `data/hs300/current_members.json` mtime/hash 不被测试改变。
- [ ] 运行 Ruff、三审计和 `git diff --check`；主代理审查后 `git commit -s` 并 push。

### Task 2: R668 冻结设计、v8 登记与预注册实现

**Files:**
- Modify: `docs/superpowers/specs/2026-12-11-r668-revenue-growth-increment.md`
- Existing: `scripts/register_r668_research_factor_set.py`, `backend/tests/test_research_r668_factor_set.py`, `data/factor_research/sets/research_ep_gated_v1/versions/v0008.json`
- Create: `scripts/research_r668_revenue_growth_increment.py`, `backend/tests/test_research_r668_revenue_growth_increment.py`
- Later: `data/factor_research/research/r668_revenue_growth_increment_preregistration.json` and sidecar

**Interfaces:**
- Produces `variant_specs()`, `run_plan()`, `scientific_design()`, `_preregistration_payload()`, `dry_diagnostic()`, `preflight()`, `run_study()`.
- v8 exact file SHA `6ef51e3f...`, parent v4, head watch v4, active null; do not regenerate to bypass drift.
- Dry/design/preflight cannot read candidate portfolio returns.

- [ ] 先写失败测试：low 端点/零/null、残差数值、基线重构、两个备择、12+12 运行预算、no-winner、选择资格先于 Pareto、缺失 Sharpe、validation 身份。
- [ ] 实现薄 runner，复用 R664 正式链；所有 runtime files、每窗口 kline trees、prepared matrices、factor set v8、R661A/R667C 源、runner/测试/规格均绑定。
- [ ] 在导入阶段禁用默认成分刷新，使用本地固定池；`--design-check`/dry 只验证定义、覆盖、分数及 manifest 计划。
- [ ] DeepSeek 设计/代码审查无 P0/P1 后，主代理审查、冻结预注册和 sidecar，并提交推送。

### Task 3: 正式历史回测与不可变发布

**Files:**
- Create only after freeze: R668 result JSON/Markdown/sidecars, selected manifests, MC artifacts and sidecars, ResearchLedger append, research audit outputs.
- Do not modify frozen runner/prereg; if changed, retain failure and open R668A.

**Interfaces:**
- `run_with_evidence()` for all 24 new runs, saved+lookahead+execution-timing gate on every manifest.
- Exactly 12 deterministic base replays, matching frozen summary/trade/curve hashes.
- Publish `diagnostic_only` / `watch_only` / no-winner according to frozen gates; no active/forward OOS claim.

- [ ] preflight 和每个 candidate 至少一条 sample replay 通过后才启动 24 条新正式回测。
- [ ] 失败写 attempt/observed manifest；不得换参数重试或隐藏负结果。
- [ ] 从实际权益曲线输出 MC 参数路径/Pareto/bootstrap 图及完整风险收益画像；无 winner 明确标注 no selected bootstrap。
- [ ] 主代理独立重算三折选择、至少一条新正式回测与一条 base replay；DeepSeek 独立审查 result/Markdown/ledger/factor set。
- [ ] 定向测试、全量后端（禁用网络刷新）、Ruff、三审计、ledger verify、diff check 全部实测；等待全部子代理完成后提交推送。

### Task 4: 结果导向的下一轮（仅在 R668 发布后）

- 若 raw 与 residual 都无风险补偿：保留负知识，不追加同轴后缀；转向尚未占用的横截面轴。
- 若只有一个 train winner 且 validation 未证实：保留 watch，不激活、不放大权重、不拿 recent 回选。
- 若出现成本后收益与风险均有补偿的候选：仍只是历史 diagnostic；下轮优先做 K7 收益归因、持仓/成本敏感性与真正独立历史数据确认，不把同一批数据包装为独立 OOS。
