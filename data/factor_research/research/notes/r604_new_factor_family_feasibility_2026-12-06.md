# R604 新因子家族可行性预研（只读）

> 性质：只读预研笔记。未创建 runner、未发布 ledger、未写任何数据文件（本 notes 除外）、未执行同步。
> 日期：2026-12-06。
> 环境：cwd=/Users/ww/Project/hs300；Python 3.12.13；Polars 1.44.1。
> 结论上限：本报告不是收益结论。任何候选即使通过 R604，也只能进入下一轮正式加一或组合验证；`active_version=null`，不生成订单、纸面目标或生产启用。

## 0. 结论摘要

- **本地没有同时满足“数据覆盖 ≥75%、经济逻辑清晰、与 R578 13 因子低相关、且从未被任何研究消费”的高质量新因子家族。** 财务主数据 2021-2026 已被 R22-R35、R80-R93、R221-R246、R575 等系统性挖掘；日线量价已被 R10、R25、R55、R566、R579、R581 覆盖；分钟、盘口和竞价历史缺失或不足。
- **唯一值得进入 R604 的残余方向是“现金流构成/质量”这个新组合家族。** 其核心因子 `cash_flow_mix` 的 panel 覆盖率为 98.48%，与 R578 13 因子的最大平均绝对截面相关仅 0.121；同族 `financing_flow_share` 为 98.48% / 0.088。它们使用已存在的现金流三表金额，但“经营/投资/融资现金流的相对构成”没有被任何已注册因子或历史研究直接测过。
- **次优是现金流估值因子 `ocfps_yield_ttm`。** panel 覆盖率 82.51%，与 R578 13 因子的最大平均绝对相关为 0.434（对 `dividend_yield`），经济逻辑是“每股经营现金流/股价”的现金收益率；它不是新的 conditioner，也没有对应注册因子。但 `operating_cash_per_share` 曾在 R594 被作为 `ocfps_qoq` conditioner 使用，R596 OOS 为 0/39，因此属于“数据字段被消费、因子形式未被消费”。
- **第三是股本结构因子 `free_float_ratio`。** panel 覆盖率 82.09%，与 R578 13 因子的最大平均绝对相关为 0.241；但 `data/financials/shares` 只有当前 300 只 HS300 股票，历史退出成员没有股本历史，存在明显的当前成分幸存者偏差。建议先补齐历史股本数据，再在后续独立轮次测试，不进入 R604 主筛。
- **用户举例的若干“新因子”实际上已被测过或被数据条件否定：**
  - `rd_expense / revenue`：本项目对应 `ext_alt_hs300_rd_intensity`；R575 覆盖率 80.36%，train IC -0.011227、validation IC +0.031450、增量 IC +0.000633、增量 p 0.9245、q 0.9620，判定 `reject`；更早的 R86 也已否定研发/商誉/无形/资本开支维度。`data/financials/income` 本身没有 `rd_expense` 列，只有 `data/research/r86_intangible` 缓存有该字段。
  - `(high-low)/close` 的 20 日均值：注册因子 `amplitude` 早已存在；早期研究明确记录“低振幅水平与低波动腿截面相关 +0.919，高度冗余”；`amplitude_trend_20_60` 在 R579 也是 `reject`。
  - 竞价量比：`ext_auction_scan` 当前只有 2026-12-03 的 19 行命中记录，且采集器只保存“高开 ≥5% 且竞价量比 ≥10”的极端事件，不是全市场横截面，无法计算覆盖全样本的竞价量比因子。
- **R604 建议：** 若必须启动，只做 `cash_flow_mix`、`financing_flow_share`、`ocfps_yield_ttm` 三个残余现金流因子的探索性统计筛查；主口径 5 个交易日，BH family 为 3 个因子 × 1 个主口径 = 3 个检验，q ≤ 0.20；即使全过，也最多 `watch_only`。若目标是真正的新因子家族，优先补数据，而不是继续在本地已有数据上做组合和变体。

## 1. 研究边界与统一口径

### 1.1 本报告做了什么

- 读取并汇总 `data/financials/{income,balance_sheet,cash_flow,shares,metrics}/part.parquet` 的列、行数、非空率和日期范围。
- 读取 `data/kline_daily_enriched` 全部分区，汇总 15 列的非空率、日期范围和覆盖。
- 读取 `data/ext_data/ext_auction_scan`、`data/ext_data/ext_gn_ths`、`data/ext_data/ext_hy_ths`、`data/depth5`、`data/instruments_ext`，核对其实际路径、文件数、行数和覆盖。
- 用 `rg` 搜索 `scripts/`、`data/factor_research/research/`，并额外搜索 `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/LEDGER.md`，因为 R22-R99 的若干研究只记录在该历史台账中，未进入现行 `scripts/research_*.py`。
- 对候选因子做 panel 级非空覆盖、有效日期、横截面宽度，以及与 R578 13 因子和 `alt_hs300_v5` 111 个扩展字段的月度截面 Spearman 相关。
- **没有计算候选因子的 IC、分组收益、组合收益或置换 p 值。** 这是为了遵守预注册纪律：候选定义冻结前只看覆盖和相关性，不提前观察收益结果。

### 1.2 panel 定义

- 成员：`data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` 的逐日 HS300 成员。
- 样本：2022-05-05 至 2026-11-05，共 1,093 个交易日、327,900 个成员-日；与 `kline_daily_enriched` 内连接后覆盖 422 个有干净价格历史的 symbol（r526 共 460 个 ever-member）。
- 数据完整性：按 R579/R581 的既定口径，整分区排除非交易日 `date=2026-10-15`；对 2026-10-16/19/20/21/22 五个全市场快照按当日 r526 名单逐行归一。
- 覆盖率：panel 非空行数 / 327,900；有效日期 = 当日非空横截面 ≥30 的交易日数；中位横截面 = 有效日期的非空股票数中位数。
- 因子收益口径：本报告不计算；R604 建议沿用 R575/R581 的 5 日 forward return，R566/R574 的 20/60 日只作为确认性稳健披露。

### 1.3 相关性口径

- 月度截面：每个月最后一个有数据的交易日，共 55 个月末。
- 对每个候选 × 每个已有因子，计算该日横截面 Spearman 相关，再对 55 个月取均值；报告 `max |mean ρ|` 及最大相关因子。
- R578 13 因子：`dividend_yield`、`fund_holding_ratio_low`、`holder_top10_share_chg_qoq`、`holder_top10_share_chg_yoy`、`lhb_event_count_20d_low`、`lhb_inst_net_buy_ratio_20d`、`short_ratio_low`、`idio_vol_20d_low`、`idio_vol_40d_low`、`idio_vol_60d_low`、`vol_of_vol_20d_low`、`vol_of_vol_60d_low`、`cs_spread_60d`。
- “全 ext 字段”指 `data/ext_data/alt_hs300_v5_2026_12_06` 的 111 个字段；其中市场级字段在同一日对所有股票相同，不会产生有效横截面相关，相关结果只对股票级字段有意义。

## 2. 财务原始数据盘点

### 2.1 五张表的规模与日期

| 表 | 行数 | symbol 数 | period_end 范围 | announce_date 范围 | 数值列数 |
| --- | ---: | ---: | --- | --- | ---: |
| `income` | 118,473 | 5,245 | 2021-03-31 至 2026-09-30 | 2021-05-14 至 2026-11-06 | 11 |
| `balance_sheet` | 116,901 | 5,245 | 2021-03-31 至 2026-09-30 | 2021-04-07 至 2026-11-06 | 9 |
| `cash_flow` | 118,311 | 5,245 | 2021-03-31 至 2026-09-30 | 2021-05-14 至 2026-11-06 | 8 |
| `shares` | 15,457 | 300 | 2009-12-29 至 2026-10-16 | 2009-12-24 至 2026-10-17 | 2 |
| `metrics` | 125,403 | 5,578 | 2021-03-31 至 2026-09-30 | 2021-04-29 至 2026-11-06 | 13 |

说明：

