# B5 / B6 覆盖与定义处置

日期：2026-12-16。本文是基于本地资料的只读覆盖、季度连续性、PIT 与缺失语义审查；未运行 IC、收益计算、组合回测或参数选择，未预注册、冻结或发布新证据，也未修改研究数据/运行器。研究池沿用 R630 固定 283 只股票，历史数据截止 2026-11-05；因此不代表历史 PIT 成分池，存在幸存者偏差。

## 共同数据口径与边界

- 使用本地 `data/financials/income/part.parquet` 的 `operating_profit` 与 `data/financials/balance_sheet/part.parquet` 的 `total_assets`；季度标签由 `period_end` 决定。单季利润按一季度累计值或连续季度累计值差分还原；缺少连续前季累计值时该单季值缺失，不补零。同比比较要求同一股票、相隔四个季度的观测齐备。
- PIT 采用本地公告快照的 `announce_date`，同一股票/报告期保留公告日期排序最后一条。依 R722 的现有重建约定，公告日在报告期末之后且不晚于该期披露 deadline 时，使用公告日；否则映射至 deadline + 3 天。除此逐项映射外，R722 `acceleration_panel()` 明确规定 `_available = max(单季利润可用日, 同比利润可用日, 滞后资产可用日, 当季 deadline+3)`，随后 `_effective = _available+1`。本次 B6 底层 `g` 完整采用这一共同披露下限；三季窗口再取三个 effective date 的最大值。B5 每个亏损率采用 `max(当季单季利润可用日, 滞后资产可用日, 当季 deadline+3)+1`，相邻两期取最大值；不引入公式未使用的同比利润。
- deadline 按一季报 4 月 30 日、半年报 8 月 31 日、三季报 10 月 31 日及年报次年 4 月 30 日确定；`+3`、`+1` 是自然日。表中 effective date 是可用门槛，可能落在非交易日；本审查未映射日频交易日或计算日频覆盖，不能把它当作实际成交日。
- 上述是本地修订快照的历史时点重建约定，不是对原始供应商发布时间或历史修订 vintage 的独立证明。特别是异常晚公告也会被映射至 deadline+3，不能仅凭该规则声称原始发布时点已被严格证明。源日期检查显示两份财报在固定池内最晚报告期均为 2026-09-30、最晚公告日均为 2026-10-31，无 2026-11-05 之后观察。
- 空值、非有限值、非正分母、单季还原缺失或任何所需季度断档均保持缺失；不得填零、跳过中间季度后再把较远季度当作连续窗口。
- 覆盖只计公式依赖齐全的股票-季度观察，不使用未来收益、IC 或结果表现筛定义。覆盖统计以有效季度行及股票、季度期数表示；不同公式的覆盖分母不可互换。

## B5：严格亏损收窄速度

候选定义（季度 t）：

```text
loss_rate_t = - single_quarter_operating_profit_t / total_assets_(t-4)
B5_t = loss_rate_(t-1) - loss_rate_t
```

按经济公式，只要求 `q_op_t < 0`、`q_op_(t-1) < 0`，且 `A_(t-4)` 与 `A_(t-5)` 有效且大于零；单季利润还原、相关资产和时点依赖必须齐全，相邻两季必须连续。公式不使用同比比较季利润，因此不要求其存在或为负。`B5 > 0` 表示亏损率连续两季下降。任一必要项缺失则整个 B5 观察缺失，亏损转盈利不属于此连续亏损子样本。

| 只读覆盖统计 | 数值 |
|---|---:|
| 有效连续亏损状态观察 | 234 行 / 52 只股票 / 18 个季度期 |
| 每季度有效股票数范围 | 5–20 |
| 其中 B5 为正 | 124 行 / 45 只股票 / 18 个季度期 |
| 每季度正值股票数范围 | 2–13 |
| 首末有效日期门槛 | 2022-09-04 至 2026-11-04 |

原稿增加了经济公式不需要的同比利润条件，本次撤下旧统计，以仅两季亏损和必要资产依赖的复算结果替代；这项修正来自公式语义，不是根据覆盖多少选择定义。本审查不设 30 只等机械准入阈值，也不按覆盖扩大公式。

**处置：可计算但稀疏；待一个窄范围预注册审查。** 适用范围是连续两季营业利润为负的子样本；每季 5–20 只的覆盖限制须如实披露。本只读盘点不能证明其适用于完整 283 只的横截面排名，也不按收益或 IC 接受/拒绝。若拟作该亏损子样本的候选，应事先固定用途、覆盖验收与缺失规则；若用途必须覆盖更广股票池，须先说明数据扩展或其他独立理由，不能靠放松亏损状态、改分母或跨缺口取值补足。本次未进行预注册或日频适用性验证。

## B6：营业利润同比改善的持续性

R722 B1 底层季度变化量为：

```text
g_t = (single_quarter_operating_profit_t - single_quarter_operating_profit_(t-4))
      / total_assets_(t-4)
```

B6 可考虑的唯一窄定义是固定三季度窗口的弱链分数 `min(g_t, g_(t-1), g_(t-2))`。要求三个 `g` 均按各自 PIT effective date 可见，且是严格相邻季度；任一季度断档、任何利润/资产/公告依赖缺失或非正资产即整段窗口缺失。弱链分数本身不要求为正；若报告“持续正改善”覆盖，另计三个 `g` 均为正的窗口，不将不满足门槛的行置零。此处只审查覆盖，不建议硬性投资门槛、期限比较、残差/原始变体、权重或参数网格。

