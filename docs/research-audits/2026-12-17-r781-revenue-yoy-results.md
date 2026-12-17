# R781 营收同比增长低向 raw 0.05 结果

## 结论

R781 在 R714 `static13_cq` 上测试 `revenue_yoy_latest` 低向 raw 0.05，24 条正式路径全部走共享证据链。训练三折平均增量年化超额 **−2.9794pp**、三折复合增量 **−9.6203%**，f1/f2/f3 为 −6.9121pp / −2.1933pp / +0.1673pp，训练未入选，validation 未进入确认程序。full 2x 候选 **17.85% / −13.35% / Sharpe 1.23 / Calmar 1.34**，对照 **19.11% / −15.59% / Calmar 1.23**：回撤改善约 2.24pp，但收益下降约 1.25pp，且风险互补画像仍弱于现有 R768（19.58%/−12.51%/Calmar 1.57）；full 3x 也低于对照。

- 结果：`data/factor_research/research/r781_revenue_yoy_latest_result.json`（SHA-256 `835a6d87b8cf6c82689846e57c0924ce7a59b7b9a541ba40cc497bf13edca9a6`）
- 预注册：`data/factor_research/research/r781_revenue_yoy_latest_preregistration.json`
- 台账：`lr_cc5e80b07984b1c659e3ea47`（ResearchLedger #473）

## 处置

训练未入选，记 `train_increment_failed`；关闭“营收增长水平”轴：不测试 0.05→0.10、方向翻转、residual、状态、窗口或持有期网格。full 回撤改善仅作为风险互补记录，因训练失败且被 R768 支配，不提升、不激活。净利润同比增长是另一条 bottom-line 轴，另行独立预注册（R782），不与营收增长混测。R714 仍是唯一当前对照，R775 仍是最高收益/最高 Calmar 研究候选，全部 `active_version=null`。