- 财务主表只有 2021 年之后的报告期；TTM 因子最早也要到 2021 年末/2022 年初才有四个连续季度可用。R82 曾为 2020Q1-Q4 补过 1,738 行做热身，但本次盘点没有写数据，也没有把 `r82_financial_2020` 视为正式主表。
- `shares` 只有 300 个 symbol，和当前 HS300 成分数量一致，不是 459/460 只历史成员的完整股本历史。`share_capital.py` 用它计算历史换手率，但它不能支持全历史成员的无偏股本结构研究。
- `announce_date` 的源语义有“最后更新日”问题；`backend/app/backtest/fundamentals.py` 已按“报告期后至法定截止日内保留、否则回退到截止日 +3 个自然日、次日生效”的规则归一。本报告沿用该口径。

### 2.2 `income`：14 列逐项状态

| 列名 | 非空率 | 状态 / 用途 |
| --- | ---: | --- |
| `symbol` | 100.00% | 键 |
| `period_end` | 100.00% | 键 |
| `announce_date` | 100.00% | 原始公告日；进入 PIT 归一 |
| `net_income` | 100.00% | 本表版本主要用于事件研究（R560C 等）；核心 `metrics.net_income` 另有同名列 |
| `net_income_yoy` | 98.22% | R511/R512 成长加速研究使用；不是本表注册因子 |
| `revenue` | 99.95% | `income_revenue`，用于 TTM 营业利润率、存货/应收周转 |
| `revenue_yoy` | 98.14% | 历史成长研究使用；核心 base 因子来自 metrics |
| `operating_costs` | 97.45% | TTM 营业成本；毛利率、存货周转、R242 营运资本 |
| `selling_expenses` | 96.19% | TTM 销售费用；`sales_expense_ratio_ttm_low`、SGA |
| `management_expenses` | 99.34% | TTM 管理费用；`management_expense_ratio_ttm_low`、SGA |
| `financial_expenses` | 97.52% | **没有注册因子**；仅 R23/R34/R35 的 `int_cover` 使用；R35 覆盖率 57.33%、IC +0.0098、F1/F2/F3 全否 |
| `total_operating_costs` | 99.44% | **没有注册因子**；总成本率与营业利润率家族高度同源，见 R272/R574 |
| `operating_profit` | 99.85% | `operating_margin_ttm`、`core_earnings_ratio` |
| `total_profit` | 99.87% | `core_earnings_ratio` |

**关键缺口：** `rd_expense` 不在本表；`data/financials` 没有任何研发费用列。`rd_expense` 只存在于 `data/research/r86_intangible`（452 个 parquet、3,160 行、字段含 `rd_expense/goodwill/intangible_asset/capex`），并已被构建为 `ext_alt_hs300_rd_intensity`；该因子在 R575 被拒绝。

### 2.3 `balance_sheet`：12 列逐项状态

| 列名 | 非空率 | 状态 / 用途 |
| --- | ---: | --- |
| `symbol` / `period_end` / `announce_date` | 100.00% | 键与 PIT |
| `cash_and_equivalents` | 99.36% | `cash_to_assets`、`cash_to_liabilities`、净负债权益改善 |
| `accounts_receivable` | 98.13% | 应收周转、应收增速差、R242 营运资本 |
| `inventory` | 96.31% | 存货周转、存货增速差、R242 |
| `total_assets` | 100.00% | ROA、应计、资产增长、FCF/资产 |
| `accounts_payable` | 98.34% | 应付/营业成本、R242 |
| `advance_receipts` | 32.73% | **没有因子**；R242 预注册明确写“覆盖率仅 32.99%，因结构性缺失制度而排除” |
| `total_liabilities` | 99.91% | `ocf_debt`、净负债权益 |
| `debt_to_asset_ratio` | 99.90% | `debt_ratio_latest`；R594 也用作 `debt_ratio_chg_qoq` conditioner |
| `total_equity` | 99.36% | 净负债权益改善 |

**关键缺口：** `total_current_assets`、`non_current_nets_total` 不在本表；本表没有流动资产/非流动资产拆分，也没有有息负债拆分。因此“流动比率、速动比率、净营运资本水平、净有息负债”等经典科目在本地不可直接构建。

### 2.4 `cash_flow`：11 列逐项状态

| 列名 | 非空率 | 状态 / 用途 |
| --- | ---: | --- |
| `symbol` / `period_end` / `announce_date` | 100.00% | 键与 PIT |
| `net_cash_change` | 99.58% | **没有因子**；可做 TTM 现金净增加/总资产，但方向受经营、投资、融资三流混合影响 |
| `net_cash_change_yoy` | 97.55% | **没有因子**；分布均值 -441.73、标准差 180,488.92、最小 -60,344,807、最大 5,132,654，直接使用不可行 |
| `net_operating_cash_flow` | 100.00% | `ocf_ni`、`accrual`、`ocf_debt`、`ocf_to_revenue_ttm`、FCF 代理 |
| `operating_cash_flow_ratio` | 99.58% | **没有因子**；供应商“经营性现金流-净现金流占比”，分母可接近 0，标准差 13,592.75，重尾不可直接使用 |
| `net_investing_cash_flow` | 99.50% | `fcf_proxy_to_revenue_ttm`；与 OCF 相加可做 FCF 代理 |
| `investing_cash_flow_ratio` | 99.50% | **没有因子**；标准差 20,250.80，重尾不可直接使用 |
| `net_financing_cash_flow` | 98.11% | `net_financing_4q_low`；R575 拒绝 |
| `financing_cash_flow_ratio` | 98.11% | **没有因子**；标准差 15,980.24，重尾不可直接使用 |

**关键结论：** 真正值得尝试的不是供应商的三个“净现金流占比”字段，而是用三张现金流金额自建的**gross-flow share**（分母取三流绝对值之和）。这既避免了净现金流为负或接近 0 造成的重尾，也更符合“经营现金流主导程度/融资依赖程度”的经济解释。

### 2.5 `shares`：5 列逐项状态

| 列名 | 非空率 | 状态 / 用途 |
| --- | ---: | --- |
| `symbol` / `period_end` / `announce_date` | 100.00% | 键与 PIT |
| `total_shares` | 100.00% | **没有因子**；可用于总股本稀释/同比增速，但 R68/R575 的股权供给家族已否决 |
| `float_shares` | 100.00% | 被 `backend/app/share_capital.py` 用于历史换手率计算；**没有横截面因子** |

**关键限制：** 本表只有 300 个当前 HS300 symbol；历史退出成员没有记录。`float_shares/total_shares` 的 panel 覆盖率在 2022 年只有 71.70%，2026 年才到 95.26%，原因不是报表缺失，而是当前成员覆盖率随时间提高。

### 2.6 `metrics`：16 列逐项状态

| 列名 | 非空率 | 状态 / 用途 |
| --- | ---: | --- |
| `symbol` / `period_end` / `announce_date` | 100.00% | 键与 PIT |
| `eps_basic` | 99.29% | `ep_latest`（E/P） |
| `revenue` | 99.96% | TTM 派生、净利率 |
| `revenue_yoy` | 97.76% | `revenue_yoy_latest` |
| `revenue_qoq` | 98.03% | **只被 R594 用作 conditioner**；R596 OOS 0/39；不是注册因子 |
| `net_income` | 100.00% | TTM 派生、ROE/ROA/净利率 |
| `net_income_yoy` | 97.82% | `net_income_yoy_latest` |
| `net_income_qoq` | 98.11% | **只被 R594 用作 conditioner**；R596 OOS 0/39；不是注册因子 |
| `bps` | 97.69% | `pb_latest` |
| `roe` | 97.88% | `roe_latest` |
| `operating_cash_per_share` | 97.68% | **只被 R594 用作 `ocfps_qoq` conditioner**；R596 OOS 0/39；不是注册因子 |
| `gross_margin` | 97.58% | `gross_margin_latest` |
| `net_margin` | 99.95% | `net_margin_latest` |
| `debt_to_asset_ratio` | 92.85% | `debt_ratio_latest` |

**关键结论：** `revenue_qoq`、`net_income_qoq`、`operating_cash_per_share` 是“原始数据有、注册因子没有、但研究消费过”的字段；它们只能作为新因子形式的原料，不能声称是未被研究消费的数据。`operating_cash_per_share` 的 TTM 收益率形式（OCF yield）是本节唯一值得保留的候选。

### 2.7 有原始数据但没有注册因子的列（严格清单）

按“在 `BASE_FUNDAMENTAL_FACTORS` / `DERIVED_FUNDAMENTAL_FACTORS` / `build_alt_factor_data.py` 中没有对应注册因子”统计：

