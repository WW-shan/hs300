# R673 v0.4.4 score_weight 执行诊断计划

## Task 1：纯函数与设计

- 测试 exactly two fixed sizing variants、24 new/0 replay。
- 测试 score_weight 资格只要求 mean+compounded 正增量；min-fold Sharpe 不否决。
- 测试 no-winner、negative/NaN 不填零、validation 双正确认。
- 测试 runtime receipt：旧 score exact match、旧 sidecar/digest、当前 runtime、
  Tivelo simulator 实现 hash 和固定 283 hash。
- 测试风险缺失只披露、不否决；只允许平均/复合增量收益否决。

## Task 2：薄 runner 与正式链

- 创建 `scripts/research_r673_runtime_score_weight.py` 及测试。
- 用 R661A context 读取 R657A prepared/score，确认 score exact checks。
- 用 R533 `build_formal_config`，仅改变 `position_sizing`；检查两变体 prepared
  signature。
- 24 条 run 走 R578 `run_with_evidence` + `require_formal_evidence`；manifest
  runtime 必须等于当前 v0.4.4 code binding。
- 复用 R664/R651 risk profile、标准参数 artifacts 和共享发布器。
- design/binding check 不得产生 run_id、manifest 或组合收益。
- 每条 run 写入 phase/start/end/run_id/metrics；typed config 与 manifest config
  双重核对分权、成交、退出和成本。
- 发布前用 runner-local 公式/Bootstrap 独立复算 train 选择、validation、
  manifest/config/result_summary/metrics spotcheck 与 bootstrap；任何 run 缺失
  total_return/annual_return/sharpe、基准观测或负向篡改必须阻断。断言 24 个
  run_id/manifest hash/path 唯一且不复用旧 manifest；预注册启用
  `portfolio_binding_required`。确认双正也只发布 `diagnostic_only`。

## Task 3：冻结与执行

- 独立 DeepSeek/主代理审查无 P0/P1 后，signed commit/push 实现。
- 单独冻结预注册与 sidecar，signed commit/push。
- preflight 通过后运行 24 条新历史回测；失败保留 attempt，不改冻结预注册。
- 无 winner 则停止 score-weight 轴；有 winner 只进入确认/归因，不 active。

## Task 4：发布与全量验证

- 独立复算 train selection、validation 状态、至少两条正式 manifest 和一条
  bootstrap。
- 发布 result JSON/Markdown/3 PNG/sidecars、ResearchLedger 和结果审计。
- 运行全量后端、四研究审计、Ruff、diff check；更新资产台账和研究史。
- signed commit/push，报告结果与下一方向。
