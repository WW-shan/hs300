# R669 冻结前审查

## 范围与审查可用性

R669 为 `derived_analysis_only`，截至本文只允许四次已发布 K7 路径的内存非证据 replay；
没有正式回测、正式 run_id、结果、因子集移动、联网采集或定时任务。

DeepSeek `r669_implementation_review` 返回了三项代码审查发现：kline/prepared score 绑定不足、
p10/p15 manifest 与 replay 配置未逐项核对、duration 日历条件不完整。主线全部处理并新增
回归测试。该代理最终流因外部 OfficeAce HTTP 401 鉴权失败退出，另两个 DeepSeek 语义/证据
任务也以同一错误退出，因此**不宣称 DeepSeek 最终复审通过**；其已返回的具体发现仍被采用，
主代理独立核对真实源码、manifest 和数值。

## 主代理关闭项

- 四条公开行同时绑定 R659A outer、48 条 manifest 列表、p10 的 R652A→R657A 复用血缘和
  p15 的 R659A 正式新运行。逐文件 SHA、run id、saved/lookahead/execution-timing 全部核对。
- p10 历史字段 `r652a_cash_quality_residual_w0p25_score` 只在 R657A 数值摘要血缘成立时
  与重放字段 `r657_k7_cq_w0p25_source_score` 对应；无关 score 名称、方向、权重、成本、
  窗口、持仓上限和执行参数直接失败。其余可比较 config 逐项相等。
- 输入继承 R659A 的完整 kline tree/扩展数据/成分绑定，并直接展开七个窗口的 matrix
  symbols/dates/rows/close、runtime 逐文件和 K7 score 哈希。R659A result/preregistration/
  runner/Markdown 和 R657A score 关系均校验。
- 当前成分缓存由旧哈希 `8ea0289a…` 至 `45b6540f…` 的包装漂移沿用已有 R667 审计披露。
  R669 仅在这一对哈希下，且覆盖表、283 固定池、排除表、prepared matrices 与 score arrays
  全等时接受；其他差异 fail-closed。没有新刷新或采集。
- `config.mode=position` 仍经 `simulate_market_matrix`→`_simulate_portfolio_matrix`，
  `hold_days` 按全局交易日递增。四条路径每笔 `exit-entry` 矩阵 session 距离与 duration
  完全相等；不是自然日或个股有效 K 线间隔。
- 共同交易按 symbol+entry_date 对齐，p10/p15 金额分别保留；added/removed/common 的身份、
  数量和两侧 PnL 全对账。LOO 只扣会计净额，不产生替代组合曲线。
- 组合 stats 的 profit factor 与本研究的逐笔净额 PF 分别标注；年度曲线/HS300 收益保留在
  profiles。月度、单窗 MDD、bootstrap、集中度无一票否决。

## 实测

- R669 16 tests 通过；R658/R659A/R660/R669 加合同/卫生/契约套件 `112 passed, 1 skipped`。
- Ruff 通过，`git diff --check` 通过。
- Python 3.12.13 下 conformance 与静态资产 v200 通过。Python 3.11 的全量审计会在旧 R629
  f-string 语法解析失败，不能据此宣称审计通过；未修改冻结 R629。
- 合同审计在预注册冻结前唯一错误为 `preregistration_missing:r669...preregistration.json`；
  没有声明豁免或伪造空结果。冻结后必须重跑归零。
- 两次完整预冻结 dry run 最终成功：p10 full/validation 209/40 trades，p15 314/62；
  所有 curve SHA、stats、trade counts、duration、年度 HS300 对账、结果模型和 Markdown
  渲染通过。没有写结果或 ledger。

最终待冻结 runner SHA-256：`8d0cce53fb854e698b5e1e1b8e1eccadad897d831854ca29c969cff2fc84ce6e`。
若提交前 runner 字节变化，必须重新运行本审查所列检查并更新本记录，不得直接冻结。
