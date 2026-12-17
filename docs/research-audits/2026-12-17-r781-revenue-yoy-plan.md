# R781：营收同比增长低向 raw 0.05

## 研究问题

R661A 的 `revenue_yoy_latest` 覆盖 100%、train partial NW t=1.66、baseline corr 0.178，训练方向为低。此前它只在 R667/R667C 的统计预检和 R661A 全库筛选中出现；尚未在 R714 当前对照上作为独立 0.05 候选正式检验。本轮检验：低营收增长方向是否包含不同于 B1/B3 盈利加速度、ROE 与核心 13 的独立收益信息。

## 固定定义

- 因子：`revenue_yoy_latest`（本地财务指标快照的营业收入同比最新值），字段与 PIT 沿用 R714/R661A 冻结面板。
- 方向：`low`；raw 排名，不做 residual/blend/状态门控。
- 权重：`0.05`；缺失保持 null，不填零；缺失时保留 R714 对照分。
- 对照：R714 `static13_cq`。
- 执行、窗口、成本与 R780 相同：10 仓、行业 3、前 20、60 日、止损 −12%、等权、next-open、2x 主/3x 压/5x 披露，七窗口。

## 选择与停止规则

- 训练选择只看 train：f1/f2/f3 平均增量年化超额 >0 且三折复合增量收益 >0。
- 训练入选后只做一次 validation 确认：validation 绝对超额 >0 且候选减对照 >0；否则关闭，不用 recent/full 回选。
- full 2x/3x 相对对照年化超额均须 >0；若 full Calmar < 对照 Calmar 且 2x 超额 <2.0%，记 `no_risk_compensation`。
- 失败后关闭“营收增长水平”轴：不再测试 0.05→0.10、方向翻转、residual、状态、窗口或持有期网格；净利润增长是另一条 bottom-line 轴，需独立预注册，不能与营收增长同时混测。

## 预注册与验收

- 研究类型：`diagnostic_simulation`；24 条正式路径；共享 run_with_evidence/证据 guard/manifest/SHA/运行时绑定；结果 JSON/MD/PNG/台账/审计文档。
- 不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；固定 283 股、截止 2026-11-05，披露幸存者偏差。