| 表 | 列 | 原始非空率 | 备注 |
| --- | --- | ---: | --- |
| `income` | `financial_expenses` | 97.52% | 仅历史 `int_cover` 使用；家族已测 |
| `income` | `total_operating_costs` | 99.44% | 无因子；与营业利润率高度同源 |
| `balance_sheet` | `advance_receipts` | 32.73% | 覆盖率不足；R242 明确排除 |
| `cash_flow` | `net_cash_change` | 99.58% | 无因子 |
| `cash_flow` | `net_cash_change_yoy` | 97.55% | 无因子；极端重尾 |
| `cash_flow` | `operating_cash_flow_ratio` | 99.58% | 无因子；极端重尾 |
| `cash_flow` | `investing_cash_flow_ratio` | 99.50% | 无因子；极端重尾 |
| `cash_flow` | `financing_cash_flow_ratio` | 98.11% | 无因子；极端重尾 |
| `shares` | `total_shares` | 100.00% | 无因子；R68 股权供给家族已测 |
| `metrics` | `revenue_qoq` | 98.03% | 仅 R594 conditioner |
| `metrics` | `net_income_qoq` | 98.11% | 仅 R594 conditioner |
| `metrics` | `operating_cash_per_share` | 97.68% | 仅 R594 conditioner |

**重要区分：** “没有注册因子”不等于“没有被研究消费”。上表中 `financial_expenses`、`total_operating_costs`、`advance_receipts`、`total_shares` 均有明确的历史研究或数据排除记录；真正可以进入候选池的只有 `net_cash_change` 系列、现金流重尾比率（但需自建 gross-flow share）和 `operating_cash_per_share` 的 TTM 收益率形式。

## 3. `kline_daily_enriched` 盘点

### 3.1 全量覆盖

| 项目 | 值 |
| --- | ---: |
| 分区数 | 2,163 |
| 行数 | 626,473 |
| symbol 数 | 5,574 |
| 日期范围 | 2018-01-02 至 2026-12-02 |

### 3.2 15 列逐项状态

| 列名 | 非空率 | 状态 / 用途 |
| --- | ---: | --- |
| `symbol` | 100.00% | 键 |
| `date` | 100.00% | 键 |
| `open` | 100.00% | 前复权开盘；`gap_return`、`intraday_return`、`overnight_ret_20d`、`intraday_ret_20d` |
| `high` | 100.00% | 前复权最高；`amplitude`、`close_position`、`atr_14`、`cs_spread_60d` |
| `low` | 100.00% | 前复权最低；同上 |
| `close` | 100.00% | 主价格列；绝大多数价量因子 |
| `volume` | 100.00% | 成交量；量比/量价/OBV |
| `amount` | 100.00% | 成交额；Amihud、VWAP、成交额因子 |
| `raw_close` | 100.00% | 原始收盘；`dividend_yield`、涨跌停/成交口径 |
| `raw_high` | 100.00% | 原始最高；API/筛选用，没有独立因子 |
| `raw_low` | 100.00% | 原始最低；API/筛选用，没有独立因子 |
| `turnover_rate` | 99.97% | 换手率（百分数）；`turnover_rate`、`turnover_mean_20d`、`turnover_std_20d`、`turnover_z_60d` |
| `consecutive_limit_ups` | 100.00% | 连板数；涨停/连板策略 |
| `consecutive_limit_downs` | 100.00% | 连跌/跌停代理；全样本 1,321 行 >0，事件稀疏；R55 的 `limit_down_count_20d` 已测 |
| `quote_ts` | 0.00% | **全空**；不可用 |

### 3.3 日线结构候选与历史覆盖

以下候选全部属于“已在研究中出现或已注册因子”的范畴，不能算新家族：

| 候选公式 | 历史研究 / 现注册因子 | 结论 |
| --- | --- | --- |
| `mean_20((high-low)/prev_close)` | `amplitude` 注册；早期低振幅水平与低波动腿相关 +0.919 | 高度冗余，非新家族 |
| `mean_20(amplitude)/mean_60(amplitude)-1` | `amplitude_trend_20_60`；R579 | 覆盖率 98.30%，train IC +0.01212、validation +0.004613、增量 -0.005039、p 0.166、q 0.387 → reject |
| `(high-close)/(high-low)`（上影线）/ `(close-low)/(high-low)`（收盘位置） | R25 已测 `upper_shadow` 与 `close_position`；数学上互为 1-x | 同一因子，不能重复计数 |
| `open/prev_close-1`（隔夜跳空） | `gap_return`；R581 | 覆盖率 100%，train +0.009076、validation -0.005819、增量 -0.003831、p 0.0465、q 0.4199 → reject |
| `std_20(close/open-1)/(std_20(open/prev_close-1)+std_20(close/open-1))`（日内风险占比） | R352 | 低相关但没有组合增量，C 袖替换失败 |
| `consecutive_limit_downs` 的 20 日计数 | R55 `limit_down_count_20d`（跌停代理） | 事件稀疏、分组不可计算，4 个结构因子无全过 |

**结论：日线 OHLC 的振幅、影线、收盘位置、缺口、日内/隔夜分解、日内风险占比、跌停结构都已被研究过；`quote_ts` 全空；`raw_high`/`raw_low` 只是原始价口径，不是新经济维度。日线量价不存在可进入 R604 的新家族。**

## 4. 其他本地数据目录盘点

> 用户列出的 `data/depth5`、`data/ext_auction_scan`、`data/ext_gn_ths`、`data/ext_hy_ths`、`data/instruments_ext` 中，后四者实际路径在 `data/ext_data/` 下；顶层 `data/ext_auction_scan`、`data/ext_gn_ths`、`data/ext_hy_ths` 不存在。`vendor/` 目录不存在（`AGENTS.md` 提到但当前工作区没有）。

| 实际路径 | 文件/行数 | 日期或快照 | 消费状态 | 结论 |
| --- | ---: | --- | --- | --- |
| `data/depth5` | 0 文件 | 无 | 无研究使用；`depth_service.py` 只在实时链路提供盘口 | 没有历史五档，无法构建盘口因子 |
| `data/ext_data/ext_auction_scan` | 1 个分区 / 19 行 / 19 symbol | 2026-12-03 单日 | R575 列为“等待 40 日审计”；当前 1/40 日 | 只保存高开 ≥5% 且竞价量比 ≥10 的命中事件，不是全市场截面；无法计算连续竞价量比因子 |
| `data/ext_data/ext_gn_ths` | 0 个 parquet，仅 `config.json` | 配置更新 2026-12-03 | 采集失败：缺少 `fuyao_api_key` | 无数据；概念归属只有配置字段，不能研究 |
| `data/ext_data/ext_hy_ths` | 5,581 行 / 5,581 symbol / 257 个三级行业 | 静态当前快照，无日期 | 被 `industry_map.py`、`build_research_data_manifest.py`、R221/R229 等作为行业映射；行业动量/相对强度因子已有 `industry_mom_20d/60d`、`industry_rps_20d`、`industry_breadth_20d`、`stock_rel_industry_20d` | 不是新因子源；只有当前行业分类，无历史 vintage |
| `data/instruments_ext` | 0 文件 | 无 | 无 | 空目录 |
| `data/kline_minute` | 0 文件 | 无 | R73 明确记录“本地无分钟历史，外部接口不可达” | 无法做分钟级微观结构 |
| `data/kline_etf_minute` | 0 文件 | 无 | 无 | 不可用 |
| `vendor/` | 不存在 | — | `AGENTS.md` 提到该目录，但工作区没有；`packages/` 是 `tivelo-*` 代码包，不是原始数据 | 没有第三方数据可供盘点 |
| `data/research/r88_equity_incentive` | 274 个非空文件 / 38,411 行 / 271 symbol | 2020-01-02 至 2026-10-14 | R88 已做事件研究：`equity_plan_launch` 295 个 / `equity_first_grant` 142 个；D1 未过、F1-F3 全否 | 已消费且否定，不是新家族 |
| R91 重大合同中标缓存（`data/research` 下） | 51 个非空文件 / 326 行 / 51 symbol | 2022-11-10 至 2023-10-10 | R91 仅做数据可行性审计，未进入收益检验；事件高度集中于建筑央企 | 数据阶段关闭，不是可研究截面 |
| `data/research/r80_financial_notices` | 459 个文件 / 39,757 行 / 459 symbol | 2020-01-03 至 2026-10-14 | R80 用于恢复首次披露日；R81 重筛财务因子；R85 研究披露早晚 | R85 无稳定 alpha，时点维度收官；数据已被消费 |
| `data/research/r72_news` | 12 个文件 / 120 行 / 12 symbol | 2026-08-29 至 2026-10-17 | R72 新闻情绪探针 | 只有约 4 天、12 只股票，历史覆盖缺口，不可用 |
| `data/research/r321_eps_revision_probe` | 10 个文件 / 2,996 行 / 10 symbol | 2017-03-23 至 2026-10-31 | 分析师预测修正探针 | 只有 10 只股票、字段是固定 2026/27/28 年预测列，不是完整预测 vintage 历史 |
| `data/ext_data/alt_hs300_v5_2026_12_06` | 2,162 分区 / 992,358 行 / 459 symbol / 111 字段 | 2018-01-02 至 2026-12-02 | R575/R576/R578 及多轮研究消费 | 已消费；不是新数据源 |
| `data/instruments/instruments.parquet` | 3,426 行 | `as_of=2026-11-30` | 用于 `total_shares`、`float_shares`、市值、换手率 | 当前快照，不是历史 PIT 股本 |

