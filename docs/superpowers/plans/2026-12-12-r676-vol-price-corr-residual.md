# R676 design-only plan

1. 新增薄 runner/test，复用 R675 的 K7 prepared、formal guard、R673 equal
   replay、R672 rank-core OLS scoring、R664 risk 和 ResearchLedger；不复制工作台。
2. 控制 12 条 R673 equal manifest 确定性 replay；候选 12 条
   `vol_price_corr_20d low rank-core-residual 0.05` 新正式 run。
3. 预注册绑定固定 283、K7 score、R661A 因子定义/coverage/lookahead、控制 subset、
   runtime/prepared matrix、residual helper 和 `portfolio_binding_required=true`；
   明确 state_candidate 仅作血缘，不继承 posthoc 标签。
4. 先 design/binding、纯评分/选择测试和独立 review；冻结前不跑正式组合收益。
5. 冻结预注册及 sidecar 后执行 preflight、12 条候选正式历史回测和 12 条控制 replay；
   train 双正才 validation，recent/full 不回选。
6. 结果发布后审计、Ruff、focused/full 测试、diff check、signed commit/push；无 winner
   停止该残差机制，不扩同轴后缀。
