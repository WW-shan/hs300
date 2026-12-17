# R766 12-1 动量高向结果

## 结论

R766 在 R714 `static13_cq` 对照上测试 12-1 动量高向（12 个月形成、跳过最近 1 个月，0.05）。24 条正式历史路径全部走共享 `run_with_evidence()`、证据 guard、真实 manifest/SHA 和运行时绑定；窗口覆盖 99.70%。训练平均年化超额差 **−2.2904pp**、三折复合收益差 **−7.4080pp**，训练未入选、验证未运行。full 2x 年化 **14.07%**、最大回撤 **−17.78%**，显著弱于 R714 对照 19.11%/−15.59%。F1/F2 均落后，F3 与对照选股相同。保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。

- 结果：`data/factor_research/research/r766_momentum_12_1_result.json`（SHA-256 `4d4ffdc9ad075232df6a37f8a7f2956901e9e0dac50fc3dad631feb1b183ffff`）
- 预注册：`data/factor_research/research/r766_momentum_12_1_preregistration.json`
- 台账：`lr_de05bca860b824e04c87ff15`（ResearchLedger #456）
- 关键限制：固定 283 只当前成分；价格因子受行业和风格暴露影响；与现有趋势/反转因子存在相关性。