### 4.1 对 `ext_auction_scan` 的额外说明

配置 `data/ext_data/ext_auction_scan/config.json` 的描述原文是“自动筛出高开 ≥5% 且竞价量比 ≥10 的标的并按日落盘积累历史（仅从启用后首次成功扫描开始积累，不补录历史）”。这意味着：

- 它保存的是**命中事件**，不是全市场 300/5,000 只股票的每日竞价截面；
- 即使积累到 40 天，也只能做“极端高开事件”的事件研究，不能做 `auction_vol_ratio` 的横截面排序；
- 当前 19 行全部是 2026-12-03 的极端事件，`open_gap_pct` 最小值约 5.01%、最大值约 10.14%，不是连续分布。

### 4.2 对 `ext_hy_ths` 的额外说明

- 5,581 行、5,581 个 symbol、257 个三级行业，`所属同花顺行业` 100% 非空，格式是“一级-二级-三级”。
- 它是静态快照，没有 `effective_date` 或公告 vintage；`industry_history.parquet` 的申万历史才是行业中性化使用的历史映射。
- 行业层面的 `industry_mom_20d`、`industry_mom_60d`、`industry_rps_20d`、`industry_breadth_20d`、`stock_rel_industry_20d` 已经由 `build_alt_factor_data.py` 生产；R575/R581 已分别测过其中部分字段并拒绝。用 `ext_hy_ths` 再做“行业动量/行业宽度”只是重复已有字段，不是新家族。

## 5. 候选因子评估

### 5.1 现金流构成家族（本次最优先）

#### 5.1.1 `cash_flow_mix`（经营现金流主导度，高好）

- 公式：`TTM(OCF) / (|TTM(OCF)| + |TTM(ICF)| + |TTM(FIN)|)`；其中 OCF/TTM(OCF) 是经营活动现金流净额，ICF 是投资活动现金流净额，FIN 是融资活动现金流净额。
- 经济逻辑：分母是三类现金流的 gross flow 规模；分子是经营现金流。高值表示现金创造主要来自经营活动，低值表示现金变化主要来自投资/融资。它不同于 `ocf_margin_4q`（经营现金流/营收）和 `net_financing_4q_low`（融资现金流/总资产），因为它是三类现金流的相对构成，而不是单一流量水平。
- panel 覆盖率：98.48%；有效日期 1,089；中位横截面 298 只；首/末有效日 2022-05-05 / 2026-11-05。
- 年覆盖：2022 96.96%、2023 98.48%、2024 98.92%、2025 98.95%、2026 98.62%。
- 与 R578 13 因子：最大平均绝对相关 0.121（`short_ratio_low`，signed +0.101）；其次 `dividend_yield` +0.096、`fund_holding_ratio_low` -0.053。几乎正交。
- 与全 ext 字段：最大平均绝对相关 0.517（`ocf_margin_4q`，signed +0.517）；其次 `net_financing_4q_low` +0.462。说明它和现金流质量族有中等重叠，但和当前 R578 组合低相关。
- 分布：panel 1%/50%/99% = -0.651 / 0.434 / 0.782。
- 数据要求：现金流三表金额是 YTD 累计值，必须先用 `_quarterly_flow` 差分为单季，再滚动 4 季求和；四个季度必须连续，否则 null；gross flow 分母低于总资产 1% 时置 null（避免分母接近 0 的伪值）；截面 1%/99% winsorize。
- 最接近的历史研究：R575 `ocf_margin_4q`（覆盖率 80.73%，train +0.022428、validation -0.001384、增量 -0.000859、p 0.701、q 0.856 → reject）；R246 FCF/总资产（reject）；R575 `cash_flow_stability_4q_low`（80.68%，train +0.030432、validation -0.010474、增量 +0.001041、p 0.713、q 0.856 → reject）。**没有“三流 gross-flow share”直接研究。**
- 结论：**Top 1；可以进入 R604 主筛。**

#### 5.1.2 `financing_flow_share`（融资现金流依赖度，低好）

- 公式：`|TTM(net_financing_cash_flow)| / (|TTM(net_operating_cash_flow)| + |TTM(net_investing_cash_flow)| + |TTM(net_financing_cash_flow)|)`。
- 经济逻辑：高值表示现金总流量主要来自融资，低值表示经营/投资自给程度更高；低好。
- panel 覆盖率：98.48%；有效日期 1,089；中位横截面 298。
- 与 R578 13 因子：最大平均绝对相关 0.088（`short_ratio_low` -0.081）；其次 `dividend_yield` +0.036、`fund_holding_ratio_low` +0.037。几乎正交。
- 与全 ext 字段：最大平均绝对相关 0.248（`ocf_margin_4q`，signed -0.248）；其次 `net_financing_4q_low` +0.152。
- 分布：panel 1%/50%/99% = 0.005 / 0.236 / 0.744。
- 最接近的历史研究：R575 `net_financing_4q_low`（覆盖率 80.40%，train +0.016844、validation -0.020877、增量 -0.000193、p 0.931、q 0.962 → reject）；R570 净负债权益改善 reject。**没有 gross-flow 融资占比直接研究。**
- 结论：**Top 1 同族第二腿；可以进入 R604 主筛。**

#### 5.1.3 `net_cash_change_to_assets`（净现金增加/总资产，方向待定）

- 公式：`TTM(net_cash_change) / total_assets`。
- 经济逻辑：现金净增加强度；但它混合经营、投资、融资三流，正向可能来自融资（坏）也可能来自经营（好），方向不能先验固定为高好或低好。
- panel 覆盖率：98.84%；有效日期 1,089；中位横截面 298。
- 与 R578 13 因子：最大平均绝对相关 0.173（`fund_holding_ratio_low` -0.145）；与全 ext 最大 0.294（`insider_net_buy_20d`，噪声；`cash_to_assets` +0.264）。
- 分布：panel 1%/50%/99% = -0.188 / 0.0046 / 0.226。
- 最接近历史：R569 `cash_buffer_improvement_yoy`（覆盖率 75.73%，train -0.016847 / -0.04866、validation +0.034895 / +0.05462、增量 -0.014985 / -0.030488、增量 p 0.0004866 / 0.00043724、BH q 0.0004866 / 0.0004866 → reject，且最小横截面 1 失败）。
- 结论：**备选，不作为 R604 主筛。** 若要用，必须拆成经营/投资/融资三流后分别建模，不能直接用一个净额。

#### 5.1.4 供应商现金流比率字段（不建议）

- `operating_cash_flow_ratio`、`investing_cash_flow_ratio`、`financing_cash_flow_ratio` 分别有 99.58%、99.50%、98.11% 原始非空，但原始分布均值 401.29 / -448.35 / 32.79，标准差 13,592.75 / 20,250.80 / 15,980.24，最小值 -1.97e6 / -2.90e6 / -3.52e6，最大值 2.05e6 / 5.44e6 / 2.68e6。分母是净现金流，接近 0 时无界。
- 结论：**不直接作为因子。** 若需要“占比”，用 5.1.1/5.1.2 的 gross-flow share，不要用供应商比率。

