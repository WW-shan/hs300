# R669 K7 交易生命周期归因执行计划

> 仅历史派生研究；无联网、采集、同步、定时任务、订单或生产启用。

### Task 1: 规格与测试先行

- 文件：本规格/计划、`backend/tests/test_research_r669_k7_trade_lifecycle_attribution.py`。
- 验证：固定四 replay；用小额手工交易验证 duration 分桶、盈亏指标、重复标的、
  p10/p15 对齐、PnL/费用对账；无效字段、重复 key、缺失 manifest、重放不匹配必须失败。
- 先观察测试因 runner 尚不存在而失败，再实现；测试不得改写冻结输入或默认触发刷新。

### Task 2: 有界实现、绑定与独立审查

- 新建 `scripts/research_r669_k7_trade_lifecycle_attribution.py`，不改 R658/R659A/R660。
- 通过 R659A `source_binding/_load_prepared/_build_replay_config` 复用 p10 score 和执行；
  p15 从 R659A `metrics.run_manifests/outer` 明确绑定，不能借用其他研究全局变量。
- 核对 R658/R659A/R660 result/Markdown/prereg/runner、四个 manifest、prepared matrices、
  runtime code、score 和固定输入哈希；dry/design 不读取新组合收益。
- DeepSeek 分别审查交易口径、证据绑定和实现；主代理逐项复核、聚焦测试/Ruff/三审计后
  `git commit -s` 并推送实现。

### Task 3: 冻结、四次重放与不可变发布

- 仅在 runner 和输入字节最终后冻结 preregistration/sidecar，单独 DCO 提交推送。
- `run_study()` 先校验 runner/input 未漂移，再运行恰好四次非证据 replay；失败保留
  recovery ID，不原地改科学设计。新正式回测和正式 run_id 均为 0。
- 输出完整 symbol/industry/year/duration/entry cohort/exit/repeat/dilution/validation/
  reconciliation 诊断；Markdown 清楚区分会计贡献与组合收益，不做晋升。
- 主代理独立重算关键聚合和 replay identity；DeepSeek 审查最终证据。运行相关及全量
  pytest、Ruff、conformance/assets/contract、ledger verify 和 diff check；更新研究历史/
  审计，DCO 提交推送，并等待所有子代理完成。

### Task 4: 证据驱动后续

按规格的三个分支选择下一次有界研究，不因 full/recent 表现回选，不启动宽泛参数网格。
