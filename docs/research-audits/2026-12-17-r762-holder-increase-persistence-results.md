# R762 股东增持金额×月度持续性结果

## 结论

R762 在 R714 `static13_cq` 对照上测试重要股东增持公告的 180 日金额×月度持续性（公告日盘后生效，高向 0.05）。24 条正式历史路径全部走共享 `run_with_evidence()`、证据 guard、真实 manifest/SHA 和运行时绑定。因子覆盖 100%，但训练平均年化超额差 −0.7947pp、三折复合收益差 −2.7795pp，训练未入选、验证未运行。full 2x 年化 17.75%、最大回撤 −17.84%，弱于 R714 对照的 19.11%/−15.59%。F1/F2 与对照选股完全相同，F3 出现替换并落后。保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。

- 结果：`data/factor_research/research/r762_holder_increase_persistence_result.json`（SHA-256 `5813ad8e6606fcac629bb66c292a61693d0f5d24f34be8cdf9d7637c8400bcfa`）
- 预注册：`data/factor_research/research/r762_holder_increase_persistence_preregistration.json`
- 台账：`lr_71ef54b9e89482a06a4f498e`（ResearchLedger #453）
- 关键限制：固定 R630 的 283 只股票，存在幸存者偏差；r62 为本地历史重建快照，公告日为供应商披露日；事件集中在少数股东和月份；与 alt 库 90 日净增持因子存在中等相关。

## 同轮只读查重结论

本轮正式回测前，对三个曾被筛掉的方向做了只读复核，均未进入正式回测：

1. `intangible_ratio_low`：R86/R575/R661/R661A 均保留为负知识或 state_candidate；283 只覆盖 99.29%，但 train partial NW t 仅 0.33，与核心相关 +0.150，且从未有正式组合收益证据支持其作为固定权重候选。报告：`/tmp/ds_intangible_probe.md`。
2. `sga_ratio_stability_4q_low` 等费用率族：R221/R222/R225/R228 已完成正式组合检验，R237 压力测试和 R239/R241 集中度否定；R575 全族 reject。283 只真实覆盖约 81.6%，但同族秩相关约 0.706，不再重复同轴。报告：`/tmp/ds_sga_analyst_probe.md`。
3. `analyst_rating_change_20d`：R678 已完成正式 0.05 rank-core-residual 组合检验，训练平均增量年化超额 −2.1582pp、复合增量 −8.3421%，无 winner；非空值中 94.47% 精确为 0，事件密度低。报告同 `/tmp/ds_sga_analyst_probe.md`。

这些只读结论只用于避免重复研究，不构成新的收益证据；R762 是本轮唯一新增正式回测。