### 5.2 现金流估值家族

#### 5.2.1 `ocfps_yield_ttm`（每股经营现金流收益率，高好）

- 公式：`TTM(operating_cash_per_share) / raw_close`；`operating_cash_per_share` 是 YTD 累计每股经营现金流，需要 `_quarterly_flow` 差分为单季后再滚动 4 季求和；`raw_close` 用原始收盘价，避免复权价与每股现金流口径混用。
- 经济逻辑：把现金创造转换成价格收益率，类似 E/P 的现金版本；高现金流收益率对应更低的现金估值。它与 `ocf_ni`（现金流/净利润）、`ocf_debt`（现金流/负债）、`ocf_margin_4q`（现金流/营收）不同，是“现金流/股价”。
- panel 覆盖率：82.51%；有效日期 1,089；中位横截面 248；首/末 2022-05-05 / 2026-11-05。
- 年覆盖：2022 71.97%、2023 74.55%、2024 81.35%、2025 88.32%、2026 95.13%。2022-2023 略低于 75%，主因是 2021-2022 年 TTM 热身不足和早期成员财务缺失；R604 应把 2022 年标为热身/覆盖披露，不因早期覆盖低而回填。
- 与 R578 13 因子：最大平均绝对相关 0.434（`dividend_yield`，signed +0.434）；其次 `idio_vol_60d_low` +0.302、`cs_spread_60d` -0.299、`fund_holding_ratio_low` +0.287。
- 与全 ext 字段：最大平均绝对相关 0.583（`ocf_margin_4q`，signed +0.583）；其次 `inventory_turnover_ttm` +0.435、`dividend_yield` +0.434、`rd_intensity` -0.420。
- 分布：panel 1%/50%/99% = -0.583 / 0.0715 / 1.522。
- 最接近历史：R594 把 `operating_cash_per_share` 的 `ocfps_qoq` 作为 conditioner 候选（R594 结果文件确认 39 个 pair，但 R596 OOS 0/39 → reject）；没有 `ocfps_yield` 因子。R575 `ocf_margin_4q` reject、R246 FCF/资产 reject。
- 结论：**Top 2；可以进入 R604 主筛。** 它是“数据字段被 conditioner 消费、但因子形式未被注册/测试”的典型残余候选。

#### 5.2.2 财务费用率与总成本率（不建议作为新家族）

- `financial_expense_ratio_ttm = TTM(financial_expenses)/TTM(revenue)`：panel 覆盖率 83.64%，有效日期 1,089，中位 253；与 R578 13 最大相关 0.247（`fund_holding_ratio_low`），但与全 ext 最大相关 0.616（`cash_to_assets`，signed -0.616），且 `int_cover` 已在 R23/R34/R35 被拒绝（R35 IC +0.0098、覆盖率 57.33%、F1/F2/F3 全否）。
- `financial_expense_to_assets = TTM(financial_expenses)/total_assets`：panel 覆盖率 83.68%，中位 253；与全 ext 最大 0.622（`cash_to_assets`，-0.622）。
- `total_cost_ratio_ttm = TTM(total_operating_costs)/TTM(revenue)`：panel 覆盖率 98.84%，中位 298；与全 ext 最大 0.577（`ocf_margin_4q`，-0.577）；R272 的单季营业利润率同比改善是 `research_only_rejected`，R574 的 TTM 营业利润率也在 20/60 日双口径被 reject（20d train +0.002024、validation +0.007482、增量 -0.014549、p 0.02047、q 0.02443）。
- `other_cost_ratio_ttm = (TTM(total_operating_costs) - TTM(operating_costs) - TTM(selling_expenses) - TTM(management_expenses) - TTM(financial_expenses)) / TTM(revenue)`：panel 覆盖率 81.78%，中位 247；与 `rd_intensity` 平均绝对相关 0.750，说明它主要就是研发/税金等残余，而 `rd_intensity` 在 R575 已 reject。
- 结论：**不是一个新家族，而是“财务费用/营业利润率/研发费用”已有家族的重排；不建议 R604 重复。**

### 5.3 股本结构家族

#### 5.3.1 `free_float_ratio`（流通股占比，低好，方向待验证）

- 公式：`float_shares / total_shares`，用 `announce_date` 后严格生效的最新股本记录。
- 经济逻辑：低流通比例代表筹码稀缺/大股东控制，可能有稀缺溢价，也可能代表流动性和治理折价；方向先验不稳健。按“低流通比例=稀缺”先写为低好。
- panel 覆盖率：82.09%；有效日期 1,093；中位横截面 245；首/末 2022-05-05 / 2026-11-05。
- 年覆盖：2022 71.70%、2023 73.80%、2024 80.52%、2025 88.08%、2026 95.26%。只有 300 个当前成员有股本历史，早期覆盖低主要是历史退出成员缺失，而不是随机缺失。
- 与 R578 13 因子：最大平均绝对相关 0.241（`fund_holding_ratio_low`，+0.228）；其次 `short_ratio_low` +0.212、`dividend_yield` +0.209。
- 与全 ext 字段：最大平均绝对相关 0.378（`holder_top10_free_float_share`，+0.378）；其次 `fund_holding_ratio_low` +0.241、`short_ratio_low` +0.214。它与已测的股东集中度因子同源但不等同。
- 分布：原始 shares 表均值 0.826、中位 0.979、25% 0.735、1% 0.176；panel 中 19.5% 的观测 <0.9，说明不是常数。
- 最接近历史：R87 前十大流通股东集中度（Discovery 强、Validation 衰减、分组反向，维度收官）；R581 `ext_alt_hs300_holder_top10_free_float_share`（100% 覆盖，train +0.038497、validation -0.036427、增量 -0.001825、p 0.4367、q 0.5966 → reject）。**没有 `float_shares/total_shares` 直接研究。**
- 结论：**Top 3，但仅作为“数据补齐后候选”。** 由于只有 300 个当前成员，R604 主筛不应纳入；建议先补 459/460 只历史成员的股本历史，再单独立轮。

#### 5.3.2 `free_float_ratio_yoy`（流通比例同比，低好或高好待定）

- 公式：`ratio_t / ratio_{t-4} - 1`，要求相隔 300-430 天的年报/中报期，缺失不补。
- panel 覆盖率：81.99%；有效日期 1,093；中位横截面 245。
- 经济逻辑：流通比例上升对应解禁/减持供给，可能负向；下降对应回购/锁定，可能正向。方向取决于事件结构，且 R59 已研究限售解禁、R68 已研究股权供给。
- 结论：**同族；R59/R68 已覆盖，不建议作为 R604 主筛。**

#### 5.3.3 `total_shares_yoy`（总股本稀释，低好）

- 公式：`total_shares_t / total_shares_{t-4} - 1`，要求相隔 300-430 天。
- panel 覆盖率：81.99%；有效日期 1,093；中位横截面 245。
- 最接近历史：R68 股权供给因子 `equity_supply_ratio_180d_low`；R575 覆盖率 100%、train +0.005885、validation -0.006658、增量 -0.001698、p 0.2023、q 0.5517 → reject。
- 结论：**已消费家族；不建议。**

### 5.4 资产负债表客户预收家族

#### 5.4.1 `advance_receipts_to_assets`（预收账款/总资产，高好）

- 公式：`advance_receipts / total_assets`，取公告日后最新值。
- panel 覆盖率：40.46%；有效日期 1,090；中位横截面 120；2022-2026 年覆盖 31.21%-48.57%。
- 经济逻辑：预收款是客户提前付款，理论上代表订单/议价能力；但新收入准则下很多公司把预收转入合同负债，本表只抓“预收账款”科目，覆盖率低且行业结构偏差大。
- 最接近历史：R242 预注册明确写 `advance_receipts_excluded: "Advance receipts are excluded by design because their coverage is only 32.99%, which would create a structural missingness regime."`
- 结论：**覆盖率不满足 75% 门槛，不能进入 R604。**

#### 5.4.2 `advance_receipts_to_revenue`（预收账款/TTM 营收，高好）

- panel 覆盖率：38.87%；有效日期 1,089；中位横截面 115；覆盖率同样不足。
- 结论：**不能进入 R604。**

