# R809 严格过去 R775 + 资产周转率正式研究计划

## 研究身份

- `research_id`: `R809`
- `research_type`: `project_formal`
- 控制：`strict_past_r775`
- 候选：`strict_past_r775_plus_asset_turnover_ttm_high_w0p05`
- 试验族：`r809_strict_past_asset_turnover`

## 预注册与输入

研究使用 R630 冻结的 283 只股票池，不读取可变 HS300 成分缓存作为科学绑定。评分矩阵由
`preflight_r809_strict_past_asset_turnover._build_preflight()` 生成：R803 的严格过去
`gate_new`、R802 的评分物化以及 R794 的固定 0.05 资产周转率混合共同构成七个窗口
`f1`、`f2`、`f3`、`train`、`validation`、`recent`、`full`。预注册同时绑定七窗口和完整
K 线树、`prepared_matrix_binding`、运行时代码文件以及 R630/R808/R804C 的不可变结果摘要。

执行配置固定为 `open_t+1`、无杠杆、最大暴露 1.0，成本阶梯为 2x、3x、5x。正式运行前
验证预注册 JSON 与 `.sha256` sidecar、HEAD 内容和 `origin/main` 一致，且拒绝覆盖已有结果。

## 正式网格

控制和候选各执行 12 次：七个窗口均执行 2x，`train`、`validation`、`recent` 再执行 3x，
`full` 再执行 5x，共 24 次。每次运行直接调用 `StrategyBacktestService.run_with_evidence`
并立即通过 `require_formal_evidence`，随后校验 `data/backtest_runs/<run_id>.json` 的 SHA-256。

## 风险收益与确认

每次运行同时相对于 `000300.SH` 价格指数和官方 `H00300` 全收益指数计算年化收益、年化超额、
Sharpe、超额 Sharpe、Sortino、Calmar、最大回撤、tracking error、上下行捕获、交易数、胜率和
profit factor。训练三折仅在平均增量年化超额和复合增量收益均为正时选择候选；验证只有在候选
验证期超额和相对控制的增量超额都为正时标记 `confirmed_positive`。

## 标准验证

使用 `app.backtest.synthetic_gbm` 的四个场景、100 条路径、两个 beta（0.0、0.5）及 2x/3x/5x
成本，采用 30 个合成资产和 126 个评估交易日。path 0 做确定性重放，生成 GBM 分布和约束两张
PNG，并以 `fixed_frozen` 参数 MC 收据通过 `project_formal` 约束检查。

## 产物与治理

结果封装为 `ResearchResultEnvelope`，formal evidence 使用 schema version 2，输出策略保持不
激活版本、不生成订单、不生成纸面目标且不启用生产。候选试验注册到 `TrialRegistry`，发布结果
和 PNG 附件后记录 p 值并关闭试验族。该研究不承诺部署收益，也不消除冻结股票池、财务修订、
行业映射和 GBM 仅验证机制等限制。
