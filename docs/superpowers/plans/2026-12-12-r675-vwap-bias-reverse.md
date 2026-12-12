# R675 design-only plan

1. 新增薄 runner/test，复用 R673/R674 的 K7 prepared、manifest、formal guard、
   R664 risk 和 ResearchLedger；不复制工作台。
2. 控制 12 条 R673 equal manifest 确定性 replay；候选 12 条 `vwap_bias low raw 0.05`
   新正式 run。
3. 预注册绑定固定 283、K7 score、`vwap_bias` 定义/PIT/coverage、控制 subset、
   runtime/prepared matrix 和 `portfolio_binding_required=true`。
4. 先 design/binding/preflight/独立 review，再冻结；train 双正才 validation，
   recent/full 不回选。
5. 结果发布后审计、全量测试、Ruff、diff check、signed commit/push；无 winner 立即
   停止 vwap_bias 轴。