#### 5.4.3 `advance_minus_receivables_to_revenue`（预收 - 应收 / TTM 营收，高好）

- 公式：`(advance_receipts - accounts_receivable) / TTM(revenue)`。
- 经济逻辑：客户预收减应收，衡量净客户资金占用/议价能力；但 `advance_receipts` 缺失不是随机，缺失期会把整因子变 null。
- 覆盖率：与 `advance_receipts_to_revenue` 同量级（约 39%），不满足门槛；**不建议。**

### 5.5 `metrics` 中 conditioner-only 字段

- `revenue_qoq` / `net_income_qoq`：原始非空 98.03% / 98.11%，但 R594 已把它们作为 8 个 financial conditioners 之一，R596 OOS 0/39；且 QoQ 受季节性影响，单季环比不是新家族。
- `operating_cash_per_share`：原始非空 97.68%，R594 已用 `ocfps_qoq` 作为 conditioner；R596 OOS 0/39。只有 TTM 收益率形式 `ocfps_yield_ttm` 是新的因子形式。
- 结论：**不再单独提出 `ocfps_qoq`、`ocfps_yoy`、`ocfps_stability`；这些是 conditioner 路线或 OCF yield 的变体。**

### 5.6 日线结构候选（全部已在历史研究中）

见 §3.3。结论：**没有新家族。**

### 5.7 竞价扫描候选（当前不可研究）

- `auction_vol_ratio`（竞价量比）：数据集已有字段，但只对“高开 ≥5% 且量比 ≥10”的命中事件保存；不是全市场截面。
- `auction_turnover = auction_volume * 100 / float_shares`：需要全市场竞价成交量和历史流通股本；当前 19 行单日样本不可算。
- `auction_amount = auction_volume * 100 * auction_price`：同上。
- `auction_gap = open_gap_pct`：已有字段，但只在命中事件内有值。
- `first_30m_return`：需要分钟数据，`data/kline_minute` 为空。
- 结论：**R575 的“等待 40 日”仍成立；当前 1/40 日，且即使 40 日也只是事件样本，不能做全市场横截面因子。**

### 5.8 行业与概念数据候选

- `ext_hy_ths` 可派生的行业动量/行业 RPS/行业宽度/个股相对行业强弱已经存在并已被 R575/R581 部分测试；不是新家族。
- `ext_gn_ths` 概念归属尚未采集（缺 `fuyao_api_key`）；概念动量、概念宽度、概念重叠度、概念龙头等都无法计算。
- `depth5` 无历史，盘口不平衡、深度斜率、买卖价差无法计算。
- 结论：**没有可执行的新候选。**

### 5.9 候选评分卡

| 候选 | 来源 | 方向 | panel 覆盖率 | 有效日期 | 中位横截面 | max \|ρ\| vs R578-13 | max \|ρ\| vs 全 ext | 结论 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `cash_flow_mix` | 现金流三表 | 高 | 98.48% | 1,089 | 298 | 0.121 | 0.517 (`ocf_margin_4q`) | **Top 1** |
| `financing_flow_share` | 现金流三表 | 低 | 98.48% | 1,089 | 298 | 0.088 | 0.248 (`ocf_margin_4q`) | **Top 1 同族** |
| `ocfps_yield_ttm` | metrics + 行情 | 高 | 82.51% | 1,089 | 248 | 0.434 (`dividend_yield`) | 0.583 (`ocf_margin_4q`) | **Top 2** |
| `free_float_ratio` | shares | 低 | 82.09% | 1,093 | 245 | 0.241 (`fund_holding_ratio_low`) | 0.378 (`holder_top10_free_float_share`) | Top 3，仅数据补齐后 |
| `net_cash_change_to_assets` | cash_flow | 待定 | 98.84% | 1,089 | 298 | 0.173 | 0.294 (`insider_net_buy_20d`，噪声) | 备选 |
| `financial_expense_ratio_ttm` | income | 低 | 83.64% | 1,089 | 253 | 0.247 | 0.616 (`cash_to_assets`) | 家族已测，不推荐 |
| `total_cost_ratio_ttm` | income | 低 | 98.84% | 1,089 | 298 | 0.282 | 0.577 (`ocf_margin_4q`) | 家族已测，不推荐 |
| `other_cost_ratio_ttm` | income | 低 | 81.78% | 1,089 | 247 | 0.246 | 0.750 (`rd_intensity`) | 与研发因子高度重叠，不推荐 |
| `fcf_proxy_to_assets_ttm` | cash_flow | 高 | 98.84% | 1,089 | 298 | 0.172 | 0.685 (`net_financing_4q_low`) | R246 已测，不推荐 |
| `advance_receipts_to_assets` | balance_sheet | 高 | 40.46% | 1,090 | 120 | 0.117 | — | 覆盖率不足 |
| `advance_receipts_to_revenue` | balance_sheet | 高 | 38.87% | 1,089 | 115 | 0.123 | — | 覆盖率不足 |
| `free_float_ratio_yoy` | shares | 待定 | 81.99% | 1,093 | 245 | 未单独计算 | — | R59/R68 同族 |
| `total_shares_yoy` | shares | 低 | 81.99% | 1,093 | 245 | 未单独计算 | — | R68/R575 同族 |

## 6. 查重审计

### 6.1 `rg` 结果

对 `scripts/` 和 `data/factor_research/research/` 做精确字符串搜索：

| 搜索词 | 结果 |
| --- | --- |
| `financial_expense_ratio` | 0 个脚本/研究文件 |
| `financial_expense_to_assets` | 0 |
| `total_cost_ratio` | 0 |
| `other_cost_ratio` | 0 |
| `net_cash_change_to_assets` | 0 |
| `ocfps_yield` | 0 |
| `advance_receipts_to` | 0 |
| `total_operating_costs` | 仅 `data/strategies/ai/.iterations/.../evidence/r281_runtime_assembly_audit.json` 的列审计；无研究 |
| `net_cash_change_yoy` | 仅 r281 列审计；无研究 |
| `free_float_ratio` | 仅 `build_alt_factor_data.py`、`_r265_build_alt_factor_data_r131.py`、`fetch_r163_holder_batch.py` 中的“前十大股东占流通股比例”字段；不是公司 `float_shares/total_shares` |

补充搜索 `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/LEDGER.md`（R22-R99 历史台账）后，找到以下真正相关的历史研究：

