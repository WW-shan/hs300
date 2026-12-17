# R787 资产周转率 TTM 高向 raw 0.05 结果

## 结论

R787 在 R714 `static13_cq` 上测试非金融资产周转率 `asset_turnover_ttm` 高向 raw 0.05，覆盖 82.61%、剔除行业 48/49 后每日约 234–237 只。训练三折平均增量年化超额 **−2.6906pp**、三折复合增量 **−8.5606%**，f1/f2/f3 为 −6.4872pp / −1.7520pp / +0.1673pp，训练未入选，validation 未进入确认程序。

但 full 风险画像突出：候选 **18.90% / −11.94% / Sharpe 1.25 / Calmar 1.58**，对照 R714 **19.11% / −15.59% / Calmar 1.23**；只少约 0.21pp 年化收益，却改善约 3.65pp 最大回撤，Calmar 明显更高。full 3x 候选 18.16%/−12.20%/Calmar 1.49，同样保留收益—回撤优势。与现有 R768（19.58%/−12.51%/Calmar 1.57）相比，R787 收益略低、回撤略浅、Calmar 略高，是另一条风险互补线索，但不能替代 R768 或 R775。

- 结果：`data/factor_research/research/r787_asset_turnover_ttm_result.json`（SHA-256 `5c3f749e80c194fc2d9485be00262976188512a581ae4264d3a57a54d2690ca6`）
- 预注册：`data/factor_research/research/r787_asset_turnover_ttm_preregistration.json`
- 台账：`lr_8fc78ade49b8c80d685388ce`（ResearchLedger #478）

## 处置

训练未入选，记 `train_increment_failed`；但 full Calmar 高于对照且回撤改善明显，保留为 **risk_complement_only**，不晋升、不激活、不扩方向/权重/残差/行业中性/窗口网格。允许一次独立预注册的组合互补检验：**R775 + asset_turnover_ttm 高向 0.05**（R788），对照 R775，R714 只作历史参照；若组合失败则关闭资产周转轴。R714 仍是唯一当前对照，R775 仍是最高收益/最高 Calmar 研究候选，全部 `active_version=null`。
