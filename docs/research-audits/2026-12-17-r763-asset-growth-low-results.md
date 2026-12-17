# R763 总资产同比扩张低向结果

## 结论

R763 在 R714 `static13_cq` 对照上测试总资产同比扩张低向（投资/稀释机制，高向 0.05）。24 条正式历史路径全部走共享 `run_with_evidence()`、证据 guard、真实 manifest/SHA 和运行时绑定；因子窗口覆盖 99.93%、每日截面最低 279 只。训练平均年化超额差 −0.4832pp、三折复合收益差 −2.2498pp，训练未入选、验证未运行。full 2x 年化 19.10% 与对照 19.11% 基本持平，但最大回撤 −16.89% 深于对照 −15.59%，Calmar 1.13 低于 1.23。F1/F3 与对照选股完全相同，F2 出现替换并落后。保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。

- 结果：`data/factor_research/research/r763_asset_growth_low_result.json`（SHA-256 `885f8b9e3ce6c89212b09c077eb2b1562a92fc1d614032088dc6802ea534fb27`）
- 预注册：`data/factor_research/research/r763_asset_growth_low_preregistration.json`
- 台账：`lr_c156cd018d8979671d3a75cf`（ResearchLedger #454）
- 关键限制：固定 R630 的 283 只股票，存在幸存者偏差；资产负债表为本地修订快照，公告日为供应商披露日；总资产扩张混合了并购、债务融资、会计重估与行业差异，不能单独识别投资效率。