| 候选/主题 | 最接近历史研究 | 关键结果 | 结论 |
| --- | --- | --- | --- |
| `rd_expense / revenue` | R86 研发/商誉/无形/资本开支；R575 `ext_alt_hs300_rd_intensity` | R575：覆盖率 80.36%，train -0.011227、validation +0.031450、增量 +0.000633、p 0.9245、q 0.9620 | reject；不是新家族 |
| `financial_expenses` / 利息保障 | R23/R34/R35 `int_cover`：TTM 利润总额 / abs(TTM 财务费用) | R35：覆盖率 57.33%，IC +0.0098，F1/F2/F3 全否；R23 IC -0.012 | reject；财务费用水平/保障家族已测 |
| `total_operating_costs` / 营业利润率 | R272 单季营业利润率同比改善；R574 `operating_margin_ttm` | R272 `research_only_rejected`；R574 20d train +0.002024、validation +0.007482、增量 -0.014549、p 0.02047、q 0.02443 | reject；总成本率只是营业利润率的重排 |
| `cash_flow_mix` / 现金流构成 | R575 `ocf_margin_4q`、`cash_flow_stability_4q_low`、`cash_to_assets`、`net_financing_4q_low`；R246 FCF/资产；R569 现金缓冲；R570 净负债权益 | R575 `ocf_margin_4q`：80.73%，train +0.022428、validation -0.001384、增量 -0.000859、p 0.701、q 0.856；R246 FCF/资产 reject；R569/R570 reject | 家族邻近但不是同一因子；R604 可作为新组合形式探索 |
| `ocfps_yield` | R594 `ocfps_qoq` conditioner；R596 OOS；R575 `ocf_margin_4q` | R594 记录 39 个 pair；R596 0/39；R575 ocf_margin reject | 字段被 conditioner 消费，因子形式未被测；可探索 |
| `free_float_ratio` | R87 前十大流通股东集中度；R581 `ext_alt_hs300_holder_top10_free_float_share`；R60 基金持仓；R181 融券/流通股本 | R581 100% 覆盖，train +0.038497、validation -0.036427、增量 -0.001825、p 0.4367、q 0.5966；R87 维度收官 | 同行但不同定义；数据只有 300 当前成员，先补数据 |
| `advance_receipts` | R242 预注册排除 | R242 原文：覆盖率 32.99%，结构性缺失，排除 | 覆盖率不足，不能测 |
| `amplitude` | 早期低振幅研究；R579 `amplitude_trend_20_60` | 低振幅与低波腿相关 +0.919；R579 train +0.01212、validation +0.004613、增量 -0.005039、p 0.166、q 0.387 | reject/冗余；非新家族 |
| `upper_shadow` / `close_position` | R25 个股情绪因子 | `upper_shadow` 与 `close_position` 数学同源（1-x），IC/分组逐位一致 | 同一因子，不能重复 |
| `gap_return` | R581；R566 隔夜/日内；R307 跳空保留率 | R581 100% 覆盖，train +0.009076、validation -0.005819、增量 -0.003831、p 0.0465、q 0.4199 | reject；非新家族 |
| `intraday_risk_share` | R352 日内/隔夜风险占比 | 独立性最强但 C 袖替换无增量 | reject；非新家族 |
| `consecutive_limit_downs` | R55 涨跌停/连板结构 | 跌停事件稀疏、分组不可计算，4 因子无全过 | reject；非新家族 |
| 竞价量比 | R575 延期项 | 等待 40 个真实有效日；当前 1/40；且只保存命中事件 | 不可研究 |
| 股权激励 | R88 | 计划草案 295 个、首次授予 142 个；D1 失败、F1-F3 全否；两段方向不稳 | reject；数据已被消费 |
| 重大合同中标 | R91 | 51 个非空文件 / 326 行 / 51 symbol，事件集中在建筑央企；仅数据审计，未进入收益 | 数据阶段关闭 |
| 财报披露早晚 | R80/R81/R85 | R85 披露延迟截面百分位和同比变化无跨期稳定 IC，Discovery/Validation 方向翻转 | reject；数据已被消费 |
| 新闻情绪 | R72 | 12 文件 / 120 行 / 12 symbol / 约 4 天 | 历史覆盖缺口，不可研究 |
| 分析师预测修正 | R321 probe | 10 文件 / 2,996 行 / 10 symbol，固定 2026/27/28 预测列 | 不是完整预测 vintage 历史，不可研究 |

### 6.2 与 R578 13 因子的关系判断

- `cash_flow_mix` / `financing_flow_share`：与 13 因子最大 |ρ| 0.121/0.088，属于本项目近年最干净的“新财务组合”候选；但它们与全 ext 的 `ocf_margin_4q`/`net_financing_4q_low` 有 0.52/0.46 的中等相关，说明不是完全空白，只是当前 R578 组合未包含这类构成信息。
- `ocfps_yield`：与 `dividend_yield` 0.434、`idio_vol_60d_low` 0.302、`cs_spread_60d` -0.299、`fund_holding_ratio_low` 0.287，属于中等相关；经济上是现金收益率，不是股息率，但两者会同时偏向现金充裕的公司。
- `free_float_ratio`：与 `fund_holding_ratio_low` 0.241、`short_ratio_low` 0.212、`dividend_yield` 0.209，独立性可接受；但与已测的 `holder_top10_free_float_share` 0.378，且只有当前 300 只。
- `net_cash_change_to_assets`：与 13 因子最大 0.173，独立性很好，但方向不稳定；只能做备选。
- `financial_expense_ratio_ttm`：与 `cash_to_assets` -0.616，说明“财务费用低”与“现金多”高度同源；不宜当作独立新家族。
- `total_cost_ratio_ttm`：与 `ocf_margin_4q` -0.577；`other_cost_ratio_ttm`：与 `rd_intensity` +0.750；两者都不是独立信息。

## 7. Top 3 与 R604 设计建议

### 7.1 Top 3 排序

| 排名 | 候选 | 一句话公式 | panel 覆盖率 | 中位横截面 | 与 R578-13 最大 \|ρ\| | 说明 |
| ---: | --- | --- | ---: | ---: | ---: | --- |
| 1 | `cash_flow_mix` | `TTM(OCF) / (abs(TTM OCF)+abs(TTM ICF)+abs(TTM FIN))`，高好 | 98.48% | 298 | 0.121 | 现金流构成家族的首选；同族 `financing_flow_share` 一起测 |
| 2 | `ocfps_yield_ttm` | `TTM(operating_cash_per_share) / raw_close`，高好 | 82.51% | 248 | 0.434 | 现金流估值；与股息率中等相关，但不是同一因子 |
| 3 | `free_float_ratio` | `float_shares / total_shares`，低好（先验） | 82.09% | 245 | 0.241 | 股本结构；只有当前 300 只，建议补历史股本后再测，不进入 R604 主筛 |

**同族伴随因子：** `financing_flow_share`（`abs(TTM FIN)/gross sum`，低好），panel 覆盖率 98.48%，与 R578-13 最大 |ρ| 0.088；在 R604 主筛中作为第一家族的第二个腿。

### 7.2 R604 定位

- **类型：** `statistical_screen`，不是组合回测，不是正式加一，不是策略版本。
- **目的：** 回答“这三个残余现金流因子是否具有独立于 R578 13 因子的横截面预测信息”。
- **结论上限：** 最多 `watch_only`；不产生 `active_version`、订单、纸面目标或生产配置。
- **如果 0 个通过：** 写入负知识，关闭“本地残余现金流因子”方向，不再在窗口/方向/权重上搜索；下一轮应转向新数据。

### 7.3 样本与切分

- 成员：r526 逐日 HS300 历史成员。
- 样本：2022-05-05 至 2026-11-05；1,093 个交易日、327,900 个成员-日。
- 训练：2022-05-05 至 2024-12-31。
- 验证：2025-01-01 至 2025-10-13。
- 近期：2025-10-14 至 2026-11-05，仅诊断，不参与选择。
- 数据完整性：排除 `date=2026-10-15`；五个全市场快照按当日 r526 名单归一。
- 早期 TTM 覆盖：2022 年 `ocfps_yield` 覆盖 71.97%，低于 75%；R604 必须把“2022 年 TTM 热身期覆盖不足”作为披露项，不能通过回填或缩样本提高覆盖率。若项目统一要求“每年覆盖≥75%”，则 `ocfps_yield` 只能在 2023 年及以后评估，结果不能与全样本因子混比；这一点必须在预注册中写死。

### 7.4 因子列表（R604 主筛）

| 因子 id | 公式 | 方向 | 数据依赖 | 预处理 |
| --- | --- | --- | --- | --- |
| `cf_r604_cash_flow_mix` | `TTM(OCF)/gross_abs_sum`，`gross_abs_sum=abs(TTM OCF)+abs(TTM ICF)+abs(TTM FIN)` | 高 | cash_flow 三流 + total_assets | 4 个连续季度；gross_abs_sum < 1% × total_assets 置 null；截面 1%/99% winsorize |
| `cf_r604_financing_flow_share_low` | `abs(TTM FIN)/gross_abs_sum` | 低 | 同上 | 同上 |
| `cf_r604_ocfps_yield_ttm` | `TTM(OCFPS)/raw_close` | 高 | metrics.operating_cash_per_share + kline.raw_close | 4 个连续季度；raw_close>0；1%/99% winsorize |
| `cf_r604_free_float_ratio_low`（暂缓） | `float_shares/total_shares` | 低 | financials/shares | 公告日+1 生效；当前仅 300 只；数据补齐后再测 |

### 7.5 主口径与 BH family

- **主口径：** 5 个交易日 forward rank IC（与 R575/R581 的 `HORIZON=5` 一致，也与 R578 的 `signal_horizon=5` 对齐）。
- **确认性口径：** 20 日和 60 日 rank IC 只作为最终入选因子的稳健披露，不进入选择，不进入 BH family。
- **BH family：** `cash_flow_mix`、`financing_flow_share`、`ocfps_yield_ttm` 三个因子 × 1 个主口径 = **3 个检验**；BH q ≤ 0.20。
- 如果研究负责人坚持 20/60 双主口径，则 BH family = 3 × 2 = 6 个检验，q ≤ 0.20；必须在预注册中二选一，不能先看 5 日结果再改 20/60。

