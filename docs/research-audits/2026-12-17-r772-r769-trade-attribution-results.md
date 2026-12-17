# R772 R769 vs R765 交易级归因结果

## 结论

R772 确定性重放 R765（K7）与 R769（K7+R711）的 full 2x 配置，两条曲线 SHA 与成交 SHA 均与已发布结果逐字节一致。K7 共 208 笔、K7+R711 共 214 笔；按 `(symbol, entry_date)` 配对后共同 85 笔、新增 129 笔、移除 123 笔，持仓重合率 25.22%。共同交易 PnL 差 **−8,252.50**；新增交易 PnL **+944,232.97**；移除交易 PnL **779,601.22**；净 PnL 差 **+156,379.25**。新增交易利润因子 3.08、平均盈亏比 2.01、胜率 60.47%；移除交易利润因子 2.53、平均盈亏比 1.31、胜率 65.85%。增益来自 129 笔新增交易的广泛替换，而不是一两笔异常大盈利；但新增与移除的前五大股票有大量重叠（同一股票不同建仓日），不能简单解读为“新增股票更好”。

- 结果：`data/factor_research/research/r772_r769_trade_attribution_result.json`（SHA-256 `a2d50e25cb77b289175b40bbe5cb58a7f37704ebd9516a9a6e63a6f0cf4cd6b3`）
- 预注册：`data/factor_research/research/r772_r769_trade_attribution_preregistration.json`
- 台账：`lr_f6be5fd2a0c94b6744419180`（ResearchLedger #463）
- 重放检查：2 条 full 2x，`all_curve_hashes_match=true`、`all_trade_hashes_match=true`；新回测 0、新 run_id 0。

## 解释

R769 的 full 2x 年化 +1.91pp、回撤改善 +0.69pp，与净 PnL 差 +156,379 方向一致；共同持仓略差、新增交易贡献高于移除交易，说明 R711 主要通过交易替换路径改善结果。该结论仍不能解释未实现浮盈亏、资本占用和跨期路径；validation 绝对超额仍为负、recent 更差，R769 只能保留为高收益进攻候选，不能视为独立确认或激活。

## 处置

R769 保留为高收益进攻候选，R768 保留为风险互补候选，R765/R767 保留为前沿参照；均不激活、不替代 R714 对照。