| 只读覆盖统计 | 数值 |
|---|---:|
| 完整连续三季度窗口 | 4,807 行 / 283 只股票 / 17 个季度期 |
| 每季度窗口股票数范围 | 280–283 |
| 三个 `g` 均为正的窗口 | 1,593 行 / 268 只股票 |
| 三季度持续正占完整窗口比例 | 33.14% |
| 首末有效日期门槛 | 2022-11-04 至 2026-11-04 |

**处置：可计算；待一个窄范围预注册审查。** B6 是 R722 B1 的时间持续性派生，不是独立字段族；应在定义和证据中明确依赖关系。B1/B4 未获验证确认不自动否定其覆盖可行性，也不构成 B6 有效性的证据。进入任何新研究前须先依项目研究合同完成预注册与 sidecar 冻结；此文不代表已执行该步骤。只登记固定三季度定义，不加入原始/残差并行、持续时长、阈值、权重或其他变体。

## 历史重复核查

- R511/R512 与 R35/R23 已覆盖收入、净利润同比加速及盈利稳定性类表达；B5/B6 用营业利润亏损状态或营业利润改善持续性，不是其公式的直接复制。B6 不应扩写成八季度稳定性网格。
- R594 使用收入、净利润、毛利率变化及每股经营现金流等字段；R604 涉及现金流构成/收益率。本次 B5/B6 只使用营业利润与总资产，不引入现金流或利润率字段。
- R722 B1 是 `g_t - g_(t-1)` 的营业利润改善加速度。B6 对同一 `g` 做三季时序聚合，属显式相关的时间持续性扩展，应披露依赖，不宣称独立新信息源。
- R725 B4 同步利润和经营现金流改善；R740/F5 组合 B1 与金额扩张。未发现历史独立的严格营业利润亏损收窄速度或多季度营业利润持续性同式因子。该结论限于审阅的本地历史记录，不是对所有未索引材料的穷尽证明。

## 来源与可追溯性

复算脚本保存于 `/tmp/b5_b6_coverage_audit.py`，实际完整 JSON 输出保存于 `/tmp/b5_b6_coverage_audit_output.json`。脚本只导入标准库与 Polars，读取冻结 R630 股票表及两份财报，不导入/调用收益、IC 或回测入口。实际执行命令（仓库根目录）：

```bash
cd backend && uv run --frozen python /tmp/b5_b6_coverage_audit.py > /tmp/b5_b6_coverage_audit_output.json
```

源路径为 `data/factor_research/research/r630_fixed_current_universe_evaluation_preregistration.json` 的 `parameters.universe.selected_symbols`（283 只）、`data/financials/income/part.parquet` 和 `data/financials/balance_sheet/part.parquet`。日期下限逐项对照 `scripts/research_r722_profit_acceleration.py::acceleration_panel` 与 `scripts/research_r717_industry_profit_breadth.py::_deadline`。完整输出含各季度行数、股数、源路径与 SHA-256。实际执行摘要：

```text
fixed_pool_count=283; income_single_quarter_rows=6508
B5_two_negative_quarter_windows: rows=234, symbols=52, periods=18, period_width=5..20
B5_positive_windows: rows=124, symbols=45, periods=18, period_width=2..13
B5_effective_thresholds: 2022-09-04..2026-11-04
B6_complete_3q_g_windows: rows=4807, symbols=283, periods=17, period_width=280..283
B6_all_3_g_positive: rows=1593, symbols=268, periods=17, period_width=74..114
B6_positive_share=33.14%; effective_thresholds=2022-11-04..2026-11-04
income/balance_sheet: latest_period_end=2026-09-30, latest_announce_date=2026-10-31, rows_after_cut=0
```

本次已用 R722 的共同披露下限复现 B6 的 4,807 行，但原稿的日期确实漏记该下限/次日规则；表格已改为本次实算日期。临时脚本 SHA-256 为 `e478ad5f0bc7f65d17be6e316d6758b5b25c2b8eb3cae883a4256190f52636d2`；实际完整输出 SHA-256 为 `cc996ac0a2997956d7a5d841b8827910bce61ebe99c7448b521627d25e373bb5`。

所核查的实现/记录包括 `scripts/research_r722_profit_acceleration.py`、`scripts/research_r725_profit_cashflow_sync.py`、`scripts/research_r740_profit_activity_expansion.py`、`backend/app/backtest/fundamentals.py` 及 R511/R512、R594、R604、R722、R725、R740、R35/R23 的本地研究记录。关键来源 SHA-256：

| 工件 | SHA-256 |
|---|---|
| R630 preregistration | `2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da` |
| R630 result | `76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b` |
| Income parquet | `9bf784d2939de14c4f9da2e96ad3fbecd3c87ae85e8c7dfea056b636ee8164e2` |
| Balance-sheet parquet | `9253a260bb045c37c0409617bdb3082624e7f21f253d35a147036e5eeac47283` |
| R722 runner | `1eb6093da993642870d21df3e8a5d946900e67408cd70ae57dc7543df65ca6a5` |
| R725 runner | `ae19fae56e2eae1bb99365742f4fbb23d0282d738f99d99ac84be2fe69e0e747` |
| R740 runner | `9ed95f32a801308958c69a57b30bb18ce4feca2483847330b8c78fd0e4656301` |
| Shared fundamentals module | `538663ba5cf05ad7519ec9e0f5d55bf155d883c6011994b13982ccfb876614de` |

覆盖数字来自只读 PIT/季度连续性盘点，不是研究结果或正式运行证据。本审查未重放历史研究，也没有将冻结收益用于定义选择。
