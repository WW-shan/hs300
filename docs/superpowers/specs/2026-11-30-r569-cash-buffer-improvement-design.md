# R569 现金缓冲同比改善设计

## 研究问题

在项目 R526 每日 PIT HS300 成分、项目 enriched 行情和项目财务 PIT 链路下，公司现金及等价物占总资产的比例相对四个季度前的变化，是否包含稳定的横截面信息，并能相对 R547 stable7 基线提供增量？

## 与既有研究的关系

项目已有 `cash_to_assets_latest`，它衡量当前现金资产比的静态水平；R569 研究的是同一公司四个连续季度前的变化，即现金缓冲是在改善还是在消耗。静态水平容易混入行业商业模式差异，变化量更接近“边际安全垫”，但本设计仍要求行业与市值中性化后保持正向信息。R569 不重复 R568 的净利率稳定性，也不把多个财务因子拼成组合来掩盖单因子失效。

## 盲测状态披露

预注册冻结前只观察数据覆盖、有效日期和横截面规模，不计算候选 IC、收益、分组表现或与未来收益相关的统计量。冻结后的首次正式运行视为协议确认；若冻结前已经观察到候选 IC，必须披露污染，不能把本次运行包装成未污染 holdout。

## 因子定义

对每个股票、每个报告期：

```text
cash_to_assets = cash_and_equivalents / total_assets，要求 total_assets > 0
cash_buffer_improvement_yoy =
    cash_to_assets(current) - cash_to_assets(four consecutive quarters earlier)
```

要求当前季度与四季度前相差 4 个季度，两期 `cash_to_assets` 均非空。缺失季度不填零、不用累计值硬凑、不缩短窗口。高值表示现金缓冲相对一年前增强。

## 数据与 PIT 约束

- 股票池：`r526_unified_pit_bundle_window/daily_snapshots.parquet` 的每日 HS300 成分，禁止固定当前池。
- 行情：项目 `data/kline_daily_enriched`，前向收益只由项目复权收盘价计算。
- 财务：项目 `load_fundamental_snapshot()` 读取 `data/financials/{metrics,income,balance_sheet,cash_flow}`；本因子来自 balance sheet 的现金及等价物和总资产。
- 生效日取当前季度与四季度前 `_announce_balance` 的较晚者，公告日当天不可用，次一交易日起可用。
- 行业与市值中性化使用项目 `neutralize_scoring_columns`，行业+市值中性化后的训练与验证 IC 均须为正。
- 不使用外部行情、外部财务表、固定 HS300 池或临时替代回测引擎。

## 候选

- ID：`cf_r569_cash_buffer_improvement_yoy`
- 类型：single
- 成员：`{"cash_buffer_improvement_yoy": 1.0}`
- 方向：high
- 初始状态：draft
- 控制项：无；stable7 是基线，不冒充候选或控制项。

## 样本与评估

- 训练：2022-05-05 至 2024-12-31。
- 验证：2025-01-01 至 2025-10-13。
- 近期诊断：2025-10-14 至 2026-11-05，仅披露，不参与选择。
- 周期：20 日和 60 日，60 日主选，20 日确认。
- 基线：R547 stable7 日度 rank-percentile 复合。
- 增量：日度 `0.8 × stable7 rank-percentile + 0.2 × candidate rank-percentile` 相对 stable7 的 IC 差值。
- 重叠收益使用 Newey-West，滞后等于周期。
- 中性化：行业、市值、行业+市值均披露；行业+市值中性化后的训练和验证 IC 必须为正。

## 门槛

- 覆盖率 >= 75%。
- 有效横截面日期 >= 500。
- 每日最少 30 只有效股票。
- 训练 IC >= 0.005。
- 验证 IC > 0。
- 行业+市值中性化训练 IC > 0。
- 行业+市值中性化验证 IC > 0。
- 增量训练方向 > 0。
- 增量 Newey-West p <= 0.20。
- 全部正式候选/周期试验的 BH-FDR q <= 0.20。
- 与 stable7 的平均绝对相关 <= 0.85。
- 20 日与 60 日均须通过，60 日为主选。
- 近期只作诊断，不能改变选择。
- 5x 成本只作警告，不能单独否决统计因子；2x 为基线，3x 为压力。
- 无杠杆，最大暴露 100%。

## 统计筛选与后续组合边界

本轮是统计因子筛选，不生成组合净值、订单或交易建议。因此 GBM 与参数 Monte Carlo 标记为 `not_applicable`：没有组合路径，且因子公式在评估前已冻结，不能先看结果再搜索参数。只有候选通过统计门槛并进入组合策略研究时，才必须按项目规范补 GBM、参数 Monte Carlo、图表、2x/3x/5x 成本阶梯和滚动一年回测。

## 失败处理

失败结果保留为负知识，不修改阈值、窗口、方向或缺失处理来重跑同一构造。候选 JSON 保持 draft，不激活版本，不生成订单或 paper target。

## 预期交付物

- 设计、实施计划、runner 和聚焦测试。
- 预注册 JSON 与 sidecar。
- 正式结果 JSON/Markdown 与 sidecar。
- ResearchLedger 绑定。
- conformance、contract、hygiene 和资产台账更新。
