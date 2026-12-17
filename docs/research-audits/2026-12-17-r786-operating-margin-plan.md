# R786：营业利润率 TTM 低向 raw 0.05

## 研究问题

R661A 的 `operating_margin_ttm` 覆盖 99.96%、train partial NW t=1.09、baseline corr 0.185，训练方向为低。R574 只做过统计筛选，R724 B3 检验的是营业利润率**改善加速度**，不是利润率水平；本轮在 R714 当前对照上对 `operating_margin_ttm` 低向 raw 0.05 做一次正式组合检验。若失败，关闭营业利润率/毛利率/净利率水平同族。

## 固定定义

- 因子：`operating_margin_ttm`（TTM 营业利润 / TTM 营业收入，R661A 冻结面板）。
- 方向：`low`；raw 排名，不做 residual/blend/状态门控。
- 权重：`0.05`；缺失保持 null，不填零；缺失时保留 R714 对照分。
- 对照：R714 `static13_cq`；执行/窗口/成本与 R780–R784 相同。
- 训练选择、validation 一次确认、full 2x/3x 与 Calmar 风险补偿规则同 R780。
- 失败后关闭利润率水平同族：不再测试 gross_margin_latest、net_margin_latest、营业利润率 0.05→0.10、方向翻转、residual、状态或窗口网格；B3 加速度已是独立负知识，不混用。

## 预注册与验收

- 研究类型 `diagnostic_simulation`；24 条正式路径；共享证据链；结果 JSON/MD/PNG/台账/审计文档。
- 不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；固定 283 股、截止 2026-11-05。
