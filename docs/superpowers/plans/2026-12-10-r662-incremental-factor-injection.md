# R662 增量因子组合历史回测计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不联网、不采集、不定时和不激活策略的前提下，验证 R661A 三个统计候选对高收益 K7 基准的组合增量。

**Architecture:** 复用 R659A/R657A 的 prepared score、R578 的 `run_with_evidence` 正式链、R652A 的方向 rank/核心残差算法和 R659A 的执行及风险画像。新增单一 R662 runner，不修改共享生产评分或历史冻结结果。

**Tech Stack:** Python、Polars、项目 BacktestEngine/StrategyBacktestService、ResearchLedger。

**Spec:** `docs/research-standard.md`，特别是第 1.1 节收益目标、风险预算与因子再利用。

## Global Constraints

- 只使用截止 `2026-11-05` 的既有历史数据；不联网、不采集、不同步、不设置定时任务。
- 固定当前 283 只 HS300 成分，`historical_pit_claim=false`，披露幸存者偏差与当前行业快照回填限制。
- 方向由 R661A train-only 结果冻结：margin `high`、industry `low`、inventory `low`。不得由 validation/recent 重选。
- `inventory_growth_minus_cogs_growth` 覆盖率 63.39%，保留 `coverage_limited` 与 R468 历史负知识；不是全新独立 alpha 声明。
- 新候选暴露预算为非负 0.10；方向只应用于 rank 一次，不把 `factor_set_to_scoring()` 的负权重与已定向 rank 串联。
- 缺失值不填零；混合为“可用候选等权均值，总候选权重 0.10”，不是固定三因子等权。
- 所有新证据必须有 `persistence=saved`、`lookahead=passed`、`execution_timing=passed`；研究结论最多 `diagnostic_only`，`active_version=null`。

## 冻结网格与证据预算

| 变体 | 候选用法 | 总候选权重 |
| --- | --- | ---: |
| `base_k7_cq_w0p25_p10_c3` | R659A p10/c3 基准 | 0 |
| margin / industry / inventory raw | 单因子方向 rank | 0.10 |
| margin / industry / inventory residual | 单因子方向 rank 对 `core_score/100` 逐日 OLS 残差再 rank | 0.10 |
| `blend_raw_w0p10` | 可用原始候选等权均值 | 0.10 |

- 7 个新变体 × 12 条 = 84 条新增正式历史回测；基准复用 12 条并确定性 replay，共发布 96 条证据。
- 每变体 3 个 train 内折 2x；outer full 为 2x/3x/5x，train/validation/recent 为 2x/3x。
- 执行冻结为 p10/c3、top_rank=20、hold=60、stop=-0.12、equal、open_t+1、无杠杆、max_exposure=1.0。

## Task 1：因子集与候选契约

- [ ] 以 `research_ep_gated_v1@v4` 为父版本登记 v5，三个候选为 watch/research-only；不提前切换共享 head。
- [ ] 绑定 R661A 结果、预注册、Markdown、定义指纹和 R468 负知识。
- [ ] 明确静态成员 0.10 是单变体 nominal budget，混合另由 runner 固定为可用候选等权、合计 0.10；两者不得混用。
- [ ] 验证旧 v4 字节不变、resolver 指纹一致、无 active version。

## Task 2：评分、输入绑定与审计

- [ ] 复用 R659A prepared score 构造八组评分；基准重构误差不超过 1e-9，逐窗 score digest 冻结。
- [ ] 单测覆盖 low 只反向一次、null/NaN 不进入分子分母、混合缺失跳过、有效候选数与实际权重、基准不变。
- [ ] 预注册绑定 kline tree、矩阵 symbols/dates/rows/close、运行时代码、扩展数据截止、候选和源结果哈希。
- [ ] R662 经 R659A `_run_window` 到 R578 `run_with_evidence`，在 conformance 中以 diagnostic custom simulation 保留负知识，不冒充 project_formal。
- [ ] 更新 append-only 资产台账和审计 sidecar，旧研究字节不改。

## Task 3：选择、验证与正式执行

- [ ] 仅使用 F1/F2/F3 2x 计算每个新变体相对基准的逐折年化超额差、累计收益差和增量 Sharpe。
- [ ] 先在逐折“相对基准收益增量”上构造 Pareto 前沿，再最大化最小折增量 Sharpe；以总增量收益和冻结顺序打破平局。
- [ ] 基准只作 reference control，不参与赢家选择；validation 只确认，recent 只披露，不因月度亏损、bootstrap 或 MDD 单项删除。
- [ ] `--dry-diagnostic`、`--design-check`、冻结预注册、`--preflight`、非证据 diagnostic 均通过后才运行 `--run`。
- [ ] 检查 84 条新 manifest、12 条复用 manifest、曲线/统计/交易数 replay、2x/3x/5x 成本和完整风险收益画像。

## Task 4：发布、复核和提交

- [ ] 发布不可变 result JSON/Markdown、sidecars、ResearchLedger 和参数图；不因不显著或 validation 不佳删除变体。
- [ ] 因子集仅切到 watch v5，保持 `active_version=null`，无订单、纸面目标和生产启用。
- [ ] 主代理独立复算训练选择和至少一条 run 的曲线/指标，核对 source hashes 与全部 formal evidence。
- [ ] 执行 Ruff、聚焦测试、四项研究审计和 `git diff --check`；每个完成阶段提交并推送，最终汇总真实结果和剩余限制。
