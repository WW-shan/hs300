# R771 R768 vs R767 只读归因结果

## 结论

R771 只读取 R767（K6 修正）与 R768（K6+R711）冻结结果，不新增回测。full 2x/3x/5x 年化收益分别变化 **−1.27pp/−1.20pp/−1.24pp**，最大回撤分别改善 **+4.23pp/+4.29pp/+4.20pp**，Calmar 分别变化 **+0.32/+0.30/+0.23**；这是成本轴上稳健的“以收益换回撤”风险互补，不是收益增强。validation 2x/3x 与 R767 完全相同，recent 年化 **−0.92pp** 且回撤更差；F1 +1.71pp、F2 +0.33pp、F3 −1.21pp；train 年化 −0.11pp 且 train 窗口回撤差 **−2.54pp**（反而更深）。因此 full 的回撤改善来自连续 full 路径状态，不是逐窗一致改善；交易级归因因冻结 manifest 未保存曲线/成交而不可得。

- 结果：`data/factor_research/research/r771_r768_r767_attribution_result.json`（SHA-256 `3b5ba1e50f5a9568bb2fc430b45e6207601c0cdd247cc6556f28bf1398d4fd37`）
- 预注册：`data/factor_research/research/r771_r768_r767_attribution_preregistration.json`
- 台账：`lr_ee1e2f03b5a2563c4d70d8f8`（ResearchLedger #461）
- 叙述修正：原始 Markdown 沿用了 R770 的静态结论模板，已发布 append-only amendment `lr_d7d6a7a9fe62136f3ab7eed6`，修正为“收益下降、回撤改善”；指标与差分未变。
- 新回测 0、新 run_id 0、曲线/成交不再重放。

## 处置

R768 保留为**风险互补候选**（最低回撤/最高 Calmar），不是高收益进攻候选；R769 仍为最高收益进攻候选；R767/R765 保留为前沿参照；均不激活、不替代 R714 对照。
