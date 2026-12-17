# R790：固定当前 283 池幸存者偏差审计

## 研究问题

当前 R630 固定池由当前 HS300 成员筛选而来，历史回溯存在幸存者偏差。本轮用 R381 日度历史成分（reconstruction_proxy）构造历史成员等权组合，与当前 283 池等权组合对比，量化固定池可能带来的收益偏差。

## 固定方法

- 不新增策略回测；只读取 R630 结果、R381 `daily_snapshots.parquet` 和本地 enriched 日K。
- 交易日：2022-05-05..2026-11-05；历史成分：每日 R381 query_date 的成员；当前池：R630 selected_symbols 283。
- 计算四组等权日收益：
  1. `historical_all`：当日全部历史成员（至少一只有效收益）；
  2. `historical_current_intersection`：历史成员∩当前 283；
  3. `current_fixed`：当前 283 固定池；
  4. `historical_only`：历史成员中不在当前 283 的部分。
- 报告每日有效股票数、覆盖、年化收益、总收益、最大回撤、Sharpe、逐年收益，以及 `current_fixed - historical_all`、`current_fixed - historical_current_intersection` 的偏差。
- R381 成员为重建代理，不是严格 vintage；等权组合不是因子策略，偏差只用于说明固定池的方向和量级，不作因果 alpha 结论。
- 不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；固定截止 2026-11-05。

## 停止条件

若 R630/R381 日期或 symbol 无法对齐、有效收益覆盖不足，或交易日集合不一致，则保留为不可验证，不发布结论。
