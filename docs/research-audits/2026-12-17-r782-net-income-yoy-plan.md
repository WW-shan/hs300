# R782：净利润同比增长低向 raw 0.05

## 研究问题

R661A 的 `net_income_yoy_latest` 覆盖 100%、train partial NW t=1.15、baseline corr 0.143，训练方向为低。它与营收增长相关约 0.62 但属于 bottom-line 盈利轴，可能包含成本、费用、非经常性损益和经营杠杆信息；本轮在 R714 当前对照上做独立 0.05 正式检验。

## 固定定义

- 因子：`net_income_yoy_latest`（本地财务指标快照的净利润同比最新值），PIT 沿用 R714/R661A。
- 方向：`low`；raw 排名，不做 residual/blend/状态门控。
- 权重：`0.05`；缺失保持 null，不填零；缺失时保留 R714 对照分。
- 对照：R714 `static13_cq`；执行/窗口/成本与 R780/R781 相同（10仓、行业3、前20、60日、止损−12%、等权、next-open、2x/3x/5x、七窗口）。
- 训练选择、validation 一次确认、full 2x/3x 与 Calmar 风险补偿规则同 R780。
- 失败后关闭净利润增长水平轴：不扩权、不反向、不 residual、不状态、不窗口网格；营收增长轴已由 R781 独立关闭，不能用本轮结果重开。

## 预注册与验收

- 研究类型 `diagnostic_simulation`；24 条正式路径；共享 `run_with_evidence()`/证据 guard/manifest/SHA/运行时绑定；结果 JSON/MD/PNG/台账/审计文档。
- 不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；固定 283 股、截止 2026-11-05。
