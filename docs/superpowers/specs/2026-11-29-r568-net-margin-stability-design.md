# R568 净利率 8 季稳定性设计

## 研究问题

在项目 R526 每日 PIT HS300 成分、项目 enriched 行情和项目财务 PIT 链路下，公司单季净利率连续 8 个季度的离散度是否包含稳定的横截面信息，并能相对 R547 stable7 基线提供增量？

## 与既有研究的关系

R23 原计划包含 ROE 与净利率的 8 季稳定性，但实际只落地了 `roe_std8`。`roe_std8` 在 R23 和 R35 严格 PIT 复验中均呈负向，不能据此推断净利率稳定性也无效。R568 只研究一个新的、可审计的财务质量构造：先把累计值还原为单季值，再计算单季净利率连续 8 季的总体标准差并取负值。它不重复 R567 的行业价格广度或相对强弱，也不把多个失败因子拼成组合来掩盖单因子失效。

## 盲测状态披露

预注册冻结前只观察数据覆盖、有效日期和横截面规模，不计算候选 IC、收益、分组表现或与未来收益相关的统计量。冻结后的首次正式运行视为协议确认；若冻结前已经观察到候选 IC，必须在结果中披露污染，不能把本次运行包装成未污染 holdout。

## 因子定义

对每个股票、每个报告期：

```text
q_revenue = Q1 累计营收；或本期累计营收 - 上一期累计营收
q_net_income = Q1 累计净利润；或本期累计净利润 - 上一期累计净利润
q_net_margin = q_net_income / q_revenue，要求 q_revenue > 0
net_margin_stability_8q_low = -population_std(q_net_margin, 8 consecutive quarters)
```

要求当前季度与窗口首季度相差 7 个季度，8 个单季净利率均非空。缺失季度不填零、不用累计值硬凑、不缩短窗口。高值表示净利率更稳定。

## 数据与 PIT 约束

- 股票池：`r526_unified_pit_bundle_window/daily_snapshots.parquet` 的每日 HS300 成分，禁止固定当前池。
- 行情：项目 `data/kline_daily_enriched`，前向收益只由项目复权收盘价计算。
- 财务：项目 `load_fundamental_snapshot()` 读取 `data/financials/{metrics,income,balance_sheet,cash_flow}`；R568 的营收和净利润来自 metrics，公告生效列使用 `_announce_metrics`。
- 法定披露截止日 fallback 和严格 T+1 沿用项目财务链路：公告日当天不可用，次一交易日起可用。
- 行业与市值中性化使用项目 `neutralize_scoring_columns`，输出为稳健性披露。
- 不使用外部行情、外部财务表、固定 HS300 池或临时替代回测引擎。

## 候选

- ID：`cf_r568_net_margin_stability_8q`
- 类型：single
- 成员：`{"net_margin_stability_8q_low": 1.0}`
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
- 中性化：输出行业、市值、行业+市值中性化 IC；不额外增加选择门槛。

## 门槛

- 覆盖率 >= 75%。
- 有效横截面日期 >= 500。
- 每日最少 30 只有效股票。
- 训练 IC >= 0.005。
- 验证 IC > 0。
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
