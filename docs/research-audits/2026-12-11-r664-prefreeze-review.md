# R664 预冻结主代理与 DeepSeek 交叉审查

## 范围与结论

- 审查对象：`scripts/research_r664_factor_reuse.py` 的当前预冻结版本、v7 因子集、R661A/R659A/R657A/R578 实际调用链和聚焦测试。
- 目标：两个未占用轴加一个明确同轴弱因子复核的小预算组合增量，优先成本后收益及风险补偿；不是用低波动或每月盈利筛因子。
- 所有输入截至 2026-11-05 的既有本地历史数据；不联网采集、不向前同步、不新增定时任务、不启用生产或生成订单。v7 为 research-only/watch 分支，parent v4，不移动 head。

## DeepSeek 子代理分工与主代理核验

1. 候选审计：核验 manifest/resolver、PIT、覆盖和负知识；发现 core-earnings 与 `uf_core_earnings_quality` 同公式，主代理据实降级为 same-axis retest，不包装为独立新轴。
2. 因子集注册：测试先行生成 v7，双 resolver 路径核对；主代理复验 v4–v6/head 不变、三成员方向/权重、stale_reasons=[] 和 sidecar。
3. Runner：84 个新正式 + 12 个 base replay 的预算；明确 null 不填零、基线 typed config 和正式 manifest。主代理补查 candidate sample 和三图发布缺口。
4. 合同整合：五阶段 preflight → base sample → candidate sample → base replay → formal grid；三图通过附件/ledger 发布。无赢家不伪造 bootstrap；真实 winner 使用真实权益曲线 moving-block bootstrap。
5. 独立 reviewer 报告 coverage 阈值错误、空 Sharpe 的 float(None)、图表缺值零填和静态分类缺失；修复代理加入回归测试，主代理登记分类并复验。

## 关键裁定

- coverage_limited 固定使用 0.75 阈值；当前 1.0 / 0.934143 / 0.836766 均未触发该标记，但逐轴覆盖仍披露，绝不零填 null。
- 折内 Sharpe 缺失或非有限时保留 null，并记录具体 fold 的 unknown 原因；不能把 unknown 变成 0 或参与晋升。
- 图表在调用共享绘图器前验证真实数值，None/NaN/bool fail-closed，真实 0 合法；参数路径、Pareto 和 bootstrap 图的 bytes/SHA 均进入发布附件和 ResearchLedger。
- R664 的 `diagnostic_simulation` 是结果处置分类，不降低 84 条候选正式运行的 saved/lookahead/execution timing 要求；无 active、订单或生产启用。
- clean checkout 只精确跳过本机历史快照依赖，不跳过已提交结果合同、选择/null/config/图表或因子集不可变性。
- 资产台账追加 v186，不改 v185；冻结的候选审计原文保持原 hash，主代理补充意见独立成文。

## 已执行验证

- R664 runner + conformance + v7 + conftest：主代理最新一轮 67 passed，无 conformance 空跳过。
- 只读 dry/design 均通过；评分 fingerprint `0b731f81cbd001aa79b2ff6657429120bb4db316e3ccfde93a614b4e74895af6`，v7 文件 hash `e9a219988878aadfc5bc3428cb2d10d2f76b64e861a1ac2e1ee1bf9c036045c1`。
- 干净检出的中间合同版本：44 passed、10 个精确本地快照 skip；最终版本须在冻结后再次验证。
- Ruff、格式与 `git diff --check` 已执行；预冻结合同审计只剩预期的 `preregistration_missing`，冻结后必须归零。
- 本文写入时尚未冻结或执行 R664 正式网格；没有收益结论，不能用 dry/design 替代证据。
