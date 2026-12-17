# R770 R769 vs R765 只读归因结果

## 结论

R770 只读取 R765（K7 修正）与 R769（K7+R711）冻结结果，不新增回测。full 2x/3x/5x 收益增量分别为 **+1.91pp/+1.89pp/+1.81pp**，最大回撤改善 **+0.69pp/+0.84pp/+1.27pp**，成本轴方向一致；但 validation 2x/3x 路径与 R765 **完全相同**（收益、回撤、Sharpe、交易数全部零差），recent 年化 **−0.94pp**、回撤也更差，F3 年化 **−0.83pp**、回撤 **−1.06pp**。结论是：R769 的全期改善来自连续 full 路径状态，不是逐窗一致的新信息或验证期确认。

- 结果：`data/factor_research/research/r770_r769_r765_attribution_result.json`（SHA-256 `65e7ee9dc59b3a377f5093c0bcde50b28745a96ce3ecc55cc8801d3deec6912c`）
- 预注册：`data/factor_research/research/r770_r769_r765_attribution_preregistration.json`
- 台账：`lr_6d9f8a366af7993ee9635ac4`（ResearchLedger #460）
- 新回测 0、新 run_id 0、曲线/成交不再重放；冻结 manifest 未保存可逆权益曲线或逐笔成交，交易级归因不可得。

## 处置

R769 继续保留为**高收益进攻候选**，但不得因 full 表现替代 R714 对照或升级 active；R768 仍是最低回撤/最高 Calmar 的风险互补候选；R765/R767 保留为收益/回撤前沿的参照。全部 `active_version=null`。