### 7.6 Gate 建议

沿用 R575/R581 的统计筛查模板，并补充财务因子专门的 PIT/中性化条件：

| Gate | 阈值 | 说明 |
| --- | ---: | --- |
| coverage | ≥75% panel rows | 以全部 327,900 行或预注册的 baseline 可用行为分母 |
| valid dates | ≥500 | 每日非空横截面 ≥30 |
| minimum cross-section | ≥30 | 不得用少数股票主导 |
| train IC | ≥0.005（绝对值）且方向与预注册一致 | 方向不能从 validation/recent 选 |
| validation IC | >0 且与 train 同号 | 验证段独立 |
| incremental IC | >0 | 对 R578 13 因子静态等权分数回归后的增量 |
| incremental NW p | ≤0.20 | Newey-West lag=5 |
| BH q | ≤0.20 | 3 个主口径检验的 BH |
| max corr vs R578-13 | ≤0.85 | 每个因子与每个 13 因子月度截面均值 |
| max corr vs stable7 | ≤0.85 | 作为补充披露 |
| industry+size neutral IC | train >0 且 validation >0 | `industry_size_neutral_score` 的既有口径 |
| data gap | 0 | 任何 PIT/季度不连续/缺失不得补 0 或前向填充 |

### 7.7 预期结果与决策规则

- 若只有 `cash_flow_mix` 通过：记为“单因子残余线索”，不直接做组合；下一轮独立轮次做 `cash_flow_mix` × 宏观 conditioner 的预注册研究。
- 若 `cash_flow_mix` 与 `financing_flow_share` 都通过且彼此相关 <0.85：可作为“现金流构成”双因子家族，进入后续独立轮次的组合/中性化验证；仍需独立 OOS。
- 若 `ocfps_yield` 通过但 `cash_flow_mix` 不通过：仅记为“现金流估值残余线索”，因为它与股息率/低波中等相关，不能声称新家族。
- 若 0 个通过：负知识关闭，不再在本地数据上新增“现金流家族”变体；下一轮必须引入新数据源。
- 任何情况下不得把 R604 的 5 日统计筛查结果直接当作组合收益或交易结论。

### 7.8 明确不纳入 R604 的候选

- `free_float_ratio`：当前只有 300 个当前成员；先补历史股本，后续独立轮次再测。
- `net_cash_change_to_assets`：方向不明确，容易被融资现金流污染；只在 R604 中作为诊断，不作为主因子。
- `financial_expense_ratio`、`total_cost_ratio`、`other_cost_ratio`、`fcf_proxy_to_assets`：分别属于 int_cover/营业利润率/研发费用/FCF 已测家族，不能再包装成新家族。
- `advance_receipts`：覆盖率不足。
- 所有日线结构、竞价、行业概念、盘口候选：要么已测，要么无历史数据。

## 8. 数据缺口与下一步建议

### 8.1 如果目标是“真正的新因子家族”，优先补以下数据

1. **全市场 9:25 竞价历史**：不是当前的“命中事件”表，而是每个交易日、每只股票的 `open_gap_pct`、`auction_vol_ratio`、`auction_amount`、`auction_turnover`。至少 40 个真实交易日；最好 2-3 年历史。当前 `ext_auction_scan` 只有 1 日/19 行，且只保存命中事件，不能做横截面。
2. **分钟线历史**：`data/kline_minute` 为空；R73 已记录“本地无分钟历史且外部接口不可达”。需要 HS300 历史成员的 1min/5min bar，才能做开盘 30 分钟动量、尾盘资金流、日内 VWAP 偏离、日内风险分解等。当前 R566 的日线代理已经全部失败。
3. **五档盘口历史**：`data/depth5` 为空；需要至少日频快照（最好分钟级）的 bid/ask volumes、spreads，才能做盘口不平衡、深度斜率、订单流失衡。当前 `depth_service.py` 只有实时链路。
4. **历史概念归属**：`ext_gn_ths` 没有数据，且缺 `fuyao_api_key`；同花顺概念只有当前快照，没有历史 vintage。概念动量、概念宽度、概念重叠度都无法做 PIT。
5. **完整财报科目**：当前 `financials` 只有 2021+，且没有 `rd_expense`、`total_current_assets`、`non_current_nets_total`、有息负债、合同负债等。需要至少 2018-2020 的历史和完整科目；否则 TTM 热身和经典财务比率都受限。R82 的 2020 补数只是临时离线缓存，不是正式主表。
6. **分析师预测历史**：`r321_eps_revision_probe` 只有 10 只股票、固定年份预测列，不是完整的时间戳预测历史。需要按报告日保存的 EPS/营收预测与评级修订，才能做真正的盈利预测修正因子。
7. **重大合同/中标完整历史**：R91 缓存仅 326 行/51 symbol/约 1 年，且集中在建筑央企；不足以做全指数横截面。若补到 2018 年以来全市场，可重新评估事件研究，但仍需处理行业集中度。

### 8.2 不推荐的方向

- 不再在 2022-2026 同一段样本上做窗口、方向、权重、行业中性化或阈值的再组合；R601/R602 已证明参数网格没有留下可用点（R601 0/27，R602 rejected）。
- 不把 `catalog_only` 或“注册表中有但没被字面引用”的因子再当作新因子；R581 的 19 个未测因子最终 0 个通过。
- 不把 `ocfps_qoq`、`revenue_qoq`、`net_income_qoq` 当作新因子；它们已被 R594 作为 conditioner 消费，R596 OOS 0/39。
- 不把 `advance_receipts`、`free_float_ratio` 直接塞进 R604 主筛；前者覆盖率 40%，后者只有当前 300 只。

## 9. 复现与附录

### 9.1 关键事实的复现路径

- 财务表 schema / 行数 / 非空率：`polars.read_parquet("data/financials/<table>/part.parquet")`。
- 财务 PIT：`backend/app/backtest/fundamentals.py` 的 `_pit_expr`、`financial_pit_date`；本报告用同一法定截止日+3 天回退逻辑，再做 `date > effective_date` 的严格过滤。
- 日线 schema：`data/kline_daily_enriched/date=*/part.parquet`；15 列，2,163 分区。
- R578 13 因子：`data/factor_research/research/r578_macro_gated_portfolio_result.json` 的 `metrics.design.candidates`。
- ext 字段：`data/ext_data/alt_hs300_v5_2026_12_06/timeseries/date=*/part.parquet`，111 个字段。
- R575/R581 的筛选门槛：`scripts/research_r575_untapped_incremental_screen.py`、`scripts/research_r581_untested_factor_screen.py`。
- R594 conditioner 结果：`data/factor_research/research/r594_new_financial_conditioner_ic_prescreen_result.json`；R596：`r596_new_financial_conditioner_oos_retest_result.json`。
- R88/R91/R80/R85/R72/R73：`data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/LEDGER.md` 对应轮次；R88 事件缓存 `data/research/r88_equity_incentive/`。

### 9.2 本报告的计算口径边界

- panel 覆盖率是“有 K 线价格的 422 个 symbol × 1,093 个交易日”的口径；不是 r526 全部 460 个成员的口径。R579/R581 已记录 159/460 个成员没有干净价格历史，本报告与之一致。
- 财务因子的覆盖率是 as-of PIT 后的非空比例；TTM 因子要求 4 个连续季度，未使用累计值硬凑。
- 月度相关性是 55 个月末的横截面 Spearman 均值；它不是 IC，也不是收益结论。
- 财务数据是当前快照，存在重述风险；`announce_date` 的源语义见 `fundamentals.py` 注释。银行/非银/地产的财务费用和杠杆口径不可比。
- `data/financials/shares` 只有 300 个当前成员，任何基于它的历史因子都有幸存者偏差；R604 不应把 `free_float_ratio` 与全历史成员因子混排。
- 本报告没有运行任何回测、组合模拟、订单或数据同步；没有创建 runner、ledger、数据文件或 Git 提交。

### 9.3 一句话结论

**如果 R604 只能在本地已有数据上做，它应该被定义为“现金流构成/估值的残余因子探索”，而不是“全新因子家族发现”；真正的下一轮新因子家族，需要先补全市场竞价、分钟、盘口、概念历史和完整财报科目。**
