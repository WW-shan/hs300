# R786 营业利润率 TTM 低向 raw 0.05 结果

## 结论

R786 在 R714 `static13_cq` 上测试 `operating_margin_ttm` 低向 raw 0.05。训练三折平均增量年化超额 **+1.7223pp**、三折复合增量 **+6.1835%**，f1/f2/f3 为 +0.6218pp / +0.6833pp / +3.8617pp，三折均为正，训练入选；但 validation 候选 **−18.74%** vs 对照 −15.26%，候选减对照 **−3.49pp**，未确认。full 2x 候选 **16.49% / −14.75% / Calmar 1.12**，对照 19.11%/−15.59%/1.23；收益下降约 2.62pp，回撤改善约 0.84pp，风险补偿不足；full 3x 也低于对照。

- 结果：`data/factor_research/research/r786_operating_margin_ttm_result.json`（SHA-256 `340d537a8e9b2f63ff722be77bcbdc6d764f31bc5462e7686df96a3eed4594a8`）
- 预注册：`data/factor_research/research/r786_operating_margin_ttm_preregistration.json`
- 台账：`lr_1bfd71804241b07f3cf86287`（ResearchLedger #477）

## 处置

训练入选但 validation 未确认、full 收益/风险补偿失败，记 `train_selected_validation_unconfirmed` + `no_risk_compensation`。关闭利润率水平同族：不再测试 gross_margin_latest、net_margin_latest、operating_margin_ttm 的 0.05→0.10、方向翻转、residual、状态或窗口网格；B3 利润率加速度已是独立负知识。R714 仍是唯一对照，R775 仍是最高收益/最高 Calmar 研究候选，全部 `active_version=null`。
