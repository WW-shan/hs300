# R784 流通市值对数低向 raw 0.05 结果

## 结论

R784 在 R714 `static13_cq` 上测试 `log_float_mv` 低向 raw 0.05。训练三折平均增量年化超额 **+0.6523pp**、三折复合增量 **+1.6302%**，f1/f2/f3 为 −0.2535pp / −1.6513pp / +3.8617pp，训练入选；validation 与对照完全相同（selected_minus_control=0.0），未确认。full 2x 候选 **19.18% / −15.68% / Calmar 1.224**，对照 19.11%/−15.59%/1.226；收益仅高约 0.08pp，回撤略深、Calmar 略低，full 3x 也仅小幅高收益但回撤更深。按预注册规则记 **`no_risk_compensation`**，不能作为收益增强或已验证候选。

- 结果：`data/factor_research/research/r784_log_float_mv_result.json`（SHA-256 `77b2f1832eab09ce6d9005d0af70c7f34c4cdbf5e33c6c28e0f29222d8a3db13`）
- 预注册：`data/factor_research/research/r784_log_float_mv_preregistration.json`
- 台账：`lr_416142f456ba31776446f6d7`（ResearchLedger #476）

## 处置

训练入选但 validation 与对照相同、full 无风险补偿，关闭规模轴扩展：不测试 0.05→0.10、方向翻转、residual、状态、窗口或持有期网格。它是本轮唯一训练正增量的剩余轴，可作为 **R775 + log_float_mv 低向 0.05** 的一次独立组合互补检验（R785）的输入；组合失败即关闭规模轴，不反复调权。R714 仍是唯一对照，R775 仍是最高收益/最高 Calmar 研究候选，全部 `active_version=null`。
