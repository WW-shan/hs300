# R665 执行计划

1. DeepSeek 实现纯 T-1 状态、20/60 日标签、条件摘要、完整序列 OLS-HAC、horizon 等长
   连续块置换与控制回归；主代理和另一个 DeepSeek 独立检查时间边界、数值定义与失败路径。
2. 主 runner 经 `load_existing_market_factors(..., dataset_id=v8)` 读取信用利差与
   冻结控制变量，经 R659A 既有 prepared/service 路径只读复放 full 2x K7，通过
   `repo.get_index_daily` 获取 HS300 日收益。
3. 在任何真实条件统计之前，验证源结果/sidecar、原始 manifest、预期待测曲线哈希、
   saved/lookahead/execution timing、runner/helper/数据树哈希并冻结预注册和 sidecar。
4. 只按 train 的预注册支持条件给处置；validation/recent/full 只披露。发布不可变
   JSON/Markdown、sidecar、ledger，active=null，无新正式回测或执行型输出。
5. 主代理独立复算核心序列和统计，DeepSeek 做独立结果审查；运行相关 pytest、Ruff、
   三项研究审计和 `git diff --check`。每阶段用 `git commit -s` 提交并推送并检查 CI。

## 验证重点

- 合成已知中位数、T-1 与前缀不变性、未来标签不含 t、窗内 `label_end`、缺失不补零。
- 真实 replay 曲线 SHA/stats/交易数与已发布证据精确一致；不重跑正式证据生成。
- 每个窗的两组样本数、覆盖率、控制缺失和陈旧度披露；HAC/置换不可计算时显式 unknown。
- 结果必须含标准验证 not-applicable receipt，统计 p 值不被解释为交易准入或因果证明。
