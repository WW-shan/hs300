# R663 因子再利用与增量历史回测计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 仅使用现有历史数据，复核 R661A 已筛掉、弱、反向或相关因子在 K7 高收益基线下的组合增量，寻找有足额风险补偿的高收益候选，而不是追求每月盈利。

**Architecture:** R661A 的统计处置只是候选生成；R663 先做全库 provenance/PIT/覆盖复核和少量预注册因子轴，再复用 R662 的 prepared score、真实保存证据链和 train/validation 分工。恢复机制与研究实验分离，新研究不得继承 R662 的恢复计数。

**Tech Stack:** Python、Polars、现有 KlineRepository / PreparedMatrixBacktest / run_with_evidence、ResearchLedger。

**Spec:** `docs/research-standard.md`、`CONTRIBUTING.md`、`docs/backtest-evidence.md`。

## Global Constraints

- 只读截止 2026-11-05 的既有历史数据；不联网、不采集、不同步、不新增定时任务或生产入口。
- 固定当前 HS300 成分只用于诊断，`historical_pit_claim=false`，披露幸存者偏差；不冒充前向 OOS。
- 先验证据，后收益：覆盖、PIT、真实 manifest、代码和矩阵哈希是硬约束；单月亏损、单期 MDD、bootstrap 和集中度是披露，不是孤立否决。
- 因子方向在 train 内冻结；validation 仅确认、recent 仅披露，不回选，不因结果扩大网格。
- 反向使用 `direction=low` 与非负暴露预算，不是负权重做空；缺失不填零；coverage_limited 保持其状态。
- 所有变体保留，报告成本后收益、超额 Sharpe/Sortino、Calmar、MDD、profit factor、盈亏比与 2x/3x/5x 成本；不激活，不生成订单。

## Task 1：复核全库处置并冻结少量候选

- [ ] 重新读取 R661A 的 258 行 factor_table、修订链与源结果哈希，去重相同轴和已测试组件，不把 R662 三轴重新包装。
- [ ] 分别核对直接、反向、对核心残差、行业内、降权和状态化用途；标记数据不足/不可计算，不以笼统 reject 删除。
- [ ] 在 train 内选择少量覆盖完整、与基线相关性较低且方向可冻结的候选；优先考虑量价相关、应计项、短期风险等不同信息轴，但必须以实测为准。
- [ ] 新建 research-only 因子集版本，保持 `active_version=null`；每项记录来源结果哈希、处置和下一轮可证伪假设。

## Task 2：预注册评分和组合证据

- [ ] 用现有基线 prepared score 验证基线重构和候选方向一次变换；测试 null/NaN、缺失、重复轴、残差、行业内与无候选退化。
- [ ] 冻结逐窗行情树、矩阵 symbols/dates/rows/close、运行时代码、helper、源结果、因子定义及成本；每次 preflight 逐项重新验哈希，不能只存聚合摘要。
- [ ] 固定每个候选的直接/残差增量形式与合理的小权重；如权重是研究变量，只能使用预先声明的少量点，不可看到 validation 后调整。
- [ ] 选择目标包含成本后收益—风险增量，不以单期 Sharpe、月度盈利、严格 MDD 或 bootstrap 单项代替。

## Task 3：执行与独立复核

- [ ] 先 dry diagnostic、设计检查、冻结预注册、preflight、单条非证据 replay，再运行完整正式历史网格。
- [ ] 检查每条正式 manifest 为 saved/lookahead-passed/execution-timing-passed，绑定实际配置与成交约束；replay 不冒充新正式证据。
- [ ] train 内选择、validation 确认、recent 披露；完整保留 Pareto 前沿与未选变体，不为了有赢家调整选择口径。
- [ ] 主代理独立复算训练选择与至少一条真实样本的签名、摘要、成交数；DeepSeek 负责实现、负知识盘点和独立复核，主代理不直接接受其成功声明。

## Task 4：发布和持续集成

- [ ] 发布不可变 result JSON/Markdown/sidecars、ResearchLedger、研究因子集与资产台账；失败保留带完整绑定的 attempt，不覆盖历史。
- [ ] 测试使用仓库已提交的结果证据或临时 fixture；本机 `data/backtest_runs` 文件证据审计与 CI 结果契约分开，缺本地数据不得导致无关 CI 失败。
- [ ] 运行聚焦 pytest、研究合同/conformance/资产审计、Ruff、`git diff --check`；本次不改生产页面或数据同步，不做无关前端/全量性能改动。
- [ ] 验证后以 `git commit -s` 签署提交并推送；继续报告真实高收益/平衡/负知识结论及仍存限制。
